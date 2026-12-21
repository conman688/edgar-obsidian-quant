"""M13 item 9: a survivorship correction for the backtest (plan reports/m13-survivorship-plan-2026-12-08.md).

The price layer holds only companies listed today, so a company that left the market has no prices
and is never a pick or in the benchmark. This module adds them back as shadow rows with assumed
returns, for a sensitivity range beside the uncorrected numbers. It never touches the screen.

1. Exits from filings: each window (as_of, target] gets an exit type from 8-K items 1.03, 2.01 with
   5.01 and 3.01, and Forms 25 and 15 (exit_index), or `none` (still filing) or `unknown`.
2. Shadow candidates: unpriced filers with a public float of $75M or more, screened with the float
   as their market cap (a lower bound: EV/EBIT reads lower and net debt against it higher).
3. Assumed returns: each shadow row's return is the priced universe's equal-weight return plus the
   scenario's excess for its exit type.

Build decisions the plan leaves open are marked "Build:" and listed in the review file.
"""
from __future__ import annotations

import duckdb

# Plan part 3, fixed 2026-12-08 before any return: excess over the priced universe, by exit type.
SCENARIOS: dict[str, dict[str, float]] = {
    "low":     {"bankruptcy": -1.00, "delisting": -0.75, "deregistration": -0.50, "merger": 0.00,
                "none": -0.20, "unknown": -1.00},
    "central": {"bankruptcy": -0.95, "delisting": -0.50, "deregistration": -0.25, "merger": 0.15,
                "none": 0.00, "unknown": -0.50},
    "high":    {"bankruptcy": -0.80, "delisting": -0.25, "deregistration": 0.00, "merger": 0.30,
                "none": 0.20, "unknown": 0.00},
}
EXIT_TYPES = ("bankruptcy", "delisting", "deregistration", "merger", "none", "unknown")
# Two exits on one day: the worse for the holder counts (Build: the plan dates one exit per window).
_PRIORITY = ("bankruptcy", "delisting", "deregistration", "merger")

MERGER_FORM25_DAYS = 90        # plan: a Form 25 within 90 days after a merger 8-K is the merger's
DELISTING_DAYS = 365           # plan: a 3.01 followed within 365 days by a Form 25
FIRST_DAYS = 365               # Build: "no merger or bankruptcy first" looks back a year from the Form 15
# Build: "still filing through the horizon" is a 10-K or 10-Q filed no more than 150 days before the
# target or any time after it. The longest regular gap is a Q3 10-Q (mid-November) to the 10-K
# (end of March), about 137 days.
STILL_FILING_DAYS = 150
# Self-review R1: every periodic report counts as still filing, not only 10-K and 10-Q.
PERIODIC_FORMS = ("10-K", "10-Q", "10-K/A", "10-Q/A", "10-KT", "10-KT/A", "20-F", "20-F/A", "40-F",
                  "40-F/A")
DELISTING_FORMS = ("25", "25-NSE")
DEREGISTRATION_FORMS = ("15-12B", "15-12G", "15-15D")


def _items(item: str) -> str:
    return f"list_contains(string_split(replace(coalesce(items, ''), ' ', ''), ','), '{item}')"


def exit_events_sql() -> str:
    """One row per (cik, d, type): every dated exit the plan's part 1 defines."""
    return f"""
    WITH k AS (SELECT cik, filed, {_items('1.03')} AS i103, {_items('2.01')} AND {_items('5.01')} AS merger,
                      {_items('3.01')} AS i301
               FROM filings_8k WHERE form IN ('8-K', '8-K/A')),          -- review C5: an amendment can carry the item
    bk AS (SELECT DISTINCT cik, filed AS d FROM k WHERE i103),
    mg AS (SELECT DISTINCT cik, filed AS d FROM k WHERE merger),
    f25 AS (SELECT DISTINCT cik, filed AS d FROM exit_index WHERE form_type IN {DELISTING_FORMS}),
    f15 AS (SELECT DISTINCT cik, filed AS d FROM exit_index WHERE form_type IN {DEREGISTRATION_FORMS}),
    dl AS (
        SELECT f.cik, f.d FROM f25 f
        WHERE EXISTS (SELECT 1 FROM k WHERE k.i301 AND k.cik = f.cik
                        AND k.filed <= f.d AND k.filed >= f.d - INTERVAL {DELISTING_DAYS} DAY)
          AND NOT EXISTS (SELECT 1 FROM mg WHERE mg.cik = f.cik
                            AND mg.d <= f.d AND mg.d >= f.d - INTERVAL {MERGER_FORM25_DAYS} DAY)
    ),
    dr AS (
        SELECT f.cik, f.d FROM f15 f
        WHERE NOT EXISTS (SELECT 1 FROM (SELECT * FROM bk UNION ALL SELECT * FROM mg) e WHERE e.cik = f.cik
                            AND e.d <= f.d AND e.d >= f.d - INTERVAL {FIRST_DAYS} DAY)
    )
    SELECT cik, d, 'bankruptcy' AS type FROM bk
    UNION ALL SELECT cik, d, 'merger' FROM mg
    UNION ALL SELECT cik, d, 'delisting' FROM dl
    UNION ALL SELECT cik, d, 'deregistration' FROM dr
    """


def periodic_sql() -> str:
    return f"SELECT DISTINCT cik, filed FROM xbrl_facts WHERE form IN {PERIODIC_FORMS}"


def prepare(con: duckdb.DuckDBPyConnection) -> None:
    """The temp tables exit_type_sql reads: the exit events and each filer's periodic filing days."""
    con.execute(f"CREATE OR REPLACE TEMP TABLE sv_events AS {exit_events_sql()}")
    con.execute(f"CREATE OR REPLACE TEMP TABLE sv_periodic AS {periodic_sql()}")


def exit_type_sql(source: str) -> str:
    """source rows (cik, as_of, target, ...) plus exit_type for the window (as_of, target].

    - A lineage edge from cik in force by the target: `none` (the company continues; plan part 1).
      In force as the panel's own rule has it (lineage.active_edges_sql at the target): both
      filings public, 1:1, and a class the successor is quoted under (review C1). An edge whose
      evidence comes after the target does not hide the window's exit.
    - Else the window's first exit; on one day, the worst (_PRIORITY).
    - Else `none` when an exit comes after the target (plan: it counts as none for that horizon) or
      the filer is still filing at the target (STILL_FILING_DAYS); else `unknown`.
    Needs prepare()."""
    from src.db.lineage import active_edges_sql
    rank = "CASE e.type " + " ".join(f"WHEN '{t}' THEN {i}" for i, t in enumerate(_PRIORITY)) + " END"
    return f"""
    SELECT s.*,
           CASE WHEN EXISTS (SELECT 1 FROM ({active_edges_sql('s.target')}) a WHERE a.predecessor_cik = s.cik) THEN 'none'
                WHEN fe.type IS NOT NULL THEN fe.type
                WHEN EXISTS (SELECT 1 FROM sv_events e WHERE e.cik = s.cik AND e.d > s.target)
                  OR EXISTS (SELECT 1 FROM sv_periodic p WHERE p.cik = s.cik
                               AND p.filed >= s.target - INTERVAL {STILL_FILING_DAYS} DAY) THEN 'none'
                ELSE 'unknown' END AS exit_type
    FROM {source} s
    LEFT JOIN LATERAL (
        SELECT e.type FROM sv_events e WHERE e.cik = s.cik AND e.d > s.as_of AND e.d <= s.target
        ORDER BY e.d, {rank} LIMIT 1
    ) fe ON TRUE
    """


# ---- shadow candidates (plan part 2) ------------------------------------------------------------

MIN_FLOAT = 75_000_000         # plan: keeps out OTC-only and never-listed filers
# Plan: the latest public float, at most 15 months old. Build: aged by its filing. A 10-K states the
# float at the end of the second quarter before it, so by its own date a current float is up to
# about 18 months old (dry check 2026-12-09: aged by date, 534 filers on 2012-12-31, not ~2,500).
FLOAT_MAX_AGE_DAYS = 456


# Review C6 (user, 2026-12-10: exclude never-listed issuers), made point in time by re-check C8 (user,
# 2026-12-10: dated proof), tightened by re-check C9 (user, 2026-12-15: option 1). Listed at $as_of: the
# latest dated evidence that a listing began, filed by $as_of, with no exchange delisting or 12(b)
# deregistration filed after it and by $as_of. Evidence that a listing began:
# - an original Form 8-A12B (listing_index) filed before any delisting of the filer. An 8-A12B/A only
#   amends a registration, and an 8-A12B after a delisting may register another class (a preferred
#   or a note): neither form names its class, so neither starts or reopens a listing;
# - a cover naming a common class, read from a filing made by $as_of (class evidence, at any date).
# A later Form 25 proves a listing before the exit, not when it began, so it is never evidence of one.
# The index proves a filing date only: no class, no exchange certification date (Form 8-A General
# Instruction A(c)). So the result is an issuer-level registration sensitivity, and the report counts
# the shadow picks with no cover naming a common class (counts()). A filer with no dated evidence is
# counted as unknown (gap_by_year), not shadowed.
LISTING_ENTRY_FORMS = ("8-A12B",)
LISTING_FORMS = ("25", "25-NSE", "15-12B")      # these end a listing
LISTING_FIRST = "1993q1"                        # EDGAR's first quarterly form.idx


def common_cover_sql(cik: str) -> str:
    """A cover naming a common class, read from a filing made by $as_of. `cik` is the caller's column:
    an outer alias c or r would bind to the tables here, and any issuer's cover would match (review C11)."""
    if cik.split(".")[0] in ("c", "r"):
        raise ValueError(f"outer alias of {cik!r} is shadowed here: use another than c or r")
    return f"""SELECT r.filed FROM security_covers c JOIN security_reads r USING (cik, accn)
                WHERE c.cik = {cik} AND c.kind = 'common' AND r.status = 'ok' AND r.filed <= $as_of"""


def listed_sql(cik: str) -> str:
    return f"""EXISTS (
        SELECT 1 FROM (
            SELECT max(d) AS began FROM (
                SELECT l.filed AS d FROM listing_index l
                WHERE l.cik = {cik} AND l.form_type IN {LISTING_ENTRY_FORMS} AND l.filed <= $as_of
                  AND NOT EXISTS (SELECT 1 FROM exit_index x WHERE x.cik = {cik} AND x.form_type IN {LISTING_FORMS}
                                    AND x.filed < l.filed)
                UNION ALL
                {common_cover_sql(cik)})) e
        WHERE e.began IS NOT NULL
          AND NOT EXISTS (SELECT 1 FROM exit_index x WHERE x.cik = {cik} AND x.form_type IN {LISTING_FORMS}
                            AND x.filed > e.began AND x.filed <= $as_of))"""


def successor_priced_sql(cik: str) -> str:
    """Review C2: the filer is the predecessor of a reviewed 1:1 edge whose successor holds a quote
    by $as_of under a symbol of the edge's class pair. Today's ticker map files a security's whole
    history under its current CIK (XOM under 2115436 from 2010), so the security is in the priced
    panel already, whatever the edge's date. Build: the edge's date is not required."""
    return f"""EXISTS (
        SELECT 1 FROM issuer_lineage l JOIN issuer_lineage_classes k
          ON k.predecessor_cik = l.predecessor_cik AND k.successor_cik = l.successor_cik
        WHERE l.predecessor_cik = {cik} AND l.share_ratio = 1
          AND l.succession_accn IS NOT NULL AND l.cover_accn IS NOT NULL
          -- re-check C2: the successor's latest quote by $as_of is the class pair's symbol
          AND (SELECT arg_max(upper(p.ticker), p.price_date) FROM prices p
               WHERE p.cik = l.successor_cik AND p.price_date <= $as_of) = upper(k.symbol))"""


def _population_sql(priced: bool, listed: bool = True) -> str:
    from src.db.lineage import active_edges_sql
    cond = "EXISTS" if priced else "NOT EXISTS"
    return f"""
    WITH f AS (
        SELECT cik, period_end AS float_date, value AS float_usd, filed AS float_filed
        FROM xbrl_facts
        WHERE taxonomy = 'dei' AND tag = 'EntityPublicFloat' AND unit = 'USD'
          AND filed <= $as_of AND period_end <= filed
        QUALIFY row_number() OVER (PARTITION BY cik ORDER BY filed DESC, period_end DESC, value DESC) = 1
    )
    SELECT f.cik, NULL::DOUBLE AS close_raw, f.float_date AS price_date, NULL::VARCHAR AS ticker,
           CAST(f.float_usd AS DOUBLE) AS float_usd
    FROM f JOIN companies c USING (cik)
    WHERE NOT c.is_financial AND NOT c.is_shell
      AND f.float_usd >= {MIN_FLOAT}
      AND f.float_filed >= CAST($as_of AS DATE) - INTERVAL {FLOAT_MAX_AGE_DAYS} DAY
      AND {cond} (SELECT 1 FROM prices p WHERE p.cik = f.cik AND p.price_date <= $as_of)
      AND f.cik NOT IN (SELECT predecessor_cik FROM ({active_edges_sql()}))      -- review C1
      AND NOT {successor_priced_sql('f.cik')}                                      -- review C2
      AND {'TRUE' if priced else ('' if listed else 'NOT ') + listed_sql('f.cik')}   -- C6/C8 (a quote is listing evidence)
      -- review C7: an exit on the float's own filing day has happened too (whole filing days)
      AND NOT EXISTS (SELECT 1 FROM sv_events e WHERE e.cik = f.cik AND e.d >= f.float_filed AND e.d <= $as_of)
    """


def shadow_px_sql() -> str:
    """The population on $as_of, as valuation_sql's px rows: non-financial, non-shell filers (today's
    SIC, as the default backtest) with no close by $as_of and a public float of MIN_FLOAT or more
    from a filing made within FLOAT_MAX_AGE_DAYS before $as_of. close_raw and ticker are NULL;
    price_date is the float's date.

    Left out (Build): a predecessor of a lineage edge in force (its successor carries on, priced);
    a predecessor whose security is quoted under its successor's CIK (review C2); a filer with no
    listing evidence (review C6); a filer with an exit filed on or after its float's filing day and
    by $as_of (it had already left).
    Needs prepare()."""
    return _population_sql(priced=False)


# Issues about the quote or the share count. A shadow row has no quote and takes its market cap from
# the float, not from shares, so these say nothing about it (Build). Every other issue stands.
SHADOW_DROP = ("stale_price", "price_feed_stale", "price_break", "ticker_change", "held_source_action",
               "priced_security_not_common", "priced_security_conflict", "penny_price",
               "missing_shares", "stale_shares", "share_jump", "implausible_shares", "one_class_shares",
               "multi_class_unverified")


def shadow_metrics_sql(insider_window_days: int = 90, policy="as_first_reported") -> str:
    """metrics_sql's rows for the population, with `shadow` TRUE. nonpositive_ev is checked on the
    float-based EV (valuation's own check multiplies the quote, which is NULL here). The insider
    price check finds no close and is skipped (insiders.py), which the report counts. Binds $as_of."""
    from src.screen import metrics_sql
    return f"""
    SELECT * REPLACE (list_concat(list_filter(issues, lambda x: NOT list_contains({list(SHADOW_DROP)}, x)),
                                  CASE WHEN round(ev, 2) <= 0 THEN ['nonpositive_ev'] END) AS issues),
           TRUE AS shadow
    FROM ({metrics_sql(insider_window_days, policy, shadow_px=f"({shadow_px_sql()})")})
    """


# ---- the corrected run (plan parts 3 and 4) -----------------------------------------------------

# Inputs the shadow rows read beyond the priced snapshot's (backtest._DATED_INPUTS). A dated row moves
# every snapshot from its date on; an undated one (day 1900-01-01) moves them all: listing evidence and
# lineage count whatever their date (review C2, C6).
_ALWAYS = "DATE '1900-01-01'"
_SHADOW_INPUTS = {
    "filings_8k": ("filings_8k", "filed", "accn, cik, form, filed, items"),
    "exit_index": ("exit_index", "filed", "quarter, accn, cik, form_type, filed"),
    "listing_index": ("listing_index", "filed", "quarter, accn, cik, form_type, filed"),   # re-check C8: dated
    "security_covers": ("(SELECT c.*, r.filed, r.status FROM security_covers c JOIN security_reads r USING (cik, accn))",
                        "filed", "cik, accn, symbol, title, kind, status"),
    "lineage": ("issuer_lineage", _ALWAYS, "issuer_lineage"),
    "lineage_classes": ("issuer_lineage_classes", _ALWAYS, "issuer_lineage_classes"),
}


def _shadow_hashes(con: duckdb.DuckDBPyConnection, policy):
    from src import backtest
    base = backtest._input_hashes(con, policy)
    extra = {}
    for name, (table, day, cols) in _SHADOW_INPUTS.items():
        rows = con.execute(f"SELECT {day} AS d, bit_xor(hash(hash({cols}))) FROM {table} GROUP BY 1 ORDER BY 1").fetchall()
        days, acc, x = [], [], 0
        for d, h in rows:
            x ^= int(h)
            days.append(d)
            acc.append(x)
        extra[name] = (days, acc)

    def at(d):
        import bisect
        out = base(d)
        for days, acc in extra.values():
            i = bisect.bisect_right(days, d)
            out.append(acc[i - 1] if i else 0)
        return out
    return at


def shadow_dir(cache_dir, policy="as_first_reported"):
    from pathlib import Path
    return Path(cache_dir) / f"{policy}-shadow"


def shadow_snapshots(con: duckdb.DuckDBPyConnection, dates, cache_dir, policy="as_first_reported",
                     insider_window_days: int = 90) -> int:
    """shadow-<date>.parquet per date, as backtest.snapshots does for the priced rows: kept while its
    fingerprint (SQL and every input visible by the date) matches. Returns how many were computed.
    Needs prepare()."""
    import pyarrow.parquet as pq

    from src import backtest
    out = shadow_dir(cache_dir, policy)
    out.mkdir(parents=True, exist_ok=True)
    sql = shadow_metrics_sql(insider_window_days, policy)
    # Review C3: the snapshot SQL reads the temp tables prepare() builds; their SQL is part of the key.
    key_sql = "\n".join((sql, exit_events_sql(), periodic_sql()))
    hashes_at = _shadow_hashes(con, policy)
    computed = 0
    for d in dates:
        path = out / f"shadow-{d.isoformat()}.parquet"
        fp = backtest._fingerprint(key_sql, hashes_at(d))
        if path.exists() and (pq.read_schema(path).metadata or {}).get(b"fingerprint") == fp.encode():
            continue
        table = con.sql(sql, params={"as_of": d}).to_arrow_table()
        table = table.drop_columns([c for c in backtest.SNAPSHOT_DROP if c in table.column_names])
        table = table.replace_schema_metadata({b"fingerprint": fp.encode(), b"policy": policy.encode()})
        tmp = path.with_name(f".tmp-{path.name}")
        pq.write_table(table, tmp)
        tmp.replace(path)
        computed += 1
    return computed


def build(con: duckdb.DuckDBPyConnection, dates, cache_dir, policy="as_first_reported") -> None:
    """Temp tables for one copy: sv_panel (the priced panel, as M13's), sv_shadow (the shadow rows),
    sv_u (the priced universe's equal-weight return per date and horizon), sv_exit (each shadow
    row's exit type per horizon). The priced snapshots reuse the cache given (step 5's)."""
    from src.backtest import HORIZONS, _snapshot_dir, panel_sql, snapshots
    prepare(con)
    snapshots(con, dates, policy, cache_dir)
    files = [str(_snapshot_dir(cache_dir, policy, "today") / f"metrics-{d.isoformat()}.parquet") for d in dates]
    con.execute(f"CREATE OR REPLACE TEMP TABLE sv_snap AS SELECT * FROM read_parquet({files})")
    con.execute(f"CREATE OR REPLACE TEMP TABLE sv_panel AS {panel_sql('sv_snap')}")
    shadow_snapshots(con, dates, cache_dir, policy)
    sfiles = [str(shadow_dir(cache_dir, policy) / f"shadow-{d.isoformat()}.parquet") for d in dates]
    con.execute(f"CREATE OR REPLACE TEMP TABLE sv_shadow AS SELECT * FROM read_parquet({sfiles}, union_by_name = true)")
    u = " UNION ALL ".join(f"SELECT as_of, {h} AS m, avg(CAST(ret_{h}m AS DOUBLE)) AS u FROM sv_panel "
                           f"WHERE ret_{h}m IS NOT NULL GROUP BY as_of" for h in HORIZONS)
    con.execute(f"CREATE OR REPLACE TEMP TABLE sv_u AS {u}")
    con.execute(f"""CREATE OR REPLACE TEMP TABLE sv_w AS
        SELECT s.cik, s.as_of, h.m, last_day((s.as_of + to_months(h.m))::DATE) AS target
        FROM (SELECT DISTINCT cik, as_of FROM sv_shadow) s CROSS JOIN (SELECT unnest({list(HORIZONS)}) AS m) h""")
    con.execute(f"CREATE OR REPLACE TEMP TABLE sv_exit AS SELECT cik, as_of, m, exit_type FROM ({exit_type_sql('sv_w')})")


def shadow_panel_sql(scenario: str) -> str:
    """sv_shadow rows with ret_<h>m = the priced universe's return + the scenario's excess for the
    row's exit type in that horizon; NULL where the universe has no return yet."""
    from src.backtest import HORIZONS
    table = SCENARIOS[scenario]
    excess = "CASE x.exit_type " + " ".join(f"WHEN '{t}' THEN {v}" for t, v in table.items()) + " END"
    cols = ",\n".join(
        f"(SELECT u.u + {excess.replace('x.', f'x{h}.')} FROM sv_u u JOIN sv_exit x{h} "
        f"ON x{h}.cik = s.cik AND x{h}.as_of = s.as_of AND x{h}.m = {h} WHERE u.as_of = s.as_of AND u.m = {h}) "
        f"AS ret_{h}m, NULL::BOOLEAN AS exit_gap_{h}m, NULL::BOOLEAN AS price_break_{h}m" for h in HORIZONS)
    return f"SELECT s.*, {cols} FROM sv_shadow s"


def ranked_sql(scenario: str | None) -> str:
    """The default variant over the priced panel, plus the shadow rows for a scenario (None: none)."""
    from src.screen import rank_sql
    from src.backtest import VARIANTS
    source = "sv_panel" if scenario is None else \
        f"(SELECT *, FALSE AS shadow FROM sv_panel UNION ALL BY NAME {shadow_panel_sql(scenario)})"
    return rank_sql(VARIANTS["default"], source)


def months(con: duckdb.DuckDBPyConnection, scenario: str | None, dates, mature_through, cost_bps: float = 50):
    """M13's month list (m13.months_from_ranked) for the corrected or the plain ranking."""
    from src import m13
    con.execute(f"CREATE OR REPLACE TEMP TABLE sv_ranked AS {ranked_sql(scenario)}")
    return m13.months_from_ranked(con, "sv_ranked", {}, cost_bps, dates, mature_through)


def sector_mix(con: duckdb.DuckDBPyConnection, plain: list[dict], corrected: list[dict]) -> dict:
    """Item 16 for this correction: a corrected pick is a shadow pick when it is a shadow row
    (sv_shadow) at its rebalance. Shadow filers are unpriced, so no priced pick shares the key."""
    from src import sectors
    shadow = {(d.isoformat(), c) for d, c in con.execute("SELECT DISTINCT as_of, cik FROM sv_shadow").fetchall()}
    return sectors.corrected_mix(con, plain, corrected, shadow)


def counts(con: duckdb.DuckDBPyConnection) -> dict:
    """What the shadow rows add (the same in every scenario: only returns differ)."""
    con.execute(f"CREATE OR REPLACE TEMP TABLE sv_ranked AS {ranked_sql('central')}")
    pop = con.execute("SELECT avg(n), min(n), max(n) FROM (SELECT as_of, count(*) AS n FROM sv_shadow GROUP BY as_of)").fetchall()[0]
    picks, months_n, skipped = con.execute("""
        SELECT count(*), count(DISTINCT as_of), count(*) FILTER (WHERE n_insiders IS NOT NULL)
        FROM sv_ranked WHERE shadow AND status = 'shortlist'""").fetchall()[0]
    types = dict(con.execute("""
        SELECT x.exit_type, count(*) FROM sv_ranked r JOIN sv_exit x USING (cik, as_of)
        WHERE r.shadow AND r.status = 'shortlist' AND x.m = 12 GROUP BY 1 ORDER BY 1""").fetchall())
    pop_types = dict(con.execute("SELECT exit_type, count(*) FROM sv_exit WHERE m = 12 GROUP BY 1 ORDER BY 1").fetchall())
    status = dict(con.execute("SELECT status, count(*) FROM sv_ranked WHERE shadow GROUP BY 1 ORDER BY 1").fetchall())
    # Review C4: an 8-K the index lists but whose items were never read can hide an exit.
    # Re-check C4: also an 8-K the index lists whose submissions row is missing altogether.
    no_items = con.execute("""SELECT count(*) FROM sv_w w WHERE w.m = 12 AND (
        EXISTS (SELECT 1 FROM filings_8k k WHERE k.cik = w.cik AND k.items IS NULL
                  AND k.filed > w.as_of AND k.filed <= w.target)
        OR EXISTS (SELECT 1 FROM nt8k_index n WHERE n.cik = w.cik AND n.form_type IN ('8-K', '8-K/A')
                     AND n.filed > w.as_of AND n.filed <= w.target
                     AND NOT EXISTS (SELECT 1 FROM filings_8k k WHERE k.cik = n.cik AND k.accn = n.accn
                                       AND k.items IS NOT NULL)))""").fetchone()[0]
    # Re-check C9: shadow picks listed on the index alone (no cover naming a common class by the rebalance).
    no_class = con.execute(f"""SELECT count(*) FROM sv_ranked pick WHERE pick.shadow AND pick.status = 'shortlist'
        AND NOT EXISTS ({common_cover_sql('pick.cik').replace('$as_of', 'pick.as_of')})""").fetchone()[0]
    return {"population_avg": pop[0], "population_min": pop[1], "population_max": pop[2],
            "shadow_picks": picks, "shadow_picks_without_class_proof": no_class,
            "months_with_shadow_picks": months_n, "insider_price_check_skipped": skipped,
            "pick_exit_types_12m": types, "population_exit_types_12m": pop_types, "shadow_status": status,
            "shadow_windows_with_8k_missing_items": no_items}


# Review C10: EDGAR's 1993 pilot quarterly files end weeks before their quarter (1993q1 ends
# 1993-02-26) and are final. They are the only quarters on copy 12-10b that need this exception:
# listing 1993q1-q3, full index, SEC last modified 2026-12-05. A late Last-Modified never proves
# any other quarter complete: republished early bytes do not cover the missing dates.
PILOT_QUARTERS = ("1993q1", "1993q2", "1993q3", "1993q4")


def exit_index_gaps(con: duckdb.DuckDBPyConnection, first, last, table: str = "exit_quarters") -> list[str]:
    """Review C4: the quarters from `first` to `last` the exit index has not read through `last` (or
    the quarter's end). A quarter whose bound leaves no EDGAR business day is whole (the ingest's
    own rule, form_index.read_through); so is a 1993 pilot quarter (PILOT_QUARTERS) read from SEC's
    full index whose file SEC last modified after the quarter ended (review C10); otherwise a
    quarter read on day D holds filings before D."""
    from datetime import date as _date

    from src.ingestion.form_index import read_through
    whole = read_through(con, table)
    read = dict(con.execute(f"SELECT quarter, CAST(indexed_at AS DATE) FROM {table}").fetchall())
    modified = dict(con.execute(f"SELECT quarter, CAST(last_modified AS DATE) FROM {table} "
                                f"WHERE last_modified IS NOT NULL AND source = 'full-index' "
                                f"AND quarter IN {PILOT_QUARTERS}").fetchall())
    gaps, y, q = [], first.year, (first.month - 1) // 3 + 1
    while (y, q) <= (last.year, (last.month - 1) // 3 + 1):
        end = _date(y + (q == 4), 1 if q == 4 else 3 * q + 1, 1)          # the day after the quarter
        need = min(end, _date.fromordinal(last.toordinal() + 1))
        name = f"{y}q{q}"
        final = name in modified and modified[name] >= end
        if not final and name not in whole and (name not in read or read[name] < need):
            gaps.append(name)
        y, q = (y + 1, 1) if q == 4 else (y, q + 1)
    return gaps


def require_exit_index(con: duckdb.DuckDBPyConnection, first, last) -> None:
    """Fail the run, not price an unread delisting as `none` (review C4)."""
    gaps = exit_index_gaps(con, first, last)
    if gaps:
        raise ValueError(f"exit index not read through {last}: {', '.join(gaps)} (run `ingest exit-index`)")


def require_listing_index(con: duckdb.DuckDBPyConnection, last) -> None:
    """Re-check C8: listing evidence is read from EDGAR's first quarter through the last rebalance;
    an unread quarter would turn a listed filer into an unknown one without saying so."""
    from datetime import date as _date
    gaps = exit_index_gaps(con, _date(int(LISTING_FIRST[:4]), 1, 1), last, "listing_quarters")
    if gaps:
        shown = ", ".join(gaps[:8]) + (f" and {len(gaps) - 8} more" if len(gaps) > 8 else "")
        raise ValueError(f"listing index not read through {last}: {shown} (run `ingest listing-index --since {LISTING_FIRST}`)")


def reading(e_by_scenario: dict) -> str:
    """Plan part 5, fixed before any run."""
    low, central = e_by_scenario.get("low"), e_by_scenario.get("central")
    if low is None or central is None:
        return "unknown"
    if low > 0:
        return "survives"
    return "fragile" if central > 0 else "gone"


RECENT_FROM = "2020-12-31"     # plan part 4: also from 2020-12 on, where the gap is smaller


def gap_by_year(con: duckdb.DuckDBPyConnection, dates) -> dict:
    """Per calendar year, the population (float of MIN_FLOAT or more, as the shadow rule) on its
    month-ends and the share with no price by then (plan part 4: the gap on this population).
    Needs prepare()."""
    rows: dict[int, list[tuple[int, int, int]]] = {}
    for d in dates:
        unpriced = con.execute(f"SELECT count(*) FROM ({_population_sql(False)})", {"as_of": d}).fetchall()[0][0]
        priced = con.execute(f"SELECT count(*) FROM ({_population_sql(True)})", {"as_of": d}).fetchall()[0][0]
        unknown = con.execute(f"SELECT count(*) FROM ({_population_sql(False, listed=False)})", {"as_of": d}).fetchall()[0][0]
        rows.setdefault(d.year, []).append((priced + unpriced, unpriced, unknown))
    out = {}
    for y, v in sorted(rows.items()):
        pop = sum(p for p, _, _ in v) / len(v)
        unp = sum(u for _, u, _ in v) / len(v)
        unk = sum(k for _, _, k in v) / len(v)
        # re-check C8: unpriced filers with no dated listing evidence, outside both counts
        out[y] = {"population": round(pop), "unpriced": round(unp), "gap": unp / pop if pop else None,
                  "unknown_listing": round(unk)}
    return out


def run(con: duckdb.DuckDBPyConnection, start, end, cache_dir, cost_bps: float = 50,
        draws: int | None = None, mature_through=None) -> dict:
    """The corrected E and H for each scenario beside the uncorrected, on one copy (plan part 4)."""
    from datetime import date as _date

    from src import m13
    from src.backtest import month_ends
    draws = draws or m13.DRAWS
    mature_through = mature_through or m13.MATURE_THROUGH
    dates = month_ends(start, end)
    horizon_end = month_ends(mature_through, _date(mature_through.year + 1, 12, 31))[12]
    # An exit after a float's filing removes the filer: the earliest float is FLOAT_MAX_AGE_DAYS back.
    require_exit_index(con, _date.fromordinal(dates[0].toordinal() - FLOAT_MAX_AGE_DAYS), horizon_end)
    require_listing_index(con, dates[-1])
    build(con, dates, cache_dir)
    windows: dict[str, dict] = {"full": {}, "recent": {}}
    lists: dict[str, list] = {}
    for scen in (None,) + tuple(SCENARIOS):
        name = scen or "uncorrected"
        ms = lists[name] = months(con, scen, dates, mature_through, cost_bps)
        windows["full"][name] = m13.analyse(ms, (), draws=draws)["baseline"]
        windows["recent"][name] = m13.analyse([m for m in ms if m["as_of"] >= RECENT_FROM], (), draws=draws)["baseline"]
    return {"dates": [dates[0].isoformat(), dates[-1].isoformat()], "mature_through": _date.isoformat(mature_through),
            "cost_bps": cost_bps, "recent_from": RECENT_FROM, "scenarios": SCENARIOS, "windows": windows,
            "reading": reading({s: windows["full"][s]["E"] for s in SCENARIOS}),
            "counts": counts(con), "gap_by_year": gap_by_year(con, dates),
            "sectors": sector_mix(con, lists["uncorrected"], lists["central"]),      # descriptive (item 16)
            "provenance": m13.provenance(con),
            "exit_quarters": con.execute("SELECT count(*), min(quarter), max(quarter), sum(lines) FROM exit_quarters").fetchall()[0]}


def _pct(v, d: int = 1) -> str:
    return "-" if v is None else f"{v * 100:.{d}f}%"


def render(res: dict, meta: dict) -> str:
    """The dated note's tables. The prose (what it means) is written by hand around them."""
    lines = [f"# M13 item 9: survivorship correction ({meta['run_date']})", "",
             "Plan: reports/m13-survivorship-plan-2026-12-08.md. "
             f"Code {meta['commit']}; data {meta['db']} (sha256 {meta['db_sha256']}), read-only.", "",
             f"Reading: **{res['reading']}** (plan part 5: survives if E > 0 under low; fragile if E > 0 under "
             "central only; gone if E <= 0 under central). The shadow population is an issuer-level registration "
             "sensitivity (re-check C9): see Listing below.", ""]
    for w, title in (("full", "Full window"), ("recent", f"From {res['recent_from']}")):
        lines += [f"## {title}", "", "| | E | 95% interval | H | 95% interval | measured / empty / unmeasured / immature |",
                  "|---|---|---|---|---|---|"]
        for name, b in res["windows"][w].items():
            ci_e, ci_h, s = b["E_ci95"], b["H_ci95"], b["states"]
            lines.append(f"| {name} | {_pct(b['E'])} | {_pct(ci_e[0])} to {_pct(ci_e[1])} | {_pct(b['H'])} | "
                         f"{_pct(ci_h[0])} to {_pct(ci_h[1])} | {s['measured']} / {s['empty']} / {s['unmeasured']} / "
                         f"{s['immature']} |")
        lines.append("")
    c = res["counts"]
    lines += ["## What the shadow rows add", "",
              f"- Population per month-end (unpriced, float of $75M or more): average {c['population_avg']:.0f}, "
              f"min {c['population_min']}, max {c['population_max']}.",
              f"- Shadow picks: {c['shadow_picks']} in {c['months_with_shadow_picks']} months. Their insider price "
              f"check found no close and was skipped: {c['insider_price_check_skipped']}.",
              f"- Exit types of shadow picks (12 months): {c['pick_exit_types_12m']}.",
              f"- Exit types of the population (12 months): {c['population_exit_types_12m']}.",
              f"- Shadow rows by status: {c['shadow_status']}.",
              "- A shadow row's market cap is its float, a lower bound (plan part 4). That lowers its EV/EBIT, "
              "so it passes the EV/EBIT gate more easily, and raises its net debt against market cap, so it "
              "fails the debt gate more easily (review C4). The bias runs both ways. It also changes their EV/EBIT rank; "
              "the default has no top N, so a rank change alone cannot add or drop a pick (re-check note C4).",
              "- Listing (re-check C8, C9): a filer is shadowed only with dated evidence, filed by the rebalance, that a "
              "listing had begun and no delisting since: an original Form 8-A12B filed before any delisting, or a "
              "cover naming a common class. An 8-A12B/A, or an 8-A12B after a delisting, never counts. The index "
              "names no class and no exchange certification date, so this is an issuer-level registration "
              "sensitivity, not proof that the common stock was listed: "
              f"{c.get('shadow_picks_without_class_proof', '?')} of {c['shadow_picks']} shadow picks have no cover "
              "naming a common class filed by the rebalance. Filers with no evidence are counted as unknown below, "
              "not shadowed.",
              f"- Shadow windows with an 8-K whose items were never read: {c.get('shadow_windows_with_8k_missing_items', 0)}.", "",
              "## Gap per year (population: float of $75M or more)", "",
              "| Year | Population | Unpriced | Gap | Unpriced, listing unknown |", "|---|---|---|---|---|"]
    lines += [f"| {y} | {g['population']:,} | {g['unpriced']:,} | {_pct(g['gap'])} | {g.get('unknown_listing', 0):,} |"
              for y, g in res["gap_by_year"].items()]
    lines += ["", "## Scenarios (fixed 2026-12-08)", "", "| Exit type | " + " | ".join(SCENARIOS) + " |",
              "|---|" + "---|" * len(SCENARIOS)]
    lines += [f"| {t} | " + " | ".join(_pct(SCENARIOS[s][t], 0) for s in SCENARIOS) + " |" for t in EXIT_TYPES]
    if res.get("sectors"):
        from src import sectors
        lines += ["", *sectors.render_corrected(res["sectors"])]
    return "\n".join(lines) + "\n"
