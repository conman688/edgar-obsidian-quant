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


# ---- Codex review round 1: C1 ------------------------------------------------------------------

def c1_panels(con):
    """Twelve mature months. The pick (1) earns 10% under either entry; a non-pick (2) earns 0% at
    the as_of close and has no next close (unknown) in every month; in month 5 the pick has no next
    close either. Same picks, no pick's known return changes."""
    from datetime import timedelta
    dates = [date(2023 + (m + 1) // 12, (m + 1) % 12 + 1, 1) - timedelta(days=1) for m in range(12)]
    rows = []
    for i, d in enumerate(dates):
        rows += [("rec", 1, d, "shortlist", 0.10), ("rec", 2, d, "pass", 0.0),
                 ("nxt", 1, d, "shortlist", None if i == 5 else 0.10), ("nxt", 2, d, "pass", None)]
    for t in ("rec", "nxt"):
        con.execute(f"CREATE OR REPLACE TABLE {t} (cik INTEGER, as_of DATE, status VARCHAR, ret_1m DOUBLE, "
                    "ret_3m DOUBLE, ret_6m DOUBLE, ret_12m DOUBLE)")
        con.executemany(f"INSERT INTO {t} VALUES (?, ?, ?, ?, ?, ?, ?)",
                        [(c, d, s, r, r, r, r) for k, c, d, s, r in rows if k == t])
    return dates


def c1_sensitivity(con):
    dates = c1_panels(con)
    for t in ("rec", "nxt"):
        con.execute(f"CREATE OR REPLACE TABLE {t}_common AS {m13.common_support_sql(t, 'nxt' if t == 'rec' else 'rec')}")
    ms = {t: m13.months_from_ranked(con, t, {}, 50, dates, dates[-1]) for t in ("rec", "nxt", "rec_common", "nxt_common")}
    return m13.entry_sensitivity(ms["rec"], ms["nxt"], draws=20, common=(ms["rec_common"], ms["nxt_common"]),
                                 coverage=m13.entry_coverage(con, "rec", "nxt", dates[-1]))


def test_c1_a_benchmark_member_lost_to_entry_timing_is_reported(con):
    s = c1_sensitivity(con)
    assert s["picks_return_changed"] == 1 and s["picks_unknown_only_next"] == 1      # month 5 only
    assert s["E_change"] == pytest.approx(-0.05)          # unpaired: the benchmark lost its 0% member
    assert s["coverage"] == {"horizon_months": 12, "benchmark_returns_record": 24, "benchmark_returns_next": 11,
                             "known_only_record": 13, "known_only_next": 0}
    assert (s["months_measured_record"], s["months_measured_next"]) == (12, 11)


def test_c1_the_paired_estimate_on_common_support_isolates_the_entry_price(con):
    p = c1_sensitivity(con)["paired"]
    assert p["E_change"] == pytest.approx(0.0) and p["H_change"] == pytest.approx(0.0)
    assert p["months_measured"] == 11 and p["E_record"] == pytest.approx(p["E_next"])


def test_c1_the_report_shows_the_coverage_change_and_the_paired_estimate(tmp_path):
    from tests.test_m13_runner import fixture_file
    path = fixture_file(tmp_path)
    c = m13.open_read_only(str(path))
    r = m13.run(c, date(2023, 9, 30), date(2024, 8, 31), tmp_path / "cache", draws=50,
                mature_through=date(2024, 8, 31))
    c.close()
    s = r["entry_next_close"]
    assert {"paired", "coverage", "months_measured_record", "months_measured_next"} <= set(s)
    md = m13.render(r, {"run_date": "d", "commit": "c", "db": "x", "db_sha256": "s"})
    assert "benchmark returns known" in md and "common support" in md
    assert "like for like" not in m13.entry_sensitivity.__doc__
