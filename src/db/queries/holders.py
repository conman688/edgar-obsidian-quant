"""Holders: short interest, 13F institutions, 13D/13G stakes and Form 144 notices.

Part of src.db.queries (split from one module with no change in behaviour); every query
takes $as_of and sees only filings with filed <= as_of.
"""
from __future__ import annotations

from datetime import date


# M12-A3: short interest as a share of shares outstanding that counts as high, and how old the
# newest cycle may be (3 cycles) before a company is treated as having none.
HIGH_SHORT_INTEREST = 0.10
# Screen issues that make the share count unusable as a denominator: missing, stale, jumped, a
# 20-F/40-F count, a typo count, one class's balance-sheet count, or classes counted but not priced
# (ROADMAP item 12, FOXA: a 2019 count of 1 share). The screen's market-cap gates read the same list.
UNTRUSTED_SHARE_ISSUES = ("missing_shares", "stale_shares", "share_jump", "foreign_filer", "implausible_shares",
                          "one_class_shares", "multi_class_unverified")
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
    subject only has no filer: it stands for itself.
    An unreadable percent (NULL) never ends or hides a stake (M13 item 10 fix 11): an initial
    13D or 13G is filed only above 5% (Rule 13d-1), so it counts, of unknown size; an amendment
    may report an exit, so its holder counts in stakes_unread, not in holders_13d or holders_13g.
    A stake whose latest filing is more than STAKE_MAX_AGE_DAYS old is not counted: filers often stop
    filing without an exit (live JOB: 17 of 20 such 13D stakes were last filed 2005-2017).
    new_13d: a holder of a 13D stake whose initial 13D was filed in the last NEW_13D_DAYS; NULL
    when no counted holder is new but an unread one could be."""
    return f"""
    WITH s AS (SELECT *, coalesce(CAST(filer_cik AS VARCHAR), accn) AS holder FROM sched13_stakes
               WHERE filed <= $as_of AND issuer_cik IS NOT NULL),
         last AS (SELECT * FROM s
                  QUALIFY row_number() OVER (PARTITION BY issuer_cik, holder
                                             ORDER BY filed DESC, accepted DESC NULLS LAST, accn DESC) = 1),
         on_ AS (SELECT l.*, n.holder IS NOT NULL AS new_, l.pct IS NULL AND l.amendment AS unread FROM last l
                 LEFT JOIN (SELECT DISTINCT issuer_cik, holder FROM s
                            WHERE form = '13D' AND NOT amendment AND filed > $as_of - INTERVAL {NEW_13D_DAYS} DAY) n
                   USING (issuer_cik, holder)
                 WHERE (l.pct >= {STAKE_MIN_PCT} OR l.pct IS NULL)
                   AND l.filed > $as_of - INTERVAL {STAKE_MAX_AGE_DAYS} DAY)
    SELECT issuer_cik AS cik,
           count(*) FILTER (WHERE form = '13D' AND NOT unread) AS holders_13d,
           max(pct) FILTER (WHERE form = '13D' AND NOT unread) AS max_pct_13d,
           max(filed) FILTER (WHERE form = '13D' AND NOT unread) AS last_filed_13d,
           -- a stake of unknown size names the top filer only when no counted 13D has a percent
           arg_max(filer_name, coalesce(pct, -1)) FILTER (WHERE form = '13D' AND NOT unread) AS top_filer_13d,
           count(*) FILTER (WHERE form = '13G' AND NOT unread) AS holders_13g,
           max(pct) FILTER (WHERE form = '13G' AND NOT unread) AS max_pct_13g,
           count(*) FILTER (WHERE unread) AS stakes_unread,
           CASE WHEN bool_or(form = '13D' AND new_ AND NOT unread) THEN TRUE
                WHEN bool_or(form = '13D' AND new_ AND unread) THEN NULL ELSE FALSE END AS new_13d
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
