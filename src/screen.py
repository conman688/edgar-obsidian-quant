"""The weekly screen: cheap, out-of-favour companies with insiders buying, as of a date.

Joins valuation, share-count trend and cluster buys over the priced, non-financial
universe. Every input is point-in-time (filed <= as_of). Each filter is TRUE, FALSE
or NULL (an input is missing), and each company gets one status:

- fail:       some filter is FALSE (`failed_filters` names them).
- quarantine: no filter fails, but an input is missing or suspect (`issues`). Never ranked.
- shortlist:  every filter passes on clean data. Ranked by EV/EBIT, cheapest first.

`flags` are warnings that do not block ranking (multi-class share counts, pre-tax
income standing in for EBIT); check those names by hand. `signals` (M12) are
informational, such as insider selling: they are joined after ranking (`screen_sql`),
so no filter, status or rank can read them, and the backtest never computes them. `sources` and `form4_accns`
trace every number to the filings it came from.
"""
from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass
from datetime import date
from pathlib import Path

import duckdb
import pyarrow as pa
import pyarrow.parquet as pq

from typing import Literal

from src.db.lineage import active_edges_sql, lineage_facts_sql, lineage_ticker_sql, membership_sql, stored_prices_sql
from src.db.pit import FACTS, Policy
from src.db.queries import (EVENT_ITEMS, HIGH_SHORT_INTEREST, LATE_FILING_DAYS, STALE_DAYS, UNTRUSTED_SHARE_ISSUES,
                             index_known_sql,
                             cluster_buys_sql, events_8k_sql, form144_coverage_sql, form144_sql,
                             going_concern_coverage_sql, going_concern_sql, insider_flow_sql, insider_stake_sql,
                             institutional_sql, last_results_8k_sql, late_filings_coverage_sql,
                             late_filings_sql, offering_coverage_sql, offering_sql, OFFERING_DAYS,
                             share_trend_sql, short_interest_sql, stakes_coverage_sql,
                             sic_as_of_sql, stakes_sql, valuation_sql)
from src.issue_checks import issue_checks_sql


@dataclass(frozen=True)
class Filters:
    """None (or False) switches a filter off, for comparing variants in the backtest."""
    # Off by default: in the M5 backtest (2012-2026) the 50%-drawdown rule left picks in 27 of
    # 177 months and only worked after 2020; without it the screen beat the universe in both
    # halves (reports/backtest-2026-11-04.md). --min-drawdown 0.5 restores it.
    min_drawdown: float | None = None           # fraction below the 52-week high, e.g. 0.5
    max_ev_ebit: float | None = 6.0
    max_net_debt_to_mcap: float | None = 0.25   # "net cash or low debt": net debt <= 25% of mcap
    require_fcf: bool = True                    # trailing FCF > 0
    require_insider: bool = True                # a cluster buy known within the window
    insider_window_days: int = 90


# us-gaap figures only an investment company reports (shortlist fix 6).
INVESTMENT_COMPANY_TAGS = ("InvestmentCompanyTotalReturn", "NetAssetValuePerShare")


# The SIC ranges reference.py marks financial and shell by.
FINANCIAL_SIC = (6000, 6799)
SHELL_SIC = 6770
SicMode = Literal["today", "as_of", "as_filed"]


def metrics_sql(insider_window_days: int = 90, policy: Policy = "as_last_known", sic: SicMode = "today",
                lineage: bool = False, shadow_px: str | None = None) -> str:
    """One row of screen inputs per priced, non-financial company as of $as_of. No filters.

    sic="today" reads companies.sic (the live screen: today's assignment is point-in-time today).
    sic="as_of" (backtest, M13 item 3) reads the FSN assignment as of $as_of; unknown is excluded.
    sic="as_filed" (backtest, item 3c) is the same, with each reading dated by its filing (sic_readings_sql).
    lineage=True (backtest, M13 item 3) reads facts through issuer lineage edges in force on $as_of
    and drops their predecessors (src/db/lineage.py). It runs inside price_lineage(con), whose
    copied series price a predecessor before active_from, when its successor is not a member.
    shadow_px (backtest only, M13 item 9): unpriced filers priced by their public float
    (src/survivorship.py), which have no price_status row. None leaves the SQL text unchanged."""
    facts = lineage_facts_sql(policy) if lineage else FACTS
    drop = (f"\n      AND v.cik NOT IN (SELECT predecessor_cik FROM ({active_edges_sql()}))"
            f"\n      AND {membership_sql()}" if lineage else "")
    if sic != "today":
        sic_join = f"\n    LEFT JOIN ({sic_as_of_sql(sic)}) sa ON sa.cik = v.cik"
        keep = (f"sa.sic IS NOT NULL AND NOT sa.sic BETWEEN {FINANCIAL_SIC[0]} AND {FINANCIAL_SIC[1]} "
                f"AND sa.sic <> {SHELL_SIC}")
        no_sic = "FALSE"                    # unknown is already excluded; fix 6 never applies
    else:
        sic_join, keep, no_sic = "", "NOT c.is_financial AND NOT c.is_shell", "c.sic IS NULL"
    return f"""
    WITH v AS ({valuation_sql(policy, facts, shadow_px, lineage_ticker_sql("prices") if lineage else None)}),
    st AS ({share_trend_sql(policy, facts)}),
    b AS ({stored_prices_sql(cluster_buys_sql(insider_window_days)) if lineage else cluster_buys_sql(insider_window_days)})
    SELECT $as_of::DATE AS as_of, ps.ticker, c.name,
           v.* REPLACE (list_concat(v.issues, CASE WHEN st.quarantine THEN ['share_jump'] END) AS issues),
           v.fcf_ttm / nullif(v.mcap, 0) AS fcf_yield,
           st.cagr_1y AS share_cagr_1y, st.cagr_3y AS share_cagr_3y,
           b.n_insiders, b.n_c_suite, b.usd_bought AS insider_buy_90d_usd,
           b.usd_bought / nullif(v.mcap, 0) AS insider_buy_to_mcap,
           b.buyers, b.accns AS form4_accns,
           -- Form 4 complete for the window (shortlist fix 5): without it "no cluster" is unknown. The
           -- nightly index read on a day lists only earlier filings, so the same-day read cannot certify
           -- that day: coverage ends the day before as_of (end_lag_days=1). A filing the index already
           -- lists up to as_of but that is not loaded is a known gap and leaves the filter unknown.
           {index_known_sql("form4", insider_window_days, end_lag_days=1, missing_in_window=True)} AS form4_known
    FROM v
    JOIN companies c USING (cik)
    {"LEFT " if shadow_px else ""}JOIN price_status ps USING (cik)
    LEFT JOIN st USING (cik)
    LEFT JOIN b ON b.issuer_cik = v.cik{sic_join}
    WHERE {keep}
      -- Investment companies with no SIC code (BDCs: PSEC, ARCC, ...) are financials too: an issuer
      -- with no SIC that has reported ASC 946 financial highlights or NAV per share by as_of
      -- (shortlist fix 6). An issuer with a SIC code is judged by it.
      AND NOT ({no_sic} AND v.cik IN (SELECT cik FROM {facts}
                                           WHERE taxonomy = 'us-gaap' AND tag IN {INVESTMENT_COMPANY_TAGS}
                                             AND filed <= $as_of
                                             -- the project's PIT guards (db/pit.py), as for any fact
                                             AND period_end <= $as_of AND period_end <= filed + INTERVAL 7 DAY)){drop}
    """


# Shortlist fix 3 (per-gate trust): the issues that make each filter's own input suspect. A filter
# that fails on a suspect input is not a verified failure: the row is quarantined and the filter is
# listed in suspect_failed_filters. A failure on a clean input stays a fail. penny_price is a rule,
# not doubt about the data, so it suspects nothing. The insider filter has no data issue yet.
# An old quote is still the right security on the right basis; the others may not be (a break, a
# switch of symbol, an unresolved split).
_PRICE_AGE_ISSUES = ("stale_price", "price_feed_stale")
_PRICE_ISSUES = _PRICE_AGE_ISSUES + ("price_break", "ticker_change", "held_source_action")
# The quote is of another security, or of one the cover lists as two kinds (shortlist fix 6b):
# every gate that reads the quote doubts it, drawdown included (Codex C6).
_SECURITY_ISSUES = ("priced_security_not_common", "priced_security_conflict")
_MCAP_ISSUES = _PRICE_ISSUES + _SECURITY_ISSUES + UNTRUSTED_SHARE_ISSUES
# A market cap that may be off by any factor, not only out of date: forensics rates nothing against it
# (ROADMAP item 12, FOXA's $68 market cap flagged every acquisition and impairment line).
MCAP_UNTRUSTED_ISSUES = tuple(i for i in _MCAP_ISSUES if i not in _PRICE_AGE_ISSUES)
_BALANCE_ISSUES = ("missing_cash", "stale_cash", "missing_debt", "stale_debt", "debt_sources_disagree",
                   "stale_balance_sheet")
GATE_ISSUES = {
    "drawdown": _PRICE_ISSUES + _SECURITY_ISSUES,
    "fcf": ("missing_fcf", "fcf_period_mismatch", "mixed_fcf_tags", "capex_scope_unclear"),
    # EBIT <= 0 fails EV/EBIT for any EV: price, share and balance issues suspect it only when EBIT > 0.
    "ev_ebit": ("missing_ebit", "mixed_ebit_tags"),
    "debt": _MCAP_ISSUES + _BALANCE_ISSUES,
    "insider": (),
}
_EV_ISSUES = _MCAP_ISSUES + _BALANCE_ISSUES + ("nonpositive_ev",)   # suspect EV/EBIT only when EBIT > 0
# Doubts whose worst case is known (user, 2026-12-24): debt is never below zero, and the market cap is
# never below the listed class's own. With only these, `ev_ebit_floor` is the lowest EV/EBIT the row can
# have, and at or over the limit there the failure is verified. Any other EV issue leaves no floor.
_DEBT_DOUBT = ("missing_debt", "stale_debt", "debt_sources_disagree")
_CLASS_DOUBT = ("missing_shares", "multi_class_unverified")
_NO_FLOOR_ISSUES = tuple(i for i in _EV_ISSUES if i not in _DEBT_DOUBT + _CLASS_DOUBT)
# stale_financials is one issue for the older of EBIT and CFO; each gate reads its own period
# instead, so a stale CFO never discredits a fresh EBIT failure, nor the reverse (review C1).
_STALE_OWN = {"ev_ebit": "ebit_period_end", "fcf": "cfo_period_end"}


def rank_sql(filters: Filters, source: str) -> str:
    """Filters, status and rank over metrics rows in `source` (a table or subquery).
    Works on many as_of dates at once: ranks are per date."""
    f = filters

    def on(cond: str, enabled: bool) -> str:
        return cond if enabled else "TRUE"

    floor_fails = "FALSE" if f.max_ev_ebit is None else f"coalesce(ev_ebit_floor >= {float(f.max_ev_ebit)}, FALSE)"

    def suspect(gate: str) -> str:
        issues = GATE_ISSUES[gate]
        own = f"list_has_any(issues, {list(issues)})" if issues else "FALSE"
        if gate in _STALE_OWN:
            own = f"({own} OR coalesce(datediff('day', {_STALE_OWN[gate]}, as_of) > {STALE_DAYS}, FALSE))"
        if gate == "ev_ebit":
            return f"({own} OR (ebit_ttm > 0 AND list_has_any(issues, {list(_EV_ISSUES)}) AND NOT {floor_fails}))"
        return own

    gates = ("drawdown", "fcf", "ev_ebit", "debt", "insider")
    trusted_fails = ", ".join(f"CASE WHEN NOT pass_{g} AND NOT {suspect(g)} THEN '{g}' END" for g in gates)
    suspect_fails = ", ".join(f"CASE WHEN NOT pass_{g} AND {suspect(g)} THEN '{g}' END" for g in gates)
    return f"""
    WITH j0 AS (
        -- A hold that rests only on missing Form 4 evidence names it (shortlist fix 5, Codex).
        SELECT * REPLACE (list_concat(issues, CASE WHEN {"TRUE" if f.require_insider else "FALSE"}
                                                    AND n_insiders IS NULL AND NOT form4_known
                                               THEN ['form4_unknown'] END) AS issues),
               -- EV as in the ev column, with each doubted input at its lowest. NULL without a doubt,
               -- so a row with no issues never reads it.
               CASE WHEN ebit_ttm > 0 AND list_has_any(issues, {list(_DEBT_DOUBT + _CLASS_DOUBT)})
                         AND NOT list_has_any(issues, {list(_NO_FLOOR_ISSUES)})
                    THEN (CASE WHEN list_has_any(issues, {list(_CLASS_DOUBT)}) THEN listed_class_mcap ELSE mcap END
                          + CASE WHEN list_has_any(issues, {list(_DEBT_DOUBT)}) THEN 0 ELSE debt END
                          - cash_like + nci + nci_redeemable) / ebit_ttm END AS ev_ebit_floor
        FROM {source}
    ),
    j AS (
        SELECT *,
               {on(f"drawdown_52w > {float(f.min_drawdown or 0)}", f.min_drawdown is not None)} AS pass_drawdown,
               {on("fcf_ttm > 0", f.require_fcf)} AS pass_fcf,
               {on(f"CASE WHEN ebit_ttm <= 0 OR {floor_fails} THEN FALSE ELSE ev_ebit < {float(f.max_ev_ebit or 0)} END",
                   f.max_ev_ebit is not None)} AS pass_ev_ebit,
               {on(f"-net_cash_to_mcap <= {float(f.max_net_debt_to_mcap or 0)}",
                   f.max_net_debt_to_mcap is not None)} AS pass_debt,
               {on("CASE WHEN n_insiders IS NOT NULL THEN TRUE WHEN form4_known THEN FALSE END",
                   f.require_insider)} AS pass_insider
        FROM j0
    ),
    s AS (
        SELECT *,
               list_filter([{trusted_fails}], lambda x: x IS NOT NULL) AS failed_filters,
               list_filter([{suspect_fails}], lambda x: x IS NOT NULL) AS suspect_failed_filters,
               list_filter([CASE WHEN multi_class_risk THEN 'multi_class_risk' END,
                            CASE WHEN ebit_tag <> 'OperatingIncomeLoss' THEN 'ebit_is_pretax' END],
                           lambda x: x IS NOT NULL) AS flags
        FROM j
    ),
    r AS (
        SELECT *,
               CASE WHEN len(failed_filters) > 0 THEN 'fail'
                    -- An unknown filter, the insider one included (fix 5), is never a pass.
                    WHEN len(issues) > 0 OR (pass_drawdown AND pass_fcf AND pass_ev_ebit AND pass_debt
                                             AND pass_insider) IS NULL
                         THEN 'quarantine'
                    ELSE 'shortlist' END AS status
        FROM s
    )
    SELECT as_of,
           CASE WHEN status = 'shortlist'
                THEN row_number() OVER (PARTITION BY as_of, status ORDER BY ev_ebit, cik) END AS rank,
           status, ticker, name,
           * EXCLUDE (as_of, status, ticker, name)
    FROM r
    ORDER BY as_of, CASE status WHEN 'shortlist' THEN 0 WHEN 'quarantine' THEN 1 ELSE 2 END,
             ev_ebit NULLS LAST, cik
    """


# M12-B6: 13F titles of class that are not the ordinary shares the cover page counts.
INST_ADR_RE = r"\bADRS?\b|\bADS\b|SPON|DEPOSITAR"
INST_CLASS_RE = r"\bCL(ASS)?\.?\s*[A-Z]\b"


def informational_sql(ranked: str, insider_window_days: int = 90, checks: bool = True) -> str:
    """Ranked rows (one as_of) plus M12 information: insider selling and `signals`. Joined
    after ranking, so status, rank and order are exactly `ranked`'s. Binds $as_of.
    8-K signals (M12-A2) follow EVENT_ITEMS order. `checks`: M11's issue_checks, which read the
    rows' `sources`; off for backtest snapshots, which drop them (backtest.SNAPSHOT_DROP)."""
    eight_k = ",\n                        ".join(
        f"CASE WHEN list_contains(ev.items_8k, '{k}') THEN '{name}' END" for k, (name, _, _) in EVENT_ITEMS.items())
    return f"""
    WITH r AS ({ranked}),
    fl AS ({insider_flow_sql(insider_window_days)}),
    ev AS (SELECT cik, list(DISTINCT item) AS items_8k, list_sort(list(DISTINCT accn)) AS accns
           FROM ({events_8k_sql()}) GROUP BY cik),
    res AS ({last_results_8k_sql()}),
    si AS ({short_interest_sql()}),
    inst AS ({institutional_sql()}),
    stk AS ({insider_stake_sql()}),
    st AS ({stakes_sql()}),
    cov AS ({stakes_coverage_sql()}),
    f144 AS ({form144_sql()}),
    cov144 AS ({form144_coverage_sql()}),
    nt AS ({late_filings_sql()}),
    covnt AS ({late_filings_coverage_sql()}),
    off AS ({offering_sql()}),
    covoff AS ({offering_coverage_sql()}),
    gcv AS ({going_concern_sql()}),
    gck AS ({going_concern_coverage_sql()}),
    -- M11 Phase 1: a reason per issue of each quarantined row, after ranking (informational).
    chk AS ({issue_checks_sql('r') if checks else "SELECT NULL::INTEGER AS cik, NULL AS issue_checks WHERE FALSE"}),
    x0 AS (
        SELECT r.*,
               -- FINRA counts shares at settlement: put them on the price date's split basis.
               si.short_shares * split_factor(r.cik, si.settlement_date) / split_factor(r.cik, r.price_date)
                   / nullif(r.mcap / nullif(r.close_raw, 0), 0) AS si_ratio,
               si.days_to_cover, si.settlement_date AS short_settlement_date, si.known_at AS short_known_at,
               -- 13F shares at the quarter end, on the price date's split basis (M12-B6).
               inst.inst_shares * split_factor(r.cik, inst.inst_period) / split_factor(r.cik, r.price_date)
                   / nullif(r.mcap / nullif(r.close_raw, 0), 0) AS inst_ratio,
               inst.inst_period, inst.inst_known_at, inst.inst_title, inst.inst_holders, inst.inst_holders_new,
               inst.inst_holders_exited,
               -- Largest officer or director stake: shares on today's basis, put on the price
               -- date's basis like short interest and 13F.
               stk.shares_today / split_factor(r.cik, r.price_date)
                   / nullif(r.mcap / nullif(r.close_raw, 0), 0) AS stake_ratio,
               stk.share_class AS stake_share_class,
               stk.owner_name AS top_insider_name, stk.title AS top_insider_title,
               stk.filed AS top_insider_filed, stk.owner_cik AS top_insider_cik
        FROM r LEFT JOIN si ON si.cik = r.cik LEFT JOIN inst ON inst.cik = r.cik
        LEFT JOIN stk ON stk.issuer_cik = r.cik
    ),
    -- A share of shares outstanding only where the count can be trusted: not stale, jumped or
    -- a 20-F/40-F count, and not below the short position itself (cover counts of 1 or 1,000
    -- shares). Days to cover is FINRA's own figure and is kept.
    x1 AS (
        SELECT * EXCLUDE (si_ratio, inst_title),
               CASE WHEN NOT list_has_any(issues, {list(UNTRUSTED_SHARE_ISSUES)}) AND si_ratio <= 1
                    THEN si_ratio END AS short_interest_pct,
               -- Why 13F shares are not a share of shares outstanding: 13F counts depositary
               -- shares or one class, or the count is untrusted. Above 100% is shown and flagged
               -- (managers sharing discretion can report the same shares).
               CASE WHEN inst_holders IS NULL THEN NULL
                    WHEN regexp_matches(coalesce(inst_title, ''), '{INST_ADR_RE}') THEN 'adr'
                    WHEN regexp_matches(coalesce(inst_title, ''), '{INST_CLASS_RE}') THEN 'share_class'
                    WHEN list_has_any(issues, {list(UNTRUSTED_SHARE_ISSUES)}) THEN 'untrusted_shares'
                    WHEN inst_ratio > 1 THEN 'above_100pct' END AS inst_pct_note,
               -- Why the stake is not a share of shares outstanding, as for 13F.
               CASE WHEN top_insider_cik IS NULL THEN NULL
                    WHEN stake_share_class THEN 'share_class'
                    WHEN list_has_any(issues, {list(UNTRUSTED_SHARE_ISSUES)}) THEN 'untrusted_shares'
                    WHEN stake_ratio > 1 THEN 'above_100pct' END AS top_insider_stake_note
        FROM x0
    ),
    x AS (
        SELECT * EXCLUDE (inst_ratio, stake_ratio, stake_share_class),
               CASE WHEN inst_pct_note IS NULL OR inst_pct_note = 'above_100pct' THEN inst_ratio END AS inst_pct,
               CASE WHEN top_insider_stake_note IS NULL OR top_insider_stake_note = 'above_100pct'
                    THEN stake_ratio END AS top_insider_stake
        FROM x1
    )
    SELECT r.*,
           fl.usd_sold AS insider_sell_90d_usd, fl.n_sellers, fl.sellers,
           fl.usd_planned AS insider_sell_planned_90d_usd, fl.usd_unknown AS insider_sell_unknown_plan_90d_usd,
           fl.usd_routine AS insider_sell_routine_90d_usd, fl.net_flow AS net_insider_flow_90d_usd,
           fl.n_peer_sellers, fl.n_exercisers, fl.n_gifters, fl.accns AS form4_sell_accns,
           list_filter([CASE WHEN fl.n_sellers >= 2 THEN 'cluster_sell' END,
                        CASE WHEN r.n_insiders IS NOT NULL AND fl.n_peer_sellers > 0 THEN 'buy_while_peers_sell' END,
                        {eight_k},
                        CASE WHEN r.short_interest_pct >= {HIGH_SHORT_INTEREST} THEN 'high_short_interest' END,
                        CASE WHEN st.new_13d THEN 'new_13d' END,
                        CASE WHEN cov144.has_144 AND f144.pending_n > 0 THEN 'form144_pending' END,
                        CASE WHEN nt.nt_last_filed > $as_of - INTERVAL {LATE_FILING_DAYS} DAY
                             THEN 'late_filing' END,
                        CASE WHEN gcv.gc_label = 'gc' THEN 'going_concern' END,
                        -- M13 item 2: forms only (shelf or prospectus activity, not "dilution").
                        CASE WHEN off.shelf_last_filed > $as_of - INTERVAL {OFFERING_DAYS} DAY THEN 'shelf_activity' END,
                        CASE WHEN off.prospectus_last_filed > $as_of - INTERVAL {OFFERING_DAYS} DAY
                             THEN 'prospectus_activity' END],
                       lambda x: x IS NOT NULL) AS signals,
           ev.accns AS form8k_accns, res.last_results_8k,
           -- Schedule 13D/13G stakes of 5% or more (M12-B7)
           -- NULL where no filings are loaded for as_of (review C1); 13G only from XML_13G_FROM.
           CASE WHEN cov.has_13d THEN coalesce(st.holders_13d, 0) END AS holders_13d,
           CASE WHEN cov.has_13d THEN st.max_pct_13d END AS max_pct_13d,
           CASE WHEN cov.has_13d THEN st.last_filed_13d END AS last_filed_13d,
           CASE WHEN cov.has_13d THEN st.top_filer_13d END AS top_filer_13d,
           CASE WHEN cov.has_13g THEN coalesce(st.holders_13g, 0) END AS holders_13g,
           CASE WHEN cov.has_13g THEN st.max_pct_13g END AS max_pct_13g,
           -- holders whose latest amendment has no readable percent: neither counted nor ended
           CASE WHEN cov.has_13d THEN coalesce(st.stakes_unread, 0) END AS stakes_unread,
           -- Form 144 notices of proposed sales (M12-B8); NULL where the window is not loaded.
           -- Summed exactly as DECIMAL, then shown as DOUBLE.
           CASE WHEN cov144.has_144 THEN CAST(coalesce(f144.usd, 0) AS DOUBLE) END AS form144_90d_usd,
           CASE WHEN cov144.has_144 THEN coalesce(f144.sellers, 0) END AS form144_sellers_90d,
           CASE WHEN cov144.has_144 THEN CAST(f144.planned_usd AS DOUBLE) END AS form144_planned_90d_usd,
           CASE WHEN cov144.has_144 THEN CAST(coalesce(f144.pending_usd, 0) AS DOUBLE) END AS form144_pending_usd,
           CASE WHEN cov144.has_144 THEN coalesce(f144.pending_n, 0) END AS form144_pending_notices,
           -- Review C4: notices whose value is far from units x close, left out of every sum above.
           CASE WHEN cov144.has_144 THEN coalesce(f144.unchecked, 0) END AS form144_unchecked_90d,
           CASE WHEN cov144.has_144 THEN CAST(coalesce(f144.unchecked_usd, 0) AS DOUBLE) END AS form144_unchecked_usd,
           CASE WHEN cov144.has_144 THEN f144.last_filed END AS form144_last_filed,
           -- NT 10-K / NT 10-Q late-filing notices (M12-B9); the count is NULL without a dated snapshot. It
           -- runs to nt_known_through, the last day the loaded snapshots cover (review C1).
           CASE WHEN covnt.has_nt THEN coalesce(nt.nt_count_2y, 0) END AS nt_count_2y,
           nt.nt_last_filed, nt.nt_last_form,       -- observed: shown even when the count is unknown
           covnt.nt_known_through,
           -- Going-concern doubt in the latest 10-K (M12 item 10): NULL without full coverage of the
           -- window or without a 10-K in it, so a gap never reads as "no doubt".
           CASE WHEN gcv.gc_label IS NOT NULL AND gcv.gc_label <> 'unreadable' THEN gcv.gc_label = 'gc' END AS going_concern,
           gcv.gc_label, gcv.gc_10k_filed, gcv.gc_10k_accn, gcv.gc_sentence, gcv.gc_newer_10k_filed, gck.fsn_through,
           -- S-3 / 424B filings (M13 item 2); counts NULL unless a dated snapshot read this company (C1).
           CASE WHEN covoff.cik IS NOT NULL THEN coalesce(off.shelf_n, 0) END AS shelf_90d,
           CASE WHEN covoff.cik IS NOT NULL THEN coalesce(off.prospectus_n, 0) END AS prospectus_90d,
           off.offering_last_filed, off.offering_last_form, covoff.offering_known_through,
           chk.issue_checks
    FROM x r LEFT JOIN fl ON fl.issuer_cik = r.cik
    LEFT JOIN ev ON ev.cik = r.cik
    LEFT JOIN res ON res.cik = r.cik
    LEFT JOIN st ON st.cik = r.cik CROSS JOIN cov
    LEFT JOIN f144 ON f144.cik = r.cik CROSS JOIN cov144
    LEFT JOIN nt ON nt.cik = r.cik CROSS JOIN covnt
    LEFT JOIN gcv ON gcv.cik = r.cik CROSS JOIN gck
    LEFT JOIN off ON off.cik = r.cik LEFT JOIN covoff ON covoff.cik = r.cik
    LEFT JOIN chk ON chk.cik = r.cik
    ORDER BY r.as_of, CASE r.status WHEN 'shortlist' THEN 0 WHEN 'quarantine' THEN 1 ELSE 2 END,
             r.ev_ebit NULLS LAST, r.cik
    """


def screen_sql(filters: Filters = Filters(), policy: Policy = "as_last_known") -> str:
    """The live screen: ranked metrics plus M12 information. The backtest ranks
    `metrics_sql` snapshots with `rank_sql` alone."""
    ranked = rank_sql(filters, f"({metrics_sql(filters.insider_window_days, policy)})")
    return informational_sql(ranked, filters.insider_window_days)


def screen(con: duckdb.DuckDBPyConnection, as_of: date, filters: Filters = Filters(),
           policy: Policy = "as_last_known") -> duckdb.DuckDBPyRelation:
    return con.sql(screen_sql(filters, policy), params={"as_of": as_of})


def write_parquet(table: pa.Table, as_of: date, filters: Filters, out_dir: Path,
                  policy: Policy = "as_last_known") -> Path:
    """Write one dated snapshot atomically; the filters used travel in the file metadata."""
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"screen-{as_of.isoformat()}.parquet"
    meta = {**(table.schema.metadata or {}), b"as_of": as_of.isoformat().encode(),
            b"policy": policy.encode(), b"filters": json.dumps(asdict(filters), sort_keys=True).encode()}
    tmp = path.with_name(f".tmp-{path.name}")
    pq.write_table(table.replace_schema_metadata(meta), tmp)
    os.replace(tmp, path)
    return path
