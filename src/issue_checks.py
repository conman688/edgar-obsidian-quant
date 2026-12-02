"""M11 Phase 1: why each quarantined name is quarantined, read from stored facts only.

One check per issue, in the issue list's order, for rows with status `quarantine`; other rows get
NULL. Informational: the checks are joined after ranking (`src/screen.py: informational_sql`), so no
filter, status, rank, issue list or shortlist can read them.

Filing metadata is `form` and `filed` from `xbrl_facts`, grouped by accession, under the
point-in-time predicates of `src/db/pit.py`: filed <= as_of, period_end <= filed + 7 days and
period_end <= as_of. `loaded_filings` has no form or date, so it is never a source (review C4). An
accession there with no usable facts has an unknown form and date: answers that depend on the
latest or a missing filing are then `unknown`, never a guess.

Reasons:
- foreign_filer: the latest annual-form accession filed by as_of is a 20-F or 40-F.
- no_annual_in_stored_facts: the stored facts filed by as_of include a 10-Q and no annual-form
  accession, so no TTM can be built from them.
- no_cover_count: the latest 10-K or 10-Q filed by as_of has no DEI cover count.
- tag_candidates: us-gaap debt-like tags outside concept_map in the newest balance sheet's
  accession and period. Shown, never used; Phase 2 decides which may join the map.
- unknown: the facts hold no form or date evidence for the question.
- none_found: the facts were enough, and nothing explains the issue; read the filings.
- not_checked: Phase 1 has no stored-facts check for this issue (prices, security, share jumps).
"""
from __future__ import annotations

SHARE_ISSUES = ("missing_shares", "stale_shares", "one_class_shares", "implausible_shares")
FLOW_ISSUES = ("missing_ebit", "missing_fcf", "stale_financials")
DEBT_ISSUES = ("missing_debt", "stale_debt")
CASH_ISSUES = ("missing_cash", "stale_cash", "stale_balance_sheet")

ANNUAL_FORMS = r"^(10-K|20-F|40-F)"       # 10-K, 10-K/A, 10-KT, 10-K405, 20-F, 40-F and amendments
FOREIGN_FORMS = r"^(20|40)-F"
PERIODIC_FORMS = r"^10-(K|Q)"
QUARTERLY_FORMS = r"^10-Q"

# Debt candidates: a fixed name pattern (ROADMAP M11 Phase 1).
DEBT_TAG = r"Debt|Notes|Borrowing|LineOfCredit|Loan"
# Lease, Receivable and Asset from the plan. The rest are not an amount owed, found on the 11-28
# backup: debt securities held (CAVA, HUBS), unused credit-line capacity (OFLX), and disclosures
# (fair value, maturity schedules, unamortized costs, credit-loss allowances).
DEBT_TAG_EXCLUDED = (r"Lease|Receivable|Asset|Securities|Investment|AvailableForSale|HeldToMaturity|Capacity"
                     r"|FairValue|Maturit|Unamortized|IssuanceCost|Allowance|Unrealized")
# us-gaap aggregate carrying amounts outside concept_map: marked `total`. Anything else matching the
# pattern is one obligation or a part (convertible notes, one facility) and is marked `component`.
# A hint for manual reading only; Phase 2a needs definition and calculation evidence per tag.
DEBT_TOTAL_TAGS = ("DebtInstrumentCarryingAmount",)


def _in(values: tuple[str, ...]) -> str:
    return "(" + ", ".join(f"'{v}'" for v in values) + ")"


def issue_checks_sql(ranked: str) -> str:
    """One row per quarantined cik in `ranked` (a CTE name): cik, issue_checks. Binds $as_of."""
    return f"""
    SELECT cik, list(chk ORDER BY ord) AS issue_checks FROM (
    WITH q AS (SELECT cik, issues, bs_date FROM {ranked} WHERE status = 'quarantine'),
    qf AS MATERIALIZED (
        -- Usable facts of the quarantined companies: the period guard of pit.py, whatever the filing date.
        SELECT f.cik, f.accn, f.form, f.filed, f.taxonomy, f.tag, f.unit, f.period_kind, f.period_end, f.value
        FROM xbrl_facts f SEMI JOIN q ON q.cik = f.cik
        WHERE f.period_end <= f.filed + INTERVAL 7 DAY
    ),
    gap AS (
        -- Ledger accessions with no usable fact: form and filing date unknown (C4).
        SELECT l.cik, list(l.accn ORDER BY l.accn) AS accns
        FROM loaded_filings l SEMI JOIN q ON q.cik = l.cik
        ANTI JOIN (SELECT DISTINCT cik, accn FROM qf) u ON u.cik = l.cik AND u.accn = l.accn
        GROUP BY l.cik
    ),
    acc AS (
        -- Accessions known by as_of, with their form and filing date.
        SELECT cik, accn, min(form) AS form, min(filed) AS filed FROM qf
        WHERE filed <= $as_of AND period_end <= $as_of GROUP BY cik, accn
    ),
    ann AS (
        SELECT cik, accn, form, filed FROM acc WHERE regexp_matches(form, '{ANNUAL_FORMS}')
        QUALIFY row_number() OVER (PARTITION BY cik ORDER BY filed DESC, accn DESC) = 1
    ),
    per AS (
        -- The latest 10-K or 10-Q, and whether it tags a DEI cover count.
        SELECT a.cik, a.accn, a.form, a.filed,
               EXISTS (SELECT 1 FROM qf WHERE qf.cik = a.cik AND qf.accn = a.accn AND qf.taxonomy = 'dei'
                       AND qf.tag = 'EntityCommonStockSharesOutstanding' AND qf.period_end <= $as_of) AS has_cover
        FROM acc a WHERE regexp_matches(a.form, '{PERIODIC_FORMS}')
        QUALIFY row_number() OVER (PARTITION BY a.cik ORDER BY a.filed DESC, a.accn DESC) = 1
    ),
    tenq AS (
        SELECT cik, accn, form, filed FROM acc WHERE regexp_matches(form, '{QUARTERLY_FORMS}')
        QUALIFY row_number() OVER (PARTITION BY cik ORDER BY filed DESC, accn DESC) = 1
    ),
    bsacc AS (
        -- The accession of the newest balance sheet: the latest filing by as_of with an instant at bs_date.
        SELECT q.cik, q.bs_date, f.accn, f.form, f.filed
        FROM q JOIN qf f ON f.cik = q.cik AND f.period_end = q.bs_date AND f.period_kind = 'instant'
        WHERE f.filed <= $as_of AND f.taxonomy = 'us-gaap'
        QUALIFY row_number() OVER (PARTITION BY q.cik ORDER BY f.filed DESC, f.accn DESC) = 1
    ),
    cand AS (
        SELECT cik, list({{'tag': tag, 'value': value, 'accn': accn, 'period_end': period_end,
                          'kind': CASE WHEN tag IN {_in(DEBT_TOTAL_TAGS)} THEN 'total' ELSE 'component' END}}
                         ORDER BY tag, value) AS candidates
        FROM (SELECT DISTINCT f.cik, f.tag, f.value, f.accn, f.period_end
              FROM qf f JOIN bsacc b ON f.cik = b.cik AND f.accn = b.accn AND f.period_end = b.bs_date
              WHERE f.taxonomy = 'us-gaap' AND f.period_kind = 'instant' AND f.unit = 'USD'
                AND regexp_matches(f.tag, '{DEBT_TAG}') AND NOT regexp_matches(f.tag, '{DEBT_TAG_EXCLUDED}')
                AND f.tag NOT IN (SELECT tag FROM concept_map WHERE taxonomy = 'us-gaap'))
        GROUP BY cik
    ),
    i AS (SELECT cik, unnest(issues) AS issue, unnest(range(1, len(issues) + 1)) AS ord FROM q),
    j AS (
        SELECT i.cik, i.issue, i.ord, gap.accns AS gap_accns,
               ann.accn AS ann_accn, ann.form AS ann_form, ann.filed AS ann_filed,
               coalesce(regexp_matches(ann.form, '{FOREIGN_FORMS}'), FALSE) AS foreign_annual,
               per.accn AS per_accn, per.form AS per_form, per.filed AS per_filed, per.has_cover,
               tenq.accn AS q_accn, tenq.form AS q_form, tenq.filed AS q_filed,
               bsacc.accn AS bs_accn, bsacc.form AS bs_form, bsacc.filed AS bs_filed, bsacc.bs_date,
               cand.candidates,
               (SELECT count(*) FROM acc WHERE acc.cik = i.cik) AS n_acc
        FROM i LEFT JOIN gap USING (cik) LEFT JOIN ann USING (cik) LEFT JOIN per USING (cik)
        LEFT JOIN tenq USING (cik) LEFT JOIN bsacc USING (cik) LEFT JOIN cand USING (cik)
    ),
    k AS (
        SELECT *,
            CASE
                WHEN issue = 'foreign_filer' THEN 'foreign_filer'
                WHEN issue IN {_in(DEBT_ISSUES)} AND candidates IS NOT NULL THEN 'tag_candidates'
                WHEN issue NOT IN {_in(SHARE_ISSUES + FLOW_ISSUES + DEBT_ISSUES + CASH_ISSUES)} THEN 'not_checked'
                WHEN gap_accns IS NOT NULL OR n_acc = 0 THEN 'unknown'
                WHEN foreign_annual THEN 'foreign_filer'
                WHEN issue IN {_in(SHARE_ISSUES)} THEN
                    CASE WHEN per_accn IS NULL THEN 'unknown' WHEN NOT has_cover THEN 'no_cover_count'
                         ELSE 'none_found' END
                WHEN issue IN {_in(FLOW_ISSUES)} AND ann_accn IS NULL THEN
                    CASE WHEN q_accn IS NOT NULL THEN 'no_annual_in_stored_facts' ELSE 'unknown' END
                WHEN issue IN {_in(DEBT_ISSUES + CASH_ISSUES)} AND bs_accn IS NULL THEN 'unknown'
                ELSE 'none_found' END AS reason
        FROM j
    )
    SELECT cik, ord, {{
        'issue': issue, 'reason': reason,
        'accn': CASE reason WHEN 'foreign_filer' THEN ann_accn WHEN 'no_cover_count' THEN per_accn
                            WHEN 'no_annual_in_stored_facts' THEN q_accn WHEN 'tag_candidates' THEN bs_accn END,
        'form': CASE reason WHEN 'foreign_filer' THEN ann_form WHEN 'no_cover_count' THEN per_form
                            WHEN 'no_annual_in_stored_facts' THEN q_form WHEN 'tag_candidates' THEN bs_form END,
        'filed': CASE reason WHEN 'foreign_filer' THEN ann_filed WHEN 'no_cover_count' THEN per_filed
                             WHEN 'no_annual_in_stored_facts' THEN q_filed WHEN 'tag_candidates' THEN bs_filed END,
        'detail': CASE reason
            WHEN 'foreign_filer' THEN
                CASE WHEN ann_accn IS NOT NULL AND foreign_annual
                     THEN 'latest annual form in the stored facts is ' || ann_form || ' (' || ann_accn || ', filed '
                          || ann_filed || '); the concept map is us-gaap only'
                     ELSE 'shares or cash come from a 20-F or 40-F fact; the concept map is us-gaap only' END
            WHEN 'no_annual_in_stored_facts' THEN
                'the stored facts filed by as_of include a 10-Q (' || q_accn || ') and no annual-form accession, '
                || 'so no TTM can be built from the stored annual base'
            WHEN 'no_cover_count' THEN
                'the latest ' || per_form || ' (' || per_accn || ', filed ' || per_filed || ') has no DEI cover count; '
                || 'cover counts tagged per class are one possible cause, not a confirmed one'
            WHEN 'tag_candidates' THEN
                len(candidates) || ' us-gaap debt-like tag(s) outside the concept map in ' || bs_accn || ' at '
                || bs_date || '; shown for reading, never used'
            WHEN 'unknown' THEN
                CASE WHEN gap_accns IS NOT NULL
                     THEN 'loaded filing(s) with no usable facts, form and date unknown: '
                          || array_to_string(gap_accns, ', ')
                     WHEN n_acc = 0 THEN 'no stored facts filed by as_of'
                     WHEN issue IN {_in(SHARE_ISSUES)} THEN 'no 10-K or 10-Q in the stored facts filed by as_of'
                     WHEN issue IN {_in(FLOW_ISSUES)} THEN 'no annual form and no 10-Q in the stored facts filed by as_of'
                     ELSE 'no balance sheet in the stored facts filed by as_of' END
            WHEN 'none_found' THEN 'the stored facts do not explain this issue; read the filings'
            ELSE 'no stored-facts check for this issue' END,
        'candidates': CASE WHEN reason = 'tag_candidates' THEN candidates END
    }} AS chk
    FROM k
    ) GROUP BY cik
    """
