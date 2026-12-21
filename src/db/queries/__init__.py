"""As-of screeners. Every query takes $as_of and sees only filings with filed <= as_of.

Market cap = raw close on as_of x cover-page shares outstanding from the latest
filing on or before as_of, with the shares scaled for any split between the cover
date and the price date. Historical share-count trends are split-adjusted to as_of.

The queries live in modules by subject (fundamentals, insiders, events, holders, filings), split
from one module with no change in behaviour; every name stays importable from here. The valuation
queries live in `fundamentals`, so no module shares a name with the `valuation` function. A test
that monkeypatches a module constant patches the module that owns it.
"""
from __future__ import annotations

from src.db.queries import fundamentals  # noqa: F401
from src.db.queries import insiders  # noqa: F401
from src.db.queries import events  # noqa: F401
from src.db.queries import holders  # noqa: F401
from src.db.queries import filings  # noqa: F401

from src.db.queries.fundamentals import (  # noqa: F401
    share_count_trend,
    share_trend_sql,
    STALE_DAYS,
    STALE_PRICE_DAYS,
    MIN_PRICE,
    PRICE_BREAK,
    DEI_SHARES,
    MIN_SHARES,
    MIN_MCAP,
    QUOTE_SNAP_REL,
    _INSTANTS,
    _DEBT_INCL_SHORT_TERM,
    _DEBT_SCOPE_UNPROVED,
    _FLOWS,
    _CAPEX_INCL_SOFTWARE,
    latest_periodic_sql,
    valuation_sql,
    valuation,
)
from src.db.queries.insiders import (  # noqa: F401
    cluster_buys,
    conviction_buys_sql,
    _open_market_trade,
    insider_sells,
    insider_sells_sql,
    _usd_sum,
    insider_flow_sql,
    cluster_buys_sql,
    insider_holdings,
    insider_stake_sql,
    STAKE_RECENT_DAYS,
)
from src.db.queries.events import (  # noqa: F401
    EVENT_ITEMS,
    RESULTS_ITEM,
    events_8k_sql,
    last_results_8k_sql,
    LATE_FILING_DAYS,
    NT_HISTORY_DAYS,
    NT_NOTICE_FORMS,
    late_filings_sql,
    late_filings_coverage_sql,
    OFFERING_DAYS,
    offering_coverage_sql,
    offering_sql,
)
from src.db.queries.holders import (  # noqa: F401
    HIGH_SHORT_INTEREST,
    UNTRUSTED_SHARE_ISSUES,
    SHORT_INTEREST_MAX_AGE_DAYS,
    short_interest_sql,
    CUSIP_SLACK_DAYS,
    cusip_periods_sql,
    institutional_sql,
    STAKE_MIN_PCT,
    NEW_13D_DAYS,
    STAKE_MAX_AGE_DAYS,
    XML_13G_FROM,
    index_known_sql,
    stakes_coverage_sql,
    stakes_sql,
    FORM144_FROM,
    FORM144_WINDOW_DAYS,
    FORM144_PENDING_DAYS,
    FORM144_CHECK_RATIO,
    FORM144_CHECK_DAYS,
    form144_coverage_sql,
    form144_sql,
)
from src.db.queries.filings import (  # noqa: F401
    GOING_CONCERN_DAYS,
    going_concern_coverage_sql,
    going_concern_sql,
    sic_readings_sql,
    sic_as_of_sql,
    sic_resolved_sql,
)
