"""Shortlist fix 4: debt resolver (shortlist review 2026-11-28, Codex S3, Claude S4).

Figures are Codex's filing-backed carrying values at 2026-09-30 (LINE, 2026-11-29). companyfacts
holds only some of them: UPBD's notes, AN's long-term and vehicle debt and CRMD's convertible are
in company-specific tags. The ladder reads what is tagged; a partial or missing read must never
look complete or zero.
"""
from tests.test_failure_modes import CIK, fact
from tests.test_m4_screen import GAAP, add_company, cheap_company, con, inst, val_row  # noqa: F401


def debt_free():
    return cheap_company(debt=False)


def test_upbd_debt_and_capital_lease_obligations_is_a_total(con):
    """UPBD tags its $911.25M senior facilities as DebtAndCapitalLeaseObligations; the last
    laddered line was LongTermDebt for 2016-12-31 (stale_debt for ten years)."""
    tags = debt_free()
    tags[(GAAP, "LongTermDebt", "USD")] = [fact(None, "2016-12-31", 192_000_000, "2017-02-20", "k16", form="10-K")]
    tags[(GAAP, "DebtAndCapitalLeaseObligations", "USD")] = [inst("2024-06-30", 911_250_000)]
    add_company(con, CIK, "UPBD", tags)
    r = val_row(con)
    assert r["debt"] == 911_250_000 and r["debt_period_end"].isoformat() == "2024-06-30"
    assert "stale_debt" not in r["issues"] and "missing_debt" not in r["issues"]


def test_smid_notes_payable_current_plus_noncurrent(con):
    tags = debt_free()
    tags[(GAAP, "LongTermNotesPayable", "USD")] = [inst("2024-06-30", 3_283_000)]
    tags[(GAAP, "NotesPayableCurrent", "USD")] = [inst("2024-06-30", 670_000)]
    add_company(con, CIK, "SMID", tags)
    r = val_row(con)
    assert r["debt"] == 3_953_000 and "missing_debt" not in r["issues"]


def test_a_preferred_noncurrent_tag_wins_over_notes_payable(con):
    """One line per ladder level: a sub-line tag is never added on top of the main one."""
    tags = debt_free()
    tags[(GAAP, "LongTermDebtNoncurrent", "USD")] = [inst("2024-06-30", 5_000_000)]
    tags[(GAAP, "LongTermNotesPayable", "USD")] = [inst("2024-06-30", 3_000_000)]
    add_company(con, CIK, "ACME", tags)
    assert val_row(con)["debt"] == 5_000_000


def test_crmd_no_debt_tag_is_missing_not_zero(con):
    """CRMD's $145.421M convertible is in a custom tag; a numeric match tagged
    DeferredTaxLiabilitiesOther is not debt."""
    tags = debt_free()
    tags[(GAAP, "DeferredTaxLiabilitiesOther", "USD")] = [inst("2024-06-30", 145_421_000)]
    add_company(con, CIK, "CRMD", tags)
    r = val_row(con)
    assert r["debt"] is None and "missing_debt" in r["issues"]


def test_an_a_dropped_long_term_line_keeps_stale_debt(con):
    """AN: only CommercialPaper ($555M) at the newest date; long-term debt tagged 9 months earlier."""
    tags = debt_free()
    tags[(GAAP, "CommercialPaper", "USD")] = [inst("2024-06-30", 555_000_000)]
    tags[(GAAP, "LongTermDebtNoncurrent", "USD")] = [inst("2023-09-30", 3_713_700_000)]
    add_company(con, CIK, "AN", tags)
    r = val_row(con)
    assert r["debt"] == 555_000_000 and "stale_debt" in r["issues"]


def test_ar_a_combined_total_already_holds_commercial_paper_without_any_current_line(con):
    """AR 2026-09-30: DebtLongtermAndShorttermCombinedAmount $2,781.812M = LongTermDebtNoncurrent
    $2,330.812M + CommercialPaper $451M, and no current-debt line at all. The missing current line
    made the 'total already includes short-term' check NULL, so paper was added twice ($3,232.8M)."""
    tags = debt_free()
    tags[(GAAP, "DebtLongtermAndShorttermCombinedAmount", "USD")] = [inst("2024-06-30", 2_781_812_000)]
    tags[(GAAP, "LongTermDebtNoncurrent", "USD")] = [inst("2024-06-30", 2_330_812_000)]
    tags[(GAAP, "CommercialPaper", "USD")] = [inst("2024-06-30", 451_000_000)]
    add_company(con, CIK, "AR", tags)
    r = val_row(con)
    assert r["debt"] == 2_781_812_000 and "debt_sources_disagree" not in r["issues"]


# --- review round 1 (Codex) ---------------------------------------------------------------

from tests.test_m4_screen import add_buy, flow, screen_rows  # noqa: E402

COVER = ("dei", "EntityCommonStockSharesOutstanding", "shares")


def big(debt_tags, cash=800_000_000):
    """Mcap $1B (10M shares at $100), EBIT $200M, FCF positive, a qualifying buy."""
    tags = debt_free()
    tags[COVER] = [inst("2024-07-25", 10_000_000)]
    tags[(GAAP, "CashAndCashEquivalentsAtCarryingValue", "USD")] = [inst("2024-06-30", cash)]
    tags[(GAAP, "OperatingIncomeLoss", "USD")] = flow(200_000_000)
    tags[(GAAP, "NetCashProvidedByUsedInOperatingActivities", "USD")] = flow(150_000_000)
    tags[(GAAP, "PaymentsToAcquirePropertyPlantAndEquipment", "USD")] = flow(50_000_000)
    tags.update(debt_tags)
    return tags


def screened(con, tags):
    add_company(con, CIK, "ACME", tags, price_now=100.0)
    con.execute("UPDATE prices SET close_raw = 100.0 WHERE cik = ?", [CIK])
    add_buy(con, CIK, "f4", price=100.0)
    return screen_rows(con)["ACME"], val_row(con)


def test_c1_a_partial_facility_total_cannot_pass_as_complete(con):
    """UPBD's $911.25M is gross facilities only (notes are separate). On a passing fixture it gave
    EV/EBIT 5.56 and 11.1% net debt: a shortlist on unproved scope."""
    r, v = screened(con, big({(GAAP, "DebtAndCapitalLeaseObligations", "USD"): [inst("2024-06-30", 911_250_000)]}))
    assert "debt_scope_unproved" in v["issues"] and r["status"] == "quarantine"


def test_r1_a_matching_split_of_the_same_facilities_does_not_prove_scope(con):
    """Re-check C1: UPBD Note 6's two facility amounts ($45M + $866.25M) match the $911.25M total,
    but describe the same facilities; the $450M notes (Note 7) are in neither. Matching values are
    not evidence of consolidated coverage."""
    r, v = screened(con, big({
        (GAAP, "DebtAndCapitalLeaseObligations", "USD"): [inst("2024-06-30", 911_250_000)],
        (GAAP, "LongTermDebtCurrent", "USD"): [inst("2024-06-30", 45_000_000)],
        (GAAP, "LongTermDebtNoncurrent", "USD"): [inst("2024-06-30", 866_250_000)]}))
    assert "debt_scope_unproved" in v["issues"] and r["status"] == "quarantine"


def test_r1_a_single_matching_component_does_not_prove_scope(con):
    r, v = screened(con, big({
        (GAAP, "DebtAndCapitalLeaseObligations", "USD"): [inst("2024-06-30", 911_250_000)],
        (GAAP, "LongTermDebtNoncurrent", "USD"): [inst("2024-06-30", 911_250_000)]}))
    assert "debt_scope_unproved" in v["issues"] and r["status"] == "quarantine"


def test_r1_established_tags_alone_are_not_held(con):
    r, v = screened(con, big({
        (GAAP, "LongTermDebtCurrent", "USD"): [inst("2024-06-30", 45_000_000)],
        (GAAP, "LongTermDebtNoncurrent", "USD"): [inst("2024-06-30", 866_250_000)]}))
    assert "debt_scope_unproved" not in v["issues"] and r["status"] == "shortlist"


def test_c1_a_partial_total_that_already_fails_debt_stays_a_fail(con):
    """A partial read is a lower bound: failing on it is a proved failure."""
    r, v = screened(con, big({(GAAP, "DebtAndCapitalLeaseObligations", "USD"): [inst("2024-06-30", 1_500_000_000)]}))
    assert r["status"] == "fail" and "debt" in r["failed_filters"]


def test_c2_a_total_equal_to_the_split_with_paper_includes_paper(con):
    """Total $101M = current $5M + noncurrent $95M + paper $1M exactly; it is also within 1% of
    the split without paper. The exact match decides: debt $101M, not $102M."""
    tags = debt_free()
    tags[(GAAP, "DebtLongtermAndShorttermCombinedAmount", "USD")] = [inst("2024-06-30", 101_000_000)]
    tags[(GAAP, "LongTermDebtCurrent", "USD")] = [inst("2024-06-30", 5_000_000)]
    tags[(GAAP, "LongTermDebtNoncurrent", "USD")] = [inst("2024-06-30", 95_000_000)]
    tags[(GAAP, "CommercialPaper", "USD")] = [inst("2024-06-30", 1_000_000)]
    add_company(con, CIK, "ACME", tags)
    assert val_row(con)["debt"] == 101_000_000


def test_c2_wmt_a_total_equal_to_the_split_without_paper_excludes_it(con):
    tags = debt_free()
    tags[(GAAP, "DebtLongtermAndShorttermCombinedAmount", "USD")] = [inst("2024-06-30", 100_000_000)]
    tags[(GAAP, "LongTermDebtCurrent", "USD")] = [inst("2024-06-30", 5_000_000)]
    tags[(GAAP, "LongTermDebtNoncurrent", "USD")] = [inst("2024-06-30", 95_000_000)]
    tags[(GAAP, "ShortTermBorrowings", "USD")] = [inst("2024-06-30", 1_000_000)]
    add_company(con, CIK, "ACME", tags)
    assert val_row(con)["debt"] == 101_000_000


# --- re-check round 2 (Codex) -------------------------------------------------------------

def test_r2_any_total_tag_equal_to_the_split_with_paper_includes_paper(con):
    """The same proven $101M total (5 + 95 + paper 1) tagged DebtAndCapitalLeaseObligations: the
    closer split decides for every total tag, not only short-term-inclusive ones. $101M, not $102M."""
    tags = debt_free()
    tags[(GAAP, "DebtAndCapitalLeaseObligations", "USD")] = [inst("2024-06-30", 101_000_000)]
    tags[(GAAP, "LongTermDebtCurrent", "USD")] = [inst("2024-06-30", 5_000_000)]
    tags[(GAAP, "LongTermDebtNoncurrent", "USD")] = [inst("2024-06-30", 95_000_000)]
    tags[(GAAP, "CommercialPaper", "USD")] = [inst("2024-06-30", 1_000_000)]
    add_company(con, CIK, "ACME", tags)
    assert val_row(con)["debt"] == 101_000_000


def test_r2_a_long_term_total_equal_to_the_split_without_paper_still_adds_it(con):
    tags = debt_free()
    tags[(GAAP, "LongTermDebt", "USD")] = [inst("2024-06-30", 100_000_000)]
    tags[(GAAP, "LongTermDebtCurrent", "USD")] = [inst("2024-06-30", 5_000_000)]
    tags[(GAAP, "LongTermDebtNoncurrent", "USD")] = [inst("2024-06-30", 95_000_000)]
    tags[(GAAP, "CommercialPaper", "USD")] = [inst("2024-06-30", 1_000_000)]
    add_company(con, CIK, "ACME", tags)
    assert val_row(con)["debt"] == 101_000_000


def test_r2_nxpi_unproved_scope_never_adds_a_separate_short_term_line(con):
    """NXPI 0001413447-26-000059 (2026-09-27): DebtAndCapitalLeaseObligations $10.978B = current
    $0.999B + noncurrent $9.979B; CommercialPaper $2B is programme capacity (Note 9: none outstanding).
    An unproved-scope read is a lower bound only if no separate line is added on top: $10.978B,
    not $12.978B."""
    tags = debt_free()
    tags[(GAAP, "DebtAndCapitalLeaseObligations", "USD")] = [inst("2024-06-30", 10_978_000_000)]
    tags[(GAAP, "LongTermDebtCurrent", "USD")] = [inst("2024-06-30", 999_000_000)]
    tags[(GAAP, "LongTermDebtNoncurrent", "USD")] = [inst("2024-06-30", 9_979_000_000)]
    tags[(GAAP, "CommercialPaper", "USD")] = [inst("2024-06-30", 2_000_000_000)]
    add_company(con, CIK, "NXPI", tags)
    r = val_row(con)
    assert r["debt"] == 10_978_000_000 and "debt_scope_unproved" in r["issues"]
