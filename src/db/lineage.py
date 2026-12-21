"""M13 item 3, part B: issuer lineage, a reviewed seed of successions (plan #72, resolved).

An edge is written only from filings that state the succession: an 8-K12B or 8-K12G3 under Rule
12g-3(a) naming both issuers, the effective date and the conversion, and the successor's cover
evidence naming the priced class. Never a name or ticker match. Each edge records accessions,
section locators and quotes (Codex: the Alphabet 8-K12B serves both roles).

Applied by the backtest only (`metrics_sql(lineage=True)`), and only from active_from, the latest
of the effective date, the succession filing and the cover filing (C1). Only share_ratio 1, with
full evidence and a class pair whose symbol is the successor's priced ticker (C4). One edge per CIK
pair, so classes never multiply facts. The activation date is not the successor's first trading
session; prices stay as today's ticker map gives them.
"""
from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass
from datetime import date

import duckdb


@dataclass(frozen=True)
class Edge:
    predecessor_cik: int
    successor_cik: int
    effective: date
    succession_accn: str
    succession_form: str
    succession_filed: date
    succession_locator: str
    succession_quote: str
    cover_accn: str
    cover_filed: date
    cover_locator: str
    cover_quote: str
    share_ratio: float
    classes: tuple[tuple[str, str, str], ...]       # (predecessor class, successor class, symbol)
    # Price lineage (plan 2026-12-14, A.2): a filing quote that the class traded as the successor's
    # series from continuity_from through the succession. None: no closes are copied.
    continuity_from: date | None = None
    continuity_accn: str | None = None
    continuity_quote: str | None = None
    # The feed symbols that identify the proved class on a row date (review C2): (symbol, last day,
    # or None for the class's current symbol, which must be the successor series' ticker). A close
    # stamped with any other symbol is not copied.
    continuity_symbols: tuple[tuple[str, date | None], ...] = ()


def active_from(effective: date, succession_filed: date, cover_filed: date) -> date:
    return max(effective, succession_filed, cover_filed)


# Evidence fetched 2026-12-01: edgar-obsidian-quant-checks/m13-3-lineage/ (manifest.json, sha256).
LINEAGE_SEED: tuple[Edge, ...] = (
    Edge(34088, 2115436, date(2026, 7, 1),
         "0001193125-26-291990", "8-K12B", date(2026, 7, 1),
         "Explanatory Note (Rule 12g-3(a) successor registrant); Item 2.01 (conversion)",
         "each share of common stock, without par value, of ExxonMobil (“ExxonMobil Common Stock”) issued "
         "and outstanding immediately prior to the Effective Time (other than treasury shares, which were "
         "cancelled) was automatically exchanged for one share of common stock, par value $0.001 per share, of "
         "ExxonMobil Holdings Corporation",
         "0001193125-26-291990", date(2026, 7, 1),
         "cover page, Securities registered pursuant to Section 12(b) of the Act",
         "Common Stock, par value $0.001 XOM New York Stock Exchange",
         1.0, (("Common Stock, without par value", "Common Stock, par value $0.001", "XOM"),),
         # 10-K for 2009 (filed 2010-02-26), Item 5. The 10-K for 2025 (0000034088-26-000045, filed
         # 2026-02-18) lists "Common Stock, without par value XOM New York Stock Exchange" on its cover,
         # and the successor's 10-Q the hand-over (cover_quote). Evidence fetched 2026-12-14:
         # edgar-obsidian-quant-checks/price-lineage-evidence/ (manifest.json, sha256).
         date(2009, 1, 1), "0001193125-10-042929",
         "The principal market where ExxonMobil common stock (XOM) is traded is the New York Stock Exchange",
         (("XOM", None),)),
    Edge(1288776, 1652044, date(2015, 10, 2),
         "0001193125-15-336577", "8-K12B", date(2015, 10, 2),
         "Explanatory Note (Rule 12g-3(a) successor issuer); Items 1.01 and 3.03 (conversion)",
         "each share of each class of Google stock issued and outstanding immediately prior to the Alphabet "
         "Merger automatically converted into an equivalent corresponding share of Alphabet stock",
         "0001193125-15-336577", date(2015, 10, 2),
         "Item 1.01 (classes and symbols; 2015 covers have no symbol column)",
         "Alphabet Class C shares and Alphabet Class A shares continue to trade on the NASDAQ Global Select "
         "Market on an uninterrupted basis under the symbol “GOOG” and “GOOGL” respectively",
         1.0, (("Google Class A Common Stock", "Alphabet Class A Common Stock", "GOOGL"),
               ("Google Class C Capital Stock", "Alphabet Class C Capital Stock", "GOOG")),
         # Alphabet's 10-K for 2015 (m13-3-lineage/raw/googl-10k-2015.html), Item 5: one Class A line
         # under GOOG, then GOOGL. The 8-K12B adds the uninterrupted trading through the succession.
         date(2004, 8, 19), "0001652044-16-000012",
         "Our Class A common stock has been listed on the Nasdaq Global Select Market under the symbol "
         "“GOOG” since August 19, 2004 and under the symbol \"GOOGL\" since April 3, 2014",
         # Class A only: GOOG through 2014-04-02, GOOGL after. The Class C series (GOOG today) is
         # not proved by this quote and is never copied (review C2).
         (("GOOG", date(2014, 4, 2)), ("GOOGL", None))),
)


def sync_lineage(con: duckdb.DuckDBPyConnection) -> None:
    """Make issuer_lineage and issuer_lineage_classes equal LINEAGE_SEED (the code is the source)."""
    edges = {(e.predecessor_cik, e.successor_cik, e.effective, e.succession_accn, e.succession_form,
              e.succession_filed, e.succession_locator, e.succession_quote, e.cover_accn, e.cover_filed,
              e.cover_locator, e.cover_quote, e.share_ratio) for e in LINEAGE_SEED}
    classes = {(e.predecessor_cik, e.successor_cik, *c) for e in LINEAGE_SEED for c in e.classes}
    if ({tuple(r) for r in con.execute("SELECT * FROM issuer_lineage").fetchall()} == edges
            and {tuple(r) for r in con.execute("SELECT * FROM issuer_lineage_classes").fetchall()} == classes):
        return
    con.begin()
    try:
        con.execute("DELETE FROM issuer_lineage_classes")
        con.execute("DELETE FROM issuer_lineage")
        con.executemany("INSERT INTO issuer_lineage VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", sorted(edges))
        con.executemany("INSERT INTO issuer_lineage_classes VALUES (?, ?, ?, ?, ?)", sorted(classes))
        con.commit()
    except BaseException:
        con.rollback()
        raise


# The day an edge takes effect, as SQL over issuer_lineage l (greatest skips NULLs; an edge missing
# a date is excluded by active_edges_sql's evidence test anyway).
ACTIVE_FROM_SQL = "greatest(l.effective, l.succession_filed, l.cover_filed)"


def active_edges_sql(at: str = "$as_of") -> str:
    """Edges in force on `at` (default $as_of): active, 1:1, full evidence, and a class pair whose
    symbol is the ticker of the successor's latest quote by `at`, the quote the panel prices it by
    (review C2). No quote yet: not in force. One row per (predecessor, successor). `at` may be a
    column of an outer query (survivorship's horizon end)."""
    return f"""
    SELECT l.predecessor_cik, l.successor_cik FROM issuer_lineage l
    WHERE {ACTIVE_FROM_SQL} <= {at} AND l.share_ratio = 1
      AND l.effective IS NOT NULL AND l.succession_filed IS NOT NULL AND l.cover_filed IS NOT NULL
      AND l.succession_accn IS NOT NULL AND l.succession_quote IS NOT NULL
      AND l.cover_accn IS NOT NULL AND l.cover_quote IS NOT NULL
      AND EXISTS (SELECT 1 FROM issuer_lineage_classes c
                  JOIN (SELECT ticker FROM prices WHERE cik = l.successor_cik AND price_date <= {at}
                        ORDER BY price_date DESC LIMIT 1) q ON upper(c.symbol) = upper(q.ticker)
                  WHERE c.predecessor_cik = l.predecessor_cik AND c.successor_cik = l.successor_cik
                    AND c.predecessor_class IS NOT NULL AND c.successor_class IS NOT NULL)
    """


def lineage_facts_sql(policy: str = "as_first_reported") -> str:
    """The facts (FACTS: xbrl_facts and the reviewed extension rows) plus each active edge's
    predecessor facts under the successor's CIK, with their own
    accession and filing date. A fact the successor also reports (same accession, taxonomy, tag, unit,
    period start and end) is kept once, as the successor's (C2), but only when the successor's copy
    is one the resolver may read on $as_of under the policy: a copy filed later never hides a
    known one (review C1). Binds $as_of."""
    from src.db.pit import FACTS, admissible_sql
    return f"""(
    -- NOT MATERIALIZED: each of the three reads keeps its own filters on the scan; a materialized x
    -- would hold every fact row once per reader (Codex P2-3 C3).
    WITH e AS ({active_edges_sql()}), x AS NOT MATERIALIZED ({FACTS})
    SELECT * FROM x
    UNION ALL
    SELECT f.* REPLACE (e.successor_cik AS cik)
    FROM x f JOIN e ON f.cik = e.predecessor_cik
    -- s.cik IN (successors): uncorrelated, so it filters the scan. Without it DuckDB builds the
    -- anti join's hash table over every fact (77M rows on live, three times; profile 2026-12-05).
    WHERE NOT EXISTS (SELECT 1 FROM x s
                      WHERE s.cik IN (SELECT successor_cik FROM e)
                        AND s.cik = e.successor_cik AND s.accn = f.accn AND s.taxonomy = f.taxonomy
                        AND s.tag = f.tag AND s.unit = f.unit AND s.period_start = f.period_start
                        AND s.period_end = f.period_end
                        AND {admissible_sql(policy, "s")}
                      )
    )"""


# ---- price lineage (plan reports/m13-price-lineage-plan-2026-12-14.md) -----------------------

# Tables keyed by CIK that describe one price series. Inside price_lineage a temp view of the same
# name shadows each (DuckDB resolves the temp catalog first, in macros too: split_factor).
SERIES_TABLES = ("prices", "splits", "dividends", "price_actions_held")
# One action that two feeds date differently: the same value within this many days (review C9).
SAME_ACTION_DAYS = 7


def base_table(con: duckdb.DuckDBPyConnection, table: str) -> str:
    """The stored table behind any temp view of the same name (price_lineage shadows them)."""
    db = con.execute("SELECT current_database()").fetchone()[0]
    return f'"{db}".main.{table}'


def seed_continuity() -> dict[tuple[int, int], tuple[date, str, str, tuple]]:
    return {(e.predecessor_cik, e.successor_cik):
            (e.continuity_from, e.continuity_accn, e.continuity_quote, e.continuity_symbols)
            for e in LINEAGE_SEED
            if e.continuity_from and e.continuity_accn and e.continuity_quote and e.continuity_symbols}


@contextmanager
def price_lineage(con: duckdb.DuckDBPyConnection,
                  continuity: dict[tuple[int, int], tuple[date, str, str, tuple]] | None = None):
    """Backtest only (lineage=True). Copies each qualifying edge's proved successor series (prices,
    splits, dividends, held price actions, price status) to its predecessor, from continuity_from on
    (A.1, A.2, A.4): a leg or window crossing the succession reads one series under either CIK.
    Which CIK is in a cross-section is membership_sql's rule (A.3), on `lineage_copy`.

    An edge qualifies with a 1:1 ratio, complete succession and cover evidence, and a continuity
    quote whose current symbol is one of the edge's class symbols and the successor series' ticker.
    Only closes stamped with a symbol the quote proves on their date are copied (review C2); an
    action is copied when its symbol is proved on its ex-date: a held action's own, else that of the
    successor's close on or before it (with none, the first one after). Each CIK has one status row and
    at most one close or action per key: where both have one the copy wins (review C1). The
    predecessor's own close is kept where the copy has none to replace it (review C8): any symbol
    before the copy's first close, after it only a symbol the quote proves. So a close is never dropped
    because of a later one. Its own action is kept when the close on or before its ex-date is its own,
    or the last close before it is and the quote proves the symbol (review C9: the copy starts on the
    ex-date). Any other own action of the proved series is held: the feeds disagree, so a return across it
    is unknown, never silently wrong. Two records of one action at the same value within SAME_ACTION_DAYS
    count once: the earlier stays, the later is held. A copied action dated before the copy's first close
    is proved only by that close: with own closes before it, it is held from that close unless the own
    record matches. So no row dated after a day changes what that day reads (review C10).
    Temp objects only: the stored tables are untouched, and all are dropped on exit.
    The insider price check reads the stored closes (`stored_prices_sql`, review C3)."""
    cont = seed_continuity() if continuity is None else continuity
    base = {t: base_table(con, t) for t in (*SERIES_TABLES, "price_status")}
    created: list[str] = []
    try:
        con.execute("CREATE OR REPLACE TEMP TABLE lineage_copy (predecessor_cik INTEGER, successor_cik INTEGER, "
                    "copy_from DATE, continuity_accn VARCHAR, active_from DATE)")
        created.append("TABLE lineage_copy")
        con.execute("CREATE OR REPLACE TEMP TABLE lineage_symbols (predecessor_cik INTEGER, successor_cik INTEGER, "
                    "symbol VARCHAR, valid_to DATE)")
        created.append("TABLE lineage_symbols")
        cont = {k: v for k, v in sorted(cont.items()) if all(v)}
        if cont:
            con.executemany("INSERT INTO lineage_copy SELECT ?, ?, ?, ?, NULL",
                            [(p, s, f, a) for (p, s), (f, a, _q, _y) in cont.items()])
            con.executemany("INSERT INTO lineage_symbols SELECT ?, ?, upper(?), ?",
                            [(p, s, sym, to) for (p, s), (*_, syms) in cont.items() for sym, to in syms])
        con.execute(f"""DELETE FROM lineage_copy c WHERE NOT EXISTS (
            SELECT 1 FROM issuer_lineage l
            JOIN issuer_lineage_classes k USING (predecessor_cik, successor_cik)
            JOIN lineage_symbols y USING (predecessor_cik, successor_cik)
            JOIN {base["price_status"]} ps ON ps.cik = l.successor_cik
            WHERE l.predecessor_cik = c.predecessor_cik AND l.successor_cik = c.successor_cik
              AND y.valid_to IS NULL AND upper(k.symbol) = y.symbol AND upper(ps.ticker) = y.symbol
              AND l.share_ratio = 1 AND l.effective IS NOT NULL AND l.succession_filed IS NOT NULL
              AND l.cover_filed IS NOT NULL AND l.succession_accn IS NOT NULL AND l.succession_quote IS NOT NULL
              AND l.cover_accn IS NOT NULL AND l.cover_quote IS NOT NULL
              AND k.predecessor_class IS NOT NULL AND k.successor_class IS NOT NULL)""")
        con.execute(f"""UPDATE lineage_copy c SET active_from = {ACTIVE_FROM_SQL}
                        FROM issuer_lineage l WHERE l.predecessor_cik = c.predecessor_cik
                          AND l.successor_cik = c.successor_cik""")
        bound = """EXISTS (SELECT 1 FROM lineage_symbols y WHERE y.predecessor_cik = c.predecessor_cik
                           AND y.successor_cik = c.successor_cik AND y.symbol = upper(p.ticker)
                           AND (y.valid_to IS NULL OR p.price_date <= y.valid_to))"""
        con.execute(f"""CREATE OR REPLACE TEMP TABLE lineage_prices AS
            SELECT p.* REPLACE (c.predecessor_cik AS cik), FALSE AS own FROM {base["prices"]} p
            JOIN lineage_copy c ON p.cik = c.successor_cik AND p.price_date >= c.copy_from
            WHERE {bound}""")
        created.append("TABLE lineage_prices")
        con.execute("DELETE FROM lineage_copy WHERE predecessor_cik NOT IN (SELECT cik FROM lineage_prices)")
        # Review C8: the predecessor's own closes that no copied close replaces.
        con.execute(f"""INSERT INTO lineage_prices
            SELECT p.*, TRUE FROM {base["prices"]} p
            JOIN lineage_copy c ON p.cik = c.predecessor_cik
            JOIN (SELECT cik, min(price_date) AS first_copied FROM lineage_prices GROUP BY cik) f ON f.cik = p.cik
            WHERE (p.price_date < f.first_copied OR {bound})
              AND NOT EXISTS (SELECT 1 FROM lineage_prices x WHERE x.cik = p.cik AND x.price_date = p.price_date)""")
        con.execute(f"""CREATE OR REPLACE TEMP VIEW prices AS
            SELECT * FROM {base["prices"]} WHERE cik NOT IN (SELECT predecessor_cik FROM lineage_copy)
            UNION ALL SELECT * EXCLUDE (own) FROM lineage_prices""")
        created.append("VIEW prices")

        def close_proved(when: str) -> str:
            return f"""(SELECT {bound} FROM (SELECT ticker, price_date FROM {base["prices"]}
                        WHERE cik = a.cik AND price_date {when} LIMIT 1) p)"""
        # Whether the quote proves action a's symbol: its own where the importer stored one (a held
        # action), else that of its CIK's last close on or before the ex-date (NULL: no such close).
        proved = f"""CASE WHEN a.ticker IS NOT NULL
                          THEN (SELECT {bound} FROM (SELECT a.ticker AS ticker, a.ex_date AS price_date) p)
                          ELSE {close_proved("<= a.ex_date ORDER BY price_date DESC")} END"""
        # The predecessor's actions from copy_from on, one row per kind and ex-date (review C8, C9). A row
        # dated after a day never changes what that day reads (review C10), so of two records that
        # disagree the later is the one held, from its own date.
        con.execute(f"""CREATE OR REPLACE TEMP TABLE lineage_actions AS
            WITH a AS (
                SELECT cik, 'split' AS kind, ex_date, ratio AS value, NULL::VARCHAR AS ticker, source,
                       NULL::TIMESTAMP AS held_at, FALSE AS held FROM {base["splits"]}
                UNION ALL SELECT cik, 'dividend', ex_date, amount_raw, NULL, source, NULL, FALSE FROM {base["dividends"]}
                UNION ALL SELECT cik, kind, ex_date, value, ticker, source, held_at, TRUE FROM {base["price_actions_held"]}
            ), first_copied AS (
                SELECT cik, min(price_date) AS d FROM lineage_prices WHERE NOT own GROUP BY cik
            ), proved AS (
                -- early: before the copy's first close, with own closes screened by then. Only that later
                -- close brings the action into the series.
                SELECT a.* REPLACE (c.predecessor_cik AS cik), f.d AS first_copied,
                       a.ex_date < f.d AND EXISTS (SELECT 1 FROM lineage_prices x WHERE x.cik = f.cik
                                                   AND x.own AND x.price_date < f.d) AS early
                FROM a JOIN lineage_copy c ON a.cik = c.successor_cik AND a.ex_date >= c.copy_from
                JOIN first_copied f ON f.cik = c.predecessor_cik
                WHERE coalesce({proved}, {close_proved("> a.ex_date ORDER BY price_date")})
            ), copied AS (
                SELECT * EXCLUDE (first_copied, early) FROM proved WHERE NOT early
            ), own AS (
                SELECT a.*, coalesce({proved}, FALSE) AS proved,
                       (SELECT arg_max(x.own, x.price_date) FROM lineage_prices x
                        WHERE x.cik = a.cik AND x.price_date <= a.ex_date) AS own_at,
                       (SELECT arg_max(x.own, x.price_date) FROM lineage_prices x
                        WHERE x.cik = a.cik AND x.price_date < a.ex_date) AS own_before,
                       EXISTS (SELECT 1 FROM copied k WHERE k.cik = a.cik AND k.kind = a.kind AND k.value = a.value
                               AND date_diff('day', k.ex_date, a.ex_date) BETWEEN 1 AND {SAME_ACTION_DAYS}) AS redated
                FROM a JOIN lineage_copy c ON a.cik = c.predecessor_cik AND a.ex_date >= c.copy_from
                WHERE NOT EXISTS (SELECT 1 FROM copied k WHERE k.cik = a.cik AND k.kind = a.kind
                                  AND k.ex_date = a.ex_date AND k.held = a.held)
            ), kept AS (
                SELECT * EXCLUDE (own_at, own_before, redated, held), held OR redated OR NOT keep AS held
                FROM (SELECT *, coalesce(own_at, TRUE) OR (coalesce(own_before, FALSE) AND proved) AS keep FROM own)
                WHERE keep OR proved
            ), merged AS (
                SELECT k.* REPLACE (k.held OR EXISTS (
                           SELECT 1 FROM kept o WHERE NOT o.held AND o.cik = k.cik AND o.kind = k.kind AND o.value = k.value
                             AND date_diff('day', o.ex_date, k.ex_date) BETWEEN 1 AND {SAME_ACTION_DAYS}) AS held)
                FROM copied k
                UNION ALL
                SELECT * EXCLUDE (proved, keep) FROM kept
                UNION ALL
                -- An early action the predecessor's own record does not match is held from the first
                -- copied close, where the two series meet.
                SELECT * EXCLUDE (first_copied, early) REPLACE (first_copied AS ex_date, TRUE AS held) FROM proved p
                WHERE early AND NOT EXISTS (SELECT 1 FROM kept o WHERE o.cik = p.cik AND o.kind = p.kind
                                              AND o.ex_date = p.ex_date AND o.value = p.value AND o.held = p.held)
            )
            SELECT * REPLACE (CASE WHEN held THEN coalesce(ticker, (SELECT arg_max(q.ticker, q.price_date) FROM lineage_prices q
                                                           WHERE q.cik = merged.cik AND q.price_date <= merged.ex_date), '') END AS ticker,
                              CASE WHEN held THEN coalesce(held_at, now()::TIMESTAMP) END AS held_at)
            FROM merged""")
        created.append("TABLE lineage_actions")
        for t, cols in (("splits", "cik, ex_date, value, source"), ("dividends", "cik, ex_date, value, source"),
                        ("price_actions_held", "cik, kind, ex_date, value, ticker, source, held_at")):
            which = "held" if t == "price_actions_held" else f"NOT held AND kind = '{t[:-1]}'"
            con.execute(f"""CREATE OR REPLACE TEMP VIEW {t} AS
                SELECT b.* FROM {base[t]} b LEFT JOIN lineage_copy c ON b.cik = c.predecessor_cik
                WHERE c.predecessor_cik IS NULL OR b.ex_date < c.copy_from
                UNION ALL
                SELECT {cols} FROM lineage_actions WHERE {which}""")
            created.append(f"VIEW {t}")
        con.execute(f"""CREATE OR REPLACE TEMP VIEW price_status AS
            SELECT * FROM {base["price_status"]} WHERE cik NOT IN (SELECT predecessor_cik FROM lineage_copy)
            UNION ALL
            SELECT x.* REPLACE (c.predecessor_cik AS cik,
                                least(own.first_date, (SELECT min(price_date) FROM lineage_prices
                                                       WHERE cik = c.predecessor_cik)) AS first_date)
            FROM {base["price_status"]} x JOIN lineage_copy c ON x.cik = c.successor_cik
            LEFT JOIN {base["price_status"]} own ON own.cik = c.predecessor_cik""")
        created.append("VIEW price_status")
        # Review C6: the symbols a quote proves, for both CIKs of an edge from the copy on, so a proved
        # change of symbol inside one series is not a return break (lineage_ticker_sql).
        con.execute("""CREATE OR REPLACE TEMP VIEW lineage_series_symbols AS
            SELECT x.cik, y.symbol, y.valid_to, c.copy_from, 'lineage ' || c.predecessor_cik || '>' || c.successor_cik AS series
            FROM lineage_symbols y JOIN lineage_copy c USING (predecessor_cik, successor_cik),
                 LATERAL (SELECT c.predecessor_cik AS cik UNION ALL SELECT c.successor_cik) x""")
        created.append("VIEW lineage_series_symbols")
        # Review C3: the insider price check keeps the stored closes and splits (plan Part B).
        con.execute(f"CREATE OR REPLACE TEMP VIEW lineage_stored_prices AS SELECT * FROM {base['prices']}")
        created.append("VIEW lineage_stored_prices")
        con.execute(f"""CREATE OR REPLACE TEMP MACRO lineage_stored_split_factor(p_cik, p_date) AS (
            SELECT coalesce(product(ratio), 1.0) FROM {base['splits']} WHERE cik = p_cik AND ex_date > p_date)""")
        created.append("MACRO lineage_stored_split_factor")
        yield
    finally:
        for obj in reversed(created):
            kind, name = obj.split()
            con.execute(f"DROP {kind} IF EXISTS temp.main.{name}")


def lineage_scope(con: duckdb.DuckDBPyConnection, lineage: bool):
    """price_lineage(con) for a lineage run, else a no-op: the one switch callers use."""
    from contextlib import nullcontext
    return price_lineage(con) if lineage else nullcontext()


def membership_sql(alias: str = "v") -> str:
    """A.3, as a WHERE clause on <alias>.cik, for each copied edge: before active_from the successor
    is not a member, from it the predecessor is not, whether or not the facts edge is in force that
    day (review C2: a dated ticker mismatch must not leave both). Needs price_lineage's `lineage_copy`."""
    return f"""{alias}.cik NOT IN (SELECT successor_cik FROM lineage_copy WHERE active_from > $as_of)
      AND {alias}.cik NOT IN (SELECT predecessor_cik FROM lineage_copy WHERE active_from <= $as_of)"""


def lineage_ticker_sql(alias: str) -> str:
    """Review C6, C7: <alias>'s series name for the return-break and ticker_change tests inside
    price_lineage. A symbol the edge's quote proves on the row's date (from the copy on) reads as the
    edge's series, so a proved change of symbol compares equal; any other ticker reads as itself. A
    change needs both this and the stored ticker to differ: one symbol across the copy's start is
    not a change. The stored ticker is unchanged for the cover-page match."""
    return f"""coalesce((SELECT min(g.series) FROM lineage_series_symbols g
              WHERE g.cik = {alias}.cik AND g.symbol = upper({alias}.ticker) AND {alias}.price_date >= g.copy_from
                AND (g.valid_to IS NULL OR {alias}.price_date <= g.valid_to)), {alias}.ticker)"""


def stored_prices_sql(sql: str) -> str:
    """Review C3: the insider price check (insiders._open_market_trade) on the stored closes and
    splits inside price_lineage, as outside it. Fails loudly if that SQL no longer has the reads."""
    out = sql
    for old, new in (("ASOF LEFT JOIN prices p ", "ASOF LEFT JOIN lineage_stored_prices p "),
                     ("split_factor(t.issuer_cik", "lineage_stored_split_factor(t.issuer_cik")):
        if old not in out:
            raise ValueError(f"insider price check changed: {old!r} not found")
        out = out.replace(old, new)
    return out


def holding_sql(source: str) -> str:
    """Review C4: rows of source with holding_cik, the successor's CIK for a predecessor of a copied
    edge, else the row's own. evaluate tracks holdings by it, so a proved 1:1 switch is no trade."""
    return f"""SELECT s.*, coalesce(c.successor_cik, s.cik) AS holding_cik
    FROM {source} s LEFT JOIN lineage_copy c ON c.predecessor_cik = s.cik"""
