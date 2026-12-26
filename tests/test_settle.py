"""Quarantine helper: what to read by hand for each quarantined company, and where."""
from datetime import date

import pytest

from src.db.schema import connect
from src.obsidian.sync import _env, sync_vault
from src.screen import Filters
from src.settle import helper, settle
from tests.test_failure_modes import CIK
from tests.test_m4_screen import AS_OF, DEI, add_buy, add_company, cheap_company

COVER = (DEI, "EntityCommonStockSharesOutstanding", "shares")


def row(**kw):
    """Market cap 12M at $12, cash 6M, EBIT 3M: the screen's cheap company with no debt figure."""
    return {"ticker": "ACME", "cik": 7, "status": "quarantine", "issues": ["missing_debt"], "issue_checks": None,
            "mcap": 12e6, "close_raw": 12.0, "shares_adj": 1e6, "shares_period_end": date(2024, 7, 25), "cash_like": 6e6,
            "debt": None, "debt_period_end": None, "ebit_ttm": 3e6, "nci": 0.0, "nci_redeemable": 0.0, "cover_classes": None,
            "sources": [{"item": "cash", "tag": "Cash", "period_end": date(2024, 6, 30), "accns": ["0000000007-24-000002"]}]} | kw


def test_a_missing_debt_figure_gets_the_most_debt_that_still_passes():
    s = settle(row(), Filters())
    assert s["kind"] == "debt" and s["high"] == pytest.approx(9e6)          # net debt 25% of 12M, plus 6M cash
    assert settle(row(ebit_ttm=2e6), Filters())["high"] == pytest.approx(6e6)   # EV under 6 x 2M
    assert settle(row(ebit_ttm=2e6, nci=1e6, nci_redeemable=2e6), Filters())["high"] == pytest.approx(3e6)


def test_the_limits_are_the_screens_own():
    assert settle(row(), Filters(max_net_debt_to_mcap=0.5))["high"] == pytest.approx(12e6)
    assert settle(row(), Filters(max_ev_ebit=3.0))["high"] == pytest.approx(3e6)
    assert settle(row(), Filters(max_ev_ebit=None, max_net_debt_to_mcap=None)) is None


def test_a_missing_share_count_gets_the_counts_that_still_pass():
    r = row(issues=["missing_shares", "multi_class_unverified"], mcap=None, shares_adj=None, debt=9e6)
    s = settle(r, Filters())
    assert s["kind"] == "shares" and s["low"] == pytest.approx(1e6) and s["high"] == pytest.approx(1.25e6)
    assert settle(r | {"debt": 1e6}, Filters())["low"] == 0


def test_a_number_that_cannot_change_the_answer_is_said():
    assert not settle(row(), Filters())["fails"]
    assert settle(row(ebit_ttm=1e6), Filters())["fails"]                    # EV is 6M with no debt at all: not under 6 x 1M
    assert settle(row(issues=["missing_shares"], debt=30e6), Filters())["fails"]    # no count passes both limits


def test_two_unknowns_or_another_doubt_give_no_limit():
    assert settle(row(issues=["missing_debt", "missing_cash"], cash_like=None), Filters()) is None
    assert settle(row(issues=["missing_debt", "stale_shares"]), Filters()) is None
    assert settle(row(issues=["stale_debt", "ticker_change"], debt=5e6), Filters()) is None      # each figure is on file


def test_every_company_is_in_one_group_and_nothing_else_is():
    foreign = row(cik=1, ticker="FRGN", issues=["foreign_filer", "missing_debt"])
    new = row(cik=2, ticker="NEW", issues=["missing_ebit"],
              issue_checks=[{"issue": "missing_ebit", "reason": "no_annual_in_stored_facts", "candidates": None}])
    several = row(cik=3, ticker="MANY", issues=["missing_cash", "stale_debt", "missing_debt", "ticker_change"])
    fails = row(cik=4, ticker="OVER", ebit_ttm=1e6)
    h = helper([row(), foreign, new, several, fails, row(cik=5, ticker="GOOD", status="shortlist", issues=[])], Filters())
    assert {k: [x["ticker"] for x in v] for k, v in h.items()} == {
        "one": ["ACME"], "fails": ["OVER"], "several": ["MANY"], "new": ["NEW"], "foreign": ["FRGN"]}
    assert h["several"][0]["read"] == ["cash and short-term investments: balance sheet", "total debt: balance sheet and debt note"]
    assert h["several"][0]["other"] == ["ticker_change"]


def test_the_link_opens_the_newest_filing_and_falls_back_to_the_filing_list():
    old = {"item": "debt", "tag": "Debt", "period_end": date(2018, 11, 3), "accns": ["0000000007-19-000009"]}
    r = row(sources=[old, *row()["sources"]])
    assert "cik=7&accession_number=0000000007-24-000002" in helper([r], Filters())["one"][0]["url"]
    assert "CIK=0000000007" in helper([row(sources=None)], Filters())["one"][0]["url"]


def test_what_is_on_file_is_shown_beside_the_number():
    stale = row(issues=["stale_debt"], debt=5e6, debt_period_end=date(2018, 11, 3), issue_checks=[
        {"issue": "stale_debt", "reason": "tag_candidates",
         "candidates": [{"kind": "total", "tag": "DebtInstrumentCarryingAmount", "value": 4e6, "accn": "a", "period_end": date(2024, 6, 30)}]}])
    assert helper([stale], Filters())["one"][0]["on_file"] == [
        (None, 5e6, date(2018, 11, 3)), ("DebtInstrumentCarryingAmount", 4e6, date(2024, 6, 30))]
    classes = row(issues=["missing_shares"], mcap=None, shares_adj=None, debt=1e6, cover_classes=[
        {"member": "us-gaap:CommonClassAMember", "shares": 1_000_000.0, "symbols": None, "dei_date": date(2024, 7, 25)}])
    assert helper([classes], Filters())["one"][0]["on_file"] == [("CommonClassA", 1e6, date(2024, 7, 25))]


def test_a_sync_writes_the_page_and_the_dashboard_links_it(tmp_path):
    con = connect(":memory:")
    add_company(con, CIK, "ACME", cheap_company(debt=False))
    add_buy(con, CIK, "f4-acme")
    tags = cheap_company()
    del tags[COVER]
    add_company(con, 4000, "NOCOVER", tags)
    add_buy(con, 4000, "f4-nocover")
    sync_vault(con, tmp_path, AS_OF)
    text = (tmp_path / "Quarantine.md").read_text()
    assert "2 companies" in text and "Nothing read here changes the screen" in text
    assert "EV/EBIT under 6.0 and net debt at or under 25.0% of market cap" in text and "\n\n## One number" in text
    assert "| [[ACME]] | total debt" in text and "under $9.0M" in text
    assert "| [[NOCOVER]] | shares of every class" in text and "under 1,916,667 shares" in text
    assert "[[Quarantine]]" in (tmp_path / "Dashboard.md").read_text()


def test_the_page_says_so_when_nothing_is_quarantined():
    text = _env().get_template("quarantine.md.j2").render(as_of=AS_OF, f=Filters(), h=helper([], Filters()), n=0, link={})
    assert "No company is quarantined on 2024-09-03" in text and "## " not in text
