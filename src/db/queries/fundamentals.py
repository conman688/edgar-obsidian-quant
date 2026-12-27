"""Valuation: market cap, EV, EV/EBIT, FCF and the share-count trend, as of a date.

Part of src.db.queries (split from one module with no change in behaviour); every query
takes $as_of and sees only filings with filed <= as_of.
"""
from __future__ import annotations

from datetime import date

import duckdb

from src.db.pit import FACTS, Policy, concepts_sql, latest_instant_sql, ttm_flow_sql
from src.issue_checks import PERIODIC_FORMS


def share_count_trend(con: duckdb.DuckDBPyConnection, as_of: date, policy: Policy = "as_last_known"):
    """1y and 3y diluted share CAGR on annual weighted-average diluted shares."""
    return con.sql(share_trend_sql(policy), params={"as_of": as_of})


def share_trend_sql(policy: Policy = "as_last_known", facts: str = FACTS) -> str:
    """SQL behind share_count_trend(); binds only $as_of.

    Split-adjusts every period to as_of basis via split_factor(cik, period_end).
    |CAGR| > 40%/yr is quarantined: almost always a missed split, a spin-off or an
    M&A share issue, not buybacks.

    One row per period_end: a year reported twice with period_start a day apart (52/53-week
    years, restatements) goes to the filing the policy picks, then the later period_start.
    Ranked as two rows, the twin was "a year ago" and row order chose which twin was "now".
    """
    way = "ASC" if policy != "as_last_known" else "DESC"
    sql = f"""
    WITH s AS (
        SELECT cik, period_end, value * split_factor(cik, period_end) / split_factor(cik, $as_of) AS shares
        FROM ({concepts_sql(policy, ('diluted_shares',), facts)}) WHERE period_kind = 'annual'
        QUALIFY row_number() OVER (PARTITION BY cik, period_end
                                   ORDER BY filed {way}, accn {way}, period_start DESC) = 1
    ),
    r AS (
        SELECT cik, period_end, shares,
               row_number() OVER (PARTITION BY cik ORDER BY period_end DESC) AS rn
        FROM s
    ),
    j AS (
        SELECT cur.cik, cur.period_end, cur.shares AS sh_now,
               y1.shares AS sh_1y, y1.period_end AS end_1y,
               y3.shares AS sh_3y, y3.period_end AS end_3y
        FROM r cur
        LEFT JOIN r y1 ON y1.cik = cur.cik AND y1.rn = 2
        LEFT JOIN r y3 ON y3.cik = cur.cik AND y3.rn = 4
        WHERE cur.rn = 1
    )
    SELECT *,
        CASE WHEN sh_1y > 0 THEN pow(sh_now / sh_1y, 365.25 / datediff('day', end_1y, period_end)) - 1 END AS cagr_1y,
        CASE WHEN sh_3y > 0 AND datediff('day', end_3y, period_end) BETWEEN 1000 AND 1200
             THEN pow(sh_now / sh_3y, 365.25 / datediff('day', end_3y, period_end)) - 1 END AS cagr_3y,
        coalesce(abs(sh_now / nullif(sh_1y, 0) - 1) > 0.40, FALSE) AS quarantine
    FROM j
    """
    return sql


# Older than this, a cover-page share count, balance sheet or TTM figure no longer
# describes the company: timely filers report every quarter, within ~90 days of it.
STALE_DAYS = 200
STALE_PRICE_DAYS = 7          # last close older than this: halted, delisted or a feed gap
MIN_PRICE = 1.0               # below $1 a quote moves a tick at a time and cannot be traded in size
# A one-day rise of 10x or more in the split-adjusted close is a broken series (bankruptcy
# shares replaced under the same ticker, an unadjusted reverse split), not a market move.
PRICE_BREAK = 10.0
DEI_SHARES = "EntityCommonStockSharesOutstanding"
# Below these a share count is a typo or a stub, not a listed company (QVCG reported 1 share).
MIN_SHARES = 1_000
MIN_MCAP = 1_000_000
# Two binary32 units in the last place (2^-22): covers a quote's rounding and a later split's multiply.
QUOTE_SNAP_REL = 2.0 ** -22

_INSTANTS = {"sh": "shares_outstanding", "cash": "cash", "sti": "st_investments", "dt": "debt_total",
             "dc": "debt_current", "dn": "debt_noncurrent", "stb": "short_term_debt",
             "gw": "goodwill", "eq": "equity", "nci": "nci",
             # Redeemable NCI: the total, else the sum of its class lines at the same date.
             "ncr": "nci_redeemable", "ncrc": "nci_redeemable_common",
             "ncrp": "nci_redeemable_preferred", "ncro": "nci_redeemable_other"}
# Debt tags that already include short-term borrowings, so those are not added again.
_DEBT_INCL_SHORT_TERM = ("DebtLongtermAndShorttermCombinedAmount", "DebtCurrent")
# Ladder tags added by shortlist fix 4 whose scope a filer may not match (UPBD: facilities only).
_DEBT_SCOPE_UNPROVED = ("DebtAndCapitalLeaseObligations", "LongTermNotesPayable", "NotesPayableCurrent")
# "Class A common stock, par value $0.01": the class a cover title names, whole: AA, A-1, 1, "A AND B". The plural
# gives "ES" and a "class" with no name gives "": neither is any class, so such a title proves nothing.
_TITLE_CLASS_RE = r"\bCLASS(?:\b\W*)?([A-Z0-9-]*(?:\s*(?:AND\b|OR\b|&|/)\s*[A-Z0-9-]{1,2}\b)*)"
# us-gaap:CommonClassAMember, x:ClassACommonStockMember: the class in a tagged member's name,
# whole (x:ClassAACommonStockMember is AA).
_MEMBER_CLASS_RE = r"Class([A-Z0-9]+?)(?:[A-Z][a-z]|$)"
_FLOWS = ("ebit", "cfo", "capex", "capsw", "capex_generic", "acquisitions_paid")
# A capex total that can already include capitalized software: software is not deducted again.
_CAPEX_INCL_SOFTWARE = "PaymentsToAcquireProductiveAssets"


def latest_periodic_sql(ciks: str) -> str:
    """Phase 1's `per` (src/issue_checks.py): per company in `ciks` (a query giving cik), the latest
    10-K or 10-Q accession known by $as_of, under pit.py's guards, with its form and filing date. A
    filing-bound M11 read (cover shares, debt zero) applies only to this accession (Codex C2/C3)."""
    return f"""
        SELECT cik, accn, form, filed FROM (
            SELECT f.cik, f.accn, min(f.form) AS form, min(f.filed) AS filed
            FROM xbrl_facts f
            SEMI JOIN ({ciks}) q ON q.cik = f.cik
            WHERE f.filed <= $as_of AND f.period_end <= $as_of AND f.period_end <= f.filed + INTERVAL 7 DAY
            GROUP BY f.cik, f.accn)
        WHERE regexp_matches(form, '{PERIODIC_FORMS}')
        QUALIFY row_number() OVER (PARTITION BY cik ORDER BY filed DESC, accn DESC) = 1"""


_PX = """
        SELECT cik, close_raw, price_date, ticker FROM prices WHERE price_date <= $as_of
        QUALIFY row_number() OVER (PARTITION BY cik ORDER BY price_date DESC) = 1
    """

_SHADOW_PX = "SELECT cik, close_raw, price_date, ticker, float_usd FROM {px}"
_FLOAT_MCAP = "WHEN px.float_usd IS NOT NULL THEN px.float_usd\n                    "


def valuation_sql(policy: Policy = "as_last_known", facts: str = FACTS, px: str | None = None,
                  series_ticker: str | None = None) -> str:
    """SQL behind valuation(); binds only $as_of, so other screens can embed it.

    series_ticker (lineage runs only, review C7): the series name of a price row, so symbols an edge's
    filing quote proves count as one in ticker_change. None leaves the SQL text unchanged.

    px (backtest only, M13 item 9): rows (cik, close_raw, price_date, ticker, float_usd) that replace
    the latest closes; a row with float_usd takes it as its market cap (src/survivorship.py). None
    leaves the SQL text exactly as the live screen's."""
    def one(concept: str) -> str:
        return f"SELECT * FROM pit WHERE concept = '{concept}'"

    parts = {k: latest_instant_sql(policy, one(c)) for k, c in _INSTANTS.items()}
    parts |= {k: ttm_flow_sql(policy, one(k)) for k in _FLOWS}
    ctes = ",\n".join(f"{k} AS ({v})" for k, v in parts.items())
    return f"""
    WITH pit AS MATERIALIZED ({concepts_sql(policy, tuple(_INSTANTS.values()) + _FLOWS, facts)}),
    {ctes},
    capsw_seen AS (SELECT cik, max(period_end) AS last_end FROM pit WHERE concept = 'capsw' GROUP BY cik),
    gen_legs AS (
        -- Each generic duration fact of the last 400 days to CFO's period, against the same period's
        -- capex and tagged acquisitions (a missing acquisition fact explains only a zero leg).
        SELECT g.cik,
               bool_or(abs(g.value) >= 1 AND g.period_end >= cfo.period_end - INTERVAL 365 DAY) AS nonzero_recent,
               -- coalesce: bool_and skips NULLs, so a leg with no matching fact must count as unexplained.
               bool_and(coalesce(abs(g.value) < 1
                                 OR abs(g.value - c.value) < 1
                                 OR abs(g.value - a.value) < 1
                                 OR abs(g.value - c.value - a.value) < 1, FALSE)) AS explained
        FROM pit g JOIN cfo USING (cik)
        LEFT JOIN pit c ON c.cik = g.cik AND c.concept = 'capex'
             AND c.period_start = g.period_start AND c.period_end = g.period_end
        LEFT JOIN pit a ON a.cik = g.cik AND a.concept = 'acquisitions_paid'
             AND a.period_start = g.period_start AND a.period_end = g.period_end
        WHERE g.concept = 'capex_generic' AND g.period_kind <> 'instant'
          AND g.period_end > cfo.period_end - INTERVAL 400 DAY AND g.period_end <= cfo.period_end
        GROUP BY g.cik
    ),
    feed AS (
        -- The feed's newest close, and the session it should have: the latest weekday on or before
        -- as_of that is not an NYSE holiday (shortlist fix 5; as_of is read after that day's close).
        SELECT (SELECT max(price_date) FROM prices WHERE price_date <= $as_of) AS feed_last,
               (SELECT max(d) FROM (SELECT CAST(unnest(generate_series(CAST($as_of AS DATE) - INTERVAL 14 DAY,
                                                                      CAST($as_of AS DATE), INTERVAL 1 DAY)) AS DATE) AS d)
                WHERE isodow(d) < 6 AND d NOT IN (SELECT day FROM market_holidays)) AS feed_expected
    ),
    px AS ({_PX if px is None else _SHADOW_PX.format(px=px)}),
    cover AS (
        -- The priced symbol's security on the newest cover read by as_of (shortlist fix 6b). No
        -- read, or a symbol the cover does not list (a not_found read lists none), is unknown:
        -- NULL, never a guess. An error read is no answer and is skipped (Codex C2).
        -- One row per issuer (Codex C1): the exact symbol decides; else every punctuation alias
        -- (BRK.B for BRK-B). One kind is that kind; two known kinds, or a symbol the cover itself
        -- lists as conflicting, are a proven 'conflict' (Codex C5); anything else is 'unknown'.
        SELECT cik,
               CASE WHEN count(DISTINCT kind) = 1 THEN any_value(kind)
                    WHEN bool_or(kind = 'conflict')
                         OR count(DISTINCT kind) FILTER (WHERE kind IN ('common', 'preferred', 'other')) >= 2
                    THEN 'conflict' ELSE 'unknown' END AS kind
        FROM (
            SELECT px.cik, c.kind, upper(c.symbol) = upper(px.ticker) AS exact
            FROM px
            JOIN (SELECT cik, accn FROM security_reads
                  WHERE filed <= $as_of AND status IN ('ok', 'incomplete', 'not_found')
                  QUALIFY row_number() OVER (PARTITION BY cik ORDER BY filed DESC, accn DESC) = 1) r USING (cik)
            JOIN security_covers c ON c.cik = r.cik AND c.accn = r.accn
                 AND regexp_replace(upper(c.symbol), '[^A-Z0-9]', '', 'g')
                   = regexp_replace(upper(px.ticker), '[^A-Z0-9]', '', 'g')
            QUALIFY exact OR NOT bool_or(exact) OVER (PARTITION BY px.cik))
        GROUP BY cik
    ),
    -- M11 2b (P2-1): cover shares per class, only from a read of the latest 10-K or 10-Q filed by
    -- as_of (Codex C3): an older read, or an error on the latest filing, proves nothing about it.
    -- A not_found read of the latest filing means no class counts. See src/ingestion/cover_shares.py.
    cper AS (
        SELECT cik, accn FROM ({latest_periodic_sql("SELECT DISTINCT cik FROM quarantine_checks WHERE family = 'm11_cover'")})
    ),
    cread AS (
        SELECT q.cik, q.accn, q.filed FROM quarantine_checks q JOIN cper USING (cik, accn)
        WHERE q.family = 'm11_cover' AND q.filed <= $as_of AND q.status IN ('ok', 'not_found')
    ),
    csym AS (
        SELECT s.cik, s.member, upper(s.symbol) AS symbol
        FROM cover_shares s JOIN cread USING (cik, accn) WHERE s.fact = 'symbol' GROUP BY ALL
    ),
    ccls AS (
        -- One row per class: its contexts must agree (n_values = 1), and every count is dated by
        -- as_of and within a week of its filing, as pit.py dates any fact (Codex C2).
        SELECT s.cik, s.member, count(DISTINCT s.shares) AS n_values, max(s.shares) AS shares,
               min(s.dei_date) AS dei_date,
               bool_and(s.dei_date <= $as_of AND s.dei_date <= r.filed + INTERVAL 7 DAY) AS dated_ok,
               own.symbols
        FROM cover_shares s JOIN cread r USING (cik, accn)
        LEFT JOIN (SELECT cik, member, list(DISTINCT symbol ORDER BY symbol) AS symbols
                   FROM csym WHERE member IS NOT NULL GROUP BY ALL) own USING (cik, member)
        WHERE s.fact = 'shares' GROUP BY s.cik, s.member, own.symbols
    ),
    cov AS (
        -- Market cap only in the ROADMAP's first case: one counted class (a class with 0 shares in
        -- every context adds nothing at any price: HRL, MSGM), its counts agreeing and dated, and the
        -- filing tagging exactly one symbol, the priced ticker, in no class context or in the counted
        -- class's own (Codex C4). The second case, every class at its own close, needs secondary
        -- tickers priced: prices keeps one ticker per CIK, so another issuer's quote never stands in
        -- (Codex C1). Until then, more than one counted class is unverified.
        SELECT c.cik, any_value(r.accn) AS cover_accn,
               min(c.dei_date) FILTER (WHERE c.shares > 0) AS cover_dei_date,
               list({{'member': c.member, 'shares': c.shares, 'symbols': c.symbols, 'dei_date': c.dei_date}}
                    ORDER BY c.member) AS cover_classes,
               CASE WHEN count(*) FILTER (WHERE c.shares > 0) = 1
                         AND bool_and(c.dated_ok)
                         AND max(c.n_values) FILTER (WHERE c.shares > 0) = 1
                         AND fs.n_syms = 1 AND fs.sym = upper(px.ticker)
                         AND (coalesce(len(fs.sym_members), 0) = 0
                              OR fs.sym_members = [any_value(c.member) FILTER (WHERE c.shares > 0)])
                    THEN 'one_class' END AS cover_method,
               sum(c.shares * split_factor(c.cik, c.dei_date) / split_factor(c.cik, px.price_date))
                   AS cover_shares_adj
        FROM ccls c JOIN cread r USING (cik) JOIN px USING (cik)
        LEFT JOIN (SELECT cik, count(DISTINCT symbol) AS n_syms, any_value(symbol) AS sym,
                          list(DISTINCT member) FILTER (WHERE member IS NOT NULL) AS sym_members
                   FROM csym GROUP BY cik) fs USING (cik)
        GROUP BY c.cik, px.ticker, px.price_date, fs.n_syms, fs.sym, fs.sym_members
    ),
    -- A cover read counts unless a DEI cover count at least as new exists (companyfacts' own).
    cov_use AS (
        SELECT cov.*, (sh.value IS NULL OR sh.tag IS DISTINCT FROM '{DEI_SHARES}'
                       OR cov.cover_dei_date >= sh.period_end) AS cover_current
        FROM cov LEFT JOIN sh USING (cik)
    ),
    lcls AS (
        -- The priced ticker's own class, from the same read as the counts: the class its symbol is
        -- tagged on, else the one class its title on that filing's cover names (ROAD: "Class A common
        -- stock"). It is a lower bound on the market cap, never the market cap: another class is worth
        -- zero or more. No single usable class, no row. Nor when that cover contradicts itself (#146,
        -- Codex C1): it calls the symbol something other than common, or tags it on one class and names
        -- another, or several, in its title. A title that names no class contradicts nothing.
        SELECT c.cik, c.shares * split_factor(c.cik, c.dei_date) / split_factor(c.cik, px.price_date) AS shares_adj
        FROM ccls c JOIN cread r USING (cik) JOIN px USING (cik)
        LEFT JOIN (SELECT cik, symbol, list(DISTINCT member) AS members FROM csym WHERE member IS NOT NULL
                   GROUP BY ALL) own ON own.cik = c.cik AND own.symbol = upper(px.ticker)
        LEFT JOIN (SELECT s.cik, s.accn, bool_and(s.kind = 'common') AS common,
                          bool_and(upper(s.symbol) = upper(px.ticker)) AS exact,
                          list_distinct(flatten(list(regexp_extract_all(upper(s.title), '{_TITLE_CLASS_RE}', 1))))
                              AS letters
                   FROM security_covers s JOIN px USING (cik)
                   WHERE regexp_replace(upper(s.symbol), '[^A-Z0-9]', '', 'g')
                       = regexp_replace(upper(px.ticker), '[^A-Z0-9]', '', 'g')
                   GROUP BY s.cik, s.accn) t ON t.cik = c.cik AND t.accn = r.accn
        WHERE c.n_values = 1 AND c.dated_ok AND c.shares > 0 AND coalesce(t.common, TRUE)
          AND CASE WHEN own.members IS NOT NULL
                   THEN own.members = [c.member] AND (coalesce(len(t.letters), 0) = 0
                        OR t.letters = [nullif(regexp_extract(c.member, '{_MEMBER_CLASS_RE}', 1), '')])
                   ELSE t.exact AND len(t.letters) = 1
                        AND ends_with(c.member, ':CommonClass' || t.letters[1] || 'Member') END
        QUALIFY count(*) OVER (PARTITION BY c.cik) = 1
    ),
    hi AS (
        -- Prices move opposite to share counts: a 10-for-1 split divides old prices by 10.
        SELECT cik, max(close_raw / split_factor(cik, price_date) * split_factor(cik, $as_of)) AS hi_52w
        FROM prices WHERE price_date BETWEEN $as_of - INTERVAL 365 DAY AND $as_of GROUP BY cik
    ),
    brk AS (
        SELECT DISTINCT cik FROM (
            SELECT cik, close_raw / split_factor(cik, price_date) AS adj,
                   lag(close_raw / split_factor(cik, price_date)) OVER (PARTITION BY cik ORDER BY price_date) AS prev
            FROM prices WHERE price_date BETWEEN $as_of - INTERVAL 365 DAY AND $as_of
        ) WHERE adj >= {PRICE_BREAK} * prev
    ),
    tkc AS (
        -- Rows priced under more than one ticker in the year may be two securities (a primary
        -- switch from debt or warrants to common, or a rename). Never one series until reviewed.
        SELECT cik FROM prices WHERE price_date BETWEEN $as_of - INTERVAL 365 DAY AND $as_of
        GROUP BY cik HAVING count(DISTINCT ticker) > 1{f" AND count(DISTINCT {series_ticker}) > 1" if series_ticker else ""}
    ),
    held AS (
        -- Source actions that could not be tied to a security (review C2): unresolved inputs.
        SELECT DISTINCT cik FROM price_actions_held WHERE ex_date BETWEEN $as_of - INTERVAL 365 DAY AND $as_of
    ),
    bs AS (
        -- Balance-sheet date: the newest period among the items EV is built from. An item
        -- last reported before it is stale (the filer stopped tagging it or moved tags).
        SELECT cik, max(period_end) AS bs_date FROM (
            SELECT cik, period_end FROM cash UNION ALL SELECT cik, period_end FROM dt
            UNION ALL SELECT cik, period_end FROM dc UNION ALL SELECT cik, period_end FROM dn
            UNION ALL SELECT cik, period_end FROM stb UNION ALL SELECT cik, period_end FROM eq
            UNION ALL SELECT cik, period_end FROM nci UNION ALL SELECT cik, period_end FROM ncr
            UNION ALL SELECT cik, period_end FROM ncrc UNION ALL SELECT cik, period_end FROM ncrp
            UNION ALL SELECT cik, period_end FROM ncro
        ) GROUP BY cik
    ),
    debt_src AS (
        SELECT ids.cik, dt.value AS t_val, dt.period_end AS t_end, dt.tag AS t_tag, dt.accn AS t_accn,
               dc.value AS c_val, dc.period_end AS c_end, dc.tag AS c_tag, dc.accn AS c_accn,
               dn.value AS n_val, dn.period_end AS n_end, dn.tag AS n_tag, dn.accn AS n_accn,
               stb.value AS s_val, stb.period_end AS s_end, stb.tag AS s_tag, stb.accn AS s_accn,
               greatest(dt.period_end, dc.period_end, dn.period_end, stb.period_end) AS d_end
        FROM (SELECT cik FROM dt UNION SELECT cik FROM dc UNION SELECT cik FROM dn UNION SELECT cik FROM stb) ids
        LEFT JOIN dt USING (cik) LEFT JOIN dc USING (cik) LEFT JOIN dn USING (cik) LEFT JOIN stb USING (cik)
    ),
    debt_lines AS (
        -- Debt is read at its newest date, d_end. Which lines are reported then:
        SELECT *,
               coalesce(t_end = d_end, FALSE) AS has_t,
               coalesce(c_end = d_end, FALSE) AS has_c,
               coalesce(n_end = d_end, FALSE) AS has_n,
               coalesce(s_end = d_end, FALSE) AS has_s,
               -- Does the total already include short-term borrowings? With current, noncurrent and
               -- borrowings all at d_end and the total within 1% of the split with or without them,
               -- the closer split decides, for every total tag (review C2; re-check 2: the same proven
               -- $101M relabelled DebtAndCapitalLeaseObligations). A tie counts as including them.
               -- Otherwise the tag decides: a "short and long term" total includes them, also with no
               -- current line (AR); WMT's equals current + noncurrent and so excludes them.
               coalesce(CASE WHEN t_end = d_end AND c_end = d_end AND n_end = d_end AND s_end = d_end
                                  AND least(abs(t_val - c_val - n_val), abs(t_val - c_val - n_val - s_val))
                                      <= 0.01 * abs(t_val)
                             THEN abs(t_val - c_val - n_val - s_val) <= abs(t_val - c_val - n_val)
                             ELSE t_tag IN {_DEBT_INCL_SHORT_TERM}
                                  AND NOT coalesce(t_end = d_end AND c_end = d_end AND n_end = d_end
                                                   AND abs(t_val - c_val - n_val) <= 0.01 * abs(t_val), FALSE) END,
                        FALSE) AS t_incl_s,
               coalesce(c_tag IN {_DEBT_INCL_SHORT_TERM}, FALSE) AS c_incl_s
        FROM debt_src
    ),
    debt_sums AS (
        -- Two alternative sources at d_end: the total, and current + noncurrent. Each gets
        -- short-term borrowings added unless its tag already includes them.
        SELECT *,
               -- Tags whose scope a filing may not match (review C1: UPBD's facilities-only
               -- DebtAndCapitalLeaseObligations). Always read as unproved: matching values are not
               -- evidence of consolidated coverage (re-check 1: UPBD's facility split matches its
               -- total and omits the notes). A partial read is a lower bound, so it blocks a pass,
               -- never a failure; filing evidence of scope (M11) is what would clear it.
               coalesce((has_t AND t_tag IN {_DEBT_SCOPE_UNPROVED}) OR (has_c AND c_tag IN {_DEBT_SCOPE_UNPROVED})
                        OR (has_n AND n_tag IN {_DEBT_SCOPE_UNPROVED}), FALSE) AS debt_scope_unproved,
               CASE WHEN has_t THEN t_val + CASE WHEN has_s AND NOT t_incl_s THEN s_val ELSE 0 END END AS by_total,
               CASE WHEN has_c OR has_n OR (has_s AND NOT has_t)
                    THEN CASE WHEN has_c THEN c_val ELSE 0 END + CASE WHEN has_n THEN n_val ELSE 0 END
                         + CASE WHEN has_s AND NOT (has_c AND c_incl_s) THEN s_val ELSE 0 END END AS by_split
        FROM debt_lines
    ),
    debt_facts AS (
        SELECT cik, d_end AS debt_period_end,
               -- The larger source is a lower bound on what is owed. Under unproved scope only the
               -- reported lines themselves are: a separate short-term line may be inside the total or
               -- not debt at all (re-check 2, NXPI: $2B CommercialPaper is programme capacity), so it
               -- is never added. NXPI reads $10.978B, not $12.978B.
               CASE WHEN debt_scope_unproved
                    THEN greatest(CASE WHEN has_t THEN t_val END,
                                  CASE WHEN has_c OR has_n THEN CASE WHEN has_c THEN c_val ELSE 0 END
                                                               + CASE WHEN has_n THEN n_val ELSE 0 END END)
                    ELSE greatest(by_total, by_split) END AS debt,
               debt_scope_unproved,
               -- The sources conflict when a complete split misses the total by over 10%,
               -- or a current line exceeds a total that should contain it.
               coalesce(has_t AND has_n AND abs(by_total - by_split) > 0.10 * greatest(abs(by_total), abs(by_split)), FALSE)
                 OR coalesce(has_t AND has_c AND c_val > 1.10 * t_val, FALSE) AS debt_sources_disagree,
               -- A positive line reported in the last 400 days but not at d_end, and not
               -- covered by a line that is, may still be owed: a missing tag is not a
               -- repayment. Older lines have been left out of a full 10-K since; lines under
               -- 5% of debt cannot move the screen. Current LTD is covered by short-term
               -- borrowings (JNJ shows it inside that line in 10-Qs).
               list_sum([
                   CASE WHEN t_end < d_end AND NOT has_n AND datediff('day', t_end, d_end) <= 400 THEN t_val END,
                   CASE WHEN c_end < d_end AND NOT has_t AND NOT has_s AND datediff('day', c_end, d_end) <= 400 THEN c_val END,
                   CASE WHEN n_end < d_end AND NOT has_t AND datediff('day', n_end, d_end) <= 400 THEN n_val END,
                   CASE WHEN s_end < d_end AND NOT ((has_t AND t_incl_s) OR (has_c AND c_incl_s))
                             AND datediff('day', s_end, d_end) <= 400 THEN s_val END
               ]) AS dropped_recent,

               array_to_string([CASE WHEN has_t THEN t_tag END, CASE WHEN has_c THEN c_tag END,
                                CASE WHEN has_n THEN n_tag END, CASE WHEN has_s THEN s_tag END], '+') AS debt_tag,
               list_distinct(list_filter([CASE WHEN has_t THEN t_accn END, CASE WHEN has_c THEN c_accn END,
                                          CASE WHEN has_n THEN n_accn END, CASE WHEN has_s THEN s_accn END],
                                         lambda a: a IS NOT NULL)) AS debt_accns
        FROM debt_sums
    ),
    -- M11 2c (P2-2): debt confirmed zero by the filing's own balance sheet. A proof is bound to its
    -- filing and column (Codex C2): only for the latest 10-K or 10-Q filed by as_of, and only for the
    -- column dated the screen's bs_date. A newer eligible filing ends it, even for the same period.
    -- It never replaces a debt reported at bs_date; it replaces a missing or stale one.
    dzp AS (
        SELECT z.cik, z.accn, z.bs_date FROM debt_zero z
        JOIN quarantine_checks q ON q.cik = z.cik AND q.accn = z.accn AND q.family = 'm11_balance_sheet'
             AND q.status = 'ok'
        JOIN ({latest_periodic_sql('SELECT cik FROM debt_zero')}) p ON p.cik = z.cik AND p.accn = z.accn
        JOIN bs ON bs.cik = z.cik AND bs.bs_date = z.bs_date
        WHERE z.filed <= $as_of
    ),
    debt AS (
        SELECT coalesce(cik, z_cik) AS cik,
               CASE WHEN zp THEN 0 ELSE debt END AS debt,
               CASE WHEN zp THEN z_bs_date ELSE debt_period_end END AS debt_period_end,
               CASE WHEN zp THEN FALSE ELSE debt_scope_unproved END AS debt_scope_unproved,
               CASE WHEN zp THEN FALSE ELSE debt_sources_disagree END AS debt_sources_disagree,
               CASE WHEN zp THEN 0 ELSE dropped_recent END AS dropped_recent,
               CASE WHEN zp THEN 'debt_zero:balance_sheet_no_debt' ELSE debt_tag END AS debt_tag,
               CASE WHEN zp THEN [z_accn] ELSE debt_accns END AS debt_accns
        FROM (SELECT f.*, z.cik AS z_cik, z.accn AS z_accn, z.bs_date AS z_bs_date,
                     -- A positive debt reported at bs_date contradicts the proof (Codex C3): it
                     -- is kept, with its dropped-line issue, even when another line is stale.
                     z.cik IS NOT NULL AND (f.debt IS NULL OR f.debt_period_end < z.bs_date
                         OR coalesce(f.dropped_recent > 0 AND f.debt <= 0, FALSE)) AS zp
              FROM debt_facts f FULL JOIN dzp z ON z.cik = f.cik)
    ),
    base AS (
        SELECT px.cik, px.price_date, px.close_raw,
               datediff('day', px.price_date, $as_of) AS price_age_days,
               feed.feed_last, feed.feed_expected,
               cover.kind AS priced_security_kind,
               brk.cik IS NOT NULL AS price_break,
               tkc.cik IS NOT NULL AS ticker_change,
               held.cik IS NOT NULL AS held_source_action,
               -- Cover shares are counted before the price date; a split in between
               -- (NVDA: May 24 count, June 10 split) must scale them to the price's basis.
               -- M11 2b: a proved cover-class count replaces an older or non-DEI count. Counted classes
               -- with no proved case give no market cap: the older or one-class count they replace is
               -- not a fallback (ROADMAP item 12, FOXA: a 2019 count of 1 share, $68).
               CASE {_FLOAT_MCAP if px is not None else ""}WHEN (cu.cover_method IS NOT NULL AND cu.cover_current)
                    THEN px.close_raw * cu.cover_shares_adj
                    WHEN cu.cover_current THEN NULL
                    ELSE px.close_raw * sh.value * split_factor(px.cik, sh.period_end)
                         / split_factor(px.cik, px.price_date) END AS mcap,
               -- The count on the price's split basis, for the share floor (review C1: dividing mcap
               -- by the price again gives 999.9999999999999 for 1,000 shares at $1,048.63).
               CASE WHEN (cu.cover_method IS NOT NULL AND cu.cover_current) THEN cu.cover_shares_adj
                    WHEN cu.cover_current THEN NULL
                    ELSE sh.value * split_factor(px.cik, sh.period_end) / split_factor(px.cik, px.price_date)
                    END AS shares_adj,
               CASE WHEN (cu.cover_method IS NOT NULL AND cu.cover_current) THEN 'cover_shares:' || cu.cover_method ELSE sh.tag END AS shares_tag,
               CASE WHEN (cu.cover_method IS NOT NULL AND cu.cover_current) THEN cu.cover_dei_date ELSE sh.period_end END AS shares_period_end,
               datediff('day', CASE WHEN (cu.cover_method IS NOT NULL AND cu.cover_current) THEN cu.cover_dei_date ELSE sh.period_end END, $as_of)
                   AS shares_age_days,
               -- Counted classes with no proved case: shown for manual review, never a market cap.
               coalesce(cu.cover_method IS NULL AND cu.cover_current, FALSE) AS cover_unverified,
               CASE WHEN cu.cover_current THEN cu.cover_classes END AS cover_classes,
               CASE WHEN cu.cover_method IS NULL AND cu.cover_current
                    THEN px.close_raw * lcls.shares_adj END AS listed_class_mcap,
               bs.bs_date,
               -- Investments only count at the cash date: an old figure may be long sold.
               cash.value + CASE WHEN sti.period_end = cash.period_end THEN sti.value ELSE 0 END AS cash_like,
               -- 20-F / 40-F filers: annual cover shares, often non-USD statements, and an
               -- ADS price against an ordinary-share count. Market cap cannot be trusted.
               regexp_matches(coalesce(sh.form, ''), '^(20|40)-F')
                   OR regexp_matches(coalesce(cash.form, ''), '^(20|40)-F') AS foreign_filer,
               cash.period_end AS cash_period_end,
               debt.debt, debt.debt_period_end, debt.debt_sources_disagree, debt.debt_scope_unproved,
               -- NCI counts only at bs_date. A nonzero line reported in the last 400 days but
               -- not then may still be there (a missing tag is not a buyout): not current,
               -- and the stale_nci issue at any size, since a little NCI can cross the
               -- EV/EBIT cutoff (review C2). Older lines have been left out of a full 10-K
               -- since (GIII, LRN last tagged NCI in 2014-2017). Untagged means none.
               -- Redeemable NCI is the total, else the sum of class lines; a current total
               -- covers every class, but one current class says nothing of another (C1).
               CASE WHEN nci.period_end = bs.bs_date THEN nci.value ELSE 0 END AS nci,
               CASE WHEN ncr.period_end = bs.bs_date THEN ncr.value
                    ELSE coalesce(list_sum([CASE WHEN ncrc.period_end = bs.bs_date THEN ncrc.value END,
                                            CASE WHEN ncrp.period_end = bs.bs_date THEN ncrp.value END,
                                            CASE WHEN ncro.period_end = bs.bs_date THEN ncro.value END]), 0)
               END AS nci_redeemable,
               list_bool_or(list_transform(
                   CASE WHEN ncr.period_end = bs.bs_date
                        THEN [{{'end': nci.period_end, 'v': nci.value}}]
                        ELSE [{{'end': nci.period_end, 'v': nci.value}}, {{'end': ncr.period_end, 'v': ncr.value}},
                              {{'end': ncrc.period_end, 'v': ncrc.value}}, {{'end': ncrp.period_end, 'v': ncrp.value}},
                              {{'end': ncro.period_end, 'v': ncro.value}}] END,
                   lambda x: coalesce(x.end < bs.bs_date AND datediff('day', x.end, bs.bs_date) <= 400
                                      AND x.v <> 0, FALSE))) AS nci_stale,
               coalesce(debt.dropped_recent > 0.05 * greatest(debt.debt, 0)
                        OR (debt.dropped_recent > 0 AND debt.debt <= 0), FALSE) AS debt_line_dropped,
               ebit.value AS ebit_ttm, ebit.basis AS ebit_basis, ebit.tag AS ebit_tag,
               ebit.period_end AS ebit_period_end, ebit.same_tag AS ebit_same_tag,
               cfo.value AS cfo_ttm, capex.value AS capex_ttm,
               cfo.period_end AS cfo_period_end, capex.period_end AS capex_period_end,
               -- Capitalized software counts only for CFO's own period, and never on top of a
               -- capex total that may already hold it (review S1, NTWK).
               CASE WHEN capsw.period_end = cfo.period_end
                         AND capex.tag IS DISTINCT FROM '{_CAPEX_INCL_SOFTWARE}' THEN capsw.value END AS capsw_ttm,
               -- Software reported in the last year (any period, review C1: a current YTD with no
               -- annual base has no TTM) but with no TTM for CFO's period is a missing leg.
               coalesce(capsw_seen.last_end >= cfo.period_end - INTERVAL 365 DAY
                        AND capsw.period_end IS DISTINCT FROM cfo.period_end
                        AND capex.tag IS DISTINCT FROM '{_CAPEX_INCL_SOFTWARE}', FALSE) AS capsw_stale,
               -- A software bridge mixing ladder tags is untrusted: it may not decide FCF (review C2).
               coalesce(capsw.period_end = cfo.period_end AND NOT capsw.same_tag
                        AND capex.tag IS DISTINCT FROM '{_CAPEX_INCL_SOFTWARE}', FALSE) AS capsw_mixed,
               cfo.same_tag AND capex.same_tag
                   AND (capsw.same_tag OR capsw.period_end IS DISTINCT FROM cfo.period_end
                        OR capex.tag IS NOT DISTINCT FROM '{_CAPEX_INCL_SOFTWARE}') AS fcf_same_tag,
               -- Generic investing purchases are never capex; their scope is unknown unless explained
               -- (review C3 and re-check 1). With a TTM for CFO's period, a zero TTM is no unknown spend
               -- (FLOC). Without one (NTWK's FY fallback; a current-only YTD), any nonzero leg in the
               -- last year counts. Either way every recent leg must equal the same period's capex,
               -- tagged acquisitions, or their sum; equal TTM totals alone prove nothing.
               coalesce(CASE WHEN capex_generic.period_end = cfo.period_end THEN abs(capex_generic.value) >= 1
                             ELSE gen_legs.nonzero_recent END
                        AND NOT gen_legs.explained, FALSE) AS capex_scope_unclear,
               CASE WHEN gw.period_end = eq.period_end THEN gw.value / nullif(eq.value, 0) END AS goodwill_to_equity,
               hi.hi_52w,
               1 - px.close_raw / nullif(hi.hi_52w, 0) AS drawdown_52w,
               list_filter([
                   CASE WHEN (cu.cover_method IS NOT NULL AND cu.cover_current)
                        THEN {{'item': 'shares', 'tag': 'cover_shares:' || cu.cover_method,
                               'period_end': cu.cover_dei_date, 'accns': [cu.cover_accn]}}
                        WHEN cu.cover_current THEN NULL
                        ELSE {{'item': 'shares', 'tag': sh.tag, 'period_end': sh.period_end, 'accns': [sh.accn]}} END,
                   {{'item': 'cash', 'tag': cash.tag, 'period_end': cash.period_end, 'accns': [cash.accn]}},
                   {{'item': 'st_investments', 'tag': sti.tag, 'period_end': sti.period_end,
                     'accns': CASE WHEN sti.period_end = cash.period_end THEN [sti.accn] END}},
                   {{'item': 'debt', 'tag': debt.debt_tag, 'period_end': debt.debt_period_end, 'accns': debt.debt_accns}},
                   {{'item': 'nci', 'tag': nci.tag, 'period_end': nci.period_end,
                     'accns': CASE WHEN nci.period_end = bs.bs_date THEN [nci.accn] END}},
                   {{'item': 'nci_redeemable',
                     'tag': CASE WHEN ncr.period_end = bs.bs_date THEN ncr.tag
                                 ELSE array_to_string([CASE WHEN ncrc.period_end = bs.bs_date THEN ncrc.tag END,
                                                       CASE WHEN ncrp.period_end = bs.bs_date THEN ncrp.tag END,
                                                       CASE WHEN ncro.period_end = bs.bs_date THEN ncro.tag END], '+') END,
                     'period_end': bs.bs_date,
                     'accns': CASE WHEN ncr.period_end = bs.bs_date THEN [ncr.accn]
                                   ELSE list_sort(list_distinct(list_filter(
                                       [CASE WHEN ncrc.period_end = bs.bs_date THEN ncrc.accn END,
                                        CASE WHEN ncrp.period_end = bs.bs_date THEN ncrp.accn END,
                                        CASE WHEN ncro.period_end = bs.bs_date THEN ncro.accn END],
                                       lambda a: a IS NOT NULL))) END}},
                   {{'item': 'ebit', 'tag': ebit.tag, 'period_end': ebit.period_end, 'accns': ebit.accns}},
                   {{'item': 'cfo', 'tag': cfo.tag, 'period_end': cfo.period_end, 'accns': cfo.accns}},
                   {{'item': 'capex', 'tag': capex.tag, 'period_end': capex.period_end, 'accns': capex.accns}},
                   {{'item': 'capitalized_software', 'tag': capsw.tag, 'period_end': capsw.period_end,
                     'accns': CASE WHEN capsw.period_end = cfo.period_end
                                        AND capex.tag IS DISTINCT FROM '{_CAPEX_INCL_SOFTWARE}' THEN capsw.accns END}}
               ], lambda s: s.accns[1] IS NOT NULL) AS sources
        FROM px
        LEFT JOIN sh USING (cik) LEFT JOIN bs USING (cik)
        LEFT JOIN cash USING (cik) LEFT JOIN sti USING (cik) LEFT JOIN debt USING (cik)
        LEFT JOIN gw USING (cik) LEFT JOIN eq USING (cik)
        LEFT JOIN nci USING (cik) LEFT JOIN ncr USING (cik)
        LEFT JOIN ncrc USING (cik) LEFT JOIN ncrp USING (cik) LEFT JOIN ncro USING (cik)
        LEFT JOIN ebit USING (cik) LEFT JOIN cfo USING (cik) LEFT JOIN capex USING (cik)
        LEFT JOIN capsw USING (cik) LEFT JOIN capex_generic USING (cik) LEFT JOIN acquisitions_paid USING (cik)
        LEFT JOIN capsw_seen USING (cik) LEFT JOIN gen_legs USING (cik)
        LEFT JOIN hi USING (cik) LEFT JOIN brk USING (cik) LEFT JOIN tkc USING (cik) LEFT JOIN held USING (cik)
        CROSS JOIN feed
        LEFT JOIN cover ON cover.cik = px.cik
        LEFT JOIN cov_use cu ON cu.cik = px.cik
        LEFT JOIN lcls ON lcls.cik = px.cik
    )
    SELECT * EXCLUDE (nci_stale),
        -- An older capex or software leg is never used as current (review S2, LPG): FCF unknown.
        CASE WHEN capex_period_end = cfo_period_end AND NOT capsw_stale AND NOT capsw_mixed
             THEN cfo_ttm - capex_ttm - coalesce(capsw_ttm, 0) END AS fcf_ttm,
        mcap + debt - cash_like + nci + nci_redeemable AS ev,
        CASE WHEN ebit_ttm > 0 THEN (mcap + debt - cash_like + nci + nci_redeemable) / ebit_ttm END AS ev_ebit,
        (cash_like - debt) / nullif(mcap, 0) AS net_cash_to_mcap,
        shares_age_days > {STALE_DAYS} AS stale_shares,
        -- Multi-class filers tag cover shares per class, which companyfacts drops; what is
        -- left is a balance-sheet count of one class, or nothing (META, BRK, V).
        shares_tag IS DISTINCT FROM '{DEI_SHARES}' AS multi_class_risk,
        list_filter([
            CASE WHEN mcap IS NULL THEN 'missing_shares'
                 WHEN shares_age_days > {STALE_DAYS} THEN 'stale_shares' END,
            -- Sanity (shortlist review S1-S3): a typo count (QVCG: 1 share) or a balance-sheet count
            -- of one class (MIR) makes a company look cheap; only a cover count prices all classes.
            CASE WHEN round(mcap, 2) < {MIN_MCAP} OR round(shares_adj, 6) < {MIN_SHARES} THEN 'implausible_shares' END,
            CASE WHEN mcap IS NOT NULL AND shares_tag IS DISTINCT FROM '{DEI_SHARES}'
                      AND NOT starts_with(coalesce(shares_tag, ''), 'cover_shares:') THEN 'one_class_shares' END,
            CASE WHEN cover_unverified THEN 'multi_class_unverified' END,
            -- EV at or below zero passes "EV/EBIT < 6" trivially; the 26 with positive EBIT on 11-13 were all data errors.
            -- The same EV as the ev column, so NCI counts (equity and redeemable, at bs_date).
            -- At cent precision on the printed quote (review C2, re-checks 1-2). Yahoo quotes arrive as
            -- binary32 (SNAP's $5.26 is 5.260000228881836), and to_raw may multiply them by a later
            -- split (x3: 15.780000686645508). The share count multiplies that error ($0.2289, $0.6866
            -- on an exact zero). A close within {QUOTE_SNAP_REL} of a 4-decimal value is read as that
            -- value; any other close (a real sub-cent quote included) is used as stored.
            CASE WHEN round(CASE WHEN abs(close_raw - round(close_raw, 4)) <= {QUOTE_SNAP_REL} * abs(close_raw)
                                 THEN round(close_raw, 4) ELSE close_raw END * shares_adj + debt - cash_like + nci + nci_redeemable, 2) <= 0
                 THEN 'nonpositive_ev' END,
            -- No close for the expected session (shortlist fix 5, Codex): one issuer's gap while the
            -- feed is current, as well as the old 7-day case.
            CASE WHEN price_age_days > {STALE_PRICE_DAYS} OR price_date < feed_expected THEN 'stale_price' END,
            -- The feed itself stopped (no priced company has a recent close), not one quiet stock
            -- (shortlist fix 5, review S6).
            CASE WHEN feed_last < feed_expected THEN 'price_feed_stale' END,
            -- The priced symbol is preferred, notes or warrants on its own cover page: not the common
            -- equity a market cap and EV need (shortlist fix 6b; CHS priced on CHSCP).
            CASE WHEN priced_security_kind IN ('preferred', 'other') THEN 'priced_security_not_common' END,
            -- The cover lists the priced symbol as two kinds of security: the quote is not proved
            -- to be the common (Codex C5).
            CASE WHEN priced_security_kind = 'conflict' THEN 'priced_security_conflict' END,
            CASE WHEN close_raw < {MIN_PRICE} THEN 'penny_price' END,
            CASE WHEN price_break THEN 'price_break' END,
            CASE WHEN ticker_change THEN 'ticker_change' END,
            CASE WHEN held_source_action THEN 'held_source_action' END,
            CASE WHEN foreign_filer THEN 'foreign_filer' END,
            CASE WHEN cash_like IS NULL THEN 'missing_cash' WHEN cash_period_end < bs_date THEN 'stale_cash' END,
            CASE WHEN debt IS NULL THEN 'missing_debt'
                 WHEN debt_period_end < bs_date OR debt_line_dropped THEN 'stale_debt' END,
            CASE WHEN debt_sources_disagree THEN 'debt_sources_disagree' END,
            CASE WHEN nci_stale THEN 'stale_nci' END,
            CASE WHEN debt_scope_unproved THEN 'debt_scope_unproved' END,
            CASE WHEN datediff('day', bs_date, $as_of) > {STALE_DAYS} THEN 'stale_balance_sheet' END,
            CASE WHEN ebit_ttm IS NULL THEN 'missing_ebit' WHEN NOT ebit_same_tag THEN 'mixed_ebit_tags' END,
            CASE WHEN cfo_ttm IS NULL OR capex_ttm IS NULL THEN 'missing_fcf'
                 WHEN cfo_period_end <> capex_period_end OR capsw_stale THEN 'fcf_period_mismatch'
                 WHEN NOT fcf_same_tag THEN 'mixed_fcf_tags' END,
            CASE WHEN capex_scope_unclear THEN 'capex_scope_unclear' END,
            CASE WHEN datediff('day', least(ebit_period_end, cfo_period_end), $as_of) > {STALE_DAYS}
                 THEN 'stale_financials' END
        ], lambda x: x IS NOT NULL) AS issues
    FROM base
    """


def valuation(con: duckdb.DuckDBPyConnection, as_of: date, policy: Policy = "as_last_known"):
    """Market cap, EV, EV/EBIT, net cash / mcap, FCF, goodwill/equity, as of a date.

    EV = market cap + debt - cash and short-term investments + noncontrolling interest
    (equity and redeemable, at the balance-sheet date). Net cash / mcap leaves NCI out.

    One row per priced company. Missing inputs stay NULL and are named in `issues`
    (missing_debt, stale_cash, ...), so a filer that simply didn't tag debt cannot pass
    as debt-free and a stale number cannot pass as current. `sources` lists the tag,
    period and accession numbers behind each input. All concepts come from one scan.
    """
    return con.sql(valuation_sql(policy), params={"as_of": as_of})
