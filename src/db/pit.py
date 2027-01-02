"""Point-in-time resolution: which number did the market know on `as_of`?

Two policies:
- as_first_reported: the original print. Use for backtests of what traded on news.
- as_last_known: latest restatement filed on or before as_of. Use for live screens.
Both refuse to see anything filed after as_of, which removes look-ahead bias.
"""
from __future__ import annotations

from datetime import date
from typing import Literal

import duckdb

# leaky_period_end exists only to prove the backtest can detect look-ahead: it sees each
# number from its period end, weeks before it was filed. Never use it to screen.
Policy = Literal["as_first_reported", "as_last_known", "leaky_period_end"]


def admissible_sql(policy: Policy, a: str = "f") -> str:
    """The facts the resolver may read on $as_of under the policy (alias `a`). Binds $as_of. Ends in
    a line comment: follow it with a newline."""
    known = f"{a}.period_end <= $as_of" if policy == "leaky_period_end" else f"{a}.filed <= $as_of"
    return f"""{known}
      -- No period ends after the filing that reports it. Typos (2034 cover dates) would
      -- otherwise win every "latest period" pick for years; a week covers cover pages
      -- dated a day or two after filing.
      AND {a}.period_end <= {a}.filed + INTERVAL 7 DAY
      AND {a}.period_end <= $as_of               -- nor after the screen date (negative ages)"""


# Every fact the resolver may read: companyfacts' xbrl_facts and the reviewed company-specific rows
# of extension_facts (M11 2d), which only a concept_map row for their filer's taxonomy can select.
# The one source for concept lookups, valuation and the issuer lineage view (Codex P2-3 C1, C2).
FACTS = "(SELECT * FROM xbrl_facts UNION ALL BY NAME SELECT * EXCLUDE (namespace) FROM extension_facts)"


def _resolve_sql(policy: Policy, concept_filter: str, facts: str = FACTS) -> str:
    first = policy != "as_last_known"
    order = "f.filed ASC" if first else "f.filed DESC"
    return f"""
    SELECT f.cik, f.period_start, f.period_end, f.period_days, f.period_kind, f.fy, f.fp,
           f.value, f.taxonomy, f.tag, f.unit, f.accn, f.filed, m.priority, f.form, m.concept
    FROM {facts} f
    JOIN concept_map m
      ON {concept_filter} AND m.taxonomy = f.taxonomy AND m.tag = f.tag AND m.unit = f.unit
    WHERE {admissible_sql(policy)}
    QUALIFY row_number() OVER (
        PARTITION BY m.concept, f.cik, f.period_kind, f.period_start, f.period_end
        -- The policy picks the filing; the tag ladder only breaks ties within it. Priority
        -- first would let a later filing's preferred tag override the first-reported value.
        ORDER BY {order}, m.priority ASC, f.accn {'ASC' if first else 'DESC'}
    ) = 1
    """


def concept_sql(policy: Policy) -> str:
    """SQL resolving one concept per (cik, period_kind, period_end).

    Binds $as_of (DATE) and $concept (VARCHAR). The tag ladder is applied after the
    as-of filter, so a later filing that switches tags cannot leak backwards.
    """
    return _resolve_sql(policy, "m.concept = $concept")


def concepts_sql(policy: Policy, concepts: tuple[str, ...], facts: str = FACTS) -> str:
    """concept_sql for several concepts in one scan of xbrl_facts; binds only $as_of.

    Rows carry a `concept` column. Each pass over the 100M-row facts table costs seconds,
    so callers that need many concepts resolve them all at once and filter after. `facts` is the
    table or subquery read (the backtest's lineage view, M13 item 3); default FACTS.
    """
    for c in concepts:
        if not c.replace("_", "").isalnum():
            raise ValueError(c)
    return _resolve_sql(policy, f"m.concept IN ({', '.join(repr(c) for c in concepts)})", facts)


def concept(
    con: duckdb.DuckDBPyConnection, name: str, as_of: date, policy: Policy = "as_last_known"
) -> duckdb.DuckDBPyRelation:
    return con.sql(concept_sql(policy), params={"as_of": as_of, "concept": name})


# Year-to-date spans of filers whose quarters are 12 or 16 weeks (PepsiCo, Albertsons): 16, 24, 28 and 36 weeks. They fall
# between the lengths of 3, 6 and 9 months, so their period_kind is 'other'. 12 and 40 weeks have a kind of their own.
WEEK_SPANS = (112, 168, 196, 252)


def ttm_flow_sql(policy: Policy, source: str | None = None) -> str:
    """Trailing-twelve-month value for a duration concept, as of $as_of.

    TTM = latest FY + current YTD - prior-year YTD. Filers rarely tag a discrete Q4,
    so summing four quarters silently fails; the YTD bridge does not. YTD rows are
    matched on fiscal-year start (+/-10 days), not calendar dates, so non-December
    and 52/53-week fiscal years align. Falls back to the plain FY value.
    A YTD of WEEK_SPANS counts only when the prior year has one of the same length that starts
    with the fiscal year (+/-10 days); without it the newest YTD of a known kind stands.

    `source` is SQL yielding one concept's resolved rows (default: concept_sql, which
    binds $concept). `accns` lists the filings the value came from; `same_tag` is FALSE
    when the bridge mixes ladder tags (say operating income for the year, pre-tax YTD).

    Each leg takes the latest period_end; rows tied on it (a restated comparative dated a
    day off the original, HOFT 2025 H1) go to the filing the policy picks, then to
    period_start, so the pick never depends on row order.
    """
    first = policy != "as_last_known"
    way = "ASC" if first else "DESC"

    def pick(t: str) -> str:
        return f"{t}.period_end DESC, {t}.filed {way}, {t}.accn {way}, {t}.period_start DESC"

    def year_before(p: str, y: str) -> str:
        return (f"datediff('day', {p}.period_start, {y}.period_start) BETWEEN 355 AND 375 "
                f"AND datediff('day', {p}.period_end, {y}.period_end) BETWEEN 355 AND 375")

    def same_weeks(p: str, y: str) -> str:
        return f"{p}.period_days = {y}.period_days AND abs(datediff('day', fy.period_start, {p}.period_start)) <= 10"
    return f"""
    WITH c AS ({source or concept_sql(policy)}),
    fy AS (
        SELECT cik, value, period_start, period_end, tag, accn
        FROM c WHERE period_kind = 'annual'
        QUALIFY row_number() OVER (PARTITION BY cik ORDER BY {pick('c')}) = 1
    ),
    ytd AS (
        SELECT c.cik, c.value, c.period_start, c.period_end, c.period_days, c.period_kind, c.tag, c.accn
        FROM c JOIN fy USING (cik)
        WHERE (c.period_kind IN ('quarterly', 'semiannual', 'ytd9m')
               OR (c.period_days IN {WEEK_SPANS}
                   AND EXISTS (SELECT 1 FROM c p WHERE p.cik = c.cik AND {same_weeks('p', 'c')}
                               AND {year_before('p', 'c')})))
          AND c.period_end > fy.period_end
          AND abs(datediff('day', fy.period_end, c.period_start)) <= 10
        QUALIFY row_number() OVER (PARTITION BY c.cik ORDER BY {pick('c')}) = 1
    ),
    ytd_prior AS (
        SELECT p.cik, p.value, p.tag, p.accn
        FROM c p JOIN ytd y ON p.cik = y.cik AND p.period_kind = y.period_kind JOIN fy ON fy.cik = y.cik
        WHERE {year_before('p', 'y')}
          AND (y.period_kind <> 'other' OR ({same_weeks('p', 'y')}))
        QUALIFY row_number() OVER (PARTITION BY p.cik ORDER BY {pick('p')}) = 1
    )
    SELECT fy.cik,
           CASE WHEN ytd_prior.value IS NOT NULL THEN fy.value + ytd.value - ytd_prior.value
                ELSE fy.value END AS value,
           CASE WHEN ytd_prior.value IS NOT NULL THEN ytd.period_end ELSE fy.period_end END AS period_end,
           CASE WHEN ytd_prior.value IS NOT NULL THEN 'ttm_ytd_bridge' ELSE 'fy' END AS basis,
           fy.tag,
           CASE WHEN ytd_prior.value IS NOT NULL THEN [fy.accn, ytd.accn, ytd_prior.accn]
                ELSE [fy.accn] END AS accns,
           ytd_prior.value IS NULL OR (ytd.tag = fy.tag AND ytd_prior.tag = fy.tag) AS same_tag
    FROM fy LEFT JOIN ytd USING (cik) LEFT JOIN ytd_prior USING (cik)
    """


def latest_instant_sql(policy: Policy, source: str | None = None) -> str:
    """Most recent instant (balance-sheet) value per cik as of $as_of. `source` as in ttm_flow_sql."""
    return f"""
    SELECT * FROM ({source or concept_sql(policy)}) c
    WHERE period_kind = 'instant'
    QUALIFY row_number() OVER (PARTITION BY cik ORDER BY period_end DESC, filed DESC) = 1
    """
