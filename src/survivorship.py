"""M13 item 9: a survivorship correction for the backtest (plan reports/m13-survivorship-plan-2026-12-08.md).

The price layer holds only companies listed today, so a company that left the market has no prices
and is never a pick or in the benchmark. This module adds them back as shadow rows with assumed
returns, for a sensitivity range beside the uncorrected numbers. It never touches the screen.

1. Exits from filings: each window (as_of, target] gets an exit type from 8-K items 1.03, 2.01 with
   5.01 and 3.01, and Forms 25 and 15 (exit_index), or `none` (still filing) or `unknown`.
2. Shadow candidates: unpriced filers with a public float of $75M or more, screened with the float
   as their market cap (a lower bound, so EV/EBIT is too).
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
DELISTING_FORMS = ("25", "25-NSE")
DEREGISTRATION_FORMS = ("15-12B", "15-12G", "15-15D")


def _items(item: str) -> str:
    return f"list_contains(string_split(replace(coalesce(items, ''), ' ', ''), ','), '{item}')"


def exit_events_sql() -> str:
    """One row per (cik, d, type): every dated exit the plan's part 1 defines."""
    return f"""
    WITH k AS (SELECT cik, filed, {_items('1.03')} AS i103, {_items('2.01')} AND {_items('5.01')} AS merger,
                      {_items('3.01')} AS i301
               FROM filings_8k WHERE form = '8-K'),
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


def prepare(con: duckdb.DuckDBPyConnection) -> None:
    """The temp tables exit_type_sql reads: the exit events and each filer's periodic filing days."""
    con.execute(f"CREATE OR REPLACE TEMP TABLE sv_events AS {exit_events_sql()}")
    con.execute("CREATE OR REPLACE TEMP TABLE sv_periodic AS "
                "SELECT DISTINCT cik, filed FROM xbrl_facts WHERE form IN ('10-K', '10-Q')")


def exit_type_sql(source: str) -> str:
    """source rows (cik, as_of, target, ...) plus exit_type for the window (as_of, target].

    - A lineage edge from cik taking effect in the window: `none` (the company continues; plan
      part 1). Build: by the edge's `effective` date.
    - Else the window's first exit; on one day, the worst (_PRIORITY).
    - Else `none` when an exit comes after the target (plan: it counts as none for that horizon) or
      the filer is still filing at the target (STILL_FILING_DAYS); else `unknown`.
    Needs prepare()."""
    rank = "CASE e.type " + " ".join(f"WHEN '{t}' THEN {i}" for i, t in enumerate(_PRIORITY)) + " END"
    return f"""
    SELECT s.*,
           CASE WHEN EXISTS (SELECT 1 FROM issuer_lineage l WHERE l.predecessor_cik = s.cik
                               AND l.effective > s.as_of AND l.effective <= s.target) THEN 'none'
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
FLOAT_MAX_AGE_DAYS = 456       # plan: the latest public float, at most 15 months old (by its date)


def shadow_px_sql() -> str:
    """The population on $as_of, as valuation_sql's px rows: non-financial, non-shell filers (today's
    SIC, as the default backtest) with no close by $as_of and a public float of MIN_FLOAT or more
    dated within FLOAT_MAX_AGE_DAYS, from a filing made by $as_of. close_raw and ticker are NULL;
    price_date is the float's date.

    Left out (Build): a predecessor of a lineage edge in effect (its successor carries on, priced);
    a filer with an exit filed after its float's filing and by $as_of (it had already left).
    Needs prepare()."""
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
      AND f.float_date >= CAST($as_of AS DATE) - INTERVAL {FLOAT_MAX_AGE_DAYS} DAY
      AND NOT EXISTS (SELECT 1 FROM prices p WHERE p.cik = f.cik AND p.price_date <= $as_of)
      AND NOT EXISTS (SELECT 1 FROM issuer_lineage l WHERE l.predecessor_cik = f.cik AND l.effective <= $as_of)
      AND NOT EXISTS (SELECT 1 FROM sv_events e WHERE e.cik = f.cik AND e.d > f.float_filed AND e.d <= $as_of)
    """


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
