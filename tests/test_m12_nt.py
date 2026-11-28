"""M12-B9: NT 10-K / NT 10-Q late-filing notices, informational only (user, 2026-11-28).

Live facts (ROADMAP item 9, verified 2026-11-28):
- submissions.zip lists every NT form with its filing date: 48,147 NT 10-K and 80,280 NT 10-Q
  from 1994 for profiled companies. No per-filing fetch.
- The notice is known from its filing date. Its report date can be wrong (Spire Global), so the
  first flag is the notice itself, not "report still missing".
- Rule 12b-25 (C&DI 135.02-135.04): a notice is due for any late report; the 15/5-day extension
  is conditional and runs from the report's due date.
"""
from datetime import date

import pytest

from src.db.schema import connect
from src.ingestion import reference
from src.ingestion.events_8k import load_8k_zip, load_nt_zip
from src.obsidian.sync import sync_vault
from src.obsidian.writer import split_note
from tests.test_failure_modes import CIK
from tests.test_m4_screen import AS_OF, add_buy, add_company, cheap_company, screen_rows
from tests.test_m12_8k_events import SHA, ev, make_zip


def nt(accn, filed, form="NT 10-K", report="2024-06-30"):
    return (accn, form, filed, f"{filed}T21:05:00.000Z", report, "")


@pytest.fixture
def con():
    c = connect(":memory:")
    add_company(c, CIK, "ACME", cheap_company())             # AS_OF 2024-09-03
    return c


def newest(filed):
    """A filing of a form neither loader keeps: it dates the snapshot (complete the day before)."""
    return (f"x-{filed}", "10-Q", filed, f"{filed}T21:00:00.000Z", "", "")


def load(con, tmp_path, recent, pages=(), sha=SHA, sic="3571", through="2024-09-30"):
    """`through`: the snapshot's newest filing of any form (None: only `recent` dates it)."""
    rows = list(recent) + ([newest(through)] if through else [])
    path = make_zip(tmp_path / f"submissions-{sha[:4]}.zip", {CIK: (rows, list(pages), sic)})
    return load_nt_zip(con, path, sha), path


def row(con, as_of=AS_OF):
    return screen_rows(con, as_of)["ACME"]


# --- ingest -------------------------------------------------------------------------

def test_loads_recent_and_paged_nt_notices_only(con, tmp_path):
    n, path = load(con, tmp_path,
                   recent=[nt("n1", "2024-08-15", "NT 10-Q"), ev("a1", "2024-08-01", "4.02"),
                           ("k1", "10-K", "2024-03-01", "", "2023-12-31", "")],
                   pages=[[nt("n0", "2019-04-01", "NT 10-K", "2018-12-31"), nt("n0a", "2019-04-02", "NT 10-K/A")]])
    assert n == 3
    assert con.sql("SELECT accn, form, filed, report_date FROM filings_nt ORDER BY filed").fetchall() == [
        ("n0", "NT 10-K", date(2019, 4, 1), date(2018, 12, 31)), ("n0a", "NT 10-K/A", date(2019, 4, 2), date(2024, 6, 30)),
        ("n1", "NT 10-Q", date(2024, 8, 15), date(2024, 6, 30))]
    load_8k_zip(con, path, SHA)
    assert con.sql("SELECT accn FROM filings_8k").fetchall() == [("a1",)]       # no NT among 8-Ks


def test_replay_inserts_nothing_and_a_new_snapshot_adds_only_new_notices(con, tmp_path):
    rows = [nt("n1", "2024-08-15")]
    assert load(con, tmp_path, rows)[0] == 1
    assert load(con, tmp_path, rows)[0] == 0                                    # same snapshot: ledger
    assert load(con, tmp_path, rows + [nt("n2", "2024-08-20", "NT 10-Q")], sha="b" * 64)[0] == 1


def test_a_snapshot_with_8ks_loaded_still_reruns_until_nt_is_loaded(con, tmp_path):
    """The live ledger holds the 2026-11-28 snapshot as done for profiles and 8-Ks: after this
    change the same snapshot must load again for its NT notices."""
    path = make_zip(tmp_path / "s.zip", {CIK: ([nt("n1", "2024-08-15")], [], "3571")})
    reference.load_companies_zip(con, path, SHA)
    load_8k_zip(con, path, SHA)
    assert not reference.is_loaded(con, SHA)
    assert load_nt_zip(con, path, SHA) == 1
    assert reference.is_loaded(con, SHA)


def test_individuals_without_sic_or_ticker_are_skipped(con, tmp_path):
    assert load(con, tmp_path, [nt("n1", "2024-08-15")], sic="")[0] == 0


# --- screen -------------------------------------------------------------------------

def test_a_notice_in_the_last_90_days_is_a_signal_with_its_form_and_date(con, tmp_path):
    load(con, tmp_path, [nt("n1", "2024-08-15", "NT 10-Q"), nt("n0", "2023-04-01")])
    r = row(con)
    assert "late_filing" in r["signals"]
    assert (r["nt_last_filed"], r["nt_last_form"], r["nt_count_2y"]) == (date(2024, 8, 15), "NT 10-Q", 2)


def test_a_notice_over_90_days_old_counts_but_is_no_signal(con, tmp_path):
    load(con, tmp_path, [nt("n1", "2024-06-05")])                             # 90 days before AS_OF
    r = row(con)
    assert "late_filing" not in r["signals"] and r["nt_count_2y"] == 1
    assert "late_filing" in row(con, date(2024, 9, 2))["signals"]


def test_a_notice_filed_after_as_of_is_never_read(con, tmp_path):
    load(con, tmp_path, [nt("n1", "2024-09-04")])
    r = row(con)
    assert "late_filing" not in r["signals"] and (r["nt_count_2y"], r["nt_last_filed"]) == (0, None)


def test_the_2_year_count_and_amendments(con, tmp_path):
    load(con, tmp_path, [nt("n1", "2024-08-15"), nt("n1a", "2024-08-16", "NT 10-K/A"),
                         nt("n0", "2022-09-05"), nt("old", "2022-09-04")])       # 730 days back: out
    r = row(con)
    assert r["nt_count_2y"] == 2                                              # an amendment is not a new notice
    assert r["nt_last_form"] == "NT 10-K"


def test_two_notices_on_one_day_pick_a_fixed_form(con, tmp_path):
    load(con, tmp_path, [nt("q", "2024-08-15", "NT 10-Q"), nt("k", "2024-08-15", "NT 10-K")])
    assert {row(con)["nt_last_form"] for _ in range(5)} == {"NT 10-Q"}


def test_nothing_loaded_is_unknown_not_zero(con):
    r = row(con)
    assert (r["nt_count_2y"], r["nt_last_filed"], r["nt_last_form"]) == (None, None, None)
    assert "late_filing" not in r["signals"]


def test_a_loaded_snapshot_without_notices_is_zero(con, tmp_path):
    load(con, tmp_path, [ev("a1", "2024-08-01", "8.01")])
    assert row(con)["nt_count_2y"] == 0


def test_nt_data_never_changes_status_rank_or_shortlist(tmp_path):
    def build(with_nt):
        c = connect(":memory:")
        add_company(c, CIK, "ACME", cheap_company())
        add_buy(c, CIK, "b1")
        if with_nt:
            load(c, tmp_path, [nt("n1", "2024-08-15")])
        return {t: (r["status"], r["rank"], r["failed_filters"], r["issues"], r["flags"],
                    [x for x in r["signals"] if x != "late_filing"])
                for t, r in screen_rows(c).items()}
    assert build(True) == build(False)


# --- vault --------------------------------------------------------------------------

def test_company_note_dashboard_and_source_note_show_nt(con, tmp_path):
    add_buy(con, CIK, "b1")
    load(con, tmp_path, [nt("n1", "2024-08-15", "NT 10-Q"), nt("n0", "2023-04-01")])
    vault = tmp_path / "vault"
    sync_vault(con, vault, AS_OF)
    note = (vault / "Companies" / "ACME.md").read_text()
    meta = dict(split_note(note)[0])
    assert meta["nt_count_2y"] == 2 and "late_filing" in meta["signals"]
    assert ("Late-filing notices (NT 10-K, NT 10-Q) filed in the 2 years to 2024-09-03: 2, the latest an "
            "NT 10-Q filed 2024-08-15.") in note
    assert "NT 10-K/10-Q filed 2024-08-15" in (vault / "Dashboard.md").read_text()
    source = (vault / "Sources" / "SEC NT 10-K and NT 10-Q notices.md").read_text()
    assert "12b-25" in source and "report date" in source
    assert sum(sync_vault(con, vault, AS_OF).written.values()) == 0


def test_the_note_says_none_or_not_loaded(con, tmp_path):
    add_buy(con, CIK, "b1")
    sync_vault(con, tmp_path / "v1", AS_OF)
    assert "Late-filing notices (NT 10-K, NT 10-Q) are not loaded." in (tmp_path / "v1" / "Companies" / "ACME.md").read_text()
    load(con, tmp_path, [ev("a1", "2024-08-01", "8.01")])
    sync_vault(con, tmp_path / "v2", AS_OF)
    assert ("No late-filing notice (NT 10-K, NT 10-Q) in the 2 years to 2024-09-03."
            in (tmp_path / "v2" / "Companies" / "ACME.md").read_text())


# --- coverage through the snapshot's date (review C1) ------------------------------------

def test_an_old_snapshot_counts_only_through_its_own_date(con, tmp_path):
    """A snapshot whose newest filing is 2024-08-03 is complete through 2024-08-02. At 2024-09-03
    a full-window 0 would be false: a notice filed on 2024-08-15 is not in it."""
    load(con, tmp_path, [ev("a1", "2024-07-01", "8.01")], through="2024-08-03")
    r = row(con)
    assert (r["nt_count_2y"], r["nt_known_through"]) == (0, date(2024, 8, 2))
    load(con, tmp_path, [nt("n1", "2024-08-15")], sha="b" * 64, through="2024-09-04")
    r = row(con)
    assert (r["nt_count_2y"], r["nt_known_through"]) == (1, AS_OF) and "late_filing" in r["signals"]


def test_a_snapshot_through_as_of_gives_a_known_zero(con, tmp_path):
    load(con, tmp_path, [ev("a1", "2024-07-01", "8.01")], through="2024-09-04")
    r = row(con)
    assert (r["nt_count_2y"], r["nt_known_through"]) == (0, AS_OF)


def test_a_loaded_notice_is_a_signal_even_past_the_snapshot_date(con, tmp_path):
    load(con, tmp_path, [nt("n1", "2024-08-15")], through="2024-08-16")
    r = row(con)
    assert "late_filing" in r["signals"] and r["nt_known_through"] == date(2024, 8, 15)


def test_the_note_names_the_date_counts_are_complete_through(con, tmp_path):
    add_buy(con, CIK, "b1")
    load(con, tmp_path, [ev("a1", "2024-07-01", "8.01")], through="2024-08-03")
    sync_vault(con, tmp_path / "v", AS_OF)
    note = (tmp_path / "v" / "Companies" / "ACME.md").read_text()
    assert "No late-filing notice (NT 10-K, NT 10-Q) in the 2 years to 2024-08-02" in note
    assert "in the 2 years to 2024-09-03" not in note
    assert "SEC's list is complete through 2024-08-02" in note


def test_a_replayed_old_archive_dates_coverage_by_its_contents_not_the_load_time(con, tmp_path):
    from types import SimpleNamespace
    from src import cli
    path = make_zip(tmp_path / "old.zip", {CIK: ([ev("a1", "2024-07-01", "8.01"), newest("2024-08-03")], [], "3571")})
    cli.ingest_companies(con, SimpleNamespace(zip=str(path), keep_raw=True))
    assert row(con)["nt_known_through"] == date(2024, 8, 2)
