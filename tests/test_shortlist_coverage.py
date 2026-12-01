"""Shortlist fix 5: coverage (shortlist review 2026-11-28, Codex S6/S7, Claude S8).

No cluster buy is a verified insider failure only when Form 4 is complete for the window: every
quarter read after the dates it covers, and no indexed filing of a priced company left unloaded.
Otherwise the insider filter is unknown. A price feed that stopped for everyone is told apart from
one quiet stock.
"""
from datetime import date

import duckdb

from src.db.schema import MIGRATIONS, connect, migrate
from tests.test_failure_modes import CIK
from tests.test_m4_screen import AS_OF, add_buy, add_company, cheap_company, con, screen_rows, val_row  # noqa: F401


def covered(con, quarters=("2024q2", "2024q3"), read_on="2024-09-03 06:00:00"):
    """add_company marks every 2024 quarter covered; replace that with these reads. An index read on
    a day lists the filings before it, and the window ends the day before as_of, so a read on
    as_of (2024-09-03) covers it."""
    con.execute("DELETE FROM form4_quarters")
    for q in quarters:
        con.execute("INSERT OR REPLACE INTO form4_quarters VALUES (?, 'index', ?)", [q, read_on])


def test_no_buy_with_complete_coverage_fails_insider(con):
    add_company(con, CIK, "ACME", cheap_company())
    covered(con)
    r = screen_rows(con)["ACME"]
    assert r["status"] == "fail" and r["failed_filters"] == ["insider"]


def test_no_buy_without_coverage_is_unknown_not_a_fail(con):
    add_company(con, CIK, "ACME", cheap_company())
    con.execute("DELETE FROM form4_quarters")
    r = screen_rows(con)["ACME"]
    assert r["form4_known"] is False
    assert r["status"] == "quarantine" and r["failed_filters"] == [] and r["pass_insider"] is None


def test_a_quarter_read_before_as_of_does_not_cover_it(con):
    add_company(con, CIK, "ACME", cheap_company())
    # Lists filings before Fri 08-30: 08-30 uncovered. (A read on 09-02 would now cover: Labor Day,
    # EDGAR closed, Codex C1.)
    covered(con, read_on="2024-08-30 06:00:00")
    assert screen_rows(con)["ACME"]["status"] == "quarantine"


def test_an_unloaded_indexed_filing_of_a_priced_company_leaves_insider_unknown(con):
    add_company(con, CIK, "ACME", cheap_company())
    covered(con)
    con.execute("INSERT INTO form4_index VALUES ('2024q3', 'a-pending', ?, '4', DATE '2024-08-20', 'p')", [CIK])
    assert screen_rows(con)["ACME"]["status"] == "quarantine"


def test_a_cluster_buy_passes_whatever_the_coverage(con):
    add_company(con, CIK, "ACME", cheap_company())
    add_buy(con, CIK, "f4")
    assert screen_rows(con)["ACME"]["status"] == "shortlist"


def test_a_feed_gap_for_everyone_is_price_feed_stale(con):
    add_company(con, CIK, "ACME", cheap_company())
    add_buy(con, CIK, "f4")
    con.execute("DELETE FROM prices WHERE price_date > DATE '2024-08-15'")        # newest close 08-15
    issues = val_row(con)["issues"]
    assert "price_feed_stale" in issues and "stale_price" in issues
    assert screen_rows(con)["ACME"]["status"] == "quarantine"


def test_one_quiet_stock_is_stale_price_only(con):
    add_company(con, CIK, "ACME", cheap_company())
    add_company(con, 2000, "BETA", cheap_company())
    con.execute("DELETE FROM prices WHERE cik = ? AND price_date > DATE '2024-08-15'", [CIK])
    issues = val_row(con)["issues"]
    assert "stale_price" in issues and "price_feed_stale" not in issues


def test_migration_backfills_coverage_from_datasets_and_indexes(tmp_path):
    con = duckdb.connect(str(tmp_path / "e.duckdb"))
    migrate(con, [m for m in MIGRATIONS if m[0] < 18])
    con.execute("INSERT INTO ledger (accn, stage, schema_version, status, updated_at) "
                "VALUES ('form345:2024q2@abcdef0123456789', 'form4_dataset', 1, 'done', TIMESTAMP '2024-08-10 03:00:00')")
    con.execute("INSERT INTO form4_index VALUES ('2024q3', 'x1', 1, '4', DATE '2024-09-02', 'p'), "
                "('2024q2', 'x0', 1, '4', DATE '2024-05-01', 'p')")
    migrate(con, MIGRATIONS)
    got = dict((q, (s, str(t))) for q, s, t in con.execute("SELECT * FROM form4_quarters").fetchall())
    assert got == {"2024q2": ("dataset", "2024-08-10 03:00:00"), "2024q3": ("index", "2024-09-03 00:00:00")}


# --- Codex preflight guardrails -----------------------------------------------------------------

def feed(con, last, as_of):
    con.execute("DELETE FROM prices WHERE price_date > ?", [last])
    return val_row(con, as_of)["issues"]


def test_monday_after_a_good_friday_with_monday_missing_is_stale(con):
    """2024-09-09 (Mon) expects its own session; the feed stopped at Fri 09-06. Four calendar days
    would have called this fresh."""
    add_company(con, CIK, "ACME", cheap_company())
    con.execute("INSERT INTO prices (cik, ticker, price_date, close_raw, source) VALUES (?, 'ACME', DATE '2024-09-06', 12.0, 't')", [CIK])
    assert "price_feed_stale" in feed(con, date(2024, 9, 6), date(2024, 9, 9))


def test_a_weekend_is_not_a_missed_session(con):
    add_company(con, CIK, "ACME", cheap_company())
    con.execute("INSERT INTO prices (cik, ticker, price_date, close_raw, source) VALUES (?, 'ACME', DATE '2024-09-06', 12.0, 't')", [CIK])
    assert "price_feed_stale" not in feed(con, date(2024, 9, 6), date(2024, 9, 8))       # Sunday


def test_a_holiday_is_not_a_missed_session(con):
    """Labor Day 2024-09-02: a Monday screen with Friday 08-30 as the newest close is fresh."""
    add_company(con, CIK, "ACME", cheap_company())
    assert "price_feed_stale" not in feed(con, date(2024, 8, 30), date(2024, 9, 2))


def test_an_unloaded_filing_before_the_window_does_not_poison_later_windows(con):
    add_company(con, CIK, "ACME", cheap_company())
    covered(con, quarters=("2024q1", "2024q2", "2024q3"))
    con.execute("INSERT INTO form4_index VALUES ('2024q1', 'old-fail', ?, '4', DATE '2024-02-01', 'p')", [CIK])
    r = screen_rows(con)["ACME"]
    assert r["form4_known"] is True and r["status"] == "fail" and r["failed_filters"] == ["insider"]


def test_an_indexed_but_unloaded_filing_dated_as_of_leaves_insider_unknown(con):
    """Codex: the lag only stops the same-day read from certifying days it cannot list. A filing the
    index already lists for as_of, but not loaded, is a known gap: unknown, not a fail."""
    add_company(con, CIK, "ACME", cheap_company())
    covered(con)
    con.execute("INSERT INTO form4_index VALUES ('2024q3', 'today', ?, '4', DATE '2024-09-03', 'p')", [CIK])
    r = screen_rows(con)["ACME"]
    assert r["form4_known"] is False and r["status"] == "quarantine"


def test_one_issuer_missing_the_expected_session_is_stale_price(con):
    """Codex: the feed is current (BETA closed on 09-03) but ACME's 09-03 close is missing; its 08-30
    close is under 7 days old, yet the price is not the session's."""
    add_company(con, CIK, "ACME", cheap_company())
    add_buy(con, CIK, "f4")
    add_company(con, 2000, "BETA", cheap_company())
    con.execute("DELETE FROM prices WHERE cik = ? AND price_date = ?", [CIK, AS_OF])
    issues = val_row(con)["issues"]
    assert "stale_price" in issues and "price_feed_stale" not in issues
    assert screen_rows(con)["ACME"]["status"] == "quarantine"


# --- Codex preflight 2 ---------------------------------------------------------------------------

def test_p2_a_skipped_filing_without_xml_is_not_proof_of_absence(con):
    add_company(con, CIK, "ACME", cheap_company())
    covered(con)
    con.execute("INSERT INTO form4_index VALUES ('2024q3', 'noxml', ?, '4', DATE '2024-08-20', 'p')", [CIK])
    con.execute("INSERT INTO form4_filings VALUES ('noxml', ?, '4', DATE '2024-08-20', 'xml', 'skipped', 'no ownership XML', now())", [CIK])
    r = screen_rows(con)["ACME"]
    assert r["form4_known"] is False and r["status"] == "quarantine"


def test_p2_a_parsed_non_buy_filing_is_proof(con):
    add_company(con, CIK, "ACME", cheap_company())
    covered(con)
    con.execute("INSERT INTO form4_index VALUES ('2024q3', 'sale', ?, '4', DATE '2024-08-20', 'p')", [CIK])
    con.execute("INSERT INTO form4_filings VALUES ('sale', ?, '4', DATE '2024-08-20', 'xml', 'done', NULL, now())", [CIK])
    r = screen_rows(con)["ACME"]
    assert r["form4_known"] is True and r["status"] == "fail"


def test_p2_a_hold_from_form4_coverage_alone_names_its_reason(con):
    add_company(con, CIK, "ACME", cheap_company())
    con.execute("DELETE FROM form4_quarters")
    r = screen_rows(con)["ACME"]
    assert r["status"] == "quarantine" and r["issues"] == ["form4_unknown"]


def test_p2_a_qualifying_buy_or_a_disabled_insider_filter_has_no_form4_issue(con):
    from src.screen import Filters
    add_company(con, CIK, "ACME", cheap_company())
    con.execute("DELETE FROM form4_quarters")
    assert "form4_unknown" not in screen_rows(con, filters=Filters(require_insider=False))["ACME"]["issues"]
    add_buy(con, CIK, "f4")
    assert "form4_unknown" not in screen_rows(con)["ACME"]["issues"]


def test_p2_the_backtest_cache_sees_new_coverage(con, tmp_path):
    """snapshots() must recompute when form4_quarters changes: a cached [False] stayed stale."""
    from src.backtest import snapshots
    add_company(con, CIK, "ACME", cheap_company())
    con.execute("DELETE FROM form4_quarters")
    import pyarrow.parquet as pq
    assert snapshots(con, [AS_OF], "as_first_reported", tmp_path) == 1
    read = lambda: pq.read_table(next((tmp_path / "as_first_reported").glob("metrics-*.parquet"))).column("form4_known").to_pylist()
    assert read() == [False]
    covered(con)
    assert snapshots(con, [AS_OF], "as_first_reported", tmp_path) == 1          # recomputed, not kept
    assert read() == [True]


def test_p3_a_ledger_row_with_no_filed_date_does_not_break_the_cache(con, tmp_path):
    """tests/test_m9_ops.py's legal fixture: a failed fetch with filed NULL."""
    from src.backtest import snapshots
    add_company(con, CIK, "ACME", cheap_company())
    con.execute("INSERT INTO form4_filings VALUES ('x', NULL, NULL, NULL, 'xml', 'failed', 'boom', now())")
    assert snapshots(con, [AS_OF], "as_first_reported", tmp_path) == 1


def test_p3_a_status_change_reaches_the_cache_through_its_index_date(con, tmp_path):
    from src.backtest import snapshots
    add_company(con, CIK, "ACME", cheap_company())
    covered(con)
    con.execute("INSERT INTO form4_index VALUES ('2024q3', 'p1', ?, '4', DATE '2024-08-20', 'p')", [CIK])
    con.execute("INSERT INTO form4_filings VALUES ('p1', ?, '4', NULL, 'xml', 'failed', 'boom', now())", [CIK])
    assert snapshots(con, [AS_OF], "as_first_reported", tmp_path) == 1
    con.execute("UPDATE form4_filings SET status = 'done' WHERE accn = 'p1'")
    assert snapshots(con, [AS_OF], "as_first_reported", tmp_path) == 1


# --- Codex round 1, C1: an index read proves only the dates its own lines reach ------------------

def form_idx(lines):
    """A form.idx: (form, cik, filed) per line."""
    head = ("Form Type   Company Name                                                  CIK         Date Filed  File Name\n"
            + "-" * 140 + "\n")
    return head + "".join(f"{form:<17}{'SOME CO':<62}{cik:<12}{filed.isoformat()}  edgar/data/{cik}/0000000000-24-{i:06d}.txt\n"
                          for i, (form, cik, filed) in enumerate(lines))


def form4_known(con, as_of):
    from src.db.queries import index_known_sql
    return con.execute(f"SELECT {index_known_sql('form4', 90, end_lag_days=1, missing_in_window=True)}",
                       {"as_of": as_of}).fetchall()[0][0]


def test_c1_an_old_index_snapshot_read_later_does_not_cover_later_dates(con):
    """Codex's case: Q3 bytes that list July 2 only, read on as_of, certified July 3 to Sept 2."""
    from src.ingestion import form4_sources as fs
    add_company(con, CIK, "ACME", cheap_company())
    covered(con, quarters=("2024q2",))
    fs.load_index(con, "2024q3", form_idx([("4", 9999999, date(2024, 7, 2))]))
    r = screen_rows(con)["ACME"]
    assert r["form4_known"] is False and r["status"] == "quarantine" and r["pass_insider"] is None


def test_c1_a_complete_snapshot_covers_through_its_newest_line_and_a_holiday(con):
    """Lines through Fri 08-30; Mon 09-02 is Labor Day, so a 09-03 screen is covered."""
    from src.ingestion import form4_sources as fs
    add_company(con, CIK, "ACME", cheap_company())
    covered(con, quarters=("2024q2",))
    fs.load_index(con, "2024q3", form_idx([("4", 9999999, date(2024, 7, 2)), ("10-Q", 9999998, date(2024, 8, 30))]))
    r = screen_rows(con)["ACME"]
    assert r["form4_known"] is True and r["status"] == "fail"


def test_c1_any_form_type_dates_the_snapshot(con):
    """The newest line of any form shows how far the bytes reach, not only Form 4 lines."""
    from src.ingestion import form4_sources as fs
    covered(con, quarters=("2024q2",))
    fs.load_index(con, "2024q3", form_idx([("4", 9999999, date(2024, 7, 2)), ("8-K", 9999998, date(2024, 8, 30))]))
    assert form4_known(con, date(2024, 9, 3)) is True


def test_c1_a_weekend_after_the_newest_line_is_not_missing(con):
    from src.ingestion import form4_sources as fs
    covered(con, quarters=("2024q2",))
    fs.load_index(con, "2024q3", form_idx([("4", 9999999, date(2024, 9, 6))]))         # Friday
    assert form4_known(con, date(2024, 9, 9)) is True                                  # Monday: Sat-Sun before it
    assert form4_known(con, date(2024, 9, 10)) is False                                # Monday 09-09 missing


def test_c1_good_friday_is_an_edgar_business_day(con):
    """NYSE closes on Good Friday; EDGAR does not. Lines through Thu 2024-03-28 leave 03-29 open."""
    from src.ingestion import form4_sources as fs
    fs.load_index(con, "2024q1", form_idx([("4", 9999999, date(2024, 3, 28))]))
    assert form4_known(con, date(2024, 4, 1)) is False
    fs.load_index(con, "2024q1", form_idx([("4", 9999999, date(2024, 3, 29))]))
    assert form4_known(con, date(2024, 4, 1)) is True


def test_c1_columbus_day_is_not_an_edgar_business_day(con):
    """EDGAR is closed on federal holidays the NYSE trades through (Mon 2024-10-14)."""
    from src.ingestion import form4_sources as fs
    covered(con, quarters=("2024q3",), read_on="2024-10-01 06:00:00")
    fs.load_index(con, "2024q4", form_idx([("4", 9999999, date(2024, 10, 11))]))       # Friday
    assert form4_known(con, date(2024, 10, 15)) is True


def test_c1_a_response_that_is_not_a_form_idx_changes_nothing(con):
    import pytest
    from src.ingestion import form4_sources as fs
    covered(con, quarters=("2024q2",))
    fs.load_index(con, "2024q3", form_idx([("4", 9999999, date(2024, 8, 30))]))
    before = con.execute("SELECT * FROM form4_quarters ORDER BY 1").fetchall()
    with pytest.raises(ValueError):
        fs.load_index(con, "2024q3", "<html><body>Request Rate Threshold Exceeded</body></html>")
    assert con.execute("SELECT * FROM form4_quarters ORDER BY 1").fetchall() == before
    assert con.execute("SELECT count(*) FROM form4_index WHERE quarter = '2024q3'").fetchall() == [(1,)]
