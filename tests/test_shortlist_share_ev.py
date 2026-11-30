"""Shortlist fix 2: share count and EV sanity (shortlist review 2026-11-28, Claude S1-S3, Codex S4).

A cheap-looking EV/EBIT can come from a broken share count: QVCG's cover count of 1 share, a
balance-sheet count of one class (MIR), or an EV at or below zero. Each must quarantine, not pass.
"""
from tests.test_failure_modes import CIK
from tests.test_m4_screen import (DEI, GAAP, add_buy, add_company, cheap_company, con, inst,  # noqa: F401
                                  screen_rows, val_row)

COVER = (DEI, "EntityCommonStockSharesOutstanding", "shares")
CASH = (GAAP, "CashAndCashEquivalentsAtCarryingValue", "USD")


def status_and_issues(con):
    add_buy(con, CIK, "f4")
    return screen_rows(con)["ACME"]["status"], val_row(con)["issues"]


def test_baseline_is_shortlisted_with_no_sanity_issue(con):
    add_company(con, CIK, "ACME", cheap_company())
    status, issues = status_and_issues(con)
    assert status == "shortlist"
    assert not {"implausible_shares", "nonpositive_ev", "one_class_shares"} & set(issues)


def test_a_cover_count_of_one_share_is_implausible(con):
    """QVCG: dei cover count 1 for 2026-06-30 (SEC-confirmed), mcap $7.98, EV negative."""
    tags = cheap_company()
    tags[COVER] = [inst("2024-07-25", 1)]
    add_company(con, CIK, "ACME", tags)
    status, issues = status_and_issues(con)
    assert status == "quarantine" and "implausible_shares" in issues and "nonpositive_ev" in issues


def test_a_market_cap_under_one_million_is_implausible(con):
    tags = cheap_company()
    tags[COVER] = [inst("2024-07-25", 50_000)]          # $600k at $12
    add_company(con, CIK, "ACME", tags)
    assert "implausible_shares" in val_row(con)["issues"]


def test_cash_above_market_cap_plus_debt_is_a_nonpositive_ev(con):
    tags = cheap_company()
    tags[CASH] = [inst("2024-06-30", 20_000_000)]       # EV = 12M + 1M - 20M < 0
    add_company(con, CIK, "ACME", tags)
    status, issues = status_and_issues(con)
    assert val_row(con)["ev"] < 0
    assert status == "quarantine" and "nonpositive_ev" in issues and "implausible_shares" not in issues


def test_a_fresh_one_class_balance_sheet_count_is_an_issue(con):
    """MIR: a current balance-sheet count of one class prices the whole company too low."""
    add_company(con, CIK, "ACME", cheap_company(shares_tag=(GAAP, "CommonStockSharesOutstanding")))
    status, issues = status_and_issues(con)
    assert val_row(con)["multi_class_risk"] is True
    assert status == "quarantine" and "one_class_shares" in issues and "stale_shares" not in issues


def test_missing_shares_is_not_also_one_class(con):
    tags = cheap_company()
    del tags[COVER]
    add_company(con, CIK, "ACME", tags)
    issues = val_row(con)["issues"]
    assert "missing_shares" in issues and "one_class_shares" not in issues
