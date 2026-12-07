"""M13 step 5: the NT and 8-K index check (plan reports/m13-nt8k-plan-2026-12-04.md, parts 1-3).

The evidence is `nt8k_index` / `nt8k_quarters` (src/ingestion/nt8k_index.py); the loads compared
with it are `filings_nt` and `filings_8k` from submissions.zip.

- A unit is one (accession, CIK) pair. A listed pair is matched when it is loaded with a form of
  the same source and the same filing date. Listed and loaded with different dates: a conflict,
  never matched. Loaded and listed in no quarter: unlisted. Neither is credited.
- Per quarter and source (part 2): I is the listed pairs of CIKs with a close in that quarter, M
  those matched; the quarter passes when M >= 99% of I and the unlisted pairs U are at most 1%
  of I + U, U counting loaded pairs filed before the quarter's read bound (amendment 2026-12-06).
  An empty I passes only when read, with no unlisted pair.
- A month is known for a source (part 1) when every quarter its window touches was read and
  passes, and no EDGAR business day lies between each quarter's bound and the window's end there.
- A pick's label (part 3): positive on a matched positive pair in the window; else unknown on an
  unmatched pair in play or (8-K) NULL items; else negative. Only in a known month.
- Parity (Codex C6): on every pick whose loaded pairs in the window are all matched, the ungated
  predicate must equal the screen's own flag, or the run stops (ParityError).

Unknown is never read as zero. With no quarter read, load() returns None and M13 keeps both
signals unproved (m13.INDEX_UNPROVED).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, timedelta

import duckdb

from src.db.queries.events import EVENT_ITEMS, LATE_FILING_DAYS, NT_NOTICE_FORMS
from src.ingestion.form4_sources import quarter_of, quarters
from src.ingestion.nt8k_index import EIGHT_K_FORMS, SOURCE_OF, quarter_bounds

SOURCES = ("late_filing", "8k_red_flag")
RED_FLAG_ITEMS = ("4.01", "4.02", "2.06", "3.01")
assert len({EVENT_ITEMS[i][2] for i in RED_FLAG_ITEMS}) == 1      # one window serves all four
WINDOW_DAYS = {"late_filing": LATE_FILING_DAYS, "8k_red_flag": EVENT_ITEMS[RED_FLAG_ITEMS[0]][2]}
MIN_MATCHED_PCT = 99
# Plan amendment 2026-12-06 (review fix 5): unlisted pairs above this share of listed plus unlisted
# fail the quarter, so an index listing nothing no longer passes the 99% bar on its own.
MAX_UNLISTED_PCT = 1
_NT = ", ".join(f"'{f}'" for f in NT_NOTICE_FORMS)
_8K = ", ".join(f"'{f}'" for f in EIGHT_K_FORMS)
_SRC = "CASE WHEN form_type IN (" + _NT + ") THEN 'late_filing' ELSE '8k_red_flag' END"
assert set(SOURCE_OF.values()) == set(SOURCES)


class ParityError(RuntimeError):
    """The ungated predicate and the screen's flag differ on rows both read: a defect."""


_LOADED = f"""SELECT accn, cik, filed, 'late_filing' AS src, NULL AS items FROM filings_nt WHERE form IN ({_NT})
              UNION ALL
              SELECT accn, cik, filed, '8k_red_flag' AS src, items FROM filings_8k WHERE form IN ({_8K})"""
_QUARTER = "CAST(year({d}) AS VARCHAR) || 'q' || CAST(quarter({d}) AS VARCHAR)"


def _quarter_checks(con: duckdb.DuckDBPyConnection, read: set[str]) -> dict:
    q_price = _QUARTER.format(d="price_date")
    q_loaded = _QUARTER.format(d="l.filed")
    rows = con.execute(f"""
        WITH priced AS (SELECT DISTINCT cik, {q_price} AS quarter FROM prices),
             -- n_dates: the pair's distinct listed dates over every quarter read. A pair listed
             -- with two dates is a conflict everywhere, as in the pick label (Codex C1).
             idx AS (SELECT *, count(DISTINCT filed) OVER (PARTITION BY accn, cik, src) AS n_dates
                     FROM (SELECT quarter, accn, cik, filed, {_SRC} AS src FROM nt8k_index)),
             loaded AS ({_LOADED}),
             i AS (SELECT idx.* FROM idx JOIN priced USING (cik, quarter)),
             listed AS (SELECT i.quarter, i.src, count(*) AS listed,
                               count(*) FILTER (WHERE l.filed = i.filed AND i.n_dates = 1) AS matched,
                               count(*) FILTER (WHERE l.filed <> i.filed OR (l.filed = i.filed AND i.n_dates > 1))
                                   AS conflicts
                        FROM i LEFT JOIN loaded l USING (accn, cik, src) GROUP BY 1, 2),
             -- unlisted: loaded pairs filed before the quarter's read bound (indexed_at: the index
             -- lists the filings before that day) and listed in no quarter (amendment 2026-12-06).
             unlisted AS (SELECT {q_loaded} AS quarter, l.src, count(*) AS unlisted
                          FROM loaded l JOIN priced p ON p.cik = l.cik AND p.quarter = {q_loaded}
                          JOIN nt8k_quarters nq ON nq.quarter = {q_loaded} AND l.filed < CAST(nq.indexed_at AS DATE)
                          WHERE NOT EXISTS (SELECT 1 FROM idx WHERE idx.accn = l.accn AND idx.cik = l.cik
                                                                AND idx.src = l.src)
                          GROUP BY 1, 2)
        SELECT coalesce(a.quarter, u.quarter), coalesce(a.src, u.src), coalesce(a.listed, 0),
               coalesce(a.matched, 0), coalesce(a.conflicts, 0), coalesce(u.unlisted, 0)
        FROM listed a FULL JOIN unlisted u ON u.quarter = a.quarter AND u.src = a.src""").fetchall()
    got = {(src, q): (n, m, c, u) for q, src, n, m, c, u in rows}
    out = {}
    for q in read:
        for src in SOURCES:
            n, m, c, u = got.get((src, q), (0, 0, 0, 0))
            out[(src, q)] = {"listed": n, "matched": m, "share": m / n if n else None,
                             "pass": 100 * m >= MIN_MATCHED_PCT * n and 100 * u <= MAX_UNLISTED_PCT * (n + u),
                             "conflicts": c, "unlisted": u}
    return out


@dataclass
class IndexCheck:
    bounds: dict[str, date]                   # quarter read -> its coverage bound r (a date)
    checks: dict[tuple[str, str], dict]       # (source, quarter) -> the per-quarter check
    holidays: set[date]
    parity: dict[str, dict] = field(default_factory=lambda: {s: {"compared": 0, "left_out": 0} for s in SOURCES})

    def _business(self, d: date) -> bool:
        return d.isoweekday() < 6 and d not in self.holidays

    def month_known(self, src: str, as_of: date) -> bool:
        first = as_of - timedelta(days=WINDOW_DAYS[src] - 1)
        for q in quarters(quarter_of(first), quarter_of(as_of)):
            if q not in self.bounds or not self.checks[(src, q)]["pass"]:
                return False
            d, b = self.bounds[q], min(as_of, quarter_bounds(q)[1])
            while d <= b:
                if self._business(d):
                    return False
                d += timedelta(days=1)
        return True

    def labels(self, con: duckdb.DuckDBPyConnection, ciks: list[int], as_of: date,
               screen_flags: dict[int, dict[str, bool]]) -> dict[int, dict[str, bool | None]]:
        """{cik: {source: True | False | None}} for picks on as_of. screen_flags: the screen's own
        late_filing and red-flag signals for each pick, for the parity check."""
        if not ciks:
            return {}
        known = {s: self.month_known(s, as_of) for s in SOURCES}
        ph = ",".join("?" * len(ciks))
        listed, loaded = {}, {}
        for side, accn, cik, src, filed, items in con.execute(f"""
                SELECT 'i', accn, cik, {_SRC}, filed, NULL FROM nt8k_index WHERE cik IN ({ph})
                UNION ALL
                SELECT 'l', accn, cik, src, filed, items FROM ({_LOADED}) WHERE cik IN ({ph})""",
                list(ciks) * 2).fetchall():
            if side == "i":
                listed.setdefault((cik, src), {}).setdefault(accn, set()).add(filed)
            else:
                loaded.setdefault((cik, src), {})[accn] = (filed, items)
        out = {}
        for cik in ciks:
            out[cik] = {}
            for src in SOURCES:
                lo = as_of - timedelta(days=WINDOW_DAYS[src])
                inside = lambda d: lo < d <= as_of        # noqa: E731
                li, ld = listed.get((cik, src), {}), loaded.get((cik, src), {})
                matched = {a for a in li.keys() & ld.keys() if li[a] == {ld[a][0]}}
                in_play = {a for a, ds in li.items() if any(inside(d) for d in ds)} | \
                          {a for a, (d, _) in ld.items() if inside(d)}

                def positive(a):
                    if src == "late_filing":
                        return True
                    items = ld[a][1]
                    return items is not None and bool({t.strip() for t in items.split(",")} & set(RED_FLAG_ITEMS))
                pos = any(positive(a) for a in in_play & matched)
                # Parity: the screen reads the loaded pairs dated in the window.
                if all(a in matched for a, (d, _) in ld.items() if inside(d)):
                    self.parity[src]["compared"] += 1
                    if pos != bool(screen_flags.get(cik, {}).get(src)):
                        raise ParityError(f"{src} CIK {cik} on {as_of}: index predicate {pos}, "
                                          f"screen {screen_flags.get(cik, {}).get(src)}")
                else:
                    self.parity[src]["left_out"] += 1
                if not known[src]:
                    out[cik][src] = None
                elif pos:
                    out[cik][src] = True
                elif in_play - matched or (src == "8k_red_flag" and any(ld[a][1] is None for a in in_play & matched)):
                    out[cik][src] = None
                else:
                    out[cik][src] = False
        return out

    def report(self) -> dict:
        """The per-quarter table and the parity counts, for the dated note."""
        return {"quarters": [{"source": s, "quarter": q, "bound": self.bounds[q].isoformat(), **c}
                             for (s, q), c in sorted(self.checks.items(), key=lambda kv: (kv[0][0], kv[0][1]))],
                "parity": self.parity}


def load(con: duckdb.DuckDBPyConnection) -> IndexCheck | None:
    """The index evidence and its per-quarter checks, or None when no quarter was read."""
    bounds = {q: r for q, r in con.execute("SELECT quarter, CAST(indexed_at AS DATE) FROM nt8k_quarters").fetchall()}
    if not bounds:
        return None
    holidays = {d for (d,) in con.execute("SELECT day FROM edgar_holidays").fetchall()}
    return IndexCheck(bounds, _quarter_checks(con, set(bounds)), holidays)
