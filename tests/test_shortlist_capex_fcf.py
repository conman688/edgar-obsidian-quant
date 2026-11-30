"""Shortlist fix 1: capex and FCF scope (shortlist review 2026-11-28, Codex S1/S2/S9, Claude S5).

FCF = CFO - capex - capitalized software. NTWK (CIK 1039280) was a wrong 11-20 pick: its
software spend sat outside the capex ladder. LPG (CIK 1596993) priced FCF against a 2023 capex leg.
"""
from tests.test_failure_modes import CIK, fact
from tests.test_m4_screen import GAAP, add_buy, add_company, annual, cheap_company, con, flow, screen_rows, val_row  # noqa: F401

PPE = (GAAP, "PaymentsToAcquirePropertyPlantAndEquipment", "USD")
SOFTWARE = (GAAP, "PaymentsToDevelopSoftware", "USD")
GENERIC = (GAAP, "PaymentsToAcquireAssetsInvestingActivities", "USD")


def test_baseline_is_shortlisted(con):
    add_company(con, CIK, "ACME", cheap_company())
    add_buy(con, CIK, "f4")
    assert screen_rows(con)["ACME"]["status"] == "shortlist"


def test_capitalized_software_is_deducted_from_fcf(con):
    """NTWK-like: CFO 2.5M, PP&E 0.5M, software 2.1M -> FCF -0.1M, so the FCF filter fails."""
    tags = cheap_company()
    tags[SOFTWARE] = flow(2_100_000)
    add_company(con, CIK, "ACME", tags)
    add_buy(con, CIK, "f4")
    r = val_row(con)
    assert r["fcf_ttm"] == -100_000 and r["capsw_ttm"] == 2_100_000
    assert any(s["item"] == "capitalized_software" for s in r["sources"])
    row = screen_rows(con)["ACME"]
    assert row["status"] == "fail" and "fcf" in row["failed_filters"]


def test_payments_for_software_counts_too(con):
    tags = cheap_company()
    tags[(GAAP, "PaymentsForSoftware", "USD")] = flow(300_000)
    add_company(con, CIK, "ACME", tags)
    assert val_row(con)["fcf_ttm"] == 1_700_000


def test_software_is_not_added_to_a_productive_assets_total(con):
    """PaymentsToAcquireProductiveAssets can already include software: never deduct it twice."""
    tags = cheap_company()
    tags[(GAAP, "PaymentsToAcquireProductiveAssets", "USD")] = tags.pop(PPE)
    tags[SOFTWARE] = flow(300_000)
    add_company(con, CIK, "ACME", tags)
    assert val_row(con)["fcf_ttm"] == 2_000_000


def test_a_software_leg_from_an_older_period_is_a_mismatch(con):
    tags = cheap_company()
    tags[SOFTWARE] = [annual(300_000)]          # FY 2023 only; CFO runs to June 2024
    add_company(con, CIK, "ACME", tags)
    add_buy(con, CIK, "f4")
    r = val_row(con)
    assert r["fcf_ttm"] is None and "fcf_period_mismatch" in r["issues"]
    assert screen_rows(con)["ACME"]["status"] == "quarantine"


def test_generic_asset_purchases_differing_from_capex_are_an_issue(con):
    """NTWK tags software as PaymentsToAcquireAssetsInvestingActivities. That tag is a total of
    investing purchases for most filers, so it is never capex; when it differs from the capex
    line the scope is unknown and the row cannot be shortlisted."""
    tags = cheap_company()
    tags[GENERIC] = flow(2_100_000)
    add_company(con, CIK, "ACME", tags)
    add_buy(con, CIK, "f4")
    r = val_row(con)
    assert r["fcf_ttm"] == 2_000_000 and "capex_scope_unclear" in r["issues"]
    assert screen_rows(con)["ACME"]["status"] == "quarantine"


def test_generic_asset_purchases_equal_to_capex_are_not_an_issue(con):
    tags = cheap_company()
    tags[GENERIC] = flow(500_000)
    add_company(con, CIK, "ACME", tags)
    add_buy(con, CIK, "f4")
    assert "capex_scope_unclear" not in val_row(con)["issues"]
    assert screen_rows(con)["ACME"]["status"] == "shortlist"


def test_generic_asset_purchases_without_a_prior_ytd_are_still_an_issue(con):
    """NTWK as filed: the generic tag for the FY and the current YTD but not the prior YTD, so its
    TTM falls back to the FY value at an older period than CFO. Still in the last year: unclear."""
    tags = cheap_company()
    fy, current, _prior = flow(2_100_000)
    tags[GENERIC] = [fy, current]
    add_company(con, CIK, "ACME", tags)
    add_buy(con, CIK, "f4")
    assert "capex_scope_unclear" in val_row(con)["issues"]
    assert screen_rows(con)["ACME"]["status"] == "quarantine"


def test_generic_asset_purchases_over_a_year_old_are_ignored(con):
    tags = cheap_company()
    tags[GENERIC] = [fact("2022-01-01", "2022-12-31", 9_000_000, "2023-02-15", "k22")]   # FY 2022 acquisition
    add_company(con, CIK, "ACME", tags)
    assert "capex_scope_unclear" not in val_row(con)["issues"]


def test_an_old_capex_leg_is_never_used_as_current(con):
    """LPG-like: capex last reported for an older period (negative there) against current CFO."""
    tags = cheap_company()
    tags[PPE] = [annual(-2_184_345)]
    add_company(con, CIK, "ACME", tags)
    add_buy(con, CIK, "f4")
    r = val_row(con)
    assert r["fcf_ttm"] is None and "fcf_period_mismatch" in r["issues"]
    assert screen_rows(con)["ACME"]["status"] == "quarantine"


# --- review round 1 (Codex) -----------------------------------------------------------

def test_c1_current_only_software_spend_leaves_fcf_unknown(con):
    """A current YTD software fact with no annual base has no TTM, but it is known spend for
    CFO's period: FCF must stay unknown, not read as zero."""
    tags = cheap_company()
    _fy, current, _prior = flow(2_100_000)
    tags[SOFTWARE] = [dict(current, val=2_100_000)]
    add_company(con, CIK, "ACME", tags)
    add_buy(con, CIK, "f4")
    r = val_row(con)
    assert r["fcf_ttm"] is None and "fcf_period_mismatch" in r["issues"]
    assert screen_rows(con)["ACME"]["status"] == "quarantine"


def test_c2_a_mixed_tag_software_bridge_cannot_hard_fail_fcf(con):
    tags = cheap_company()
    fy, current, prior = flow(2_100_000)
    tags[SOFTWARE] = [fy]
    tags[(GAAP, "PaymentsForSoftware", "USD")] = [current, prior]
    add_company(con, CIK, "ACME", tags)
    add_buy(con, CIK, "f4")
    r = val_row(con)
    assert r["fcf_ttm"] is None and "mixed_fcf_tags" in r["issues"]
    row = screen_rows(con)["ACME"]
    assert row["status"] == "quarantine" and "fcf" not in row["failed_filters"]


def test_c2_a_same_tag_software_bridge_still_fails_fcf(con):
    tags = cheap_company()
    tags[SOFTWARE] = flow(2_100_000)
    add_company(con, CIK, "ACME", tags)
    add_buy(con, CIK, "f4")
    assert screen_rows(con)["ACME"]["status"] == "fail"


def test_c3_a_zero_generic_flow_is_not_a_scope_issue(con):
    """FLOC: generic FY 71.8M, current 9M 0, prior 9M 71.8M: a zero TTM leg, no unknown capex."""
    tags = cheap_company()
    fy, current, prior = flow(2_000_000)
    tags[GENERIC] = [fy, dict(current, val=0), dict(prior, val=2_000_000)]
    add_company(con, CIK, "ACME", tags)
    add_buy(con, CIK, "f4")
    assert "capex_scope_unclear" not in val_row(con)["issues"]
    assert screen_rows(con)["ACME"]["status"] == "shortlist"


def test_c3_a_generic_flow_equal_to_tagged_acquisitions_is_not_a_scope_issue(con):
    tags = cheap_company()
    tags[GENERIC] = flow(3_000_000)
    tags[(GAAP, "PaymentsToAcquireBusinessesNetOfCashAcquired", "USD")] = flow(3_000_000)
    add_company(con, CIK, "ACME", tags)
    assert "capex_scope_unclear" not in val_row(con)["issues"]


def test_c3_a_generic_flow_equal_to_capex_plus_acquisitions_is_not_a_scope_issue(con):
    tags = cheap_company()
    tags[GENERIC] = flow(3_500_000)
    tags[(GAAP, "PaymentsToAcquireBusinessesNetOfCashAcquired", "USD")] = flow(3_000_000)
    add_company(con, CIK, "ACME", tags)
    assert "capex_scope_unclear" not in val_row(con)["issues"]


# --- re-check round 1 (Codex, preliminary) --------------------------------------------

ACQ = (GAAP, "PaymentsToAcquireBusinessesNetOfCashAcquired", "USD")


def legs(fy_v, cur_v, prior_v):
    fy, current, prior = flow(1)
    return [dict(fy, val=fy_v), dict(current, val=cur_v), dict(prior, val=prior_v)]


def test_r1_a_current_only_nonzero_generic_line_is_a_scope_issue(con):
    tags = cheap_company()
    _fy, current, _prior = flow(2_100_000)
    tags[GENERIC] = [dict(current, val=2_100_000)]
    add_company(con, CIK, "ACME", tags)
    add_buy(con, CIK, "f4")
    assert "capex_scope_unclear" in val_row(con)["issues"]
    assert screen_rows(con)["ACME"]["status"] == "quarantine"


def test_r1_a_current_only_zero_generic_line_is_not(con):
    tags = cheap_company()
    _fy, current, _prior = flow(2_100_000)
    tags[GENERIC] = [dict(current, val=0)]
    add_company(con, CIK, "ACME", tags)
    add_buy(con, CIK, "f4")
    assert screen_rows(con)["ACME"]["status"] == "shortlist"


def test_r1_equal_ttms_with_disagreeing_legs_do_not_clear_scope(con):
    """Generic (FY, current, prior) = (0, 2.1M, 0) and acquisitions (2.1M, 0, 0): both TTMs are
    2.1M, but the latest interim reports 2.1M generic against zero acquisitions."""
    tags = cheap_company()
    tags[GENERIC] = legs(0, 2_100_000, 0)
    tags[ACQ] = legs(2_100_000, 0, 0)
    add_company(con, CIK, "ACME", tags)
    add_buy(con, CIK, "f4")
    assert "capex_scope_unclear" in val_row(con)["issues"]
    assert screen_rows(con)["ACME"]["status"] == "quarantine"


def test_r1_matching_legs_clear_scope(con):
    tags = cheap_company()
    tags[GENERIC] = legs(2_100_000, 1_050_000, 1_050_000)
    tags[ACQ] = legs(2_100_000, 1_050_000, 1_050_000)
    add_company(con, CIK, "ACME", tags)
    add_buy(con, CIK, "f4")
    assert screen_rows(con)["ACME"]["status"] == "shortlist"
