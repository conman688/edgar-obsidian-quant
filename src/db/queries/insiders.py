"""Insider trades: open-market buys and sells, flows and holdings (Form 4).

Part of src.db.queries (split from one module with no change in behaviour); every query
takes $as_of and sees only filings with filed <= as_of.
"""
from __future__ import annotations

from datetime import date

import duckdb


def cluster_buys(con: duckdb.DuckDBPyConnection, as_of: date, window_days: int = 30,
                 include_unknown_10b5_1: bool = False):
    """Discretionary open-market buys known by as_of; see cluster_buys_sql."""
    return con.sql(cluster_buys_sql(window_days, include_unknown_10b5_1), params={"as_of": as_of})


def conviction_buys_sql(window_days: int = 30, include_unknown_10b5_1: bool = False) -> str:
    """One row per discretionary open-market purchase known by as_of (filed <= as_of,
    not txn_date) with a trade date in the window. Binds $as_of.

    Reads form4_effective(as_of), where amendments filed by as_of replace the filings
    they amend. Identical lots in one filing are separate purchases and all count.

    Code 'P' means open-market *or private* purchase, so it also covers IPO
    allocations, private placements and funds buying into deals. Kept: officers and
    directors buying common stock, outside 10b5-1 plans, with no offering named in
    the footnotes, at a price within 0.5-2x the latest close of the 5 days up to the trade date
    when one is stored (catches totals typed into the price field).
    """
    # Before 2023-04-01 no checkbox existed: NULL means "no plan footnote", accept it.
    # After that date the box is mandatory, so NULL means a parse gap: reject by default.
    plan_filter = ("t.is_10b5_1 IS DISTINCT FROM TRUE" if include_unknown_10b5_1 else
                   "(t.is_10b5_1 = FALSE OR (t.is_10b5_1 IS NULL AND t.filed < DATE '2023-04-01'))")
    return f"""
        SELECT t.accn, t.line_no, t.issuer_cik, t.owner_cik, t.owner_name, t.is_officer, t.is_director,
               t.officer_title, t.txn_date, t.filed, t.shares, t.price, t.shares * t.price AS usd, t.is_10b5_1
        FROM form4_effective($as_of, p_since := $as_of - INTERVAL {int(window_days)} DAY) t
        ASOF LEFT JOIN prices p ON p.cik = t.issuer_cik AND p.price_date <= t.txn_date
        WHERE {_open_market_trade("P", "A", window_days, plan_filter)}
    """


# The price check reads the latest close on or before the trade date, this many days back at most
# (ROADMAP M13 item 10 fix 8: 70 live buys had no close on their own date, MESO $1.42 against
# $14.81). Older than that, the price cannot be judged and the trade counts.
PRICE_CHECK_DAYS = 5


def _open_market_trade(code: str, acq_disp: str, window_days: int | None, plan_filter: str | None = None) -> str:
    """WHERE clause shared by buys and sells over form4_effective t LEFT JOIN prices p: an
    officer's or director's common-stock trade with this code, dated in the window (None:
    any date) and not after its filing, priced within 0.5-2x the latest close on or before the
    trade date when one is stored in the PRICE_CHECK_DAYS before it (on the trade date's share
    basis; the caller joins it ASOF as p), with no offering named in the footnotes, and a finite
    amount below 1e30 (a parsed price of inf on a date with no close crashed the exact sums;
    review FIX-screen-determinism C1).

    The backtest's snapshot fingerprint hashes this SQL, so a changed text discards every cached
    month (review M12-A1 C1): test_backtest_metrics_sql_is_unchanged pins it."""
    window = "" if window_days is None else f"\n          AND t.txn_date > $as_of - INTERVAL {int(window_days)} DAY"
    plan = "" if plan_filter is None else f"\n          AND {plan_filter}"
    return f"""NOT t.is_derivative AND NOT t.is_holding
          AND t.txn_code = '{code}' AND t.acq_disp = '{acq_disp}'
          AND t.price > 0 AND t.shares > 0
          AND isfinite(t.price) AND isfinite(t.shares) AND t.shares * t.price < 1e30{window}
          AND t.txn_date <= t.filed          -- a later date is a typo (2033 in a 2022 filing){plan}
          AND (t.is_officer OR t.is_director)
          AND NOT regexp_matches(coalesce(t.security_title, ''),
                                 '(?i)preferred|warrant|note|debenture|unit|right|option')
          AND NOT regexp_matches(coalesce(t.footnotes, ''),
                                 '(?i)initial public offering|\\bIPO\\b|private placement|underwritten|registered direct|public offering|subscription agreement|securities purchase agreement')
          AND (p.close_raw IS NULL OR p.price_date < t.txn_date - INTERVAL {PRICE_CHECK_DAYS} DAY
               OR (p.price_date = t.txn_date AND t.price BETWEEN 0.5 * p.close_raw AND 2 * p.close_raw)
               OR (p.price_date < t.txn_date
                   AND t.price * split_factor(t.issuer_cik, p.price_date) / split_factor(t.issuer_cik, t.txn_date)
                       BETWEEN 0.5 * p.close_raw AND 2 * p.close_raw))"""


def insider_sells(con: duckdb.DuckDBPyConnection, as_of: date, window_days: int = 90):
    """Officer and director open-market sales known by as_of; see insider_sells_sql."""
    return con.sql(insider_sells_sql(window_days), params={"as_of": as_of})


def insider_sells_sql(window_days: int = 90) -> str:
    """One row per officer or director open-market sale (code S, disposed) known by as_of
    (filed <= as_of) with a trade date in the window, under the same row rules as the buys.
    Binds $as_of. Informational (M12-A1): never feeds status or rank.

    plan: 'planned' (10b5-1 box or footnote), 'discretionary' (box unchecked, or no box
    before 2023-04-01 when none existed), 'unknown' (no box from 2023-04-01: a parse gap).
    An unchecked box can still be a grandfathered pre-2023 plan, so it is not proof.

    routine: the same owner sold this issuer's stock in the same calendar month in each of
    the 3 prior calendar years (Cohen, Malloy and Pomorski 2012, "Decoding Inside
    Information"; their routine trades carry no signal). The only way to separate
    scheduled selling before the 10b5-1 box existed.
    """
    return f"""
    WITH s AS (
        SELECT t.accn, t.line_no, t.issuer_cik, t.owner_cik, t.owner_name, t.is_officer, t.is_director,
               t.officer_title, t.txn_date, t.filed, t.shares, t.price, t.shares * t.price AS usd, t.is_10b5_1,
               CASE WHEN t.is_10b5_1 THEN 'planned'
                    WHEN t.is_10b5_1 = FALSE OR t.filed < DATE '2023-04-01' THEN 'discretionary'
                    ELSE 'unknown' END AS plan
        FROM form4_effective($as_of, p_since := $as_of - INTERVAL {int(window_days)} DAY) t
        ASOF LEFT JOIN prices p ON p.cik = t.issuer_cik AND p.price_date <= t.txn_date
        WHERE {_open_market_trade("S", "D", window_days)}
    ),
    hist AS (        -- earlier sales by the same owners of the same issuers, known by as_of,
                     -- under the same row rules (any plan status): offerings never make a routine
        SELECT DISTINCT t.issuer_cik, t.owner_cik, year(t.txn_date) AS y, month(t.txn_date) AS m
        -- Bounded to filings from Jan 1, 3 years before the window's first year: the full
        -- history is 25x slower (164 s against 7 s on the 2026-11-21 database).
        FROM form4_effective($as_of, p_since := make_date(year($as_of - INTERVAL {int(window_days)} DAY) - 3, 1, 1)
                                                 - INTERVAL 1 DAY) t
        SEMI JOIN (SELECT DISTINCT issuer_cik, owner_cik FROM s) o
             ON o.issuer_cik = t.issuer_cik AND o.owner_cik = t.owner_cik
        ASOF LEFT JOIN prices p ON p.cik = t.issuer_cik AND p.price_date <= t.txn_date
        WHERE {_open_market_trade("S", "D", None)}
    ),
    r AS (
        SELECT s.accn, s.line_no, count(DISTINCT h.y) = 3 AS routine
        FROM s LEFT JOIN hist h
          ON h.issuer_cik = s.issuer_cik AND h.owner_cik = s.owner_cik AND h.m = month(s.txn_date)
         AND h.y BETWEEN year(s.txn_date) - 3 AND year(s.txn_date) - 1
        GROUP BY s.accn, s.line_no
    )
    SELECT s.*, r.routine FROM s JOIN r USING (accn, line_no)
    """


def _usd_sum(where: str | None = None) -> str:
    """Sum of `usd` to the cent, as DOUBLE. DOUBLE addition depends on the order threads add
    rows in, so a total on a half cent rounded either way run to run; DECIMAL addition is exact.
    Each row is first rounded to 1/10,000 of a dollar. DECIMAL(38, 4) holds 1e34: the largest
    stored shares x price is 1.6e23 (2026-11-21). _open_market_trade drops a lot that is not
    finite or is 1e30 or more (review C1), so no lot reaching a sum can fail the cast."""
    return f"round(sum(usd::DECIMAL(38, 4)){f' FILTER (WHERE {where})' if where else ''}, 2)::DOUBLE"


def insider_flow_sql(window_days: int = 90) -> str:
    """Per issuer, insider selling and net flow in the window as of $as_of (M12-A1,
    informational). Sold, sellers and net flow count discretionary, non-routine sales only;
    planned, unknown-plan and routine sales are summed apart. Net flow is every conviction
    buy (not only clusters) minus those sales. n_peer_sellers: discretionary sellers who did
    not also buy. Exercises (M, shares acquired) and gifts (G) are counted as context;
    tax withholding (F) is not."""
    w = int(window_days)
    disc = "plan = 'discretionary' AND NOT routine"
    return f"""
    WITH s AS ({insider_sells_sql(w)}),
    b AS ({conviction_buys_sql(w)}),
    bs AS (
        SELECT issuer_cik, {_usd_sum()} AS usd_bought, list(DISTINCT owner_cik) AS buyer_ciks
        FROM b GROUP BY issuer_cik
    ),
    ss AS (
        SELECT issuer_cik,
               {_usd_sum(disc)} AS usd_sold,
               nullif(count(DISTINCT owner_cik) FILTER (WHERE {disc}), 0) AS n_sellers,
               {_usd_sum("plan = 'planned'")} AS usd_planned,
               {_usd_sum("plan = 'unknown'")} AS usd_unknown,
               {_usd_sum("plan = 'discretionary' AND routine")} AS usd_routine,
               list_sort(list(DISTINCT owner_name) FILTER (WHERE {disc})) AS sellers,
               list(DISTINCT owner_cik) FILTER (WHERE {disc}) AS seller_ciks,
               list_sort(list(DISTINCT accn) FILTER (WHERE {disc})) AS accns
        FROM s GROUP BY issuer_cik
    ),
    ctx AS (
        SELECT t.issuer_cik,
               nullif(count(DISTINCT t.owner_cik) FILTER (WHERE t.txn_code = 'M' AND t.acq_disp = 'A'), 0)
                   AS n_exercisers,
               nullif(count(DISTINCT t.owner_cik) FILTER (WHERE t.txn_code = 'G'), 0) AS n_gifters
        FROM form4_effective($as_of, p_since := $as_of - INTERVAL {w} DAY) t
        WHERE NOT t.is_derivative AND NOT t.is_holding AND t.txn_code IN ('M', 'G')
          AND t.txn_date > $as_of - INTERVAL {w} DAY AND t.txn_date <= t.filed
          AND (t.is_officer OR t.is_director)
        GROUP BY t.issuer_cik
    )
    SELECT issuer_cik, ss.usd_sold, ss.n_sellers, ss.usd_planned, ss.usd_unknown, ss.usd_routine,
           ss.sellers, ss.accns,
           CASE WHEN bs.usd_bought IS NOT NULL OR ss.usd_sold IS NOT NULL
                THEN round(coalesce(bs.usd_bought, 0) - coalesce(ss.usd_sold, 0), 2) END AS net_flow,
           nullif(len(list_filter(coalesce(ss.seller_ciks, []),
                                  lambda x: NOT list_contains(coalesce(bs.buyer_ciks, []), x))), 0) AS n_peer_sellers,
           ctx.n_exercisers, ctx.n_gifters
    FROM ss FULL JOIN bs USING (issuer_cik) FULL JOIN ctx USING (issuer_cik)
    """


def cluster_buys_sql(window_days: int = 30, include_unknown_10b5_1: bool = False) -> str:
    """Issuers with a cluster of conviction buys (see conviction_buys_sql) in the window:
    two or more insiders, or one purchase of $100k or more."""
    return f"""
    WITH buys AS ({conviction_buys_sql(window_days, include_unknown_10b5_1)})
    SELECT issuer_cik,
           count(DISTINCT owner_cik) AS n_insiders,
           count(DISTINCT owner_cik) FILTER (WHERE regexp_matches(coalesce(officer_title, ''), '(?i)chief|ceo|cfo|president')) AS n_c_suite,
           {_usd_sum()} AS usd_bought,
           max(usd) AS max_single_usd,
           list_sort(list(DISTINCT owner_name)) AS buyers,
           bool_or(is_10b5_1 IS NULL) AS has_unknown_plan_status,
           list_sort(list(DISTINCT accn)) AS accns
    FROM buys GROUP BY issuer_cik
    HAVING count(DISTINCT owner_cik) >= 2 OR max(usd) >= 100000
    """


# A holder with no Form 4 in this many days is presumed gone (officers and directors file at
# least once a year for their grants); their last holding is not a current stake.
STAKE_RECENT_DAYS = 730
# Same pattern as the 13F share-class check (screen.INST_CLASS_RE): a class's shares are not a
# share of the cover page's count of all shares.
SHARE_CLASS_RE = r"\bCL(ASS)?\.?\s*[A-Z]\b"
# The ways of writing plain common stock that are known to mean the same, and the par value, which names no equity (_equity_sql).
PLAIN_COMMON_RE = r"^(SHARES? OF )?COMMON( STOCK| SHARES?)?$"
PAR_VALUE_RE = r"(\b(NO|WITHOUT)\s+|\$\s*[0-9.]+\s+)?\bPAR\b(\s+VALUE\b)?(\s+(OF\s+)?\$\s*[0-9.]+)?(\s+PER\s+SHARE\b)?"
# Securities some filers report in the non-derivative table that are not shares outstanding
# (review C1; live 2026-12-05: 1,677 unit rows at 88 issuers in two years). "Restricted Stock" is
# shares and is kept.
NOT_SHARES_RE = (r"PREFERRED|RESTRICTED STOCK UNIT|\bRSUS?\b|\bUNITS?\b.*\b(PERFORMANCE|RESTRICTED)\b|"
                 r"\b(PERFORMANCE|RESTRICTED|DEFERRED|PHANTOM) (STOCK |SHARE )?UNITS?\b|\bPSUS?\b|WARRANT|OPTION|"
                 r"\bNOTES?\b|DEBENTURE|\bRIGHTS?\b")


def _owner_holdings_ctes(account: str = "ownership_form, nature_of_ownership, upper(trim(coalesce(security_title, '')))") -> str:
    """Per issuer and owner, the shares held after the owner's newest filing (CTE `owner`; the rules are
    insider_stake_sql's). `account`: the columns that tell an owner's balances apart; the last of each counts (CTE `acct`).
    Binds $as_of."""
    return f"""
    WITH f AS (
        SELECT *, least(coalesce(txn_date, filed), filed) AS held_on   -- a later trade date is a typo
        FROM form4_effective($as_of, p_since := $as_of - INTERVAL {STAKE_RECENT_DAYS} DAY)
        WHERE NOT is_derivative AND shares_owned_following IS NOT NULL
          AND isfinite(shares_owned_following) AND shares_owned_following >= 0
          AND NOT regexp_matches(upper(coalesce(security_title, '')), '{NOT_SHARES_RE}')
        -- The newest filing by period of report, not by filed date: a 4/A filed today for an
        -- old trade reports the old holding.
        QUALIFY coalesce(period_of_report, held_on) = max(coalesce(period_of_report, held_on))
                OVER (PARTITION BY issuer_cik, owner_cik)
    ),
    acct AS (
        SELECT * FROM f
        QUALIFY row_number() OVER (
            PARTITION BY issuer_cik, owner_cik, {account}
            ORDER BY held_on DESC, filed DESC, accn DESC, line_no DESC) = 1
    ),
    owner AS (
        SELECT issuer_cik, owner_cik, any_value(owner_name) AS owner_name,
               bool_or(coalesce(is_officer, FALSE)) AS officer, bool_or(coalesce(is_director, FALSE)) AS director,
               max(officer_title) AS officer_title, max(filed) AS filed,
               sum(shares_owned_following * split_factor(issuer_cik, held_on)) AS shares_today,
               bool_or(regexp_matches(upper(coalesce(security_title, '')), '{SHARE_CLASS_RE}')) AS share_class
        FROM acct GROUP BY issuer_cik, owner_cik
    )"""


def insider_stake_sql() -> str:
    """Per issuer, the officer or director holding the most non-derivative shares known at $as_of.
    Binds $as_of. Informational only (AGENTS.md, M12 signals).

    A holding is read from the owner's newest filing for the issuer (by period of report, so a
    late 4/A for an old trade is not "newest"; filings sharing that period all count), never from
    older filings: a Form 4 lists the accounts it reports, and an account closed since (a GRAT that
    paid out) never files a final zero row. Within that day, the last row per account (direct,
    or each indirect nature, per security title) is summed. Live check (2026-12-05): a last row
    per account over all history put G-III's CEO at 82% (12% on the newest filing) and doubled
    Bezos when the title's spacing changed.

    `shares_today` is on today's split basis (split_factor after the holding's date), so holders
    filed before and after a split compare. `share_class`: a title naming a class (Class A, CL B).
    Rows whose title is not shares (NOT_SHARES_RE: units, preferred, options) are left out.
    Holders with no filing in STAKE_RECENT_DAYS are left out; 10%-owners that are neither officer
    nor director are left out. Ties go to the lower owner_cik.
    """
    return f"""{_owner_holdings_ctes()}
    SELECT issuer_cik, owner_cik, owner_name, filed, shares_today, share_class,
           CASE WHEN officer THEN coalesce(nullif(trim(officer_title), ''), 'Officer') ELSE 'Director' END AS title
    FROM owner WHERE officer OR director
    QUALIFY row_number() OVER (PARTITION BY issuer_cik ORDER BY shares_today DESC, owner_cik) = 1
    """


def _words_sql(text: str) -> str:
    """`text` in capitals, with one space for each run of punctuation and spaces."""
    return f"trim(regexp_replace(upper({text}), '[^\\pL\\pN+$]+', ' ', 'g'))"


def _equity_sql(title: str) -> str:
    """Which of an issuer's equities `title` names: the whole title without its par value and punctuation. Only the titles of
    PLAIN_COMMON_RE count as one; a word not known there, whatever it is, makes another equity. '' when there is no title."""
    whole = _words_sql(f"regexp_replace(upper(coalesce({title}, '')), '{PAR_VALUE_RE}', ' ', 'g')")
    return f"regexp_replace({whole}, '{PLAIN_COMMON_RE}', 'COMMON STOCK')"


def buyer_stakes_sql(window_days: int) -> str:
    """Per issuer in $ciks and buyer: the reported purchases of the window (conviction_buys_sql) added up, sales
    not taken off, beside the shares held after the buyer's newest filing and that holding's date. `shares` and
    `held` are on today's split basis. An account is direct or indirect, its description, and the equity, however its
    title is written; its last balance counts, once (Codex C5, #148). Binds $as_of and $ciks. Informational only.

    `held` is NULL when no holding is known, when the known one is older than the last purchase, when the two are not
    provably of one equity (_equity_sql), and when two balances cannot be told to be one account or two: direct holdings
    with different descriptions, a holding listed (no trade) under the description of another row of its filing, or any
    balance not said to be direct or indirect (Codex C6).
    """
    equities = f"list(DISTINCT {_equity_sql('security_title')})"
    account = ", ".join(["ownership_form", _words_sql("nature_of_ownership"), _equity_sql("security_title")])
    total = lambda x: f"sum({x} ORDER BY {x})"          # a DOUBLE sum depends on the order of its rows
    return f"""{_owner_holdings_ctes(account)},
    b AS (
        SELECT c.issuer_cik, c.owner_cik, {total("c.usd")} AS usd, {total("c.shares * split_factor(c.issuer_cik, c.txn_date)")} AS shares,
               max(c.txn_date) AS last_bought, {equities} AS equities
        FROM ({conviction_buys_sql(window_days)}) c
        JOIN (SELECT accn, line_no, owner_cik, security_title FROM form4_transactions WHERE NOT is_holding AND NOT is_derivative) t
             USING (accn, line_no, owner_cik)
        WHERE list_contains($ciks, c.issuer_cik)
        GROUP BY c.issuer_cik, c.owner_cik
    ),
    h AS (
        SELECT issuer_cik, owner_cik, max(held_on) AS held_on, {equities} AS equities,
               {total("shares_owned_following * split_factor(issuer_cik, held_on)")} AS held,
               count(*) FILTER (WHERE ownership_form = 'D') AS direct
        FROM acct GROUP BY issuer_cik, owner_cik
    ),
    unclear AS (
        SELECT issuer_cik, owner_cik FROM f GROUP BY issuer_cik, owner_cik, accn, {account}
        HAVING (bool_or(is_holding) AND count(*) > 1) OR bool_or(ownership_form IS NULL OR ownership_form NOT IN ('D', 'I'))
    )
    SELECT b.issuer_cik AS cik, b.owner_cik, b.usd, b.shares, h.held, h.held_on
    FROM b LEFT JOIN (SELECT * FROM h ANTI JOIN unclear USING (issuer_cik, owner_cik)) h
           ON h.issuer_cik = b.issuer_cik AND h.owner_cik = b.owner_cik
          AND h.held_on >= b.last_bought AND len(h.equities) = 1 AND h.equities <> [''] AND h.equities = b.equities AND h.direct <= 1
    ORDER BY b.issuer_cik, b.usd DESC, b.owner_cik
    """


def insider_holdings(con: duckdb.DuckDBPyConnection, as_of: date):
    """Current holdings per (issuer, owner): last row per account, summed across accounts.

    Account = direct, or each distinct indirect nature (trust, LLC, spouse). Summing
    every row's shares_owned_following would count the same account once per row.
    """
    sql = """
    WITH last_per_account AS (
        SELECT issuer_cik, owner_cik, owner_name, ownership_form, nature_of_ownership,
               shares_owned_following
        FROM form4_effective($as_of)
        WHERE NOT is_derivative AND shares_owned_following IS NOT NULL
        QUALIFY row_number() OVER (
            PARTITION BY issuer_cik, owner_cik, ownership_form, nature_of_ownership
            ORDER BY coalesce(txn_date, filed) DESC, filed DESC, line_no DESC
        ) = 1
    )
    SELECT issuer_cik, owner_cik, any_value(owner_name) AS owner_name,
           sum(shares_owned_following) FILTER (WHERE ownership_form = 'D') AS direct_shares,
           sum(shares_owned_following) FILTER (WHERE ownership_form = 'I') AS indirect_shares,
           list(nature_of_ownership) FILTER (WHERE ownership_form = 'I') AS indirect_vehicles
    FROM last_per_account GROUP BY issuer_cik, owner_cik
    """
    return con.sql(sql, params={"as_of": as_of})
