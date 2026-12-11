"""M13 item 10, fix 7: entry on the next close, as a sensitivity in the step 5 report.

EDGAR dates a filing accepted up to 22:00 ET (Form 4) as that day, so a screen read on as_of can
rest on filings made after as_of's close. The method of record still enters at the as_of close
(the latest close on or before as_of); the sensitivity enters at the first close after it. Picks,
status and rank are the same in both: only the entry price, and so the returns, move.
"""
from datetime import date

import pytest

from src import backtest as bt
from src import m13
from src.db.schema import connect
from tests.test_failure_modes import CIK


@pytest.fixture
def con():
    return connect(":memory:")


def px(con, cik, rows):
    con.executemany("INSERT INTO prices (cik, ticker, price_date, close_raw, source) VALUES (?, 'X', ?, ?, 't')",
                    [(cik, date.fromisoformat(d), v) for d, v in rows])


def snap(con, as_of="2024-01-31", price_date="2024-01-31", close=100.0):
    con.execute("CREATE OR REPLACE TABLE snap AS SELECT ?::INTEGER AS cik, ?::DATE AS as_of, "
                "?::DATE AS price_date, ?::DOUBLE AS close_raw", [CIK, as_of, price_date, close])


def row(con, entry):
    rel = con.sql(bt.returns_sql("snap", entry=entry))
    return dict(zip(rel.columns, rel.fetchall()[0]))


def test_the_method_of_record_is_unchanged():
    assert bt.returns_sql("snap") == bt.returns_sql("snap", entry="close")
    assert bt.panel_sql("snap") == bt.panel_sql("snap", entry="close")


def test_an_unknown_entry_rule_is_refused():
    with pytest.raises(ValueError, match="entry"):
        bt.returns_sql("snap", entry="open")


def test_next_close_enters_at_the_first_close_after_the_as_of_close(con):
    px(con, CIK, [("2024-01-31", 100.0), ("2024-02-01", 110.0), ("2024-02-29", 121.0)])
    snap(con)
    assert row(con, "close")["ret_1m"] == pytest.approx(0.21)
    assert row(con, "next_close")["ret_1m"] == pytest.approx(121 / 110 - 1)


def test_a_weekend_month_end_enters_on_the_next_trading_day(con):
    # 2024-03-31 is a Sunday: the as_of close is Friday 03-29, so a filing dated Friday after
    # the close is already in the screen. The next close is Monday 04-01.
    px(con, CIK, [("2024-03-29", 50.0), ("2024-04-01", 40.0), ("2024-04-30", 44.0)])
    snap(con, "2024-03-31", "2024-03-29", 50.0)
    assert row(con, "close")["ret_1m"] == pytest.approx(-0.12)
    assert row(con, "next_close")["ret_1m"] == pytest.approx(0.10)


def test_a_dividend_that_goes_ex_before_the_next_close_is_not_earned(con):
    px(con, CIK, [("2024-01-31", 100.0), ("2024-02-01", 98.0), ("2024-02-29", 98.0)])
    con.execute("INSERT INTO dividends VALUES (?, DATE '2024-02-01', 2.0, 't')", [CIK])
    snap(con)
    assert row(con, "close")["ret_1m"] == pytest.approx(0.0)     # 98 + 2 on 100
    assert row(con, "next_close")["ret_1m"] == pytest.approx(0.0)  # 98 on 98, the 2 went to the seller


def test_splits_between_the_two_entries_are_adjusted(con):
    px(con, CIK, [("2024-01-31", 100.0), ("2024-02-01", 52.0), ("2024-02-29", 55.0)])
    con.execute("INSERT INTO splits VALUES (?, DATE '2024-02-01', 2.0, 't')", [CIK])
    snap(con)
    assert row(con, "close")["ret_1m"] == pytest.approx(55 / 50 - 1)
    assert row(con, "next_close")["ret_1m"] == pytest.approx(55 / 52 - 1)


def test_no_close_after_the_as_of_close_within_the_window_is_unknown(con):
    px(con, CIK, [("2024-01-31", 100.0), ("2024-03-15", 90.0)])
    px(con, 99, [("2024-01-31", 1.0), ("2024-06-28", 1.0)])      # the market goes on
    snap(con)
    r = row(con, "next_close")
    assert r["ret_1m"] is None                                    # nothing between 01-31 and 02-29
    assert r["ret_3m"] == pytest.approx(0.0) and r["exit_gap_3m"] is True   # 90 -> 90, stopped trading


def test_a_break_right_after_the_as_of_close_is_unknown_in_both(con):
    # The broken windows are the same under both rules, so the comparison isolates entry timing.
    px(con, CIK, [("2024-01-31", 1.0), ("2024-02-01", 10.0), ("2024-02-29", 11.0)])
    snap(con, close=1.0)
    for entry in ("close", "next_close"):
        r = row(con, entry)
        assert r["ret_1m"] is None and r["price_break_1m"] is True


# ---- in the M13 run ----------------------------------------------------------------------------

def months(picks, bench):
    return [{"as_of": f"m{i}", "mature": True, "benchmark": bench, "picks": [{"cik": 1, "return_net": p, "signals": {}}]}
            for i, p in enumerate(picks)]


def test_the_sensitivity_reports_e_and_h_beside_the_method_of_record():
    rec, nxt = months([0.2] * 12, 0.1), months([0.15] * 12, 0.1)
    s = m13.entry_sensitivity(rec, nxt, draws=20)
    assert s["E"] == pytest.approx(0.05) and s["H"] == 1.0 and s["E_ci95"][0] is not None
    assert s["E_change"] == pytest.approx(-0.05)
    assert s["same_picks"] is True and s["picks_return_changed"] == 12


def test_different_picks_are_refused():
    rec, nxt = months([0.2] * 12, 0.1), months([0.15] * 12, 0.1)
    nxt[3]["picks"][0]["cik"] = 2
    with pytest.raises(AssertionError, match="picks"):
        m13.entry_sensitivity(rec, nxt, draws=20)


def test_the_run_and_report_carry_the_sensitivity(tmp_path):
    from tests.test_m13_runner import fixture_file
    path = fixture_file(tmp_path)
    c = m13.open_read_only(str(path))
    r = m13.run(c, date(2023, 9, 30), date(2024, 8, 31), tmp_path / "cache", draws=50,
                mature_through=date(2024, 8, 31))
    c.close()
    s = r["entry_next_close"]
    assert s["same_picks"] is True and {"E", "H", "E_ci95", "H_ci95", "E_change", "H_change"} <= set(s)
    md = m13.render(r, {"run_date": "d", "commit": "c", "db": "x", "db_sha256": "s"})
    assert "Entry at the next close (sensitivity, fix 7; not the method of record)" in md
