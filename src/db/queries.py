"""As-of screeners. Every query takes $as_of and sees only filings with filed <= as_of.

Market cap = raw close on as_of x cover-page shares outstanding from the latest
filing on or before as_of, with the shares scaled for any split between the cover
date and the price date. Historical share-count trends are split-adjusted to as_of.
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


def valuation_sql(policy: Policy = "as_last_known", facts: str = FACTS) -> str:
    """SQL behind valuation(); binds only $as_of, so other screens can embed it."""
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
    px AS (
        SELECT cik, close_raw, price_date, ticker FROM prices WHERE price_date <= $as_of
        QUALIFY row_number() OVER (PARTITION BY cik ORDER BY price_date DESC) = 1
    ),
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
        GROUP BY cik HAVING count(DISTINCT ticker) > 1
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
               -- M11 2b: a proved cover-class count replaces an older or non-DEI count.
               CASE WHEN (cu.cover_method IS NOT NULL AND cu.cover_current)
                    THEN px.close_raw * cu.cover_shares_adj
                    ELSE px.close_raw * sh.value * split_factor(px.cik, sh.period_end)
                         / split_factor(px.cik, px.price_date) END AS mcap,
               -- The count on the price's split basis, for the share floor (review C1: dividing mcap
               -- by the price again gives 999.9999999999999 for 1,000 shares at $1,048.63).
               CASE WHEN (cu.cover_method IS NOT NULL AND cu.cover_current) THEN cu.cover_shares_adj
                    ELSE sh.value * split_factor(px.cik, sh.period_end) / split_factor(px.cik, px.price_date)
                    END AS shares_adj,
               CASE WHEN (cu.cover_method IS NOT NULL AND cu.cover_current) THEN 'cover_shares:' || cu.cover_method ELSE sh.tag END AS shares_tag,
               CASE WHEN (cu.cover_method IS NOT NULL AND cu.cover_current) THEN cu.cover_dei_date ELSE sh.period_end END AS shares_period_end,
               datediff('day', CASE WHEN (cu.cover_method IS NOT NULL AND cu.cover_current) THEN cu.cover_dei_date ELSE sh.period_end END, $as_of)
                   AS shares_age_days,
               -- Counted classes with no proved case: shown for manual review, never a market cap.
               coalesce(cu.cover_method IS NULL AND cu.cover_current, FALSE) AS cover_unverified,
               CASE WHEN cu.cover_current THEN cu.cover_classes END AS cover_classes,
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
    the footnotes, at a price within 0.5-2x that day's close when one is stored
    (catches totals typed into the price field).
    """
    # Before 2023-04-01 no checkbox existed: NULL means "no plan footnote", accept it.
    # After that date the box is mandatory, so NULL means a parse gap: reject by default.
    plan_filter = ("t.is_10b5_1 IS DISTINCT FROM TRUE" if include_unknown_10b5_1 else
                   "(t.is_10b5_1 = FALSE OR (t.is_10b5_1 IS NULL AND t.filed < DATE '2023-04-01'))")
    return f"""
        SELECT t.accn, t.line_no, t.issuer_cik, t.owner_cik, t.owner_name, t.is_officer, t.is_director,
               t.officer_title, t.txn_date, t.filed, t.shares, t.price, t.shares * t.price AS usd, t.is_10b5_1
        FROM form4_effective($as_of, p_since := $as_of - INTERVAL {int(window_days)} DAY) t
        LEFT JOIN prices p ON p.cik = t.issuer_cik AND p.price_date = t.txn_date
        WHERE {_open_market_trade("P", "A", window_days, plan_filter)}
    """


def _open_market_trade(code: str, acq_disp: str, window_days: int | None, plan_filter: str | None = None) -> str:
    """WHERE clause shared by buys and sells over form4_effective t LEFT JOIN prices p: an
    officer's or director's common-stock trade with this code, dated in the window (None:
    any date) and not after its filing, priced within 0.5-2x that day's close when one is
    stored, with no offering named in the footnotes, and a finite amount below 1e30 (a parsed
    price of inf on a date with no close crashed the exact sums; review FIX-screen-determinism C1).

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
          AND (p.close_raw IS NULL OR t.price BETWEEN 0.5 * p.close_raw AND 2 * p.close_raw)"""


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
        LEFT JOIN prices p ON p.cik = t.issuer_cik AND p.price_date = t.txn_date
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
        LEFT JOIN prices p ON p.cik = t.issuer_cik AND p.price_date = t.txn_date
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


# M12-A2: 8-K items read as red flags, with how far back each counts. 5.02 covers departures,
# elections and appointments alike (Codex, Form 8-K check 2026-11-25), so its label is neutral
# and its window short. Order here is the order of `signals`.
EVENT_ITEMS: dict[str, tuple[str, str, int]] = {
    "4.02": ("8k_non_reliance", "non-reliance on prior financial statements", 365),
    "4.01": ("8k_auditor_change", "change in certifying accountant", 365),
    "2.06": ("8k_impairment", "material impairment", 365),
    "3.01": ("8k_listing_notice", "delisting or listing-rule notice, or transfer", 365),
    "5.02": ("8k_officer_change", "director or officer change", 90),
}
RESULTS_ITEM = "2.02"


def events_8k_sql() -> str:
    """One row per (8-K, red-flag item) known by as_of (filed <= as_of: the SEC filing date,
    never the acceptance time) inside that item's window. Binds $as_of. Items are SEC's
    comma-separated string, matched as whole tokens; the legacy integers used before
    2004-08-23 never match. Informational (M12-A2): never feeds status or rank."""
    cases = "\n".join(f"WHEN '{k}' THEN {w}" for k, (_, _, w) in EVENT_ITEMS.items())
    return f"""
    WITH t AS (
        SELECT e.accn, e.cik, e.form, e.filed, trim(unnest(string_split(e.items, ','))) AS item
        FROM filings_8k e
        WHERE e.filed <= $as_of AND e.filed > $as_of - INTERVAL {max(w for *_, w in EVENT_ITEMS.values())} DAY
    )
    SELECT accn, cik, form, filed, item FROM t
    WHERE filed > $as_of - (CASE item {cases} END) * INTERVAL 1 DAY
    """


def last_results_8k_sql() -> str:
    """Per company, the newest 8-K carrying Item 2.02 (results) filed by as_of. Binds $as_of."""
    return f"""
    SELECT cik, max(filed) AS last_results_8k FROM filings_8k
    WHERE filed <= $as_of AND list_contains(list_transform(string_split(items, ','), lambda x: trim(x)), '{RESULTS_ITEM}')
    GROUP BY cik
    """


# M12-B9: NT 10-K / NT 10-Q late-filing notices.
LATE_FILING_DAYS = 90                   # signal window
NT_HISTORY_DAYS = 730                   # the count shown beside it
NT_NOTICE_FORMS = ("NT 10-K", "NT 10-Q")   # amendments of a notice are not new notices


def late_filings_sql() -> str:
    """Per company, NT 10-K / NT 10-Q notices known by as_of (filed <= as_of, the SEC filing date).
    nt_count_2y counts those in the NT_HISTORY_DAYS to the day the loaded snapshots are complete
    through (late_filings_coverage_sql), never past it: an old snapshot cannot vouch for later
    days (review C1). The newest loaded notice and its form are shown whatever its date (on a
    tie, the later form name, so the pick is fixed). Binds $as_of. Informational (M12-B9). The
    notice's report date is not used: SEC's metadata can name the wrong period (ROADMAP item 9)."""
    forms = ", ".join(f"'{f}'" for f in NT_NOTICE_FORMS)
    return f"""
    WITH k AS ({late_filings_coverage_sql()})
    SELECT cik,
           count(*) FILTER (WHERE filed <= k.nt_known_through
                              AND filed > k.nt_known_through - INTERVAL {NT_HISTORY_DAYS} DAY) AS nt_count_2y,
           max(filed) AS nt_last_filed, arg_max(form, CAST(filed AS VARCHAR) || form) AS nt_last_form
    FROM filings_nt CROSS JOIN k
    WHERE form IN ({forms}) AND filed <= $as_of
      AND filed > least(k.nt_known_through, CAST($as_of AS DATE)) - INTERVAL {NT_HISTORY_DAYS} DAY
    GROUP BY cik
    """


def late_filings_coverage_sql() -> str:
    """One row: whether a dated NT snapshot is loaded (one with provenance; review C2), and the
    last day the notices are complete through at as_of: the newest loaded snapshot's complete_through, or as_of if earlier. A weekday screen
    after the Saturday snapshot is complete only through the day before that snapshot's newest
    filing (review C1)."""
    # least() skips NULLs in DuckDB: with no dated snapshot it would return as_of.
    return """SELECT max(complete_through) IS NOT NULL AS has_nt,
                     CASE WHEN max(complete_through) IS NOT NULL
                          THEN least(CAST($as_of AS DATE), max(complete_through)) END AS nt_known_through
              FROM filings_nt_snapshots"""


OFFERING_DAYS = 90                      # M13 item 2: signal and count window


def offering_coverage_sql() -> str:
    """Per company, the last day its offering filings are complete through at as_of: the newest
    dated snapshot (filings_nt_snapshots, the NT stage's dating of the same bytes) whose offering
    stage loaded and read that company's file, or as_of if earlier. A company no such snapshot
    read has no row, so its counts stay unknown (review C1)."""
    from src.ingestion.events_8k import OFFERING_STAGE, SCHEMA_VERSION, key
    k = key("x" * 64)[:-16]                 # 'submissions@'
    return f"""SELECT r.cik, least(CAST($as_of AS DATE), max(s.complete_through)) AS offering_known_through
              FROM filings_offering_read r JOIN filings_nt_snapshots s USING (sha256)
              WHERE EXISTS (SELECT 1 FROM ledger l WHERE l.accn = '{k}' || left(s.sha256, 16)
                            AND l.stage = '{OFFERING_STAGE}' AND l.schema_version = {SCHEMA_VERSION}
                            AND l.model = '' AND l.status = 'done')
              GROUP BY r.cik"""


def offering_sql() -> str:
    """Per company, S-3 and 424B filings known by as_of (filed <= as_of, the SEC filing date)
    (M13 item 2). Counts run over the OFFERING_DAYS to the day the snapshots that read the company
    are complete through, never past it; the newest loaded filing and its form are shown whatever its date. Binds $as_of.
    Informational: forms only, so neither the security offered nor who sells is known."""
    from src.ingestion.events_8k import PROSPECTUS_FORMS, SHELF_FORMS
    shelf = ", ".join(f"'{f}'" for f in SHELF_FORMS)
    pro = ", ".join(f"'{f}'" for f in PROSPECTUS_FORMS)
    return f"""
    WITH k AS ({offering_coverage_sql()})
    SELECT o.cik,
           count(*) FILTER (WHERE form IN ({shelf}) AND filed <= k.offering_known_through
                              AND filed > k.offering_known_through - INTERVAL {OFFERING_DAYS} DAY) AS shelf_n,
           count(*) FILTER (WHERE form IN ({pro}) AND filed <= k.offering_known_through
                              AND filed > k.offering_known_through - INTERVAL {OFFERING_DAYS} DAY) AS prospectus_n,
           max(filed) FILTER (WHERE form IN ({shelf})) AS shelf_last_filed,
           max(filed) FILTER (WHERE form IN ({pro})) AS prospectus_last_filed,
           max(filed) AS offering_last_filed, arg_max(form, CAST(filed AS VARCHAR) || form) AS offering_last_form
    FROM filings_offering o LEFT JOIN k ON k.cik = o.cik
    WHERE filed <= $as_of
    GROUP BY o.cik
    """


# M12-A3: short interest as a share of shares outstanding that counts as high, and how old the
# newest cycle may be (3 cycles) before a company is treated as having none.
HIGH_SHORT_INTEREST = 0.10
# Screen issues that make the cover-page share count unusable as a denominator.
UNTRUSTED_SHARE_ISSUES = ("stale_shares", "share_jump", "foreign_filer")
SHORT_INTEREST_MAX_AGE_DAYS = 45


def short_interest_sql() -> str:
    """Per company, the newest FINRA cycle known by as_of (known_at <= as_of, never the
    settlement date), matched on the company's current ticker. Binds $as_of."""
    return f"""
    SELECT ps.cik, s.settlement_date, s.known_at, s.short_shares, s.days_to_cover
    FROM short_interest s JOIN price_status ps ON ps.ticker = s.symbol
    WHERE s.known_at <= $as_of AND s.settlement_date > $as_of - INTERVAL {SHORT_INTEREST_MAX_AGE_DAYS} DAY
    QUALIFY row_number() OVER (PARTITION BY ps.cik ORDER BY s.settlement_date DESC) = 1
    """


# M12-B6: 13F institutional holdings. A quarter is read once its filing deadline has passed.

# A CUSIP's validity under its symbol ends this long after its last fails-to-deliver sighting
# when the next CUSIP under that symbol was first seen much later (a reused ticker).
CUSIP_SLACK_DAYS = 92


def cusip_periods_sql() -> str:
    """When each CUSIP stands for a company: its fails-to-deliver symbol is the company's current
    ticker (price_status; a ticker two companies hold maps to neither). A CUSIP seen under another
    symbol more than CUSIP_SLACK_DAYS after its last sighting under this one only borrowed the
    ticker (live: the Roundhill Metaverse ETF traded as META 2021-07..2022-01, then METV to
    2026-10) and never stands for the company. Days under a temporary symbol at a CUSIP change
    do not count (live: HON's old CUSIP under HONZZZZ for 15 days, LRCX's under LRCXXXXX).
    The others take turns in order of their first sighting under any symbol (live: Meta's
    30303M102 traded as FB until 2022-06): each is valid from that sighting (the first one from
    the start, so it covers years before its first fail) until the next one's, or until
    CUSIP_SLACK_DAYS after its own last sighting if that is earlier. A same-ticker CUSIP change
    (reverse split, reorganisation) keeps the company's history; an old issuer's CUSIP under a
    reused ticker stays with the years it traded. Callers also require the quarter to fall in
    the company's own price history."""
    return f"""
    WITH c AS (SELECT cusip, min(first_seen) AS first_any, max(last_seen) AS last_any FROM cusip_symbols GROUP BY cusip),
         own AS (SELECT s.symbol, s.cusip, c.first_any, s.last_seen
                 FROM cusip_symbols s JOIN c USING (cusip)
                 WHERE NOT EXISTS (SELECT 1 FROM cusip_symbols o WHERE o.cusip = s.cusip AND o.symbol <> s.symbol
                                   AND o.last_seen > s.last_seen + INTERVAL {CUSIP_SLACK_DAYS} DAY)),
         e AS (SELECT symbol, cusip, first_any, lag(last_seen) OVER w AS prev_last, row_number() OVER w AS k
               FROM own WINDOW w AS (PARTITION BY symbol ORDER BY first_any, cusip)),
         v AS (SELECT symbol, cusip, k,
                      CASE WHEN k = 1 THEN DATE '0001-01-01'
                           ELSE least(first_any, CAST(prev_last + INTERVAL {CUSIP_SLACK_DAYS} DAY AS DATE)) END AS valid_from
               FROM e),
         iv AS (SELECT *, coalesce(lead(valid_from) OVER (PARTITION BY symbol ORDER BY k), DATE '9999-12-31') AS valid_to
                FROM v),
         t AS (SELECT ticker, min(cik) AS cik, min(first_date) AS price_from, max(last_date) AS price_to
               FROM price_status GROUP BY ticker HAVING count(*) = 1)
    SELECT t.cik, iv.cusip, iv.valid_from, iv.valid_to, t.price_from, t.price_to
    FROM iv JOIN t ON t.ticker = iv.symbol
    """


def institutional_sql() -> str:
    """Per mapped company, the newest 13F quarter with on-time reports whose deadline is <= as_of
    (never the quarter end). Shares are read under the CUSIP valid at that quarter's end. A
    manager holds the company in a quarter if it reports any CUSIP valid for the company during
    that quarter (live HON 2026-06-30: the new CUSIP came on 2026-06-16 and some managers still
    reported the old one). A company no manager reported has 0 holders. New and exited count
    managers with a report in both this quarter and the one before, so a CUSIP change is not a
    change of holders; NULL when the quarter before has no on-time reports. Binds $as_of."""
    return f"""
    WITH p AS (SELECT * FROM form13f_periods WHERE deadline <= $as_of AND filers > 0 ORDER BY period DESC LIMIT 1),
         pp AS (SELECT f.period FROM form13f_periods f CROSS JOIN p
                WHERE f.period = last_day(p.period - INTERVAL 3 MONTH) AND f.filers > 0),
         cp AS ({cusip_periods_sql()}),
         m AS (SELECT c.cik, c.cusip FROM cp c CROSS JOIN p
               WHERE c.valid_from <= p.period AND p.period < c.valid_to AND c.price_from <= p.period
                 AND p.period <= c.price_to + INTERVAL {CUSIP_SLACK_DAYS} DAY),
         -- every CUSIP valid for the company at some time in quarter q (ending q.period)
         cq AS (SELECT c.cik, c.cusip, p.period FROM cp c CROSS JOIN p
                WHERE c.cik IN (SELECT cik FROM m) AND c.valid_from <= p.period
                  AND c.valid_to > last_day(p.period - INTERVAL 3 MONTH)
                UNION ALL
                SELECT c.cik, c.cusip, pp.period FROM cp c CROSS JOIN pp
                WHERE c.cik IN (SELECT cik FROM m) AND c.valid_from <= pp.period
                  AND c.valid_to > last_day(pp.period - INTERVAL 3 MONTH)),
         h AS (SELECT DISTINCT cq.cik, cq.period, f.filer_cik FROM cq
               JOIN form13f_positions f ON f.cusip = cq.cusip AND f.period = cq.period),
         both_ AS (SELECT f.filer_cik FROM form13f_positions f JOIN p USING (period)
                   INTERSECT SELECT f.filer_cik FROM form13f_positions f JOIN pp USING (period)),
         cur AS (SELECT h.cik, h.filer_cik FROM h JOIN p USING (period)),
         chg AS (SELECT coalesce(c.cik, o.cik) AS cik, count(*) FILTER (WHERE o.filer_cik IS NULL) AS new_,
                        count(*) FILTER (WHERE c.filer_cik IS NULL) AS gone
                 FROM (SELECT * FROM cur WHERE filer_cik IN (SELECT filer_cik FROM both_)) c
                 FULL JOIN (SELECT h.cik, h.filer_cik FROM h JOIN pp USING (period)
                            WHERE h.filer_cik IN (SELECT filer_cik FROM both_)) o
                   ON o.cik = c.cik AND o.filer_cik = c.filer_cik
                 GROUP BY 1),
         n AS (SELECT cik, count(*) AS holders FROM cur GROUP BY cik)
    SELECT m.cik, p.period AS inst_period, p.deadline AS inst_known_at, q.title AS inst_title,
           coalesce(n.holders, 0) AS inst_holders, coalesce(q.shares, 0) AS inst_shares,
           CASE WHEN EXISTS (SELECT 1 FROM pp) THEN coalesce(chg.new_, 0) END AS inst_holders_new,
           CASE WHEN EXISTS (SELECT 1 FROM pp) THEN coalesce(chg.gone, 0) END AS inst_holders_exited
    FROM m CROSS JOIN p LEFT JOIN form13f_quarters q ON q.period = p.period AND q.cusip = m.cusip
    LEFT JOIN chg ON chg.cik = m.cik LEFT JOIN n ON n.cik = m.cik
    """


STAKE_MIN_PCT = 5.0
NEW_13D_DAYS = 90
STAKE_MAX_AGE_DAYS = 3 * 365
XML_13G_FROM = date(2024, 12, 18)       # structured 13D/13G required; legacy 13G is not loaded


def index_known_sql(prefix: str, lookback_days: int = 0, end_lag_days: int = 0, missing_in_window: bool = False) -> str:
    """A boolean SQL expression: whether a form.idx source (form_index: sched13, form144; form4 also
    from its quarterly data sets, which cover their whole quarter) is complete for the dates from
    end - lookback_days to end, where end is $as_of - end_lag_days (review C1, C3 of M12-B7; B8).
    Every quarter those dates touch must be indexed, with no EDGAR business day (a weekday not in
    edgar_holidays) left between its read_on and the last date it covers: end for its own quarter,
    the quarter's end for an earlier one. read_on: the index lists the filings before that day
    (for form4, the day after the newest line the bytes hold, shortlist fix 5 C1). And as_of itself (not end: a filing the index already lists is
    known, even on as_of) must be before the oldest indexed filing naming a priced company that is
    not loaded yet (a failed fetch, --limit or a stopped run); with
    missing_in_window, only such filings dated inside the window count, so one old failure does
    not leave every later window unknown (shortlist fix 5).
    Outside, a count of 0 would pass a missing input as a good value."""
    assert prefix in ("sched13", "form144", "form4"), prefix
    cik = "filer_cik" if prefix == "form4" else "cik"      # form4_index lists issuers and owners
    # What counts as read. A Form 4 skipped for having no ownership XML was never parsed, so it
    # cannot prove there was no buy (shortlist fix 5, Codex): only 'done' does.
    proof = "('done')" if prefix == "form4" else "('done', 'skipped')"
    end = f"(CAST($as_of AS DATE) - INTERVAL {int(end_lag_days)} DAY)"
    window = (f"AND filed >= CAST({end} - INTERVAL {int(lookback_days)} DAY AS DATE)" if missing_in_window else "")
    return f"""(WITH q AS (SELECT make_date(CAST(left(quarter, 4) AS INTEGER), 3 * CAST(right(quarter, 1) AS INTEGER) - 2, 1)
                               AS q_start, CAST(indexed_at AS DATE) AS read_on
                    FROM {prefix}_quarters),
              need AS (SELECT CAST(unnest(generate_series(
                                  CAST(date_trunc('quarter', {end} - INTERVAL {int(lookback_days)} DAY) AS DATE),
                                  CAST(date_trunc('quarter', {end}) AS DATE), INTERVAL 3 MONTH)) AS DATE) AS q_start),
              missing AS (SELECT min(filed) AS first_missing FROM {prefix}_index
                          WHERE accn IN (SELECT accn FROM {prefix}_index WHERE {cik} IN (SELECT cik FROM price_status))
                            AND accn NOT IN (SELECT accn FROM {prefix}_filings WHERE status IN {proof})
                            {window})
         SELECT coalesce(NOT EXISTS (SELECT 1 FROM need n WHERE NOT EXISTS (
                             SELECT 1 FROM q WHERE q.q_start = n.q_start
                               AND NOT EXISTS (SELECT 1 FROM (SELECT CAST(unnest(generate_series(
                                           CAST(q.read_on AS TIMESTAMP),
                                           CAST(least(CAST({end} AS DATE),
                                                      CAST(q.q_start + INTERVAL 3 MONTH - INTERVAL 1 DAY AS DATE)) AS TIMESTAMP),
                                           INTERVAL 1 DAY)) AS DATE) AS d)
                                   WHERE isodow(d) < 6 AND d NOT IN (SELECT day FROM edgar_holidays))))
                         AND coalesce(CAST($as_of AS DATE) < (SELECT first_missing FROM missing), true), false))"""


def stakes_coverage_sql() -> str:
    """One row: whether 13D and 13G counts are known at $as_of (index_known_sql). A stake counts
    for STAKE_MAX_AGE_DAYS, so every quarter of that window must be read through, not only
    as_of's: a gap in an earlier quarter can hide a stake or the amendment that ends it (Codex
    #66 C1). The window is stakes_sql's, filed > as_of - STAKE_MAX_AGE_DAYS: from the day after,
    and only unloaded filings inside it count; an older one cannot be an active stake (C2).
    13G also needs XML_13G_FROM: legacy 13G is not loaded (user, 2026-11-27), so 13G
    counts from then on can still miss a stake filed only as legacy 13G before it."""
    return f"""
    WITH k AS (SELECT {index_known_sql("sched13", STAKE_MAX_AGE_DAYS - 1, missing_in_window=True)} AS known)
    SELECT known AS has_13d, known AND $as_of >= DATE '{XML_13G_FROM}' AS has_13g FROM k
    """


def stakes_sql() -> str:
    """Per issuer, the stakes of 5% or more at $as_of (M12-B7): each filer's latest Schedule 13D or
    13G filed on or before as_of (never by event date) stands, so an amendment below 5% ends the
    stake and a filer moving from 13G to 13D counts once, under 13D. A filing listed under its
    subject only has no filer: it stands for itself. Unreadable percents count as no stake.
    A stake whose latest filing is more than STAKE_MAX_AGE_DAYS old is not counted: filers often stop
    filing without an exit (live JOB: 17 of 20 such 13D stakes were last filed 2005-2017).
    new_13d: a holder of a 13D stake whose initial 13D was filed in the last NEW_13D_DAYS."""
    return f"""
    WITH s AS (SELECT *, coalesce(CAST(filer_cik AS VARCHAR), accn) AS holder FROM sched13_stakes
               WHERE filed <= $as_of AND issuer_cik IS NOT NULL),
         last AS (SELECT * FROM s
                  QUALIFY row_number() OVER (PARTITION BY issuer_cik, holder
                                             ORDER BY filed DESC, accepted DESC NULLS LAST, accn DESC) = 1),
         on_ AS (SELECT l.*, n.holder IS NOT NULL AS new_ FROM last l
                 LEFT JOIN (SELECT DISTINCT issuer_cik, holder FROM s
                            WHERE form = '13D' AND NOT amendment AND filed > $as_of - INTERVAL {NEW_13D_DAYS} DAY) n
                   USING (issuer_cik, holder)
                 WHERE l.pct >= {STAKE_MIN_PCT} AND l.filed > $as_of - INTERVAL {STAKE_MAX_AGE_DAYS} DAY)
    SELECT issuer_cik AS cik,
           count(*) FILTER (WHERE form = '13D') AS holders_13d,
           max(pct) FILTER (WHERE form = '13D') AS max_pct_13d,
           max(filed) FILTER (WHERE form = '13D') AS last_filed_13d,
           arg_max(filer_name, pct) FILTER (WHERE form = '13D') AS top_filer_13d,
           count(*) FILTER (WHERE form = '13G') AS holders_13g,
           max(pct) FILTER (WHERE form = '13G') AS max_pct_13g,
           bool_or(form = '13D' AND new_) AS new_13d
    FROM on_ GROUP BY issuer_cik
    """


FORM144_FROM = date(2023, 5, 1)         # electronic in full: weekly notices 250 -> 645 that week
FORM144_WINDOW_DAYS = 90
FORM144_PENDING_DAYS = 10               # Form 4 follows within 10 days for 173 of 176 matched notices
# Review C4: a notice's stated value counts only within FORM144_CHECK_RATIO of units x the issuer's
# newest close in the FORM144_CHECK_DAYS to its filing. Real data (101,293 notices): median ratio
# 1.000, p1 0.816, p99 1.135; 89 state over 10x (TENB, $4.1B for 12,000 units) and hold 17.5% of
# all notice dollars. 516 have no close in 30 days, the same as with no limit (10 days: 862).
FORM144_CHECK_RATIO = 10
FORM144_CHECK_DAYS = 30


def form144_coverage_sql() -> str:
    """One row: whether Form 144 sums are known at $as_of: the whole window indexed and loaded
    (index_known_sql), and inside the XML era."""
    w = FORM144_WINDOW_DAYS
    return f"""SELECT {index_known_sql("form144", w)} AND $as_of - INTERVAL {w} DAY >= DATE '{FORM144_FROM}' AS has_144"""


def form144_sql() -> str:
    """Per issuer, Form 144 notices of proposed sales filed in the FORM144_WINDOW_DAYS to $as_of
    (M12-B8, informational). A 144/A replaces the notice it names from its own filing date.
    pending_usd: notices filed in the last FORM144_PENDING_DAYS that give no 10b5-1 plan date and
    whose seller has no Form 4 sale (code S) of the issuer, known by as_of and not replaced by a
    4/A by then (form4_effective), dated from 3 days before the proposed sale date: the sale is
    announced but not reported yet. Sellers outside
    Section 16 never file Form 4, so theirs stay pending for the whole span.
    checked (review C4): the value is within FORM144_CHECK_RATIO either way of units x the newest
    close dated on or before the filing and at most FORM144_CHECK_DAYS earlier. Every dollar sum
    reads checked notices only; the others are counted (unchecked, unchecked_usd at the stated
    amount) and still count as sellers and pending notices."""
    w, pd, k, cd = FORM144_WINDOW_DAYS, FORM144_PENDING_DAYS, FORM144_CHECK_RATIO, FORM144_CHECK_DAYS
    return f"""
    WITH n0 AS (SELECT *, coalesce(CAST(seller_cik AS VARCHAR), seller_name, accn) AS seller FROM form144_notices
               WHERE filed <= $as_of AND filed > $as_of - INTERVAL {w} DAY AND issuer_cik IS NOT NULL
                 AND accn NOT IN (SELECT previous_accn FROM form144_notices
                                  WHERE filed <= $as_of AND previous_accn IS NOT NULL)),
         n AS (SELECT n0.*, coalesce(n0.units > 0 AND n0.market_value::DOUBLE BETWEEN n0.units * c.close / {k}
                                                                         AND n0.units * c.close * {k}, false) AS checked
               FROM n0 LEFT JOIN LATERAL (
                   SELECT p.close_raw AS close FROM prices p
                   WHERE p.cik = n0.issuer_cik AND p.close_raw > 0
                     AND p.price_date <= n0.filed AND p.price_date >= n0.filed - INTERVAL {cd} DAY
                   ORDER BY p.price_date DESC LIMIT 1) c ON true),
         p AS (SELECT n.* FROM n
               WHERE n.filed > $as_of - INTERVAL {pd} DAY AND n.plan_adopted IS NULL
                 -- Form 4 as amended by as_of: a 4/A that replaces the sale brings the notice back.
                 AND NOT EXISTS (SELECT 1 FROM form4_effective($as_of, p_since := $as_of - INTERVAL {pd + 30} DAY) t
                                 WHERE t.issuer_cik = n.issuer_cik AND t.owner_cik = n.seller_cik
                                   AND t.txn_code = 'S' AND NOT t.is_derivative
                                   AND t.txn_date <= t.filed    -- a later date is a typo (2033 in a 2026 filing)
                                   AND t.txn_date >= coalesce(n.approx_sale_date, n.filed) - INTERVAL 3 DAY))
    SELECT n.issuer_cik AS cik, sum(n.market_value) FILTER (WHERE n.checked) AS usd,
           count(DISTINCT n.seller) AS sellers,
           sum(n.market_value) FILTER (WHERE n.checked AND n.plan_adopted IS NOT NULL) AS planned_usd,
           count(*) FILTER (WHERE NOT n.checked) AS unchecked,
           sum(n.market_value) FILTER (WHERE NOT n.checked) AS unchecked_usd,
           max(n.filed) AS last_filed, any_value(pp.pending_usd) AS pending_usd, any_value(pp.pending_n) AS pending_n
    FROM n LEFT JOIN (SELECT issuer_cik, sum(market_value) FILTER (WHERE checked) AS pending_usd, count(*) AS pending_n
                      FROM p GROUP BY issuer_cik) pp
      USING (issuer_cik)
    GROUP BY n.issuer_cik
    """


# M12 item 10: going-concern doubt in 10-Ks, from SEC's Financial Statement and Notes zips.
GOING_CONCERN_DAYS = 450                # a 10-K older than this is no reading (a missed year)


def going_concern_coverage_sql() -> str:
    """One row: fsn_through, the last filing day SEC's loaded zips cover at $as_of (zips whose rows
    were public by then), capped at as_of. NULL, so every reading is unknown, unless loaded zips
    cover each month of the GOING_CONCERN_DAYS to it: a missing zip must not read as "no 10-K"."""
    return f"""
    WITH f AS (SELECT filed_from, filed_through FROM fsn_files WHERE known_date <= $as_of),
         h AS (SELECT least(max(filed_through), CAST($as_of AS DATE)) AS horizon FROM f),
         m AS (SELECT CAST(unnest(generate_series(
                          date_trunc('month', CAST($as_of AS DATE) - INTERVAL {GOING_CONCERN_DAYS} DAY),
                          date_trunc('month', h.horizon), INTERVAL 1 MONTH)) AS DATE) AS month
               FROM h WHERE h.horizon IS NOT NULL)
    SELECT CASE WHEN h.horizon >= CAST($as_of AS DATE) - INTERVAL {GOING_CONCERN_DAYS} DAY
                 AND NOT EXISTS (SELECT 1 FROM m WHERE NOT EXISTS (
                         SELECT 1 FROM f WHERE f.filed_from <= m.month AND f.filed_through >= m.month))
                THEN h.horizon END AS fsn_through
    FROM h
    """


def going_concern_sql() -> str:
    """Per company, the latest original 10-K / 10-KT filed in the GOING_CONCERN_DAYS to $as_of
    that has a reading public by as_of, and that reading: the newest one public by then (one per
    zip bytes, current PARSER; review C1). Only where coverage is complete
    (going_concern_coverage_sql). Informational (M12 item 10)."""
    from src.ingestion.going_concern import PARSER
    return f"""
    WITH r AS (
        SELECT adsh, label, sentence FROM going_concern_readings
        WHERE parser = {PARSER} AND known_at <= $as_of
        QUALIFY row_number() OVER (PARTITION BY adsh ORDER BY known_at DESC, published_at DESC, sha256 DESC) = 1
    )
    SELECT g.cik, r.label AS gc_label, g.filed AS gc_10k_filed, g.adsh AS gc_10k_accn, r.sentence AS gc_sentence
    FROM going_concern g JOIN r USING (adsh) CROSS JOIN ({going_concern_coverage_sql()}) k
    WHERE k.fsn_through IS NOT NULL AND g.filed <= k.fsn_through
      AND g.filed > CAST($as_of AS DATE) - INTERVAL {GOING_CONCERN_DAYS} DAY
    QUALIFY row_number() OVER (PARTITION BY g.cik ORDER BY g.filed DESC, g.adsh DESC) = 1
    """


def sic_readings_sql(mode: str = "as_of") -> str:
    """filing_sic with known_from, the day each reading counts from (M13 item 3).

    as_of: its known_at (the later of the filing date and the zip bytes' Last-Modified).
    as_filed (item 3c): SUB.sic is the EDGAR header value of the filing, public once EDGAR has
    disseminated it. A filing can be disseminated after the close of its filing date, so nothing
    counts before the day after the filing (review C1). A submission whose readings all agree counts
    from that day, its zip's date notwithstanding. A submission whose readings differ in SIC, CIK or
    filing date proves no original header value (review C2): each reading counts only from its own
    zip's date, and still never before the day after the filing."""
    if mode == "as_of":
        return "SELECT *, known_at AS known_from FROM filing_sic"
    if mode != "as_filed":
        raise ValueError(f"no SIC dating mode {mode!r}")
    return """SELECT *, CASE WHEN count(DISTINCT (cik, filed, sic)) OVER (PARTITION BY adsh) = 1 THEN filed + 1
                         ELSE greatest(known_at, filed + 1) END AS known_from
              FROM filing_sic"""


def sic_as_of_sql(mode: str = "as_of") -> str:
    """Per company, the SIC as of $as_of (M13 item 3): the newest submission (filed, then adsh) with
    a reading counted by as_of (sic_readings_sql's known_from for the mode), in its newest such
    reading. No reading: no row (unknown), never today's companies.sic. Binds $as_of.

    as_filed: when the newest counted readings of a submission share a publication time and
    differ in SIC, CIK or filing date, the hash order proves nothing: that submission gives NULL
    (unknown) to every company it names, dated by its latest disputed filing date, and a company is
    unknown while it is its newest (review C2, round 2). as_of keeps its order."""
    if mode == "as_filed":
        # Ambiguity is decided per accession on (cik, filed, sic) together, before ranking a
        # company's filings (review round 2): an ambiguous accession gives NULL to every company it
        # names, at its latest disputed filing date.
        newest = """k AS (SELECT * FROM ({readings}) WHERE known_from <= $as_of
               QUALIFY rank() OVER (PARTITION BY adsh ORDER BY published_at DESC) = 1),
    a AS (SELECT adsh, count(DISTINCT (cik, filed, sic)) = 1 AS clean, max(filed) AS last_filed FROM k GROUP BY adsh),
    r AS (SELECT DISTINCT k.adsh, k.cik, a.last_filed AS filed, CASE WHEN a.clean THEN k.sic END AS sic
          FROM k JOIN a USING (adsh))"""
    else:
        newest = """r AS (SELECT * FROM ({readings}) WHERE known_from <= $as_of
               QUALIFY row_number() OVER (PARTITION BY adsh ORDER BY published_at DESC, sha256 DESC) = 1)"""
    return f"""
    WITH {newest.format(readings=sic_readings_sql(mode))}
    SELECT cik, sic, adsh AS sic_adsh, filed AS sic_filed FROM r
    QUALIFY row_number() OVER (PARTITION BY cik ORDER BY filed DESC, adsh DESC) = 1
    """
