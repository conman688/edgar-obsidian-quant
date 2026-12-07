"""ROADMAP M13 item 10, fix 8: an insider trade's price is checked against the latest close on or
before its trade date, within 5 days, on the trade date's share basis.

The check was skipped when the trade date itself had no close: 70 live buys were priced far from
every close of the 5 days before (MESO: $1.42 against $14.81) and still counted. With no close in
the 5 days the price still cannot be checked, and the trade counts, as before.

The fixture company (tests.test_m4_screen) closes at $12 on 2024-08-15 and 2024-08-30.
"""
from datetime import date

import pytest

from src.db.queries import conviction_buys_sql, insider_sells_sql
from tests.test_failure_modes import CIK
from tests.test_m4_screen import AS_OF, add_company, cheap_company, con  # noqa: F401
from tests.test_m12_insider_sells import add_txn


@pytest.fixture
def db(con):
    add_company(con, CIK, "ACME", cheap_company())
    return con


def close(con, d: str, px: float):
    con.execute("INSERT INTO prices (cik, ticker, price_date, close_raw, source) VALUES (?, 'ACME', ?, ?, 't')",
                [CIK, date.fromisoformat(d), px])


def buys(con, as_of=AS_OF) -> list[tuple]:
    return con.execute(f"SELECT accn, price FROM ({conviction_buys_sql(30)}) ORDER BY accn", {"as_of": as_of}).fetchall()


def buy(con, accn, d, price, owner=501):
    add_txn(con, accn, owner, d, code="P", ad="A", price=price, filed=date(2024, 8, 26))


@pytest.mark.parametrize("price, counted", [(1.42, False), (11.5, True), (30.0, False)])
def test_a_trade_on_a_day_with_no_close_is_checked_against_the_latest_close_before_it(db, price, counted):
    """Saturday 2024-08-24 has no close; Friday 08-23 closed at $12."""
    close(db, "2024-08-23", 12.0)
    buy(db, "b1", "2024-08-24", price)
    assert (buys(db) == [("b1", pytest.approx(price))]) is counted


def test_the_trade_days_own_close_still_decides(db):
    buy(db, "b1", "2024-08-30", 1.42)           # 08-30 closes at $12
    assert buys(db) == []


def test_no_close_in_the_five_days_before_leaves_the_price_unchecked(db):
    """The last close before 2024-08-14 is 2024-01-02 ($30): too old to judge a price, so the
    trade counts, as it did before."""
    db.execute("DELETE FROM prices WHERE price_date = DATE '2024-08-15'")
    buy(db, "b1", "2024-08-14", 1.42)
    close(db, "2024-08-08", 12.0)               # 6 days before: outside the 5
    assert buys(db) == [("b1", pytest.approx(1.42))]


def test_a_close_after_the_trade_is_never_used(db):
    """2024-08-15 closes at $12, the day after a trade on 08-14 with no close of its own."""
    buy(db, "b1", "2024-08-14", 1.42)
    assert buys(db) == [("b1", pytest.approx(1.42))]


def test_a_split_between_the_close_and_the_trade_is_on_one_basis(db):
    """A 3-for-1 split goes ex on Monday 08-26, a trade day with no close stored: Friday 08-23
    closed at $36, so $12 after the split is the same price."""
    close(db, "2024-08-23", 36.0)
    db.execute("INSERT INTO splits VALUES (?, DATE '2024-08-26', 3.0, 't')", [CIK])
    buy(db, "b1", "2024-08-26", 12.0)
    assert buys(db) == [("b1", pytest.approx(12.0))]


def test_sales_are_checked_the_same_way(db):
    close(db, "2024-08-23", 12.0)
    add_txn(db, "s1", 501, "2024-08-24", price=1.42)
    add_txn(db, "s2", 502, "2024-08-24", price=12.0)
    got = db.execute(f"SELECT accn FROM ({insider_sells_sql(90)}) ORDER BY accn", {"as_of": AS_OF}).fetchall()
    assert got == [("s2",)]
