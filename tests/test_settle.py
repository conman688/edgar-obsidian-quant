"""Quarantine helper: what to read by hand for each quarantined company, and where."""
import re
from datetime import date
from decimal import Decimal

import pytest

from src.db.queries.fundamentals import MIN_MCAP
from src.db.schema import connect
from src.obsidian.sync import _env, sync_vault
from src.screen import Filters
from src.settle import helper, settle
from tests.test_failure_modes import CIK
from tests.test_m4_screen import AS_OF, DEI, GAAP, add_buy, add_company, cheap_company, inst, screen_rows

COVER = (DEI, "EntityCommonStockSharesOutstanding", "shares")


def row(**kw):
    """Market cap 12M at $12, cash 6M, EBIT 3M: the screen's cheap company with no debt figure."""
    return {"ticker": "ACME", "cik": 7, "status": "quarantine", "issues": ["missing_debt"], "issue_checks": None,
            "mcap": 12e6, "close_raw": 12.0, "shares_adj": 1e6, "shares_period_end": date(2024, 7, 25), "cash_like": 6e6,
            "debt": None, "debt_period_end": None, "ebit_ttm": 3e6, "nci": 0.0, "nci_redeemable": 0.0, "cover_classes": None,
            "sources": [{"item": "cash", "tag": "Cash", "period_end": date(2024, 6, 30), "accns": ["0000000007-24-000002"]}]} | kw


def limits(r, f=Filters()):
    """(low, passes at low, high, passes at high)"""
    s = settle(r, f)
    return tuple(s[k] for k in ("low", "low_in", "high", "high_in"))


def test_a_missing_debt_figure_gets_the_most_debt_that_still_passes():
    assert settle(row(), Filters())["kind"] == "debt"
    assert limits(row()) == (0, True, 9e6, True)                            # net debt at 25% of 12M passes, plus 6M cash
    assert limits(row(ebit_ttm=2e6)) == (0, True, 6e6, False)               # EV/EBIT at 6 does not pass
    assert limits(row(ebit_ttm=2e6, nci=1e6, nci_redeemable=2e6)) == (0, True, 3e6, False)


def test_the_limits_are_the_screens_own():
    assert limits(row(), Filters(max_net_debt_to_mcap=0.4))[2:] == (10.8e6, True)
    assert limits(row(), Filters(max_net_debt_to_mcap=0.5))[2:] == (12e6, False)      # both limits are 12M: the stricter one
    assert limits(row(), Filters(max_ev_ebit=3.0))[2:] == (3e6, False)
    assert settle(row(), Filters(max_ev_ebit=None, max_net_debt_to_mcap=None)) is None


def test_missing_shares_get_the_market_cap_that_still_passes():
    r = row(issues=["missing_shares", "multi_class_unverified"], mcap=None, shares_adj=None, debt=9e6)
    assert settle(r, Filters())["kind"] == "shares"
    assert limits(r) == (12e6, True, 15e6, False)                           # net debt 3M is 25% of 12M; EV/EBIT is 6 at 15M
    assert limits(r | {"debt": 1e6}) == (5e6, False, 23e6, False)           # EV is zero at 5M
    assert limits(r | {"debt": 1e6, "cash_like": 1e6}) == (MIN_MCAP, True, 18e6, False)     # the screen's own least market cap


def test_ev_must_stay_above_zero():
    """Codex C1: with more cash than market cap, too little debt leaves EV at or below zero, which the screen holds."""
    r = row(mcap=20.0, ebit_ttm=10.0, cash_like=100.0)
    assert limits(r) == (80, False, 105, True) and not settle(r, Filters())["fails"]
    assert limits(row(mcap=20.0, ebit_ttm=10.0, cash_like=20.0))[:2] == (0, False)      # no debt at all is EV zero
    shares = row(issues=["missing_shares"], mcap=None, shares_adj=None, cash_like=60e6, debt=1e6)
    assert limits(shares) == (59e6, False, 77e6, False)


def test_one_value_that_passes_is_not_a_failure():
    """Codex C1: no net debt allowed and no cash: debt of exactly zero passes."""
    r = row(mcap=20.0, ebit_ttm=10.0, cash_like=0.0)
    assert limits(r, Filters(max_net_debt_to_mcap=0)) == (0, True, 0, True)
    assert not settle(r, Filters(max_net_debt_to_mcap=0))["fails"]
    assert settle(row(mcap=60.0, ebit_ttm=10.0, cash_like=0.0), Filters())["fails"]     # EV/EBIT is 6 with no debt
    nothing = row(issues=["missing_shares"], mcap=None, shares_adj=None, debt=7e6)
    assert settle(nothing, Filters(max_net_debt_to_mcap=0))["fails"]                    # net debt, and none is allowed


def test_the_limits_are_where_the_screen_changes_its_mind():
    """One real screen: each company sits exactly on a limit, or one step beyond it."""
    con, debt, cover = connect(":memory:"), (GAAP, "LongTermDebt", "USD"), (DEI, "EntityCommonStockSharesOutstanding", "shares")
    cases = {"NDON": (12.0, 9_000_000, 1_000_000, "shortlist"), "NDOVER": (12.0, 9_000_001, 1_000_000, "fail"),
             "EVON": (20.0, 4_000_000, 1_000_000, "fail"), "EVUNDER": (20.0, 3_999_999, 1_000_000, "shortlist"),
             "ZEROEV": (12.0, 1_200_000, 400_000, "quarantine"), "ABOVE": (12.0, 1_200_001, 400_000, "shortlist"),
             "FEWEST": (12.0, 9_000_000, 1_000_000, "shortlist"), "FEWER": (12.0, 9_000_000, 999_999, "fail"),
             "MOST": (12.0, 9_000_000, 1_249_999, "shortlist"), "MORE": (12.0, 9_000_000, 1_250_000, "fail")}
    for i, (ticker, (price, owed, shares, _)) in enumerate(cases.items()):
        tags = cheap_company()
        tags[debt], tags[cover] = [inst("2024-06-30", owed)], [inst("2024-07-25", shares)]
        add_company(con, CIK + i, ticker, tags, price_now=price)
        add_buy(con, CIK + i, f"f4-{ticker}", price=price)
    rows = screen_rows(con)
    assert {t: rows[t]["status"] for t in cases} == {t: want for t, (*_, want) in cases.items()}
    for ticker, (price, owed, shares, want) in cases.items():
        got = rows[ticker]
        for issues, value in ((["missing_debt"], got["debt"]), (["missing_shares"], got["mcap"])):
            s = settle(got | {"issues": issues}, Filters())
            inside = (value > s["low"] or value == s["low"] and s["low_in"]) and (value < s["high"] or value == s["high"] and s["high_in"])
            assert inside is (want == "shortlist"), (ticker, issues, s)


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
        "one": ["ACME"], "fails": ["OVER"], "several": ["MANY"], "no_annual": ["NEW"], "foreign": ["FRGN"]}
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


@pytest.mark.parametrize("kw, text", [
    ({}, "at most $9,000,000"),
    ({"ebit_ttm": 2e6}, "under $6,000,000"),
    ({"mcap": 20e6, "cash_like": 100e6, "ebit_ttm": 10e6}, "over $80,000,000 and at most $105,000,000"),
    ({"issues": ["missing_shares"], "mcap": None, "shares_adj": None, "debt": 9e6},
     "a market cap of $12,000,000 or more and under $15,000,000, all classes together, and at least 1,000 shares; "
     "that is 1,000,000 to 1,249,999 shares if every class is worth $12.00"),
    ({"issues": ["missing_shares"], "mcap": None, "shares_adj": None, "debt": 1e6}, "a market cap over $5,000,000 and under $23,000,000, "
     "all classes together, and at least 1,000 shares; that is 416,667 to 1,916,666 shares if every class is worth $12.00")],
    ids=["at most", "under", "over", "market cap", "market cap over"])
def test_the_page_says_whether_the_limit_itself_passes(kw, text):
    [x] = helper([row(**kw)], Filters())["one"]
    assert x["passes"] == text


@pytest.mark.parametrize("kw, text, inside, outside", [
    ({"mcap": 20e6, "cash_like": 0.0, "ebit_ttm": (20e6 + 123.40) / 6}, "under $123.40", 123.39, 123.40),
    ({"cash_like": 2_000_000.50}, "at most $5,000,000.50", 5_000_000.50, 5_000_000.51),
    ({"mcap": 12_000_000.02}, "at most $9,000,000", 9_000_000.00, 9_000_000.01),                    # the limit is 9,000,000.005
    ({"mcap": 20e6, "cash_like": 0.0, "ebit_ttm": (20e6 + 123.405) / 6}, "at most $123.40", 123.40, 123.41),
    ({"mcap": 20.0, "cash_like": 100.005, "ebit_ttm": 10.0}, "$80.01 or more and at most $105", 80.01, 80.00)])
def test_an_amount_in_cents_is_on_the_right_side_of_the_limit_shown(kw, text, inside, outside):
    """Codex C3: "under $123" left out $123, which passes. A limit between two cents becomes the last cent that passes."""
    r = row(**kw)
    assert helper([r], Filters())["one"][0]["passes"] == text
    s = settle(r, Filters())
    ok = [(s["low"] < x or s["low_in"] and x == s["low"]) and (x < s["high"] or s["high_in"] and x == s["high"]) for x in (inside, outside)]
    assert ok == [True, False]


def test_the_least_share_count_is_said_beside_the_market_cap():
    """Codex C4: 999 shares at $2,000 are a market cap in the range, and the screen refuses the count."""
    r = row(issues=["missing_shares"], mcap=None, shares_adj=None, debt=1e6, cash_like=1e6, close_raw=2000.0)
    assert helper([r], Filters())["one"][0]["passes"] == (
        "a market cap of $1,000,000 or more and under $18,000,000, all classes together, and at least 1,000 shares; "
        "that is 1,000 to 8,999 shares if every class is worth $2,000.00")
    assert helper([r | {"close_raw": 20_000.0}], Filters())["one"][0]["passes"] == (
        "a market cap of $1,000,000 or more and under $18,000,000, all classes together, and at least 1,000 shares; "
        "no such count fits if every class is worth $20,000.00")
    r = row(issues=["missing_shares"], mcap=None, shares_adj=None, debt=1e6, close_raw=10.0)          # over $5M and under $23M
    assert "that is 500,001 to 2,299,999 shares" in helper([r], Filters())["one"][0]["passes"]


@pytest.mark.parametrize("close, shown, price", [(5.125, "$5.125", "5.125"), (5.1234, "$5.1234", "5.1234"), (37.91999816894531, "$37.92", "37.92"),
                                                 (12.0, "$12.00", "12"), (0.0003000000142492354, "$0.0003", "0.0003")])
def test_the_share_counts_belong_to_the_price_shown(close, shown, price):
    """Codex C5: counts for $5.125 beside "$5.12". A stored close is a rounded float: 37.92 is on file as 37.91999816894531."""
    r = row(issues=["missing_shares"], mcap=None, shares_adj=None, debt=1e6, cash_like=1e6, close_raw=close)      # $1M or more, under $18M
    text = helper([r], Filters())["one"][0]["passes"]
    assert text.endswith(f"if every class is worth {shown}")
    n, m = (int(x.replace(",", "")) for x in re.search(r"that is ([\d,]+) to ([\d,]+) shares", text).groups())
    fits = [1_000_000 <= count * Decimal(price) < 18_000_000 for count in (n - 1, n, m, m + 1)]
    assert fits == [False, True, True, False]


def test_the_share_counts_belong_to_the_limits_shown():
    """A market cap limit of $18,000,000.005 is shown as "at most $18,000,000", so the count worth exactly that is in."""
    r = row(issues=["missing_shares"], mcap=None, shares_adj=None, debt=1e6, cash_like=1e6, ebit_ttm=3e6 + 0.005 / 6)
    text = helper([r], Filters())["one"][0]["passes"]
    assert "and at most $18,000,000, " in text and "to 1,500,000 shares if every class is worth $12.00" in text


def test_a_price_under_a_hundredth_of_a_cent_does_not_stop_the_page():
    r = row(issues=["missing_shares"], mcap=None, shares_adj=None, debt=1e6, cash_like=1e6, close_raw=0.00002)
    assert helper([r], Filters())["one"][0]["passes"].endswith("that is 10,000,000,000 to 179,999,999,999 shares if every class is worth $0.0001")


def test_a_limit_no_number_can_meet_does_not_stop_the_page():
    """No net debt allowed, and there is some: no market cap is high enough."""
    r = row(issues=["missing_shares"], mcap=None, shares_adj=None, debt=7e6)
    assert [x["ticker"] for x in helper([r], Filters(max_net_debt_to_mcap=0))["fails"]] == ["ACME"]


@pytest.mark.parametrize("shares, held", [(999, True), (1_000, False)])
def test_the_screen_refuses_fewer_shares_than_the_page_says(shares, held):
    con = connect(":memory:")
    tags = cheap_company() | {COVER: [inst("2024-07-25", shares)]}
    add_company(con, CIK, "ACME", tags, 2000.0)
    r = screen_rows(con)["ACME"]
    assert ("implausible_shares" in r["issues"]) is held


def test_missing_annual_figures_are_not_called_a_missing_report():
    """Codex C2: a 10-K can be on file and its figures not loaded, or not usable."""
    r = row(issues=["missing_ebit"], issue_checks=[{"issue": "missing_ebit", "reason": "no_annual_in_stored_facts", "candidates": None}])
    text = _env().get_template("quarantine.md.j2").render(as_of=AS_OF, f=Filters(), h=helper([r], Filters()), n=1, link={7: "ACME"})
    part = text.split("## No annual figures stored (1)")[1]
    assert "[[ACME]]" in part and "does not show whether a 10-K was filed" in part
    assert "first annual report" not in text and "exists yet" not in text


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
    assert "EV above zero, EV/EBIT under 6.0 and net debt at or under 25.0% of market cap" in text and "\n\n## One number" in text
    assert "| [[ACME]] | total debt" in text and "| at most $9,000,000 |" in text
    assert "| [[NOCOVER]] | shares of every class" in text and "under $23,000,000, all classes together" in text and "to 1,916,666 shares" in text
    assert "[[Quarantine]]" in (tmp_path / "Dashboard.md").read_text()


def test_the_page_says_so_when_nothing_is_quarantined():
    text = _env().get_template("quarantine.md.j2").render(as_of=AS_OF, f=Filters(), h=helper([], Filters()), n=0, link={})
    assert "No company is quarantined on 2024-09-03" in text and "## " not in text
