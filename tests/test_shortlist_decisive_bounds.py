"""Quarantined rows that already fail EV/EBIT (user, 2026-12-24).

A missing input often cannot change the answer. Debt is never below zero and a share class is never
worth less than nothing, so an EV/EBIT built on zero debt, or on the listed class alone, is the
lowest the company can have (`ev_ebit_floor`). At or over the limit there, the failure is verified
and the row is a fail: LSTR is 21.8 with no debt at all. Under it, or when another input is suspect,
the row stays in quarantine. The change is one way: a row with no issues has no floor.

cheap_company: 1M shares, cash 6M, debt 1M, EBIT 3M. At zero debt EV/EBIT is (mcap - 6M) / 3M, so
the limit of 6 is a $24M market cap.
"""
from datetime import date

import pytest

from src.screen import Filters
from tests.test_failure_modes import CIK
from tests.test_m11_cover_shares import A, B, COVER, no_cover_company, read
from tests.test_m4_screen import (DEI, GAAP, add_buy, add_company, annual, cheap_company, con, flow, inst,  # noqa: F401
                                  screen_rows)

CASH = (GAAP, "CashAndCashEquivalentsAtCarryingValue", "USD")
DEBT = (GAAP, "LongTermDebt", "USD")
EBIT = (GAAP, "OperatingIncomeLoss", "USD")


def row(con, tags, price, filters=Filters(), **kw):
    add_company(con, CIK, "ACME", tags, price_now=price, **kw)
    add_buy(con, CIK, "f4", price=price)              # a buy far from the close is not counted
    return screen_rows(con, filters=filters)["ACME"]


def held(r):
    return r["status"] == "quarantine" and r["failed_filters"] == []


# --- debt: at zero it is as low as it can be -------------------------------------------------

def test_missing_debt_at_the_limit_with_no_debt_at_all_is_a_fail(con):
    r = row(con, cheap_company(debt=False), 24.0)
    assert r["issues"] == ["missing_debt"] and r["ev_ebit"] is None
    assert r["ev_ebit_floor"] == pytest.approx(6.0)
    assert r["status"] == "fail" and r["failed_filters"] == ["ev_ebit"] and r["suspect_failed_filters"] == []


def test_missing_debt_under_the_limit_stays_in_quarantine(con):
    r = row(con, cheap_company(debt=False), 23.9)
    assert r["ev_ebit_floor"] == pytest.approx(17.9 / 3)
    assert held(r)


def test_a_stale_debt_failure_that_holds_at_zero_debt_is_verified(con):
    tags = cheap_company()
    tags[DEBT] = [inst("2024-03-31", 1_000_000, filed="2024-05-01", accn="q1")]
    r = row(con, tags, 24.0)
    assert r["issues"] == ["stale_debt"]
    assert r["status"] == "fail" and r["failed_filters"] == ["ev_ebit"] and r["suspect_failed_filters"] == []


def test_a_failure_that_needs_the_stale_debt_is_not_verified(con):
    """EV/EBIT 15.3 on a 40M line that may be repaid, 2.0 without it."""
    tags = cheap_company()
    tags[DEBT] = [inst("2024-03-31", 40_000_000, filed="2024-05-01", accn="q1")]
    r = row(con, tags, 12.0)
    assert r["ev_ebit"] > 6 and r["ev_ebit_floor"] == pytest.approx(2.0)
    assert held(r) and "ev_ebit" in r["suspect_failed_filters"]


def test_noncontrolling_interest_counts_in_the_floor(con):
    tags = cheap_company(debt=False)
    tags[(GAAP, "MinorityInterest", "USD")] = [inst("2024-06-30", 1_000_000)]
    r = row(con, tags, 23.0)
    assert r["ev_ebit_floor"] == pytest.approx(6.0) and r["failed_filters"] == ["ev_ebit"]


def stale_cash(tags):
    tags[CASH] = [inst("2024-03-31", 6_000_000, filed="2024-05-01", accn="q1")]
    tags[(GAAP, "StockholdersEquity", "USD")] = [inst("2024-06-30", 9_000_000)]


def no_cash(tags):
    del tags[CASH]


def old_count(tags):
    tags[COVER] = [inst("2023-07-25", 1_000_000, filed="2023-08-01", accn="q0")]


def old_ebit(tags):
    tags[EBIT] = [annual(3_000_000)]


@pytest.mark.parametrize("spoil, issue", [(stale_cash, "stale_cash"), (no_cash, "missing_cash"),
                                          (old_count, "stale_shares"), (old_ebit, "stale_financials")])
def test_zero_debt_proves_nothing_when_another_input_is_suspect(con, spoil, issue):
    tags = cheap_company(debt=False)
    spoil(tags)
    r = row(con, tags, 29.0)
    assert {"missing_debt", issue} <= set(r["issues"])
    assert held(r)


def test_zero_debt_proves_nothing_on_an_old_quote(con):
    r = row(con, cheap_company(debt=False), 29.0, close_on_as_of=False)
    assert "stale_price" in r["issues"] or "price_feed_stale" in r["issues"]
    assert held(r)


def test_with_the_ev_ebit_filter_off_the_floor_fails_nothing(con):
    r = row(con, cheap_company(debt=False), 29.0, filters=Filters(max_ev_ebit=None))
    assert held(r)


@pytest.mark.parametrize("price, status", [(12.0, "shortlist"), (29.0, "fail")])
def test_a_row_with_no_issues_has_no_floor(con, price, status):
    r = row(con, cheap_company(), price)
    assert r["issues"] == [] and r["ev_ebit_floor"] is None and r["status"] == status


# --- share classes: the listed class alone is as low as the market cap can be ----------------

TITLE = "Class A common stock, par value $0.001"


def cover_title(con, title=TITLE, accn="q2", kind="common", symbol="ACME", filed="2024-08-01"):
    con.execute("INSERT INTO security_reads VALUES (?, ?, CAST(? AS DATE), 'ok', NULL, now(), 4)", [CIK, accn, filed])
    con.execute("INSERT INTO security_covers VALUES (?, ?, ?, ?, ?)", [CIK, accn, symbol, title, kind])


def classes(con, a=2_000_000, b=1_000_000, symbols=((None, "ACME"),), day="2024-07-25", tags=None, price=12.0,
            **kw):
    """EV/EBIT on class A alone: (a x 12 + 1M debt - 6M cash) / 3M, so 2M shares give 6.33."""
    read(con, [(A, a, day), (B, b, day)], list(symbols))
    return row(con, tags or no_cover_company(), price, **kw)


def test_the_listed_class_alone_over_the_limit_is_a_fail(con):
    cover_title(con)
    r = classes(con)
    assert set(r["issues"]) == {"missing_shares", "multi_class_unverified"}
    assert r["mcap"] is None and r["ev_ebit"] is None             # the count is still not a market cap
    assert r["ev_ebit_floor"] == pytest.approx(19 / 3)
    assert r["status"] == "fail" and r["failed_filters"] == ["ev_ebit"]


def test_a_symbol_tagged_on_its_class_needs_no_title(con):
    r = classes(con, symbols=[(A, "ACME"), (B, "ACMEB")])
    assert r["status"] == "fail" and r["failed_filters"] == ["ev_ebit"]


TAGGED = [(A, "ACME"), (B, "ACMEB")]


@pytest.mark.parametrize("title", ["Class B common stock, par value $0.001",
                                   "Class A common stock, convertible into Class B common stock"])
def test_a_tagged_symbol_whose_own_cover_title_names_another_class_proves_nothing(con, title):
    """Codex C1: tagged on class A (6.33, a fail), titled class B in the same filing (2.33)."""
    cover_title(con, title)
    r = classes(con, symbols=TAGGED)
    assert r["ev_ebit_floor"] is None and held(r)


@pytest.mark.parametrize("title", ["Class AA common stock, par value $0.001", "Class A-1 common stock", "Class 1 common stock",
                                   "Classes A and B common stock", "Class A and B common stock", "Class A/B common stock"])
def test_a_title_naming_a_class_that_is_not_the_tagged_one_letter_proves_nothing(con, title):
    """Codex C2: each names a class, and it is not plainly class A, the class the symbol is tagged on."""
    cover_title(con, title)
    r = classes(con, symbols=TAGGED)
    assert r["ev_ebit_floor"] is None and held(r)


@pytest.mark.parametrize("member, title, status", [
    ("acme:ClassAACommonStockMember", "Class AA common stock", "fail"), ("acme:ClassAACommonStockMember", TITLE, "quarantine"),
    ("acme:ClassAAMember", TITLE, "quarantine"), ("acme:OrdinaryMember", TITLE, "quarantine"),
    ("acme:OrdinaryMember", "Common stock, the only listed class", "quarantine")])
def test_the_whole_class_name_is_compared_on_both_sides(con, member, title, status):
    cover_title(con, title)
    read(con, [(member, 2_000_000, "2024-07-25"), (B, 1_000_000, "2024-07-25")], [(member, "ACME"), (B, "ACMEB")])
    assert row(con, no_cover_company(), 12.0)["status"] == status


def test_the_contradiction_is_seen_through_the_symbols_punctuation(con):
    cover_title(con, "Class B common stock, par value $0.001", symbol="AC.ME")
    r = classes(con, symbols=TAGGED)
    assert r["ev_ebit_floor"] is None and held(r)


def test_a_tagged_symbol_its_own_cover_calls_preferred_proves_nothing(con):
    """A later cover calls the symbol common, so the security check alone does not hold the row."""
    cover_title(con, "Series A preferred stock", kind="preferred")
    cover_title(con, "Common stock", accn="later", filed="2024-08-20")
    r = classes(con, symbols=TAGGED)
    assert "priced_security_not_common" not in r["issues"]
    assert r["ev_ebit_floor"] is None and held(r)


@pytest.mark.parametrize("title, accn", [(TITLE, "q2"), ("Common stock, par value $0.001", "q2"),
                                         ("Class B common stock, par value $0.001", "k")])
def test_a_tagged_symbol_stands_when_its_own_cover_does_not_contradict_it(con, title, accn):
    """The third title is from another filing: it says nothing about this one."""
    cover_title(con, title, accn=accn)
    r = classes(con, symbols=TAGGED)
    assert r["ev_ebit_floor"] == pytest.approx(19 / 3) and r["failed_filters"] == ["ev_ebit"]


@pytest.mark.parametrize("title, status", [(TITLE, "fail"),
                                           ("Class B common stock, par value $0.001", "quarantine")])
def test_a_filers_own_class_member_is_compared_by_its_letter(con, title, status):
    own = "acme:ClassACommonStockMember"
    cover_title(con, title)
    read(con, [(own, 2_000_000, "2024-07-25"), (B, 1_000_000, "2024-07-25")], [(own, "ACME"), (B, "ACMEB")])
    assert row(con, no_cover_company(), 12.0)["status"] == status


def test_the_unlisted_class_is_never_counted(con):
    cover_title(con)
    r = classes(con, a=1_000_000, b=100_000_000)
    assert r["ev_ebit_floor"] == pytest.approx(7 / 3) and held(r)


def test_both_unknowns_together_use_the_listed_class_and_no_debt(con):
    cover_title(con)
    tags = no_cover_company()
    del tags[DEBT]
    r = classes(con, tags=tags)
    assert {"missing_debt", "multi_class_unverified"} <= set(r["issues"])
    assert r["ev_ebit_floor"] == pytest.approx(6.0) and r["status"] == "fail"


def test_a_split_after_the_count_puts_it_on_the_price_basis(con):
    """1M shares counted on 07-25, split 2-for-1 on 08-10, priced at $12 after it."""
    con.execute("INSERT INTO splits (cik, ex_date, ratio, source) VALUES (?, DATE '2024-08-10', 2, 't')", [CIK])
    cover_title(con)
    r = classes(con, a=1_000_000)
    assert r["ev_ebit_floor"] == pytest.approx(19 / 3) and r["status"] == "fail"


@pytest.mark.parametrize("title", [None, "Common Stock, par value $0.001",
                                   "Class A common stock, convertible into Class B common stock",
                                   "Class C common stock, par value $0.001"])
def test_a_title_that_does_not_name_one_counted_class_proves_nothing(con, title):
    if title:
        cover_title(con, title)
    r = classes(con)
    assert r["ev_ebit_floor"] is None and held(r)


def test_a_title_from_another_filing_proves_nothing(con):
    cover_title(con, accn="k")
    assert held(classes(con))


def test_a_count_dated_after_its_filing_window_proves_nothing(con):
    cover_title(con)
    assert held(classes(con, day="2024-08-20"))


def test_two_disagreeing_counts_of_the_listed_class_prove_nothing(con):
    cover_title(con)
    read(con, [(A, 2_000_000, "2024-07-25"), (A, 3_000_000, "2024-07-26"), (B, 1, "2024-07-25")], [(None, "ACME")])
    r = row(con, no_cover_company(), 12.0)
    assert "multi_class_unverified" in r["issues"] and held(r)


def test_two_symbols_of_the_same_name_on_two_classes_prove_nothing(con):
    cover_title(con)
    assert held(classes(con, symbols=[(A, "ACME"), (B, "ACME")]))


def test_a_symbol_on_two_classes_is_not_settled_by_the_one_usable_count(con):
    """Class B's count disagrees with itself, so only class A's is usable; the symbol may still be B's."""
    read(con, [(A, 2_000_000, "2024-07-25"), (B, 1_000_000, "2024-07-25"), (B, 1_000_001, "2024-07-26")],
         [(A, "ACME"), (B, "ACME")])
    r = row(con, no_cover_company(), 12.0)
    assert r["ev_ebit_floor"] is None and held(r)


def test_a_proved_single_class_keeps_its_market_cap_and_has_no_floor(con):
    cover_title(con)
    read(con, [(A, 1_000_000, "2024-07-25")], [(None, "ACME")])
    r = row(con, no_cover_company(), 12.0)
    assert r["mcap"] == pytest.approx(12_000_000) and r["ev_ebit_floor"] is None and r["status"] == "shortlist"
