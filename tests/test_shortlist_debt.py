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
