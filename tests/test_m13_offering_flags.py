"""M13 item 2: S-3 and Rule 424(b) filings as informational flags (ROADMAP M13).

submissions.zip, already downloaded by `ingest companies`, lists every form with its filing date,
so this costs no new download (the NT pattern, M12 item 9). Forms only:
- `shelf_activity`: an S-3, S-3/A or S-3ASR filed in the last 90 days;
- `prospectus_activity`: a 424B1-424B8 filed in the last 90 days.
The form cannot tell an ATM programme from a one-off offering, equity from notes, or an issuer sale
from a resale (Codex's prep: 424B5 covers all of those), so the flags say only "activity".
Known from the filing date. Counts are unknown without a dated snapshot whose offering filings are
loaded. Never a filter, status, rank or shortlist input.
"""
from datetime import date

import pytest

from src.db.schema import connect
from src.ingestion import reference
from src.ingestion.events_8k import load_nt_zip, load_offering_zip
from src.screen import Filters, metrics_sql, rank_sql
from tests.test_failure_modes import CIK
from tests.test_m4_screen import (AS_OF, TIED_RANKS, add_buy, add_company, add_tied, cheap_company, screen_list,
                                  screen_rows)
from tests.test_m12_8k_events import SHA, make_zip
from tests.test_m12_nt import dating, published_on


def f(accn, form, filed):
    return (accn, form, filed, f"{filed}T21:05:00.000Z", "", "")


@pytest.fixture
def con():
    c = connect(":memory:")
    add_company(c, CIK, "ACME", cheap_company())             # AS_OF 2024-09-03
    return c


def load(con, tmp_path, recent, pages=(), sha=SHA, through="2024-09-30", nt=True):
    """Both stages of one snapshot, as `ingest companies` runs them. `nt` dates the snapshot."""
    companies = {CIK: (list(recent), list(pages), "3571"), **dating(through)}
    path = make_zip(tmp_path / f"submissions-{sha[:4]}.zip", companies)
    if nt:
        load_nt_zip(con, path, sha, published_on(through))
    return load_offering_zip(con, path, sha), path


def row(con, as_of=AS_OF):
    return screen_rows(con, as_of)["ACME"]


# --- ingest -------------------------------------------------------------------------

def test_loads_s3_and_424b_forms_recent_and_paged_only(con, tmp_path):
    n, _ = load(con, tmp_path,
                recent=[f("s1", "S-3", "2024-08-01"), f("s2", "S-3/A", "2024-08-10"), f("s3", "S-3ASR", "2024-08-11"),
                        f("p5", "424B5", "2024-08-20"), f("x1", "8-K", "2024-08-21"), f("x2", "S-8", "2024-08-22"),
                        f("x3", "S-1", "2024-08-23"), f("x4", "424A", "2024-08-24")],
                pages=[[f("p1", "424B1", "2015-01-05"), f("p3", "424B3", "2016-02-01"), f("p8", "424B8", "2017-03-01")]])
    assert n == 7
    assert [r[0] for r in con.sql("SELECT accn FROM filings_offering ORDER BY filed, accn").fetchall()] == \
        ["p1", "p3", "p8", "s1", "s2", "s3", "p5"]


def test_replay_inserts_nothing_and_a_snapshot_reruns_until_offerings_are_loaded(con, tmp_path):
    rows = [f("s1", "S-3", "2024-08-01")]
    path = make_zip(tmp_path / "s.zip", {CIK: (rows, [], "3571"), **dating("2024-09-30")})
    reference.load_companies_zip(con, path, SHA)
    from src.ingestion.events_8k import load_8k_zip
    load_8k_zip(con, path, SHA)
    load_nt_zip(con, path, SHA, published_on("2024-09-30"))
    assert not reference.is_loaded(con, SHA)          # the live snapshot reloads once for this
    assert load_offering_zip(con, path, SHA) == 1
    assert reference.is_loaded(con, SHA)
    assert load_offering_zip(con, path, SHA) == 0


# --- signals and counts -------------------------------------------------------------

def test_an_s3_and_a_424b_in_the_last_90_days_are_signals(con, tmp_path):
    load(con, tmp_path, recent=[f("s1", "S-3ASR", "2024-07-01"), f("p5", "424B5", "2024-08-20")])
    r = row(con)
    assert "shelf_activity" in r["signals"] and "prospectus_activity" in r["signals"]
    assert (r["shelf_90d"], r["prospectus_90d"]) == (1, 1)
    assert (r["offering_last_form"], r["offering_last_filed"]) == ("424B5", date(2024, 8, 20))


def test_older_than_90_days_counts_nothing_and_is_no_signal(con, tmp_path):
    load(con, tmp_path, recent=[f("s1", "S-3", "2024-06-05"), f("p5", "424B5", "2024-06-06")])
    r = row(con)            # the window is (as_of - 90 days, as_of], as for late_filing: 06-05 is out
    assert "shelf_activity" not in r["signals"] and "prospectus_activity" in r["signals"]
    assert (r["shelf_90d"], r["prospectus_90d"]) == (0, 1)


def test_a_filing_after_as_of_is_never_read(con, tmp_path):
    load(con, tmp_path, recent=[f("p5", "424B5", "2024-09-04")])
    r = row(con)
    assert "prospectus_activity" not in r["signals"] and r["prospectus_90d"] == 0
    assert r["offering_last_filed"] is None


def test_nothing_loaded_is_unknown_not_zero(con):
    r = row(con)
    assert r["shelf_90d"] is None and r["prospectus_90d"] is None


def test_an_undated_snapshot_leaves_counts_unknown_but_shows_the_signal(con, tmp_path):
    load(con, tmp_path, recent=[f("p5", "424B5", "2024-08-20")], nt=False)
    r = row(con)
    assert r["prospectus_90d"] is None and "prospectus_activity" in r["signals"]


def test_a_dated_snapshot_whose_offerings_are_not_loaded_is_not_coverage(con, tmp_path):
    """The NT stage dated the snapshot, but its offering filings were never read."""
    path = make_zip(tmp_path / "s.zip", {CIK: ([f("p5", "424B5", "2024-08-20")], [], "3571"), **dating("2024-09-30")})
    load_nt_zip(con, path, SHA, published_on("2024-09-30"))
    assert row(con)["prospectus_90d"] is None


def test_an_old_snapshot_counts_only_through_its_own_date(con, tmp_path):
    """Complete through 2024-08-14: a 424B filed after it is shown as a signal but the count is
    to that day only, so it reads as a known count through then."""
    load(con, tmp_path, recent=[f("p5", "424B5", "2024-08-01"), f("p6", "424B5", "2024-08-20")],
         through="2024-08-15")
    r = row(con)
    assert r["prospectus_90d"] == 1 and r["offering_known_through"] == date(2024, 8, 14)


def test_offering_data_never_changes_status_rank_or_shortlist(con, tmp_path):
    add_buy(con, CIK, "f4-acme")
    add_tied(con)
    add_company(con, 2000, "OTHER", cheap_company(debt=False))
    add_buy(con, 2000, "f4-other")
    keys = ("cik", "ticker", "status", "rank", "issues", "failed_filters", "flags")
    ranked = con.sql(rank_sql(Filters(), f"({metrics_sql()})"), params={"as_of": AS_OF})
    before = [tuple(d[k] for k in keys) for d in (dict(zip(ranked.columns, t)) for t in ranked.fetchall())]
    load(con, tmp_path, recent=[f("s1", "S-3", "2024-08-01"), f("p5", "424B5", "2024-08-20")])
    after = screen_list(con, lambda r: tuple(r[k] for k in keys))
    assert [row[2:] for row in after] == before and screen_rows(con)["ACME"]["status"] == "shortlist"
    tied = [row[3] for row in before if row[0] in {cik for cik, _ in TIED_RANKS}]
    assert tied == list(range(tied[0], tied[0] + 3))                 # ACME between its two ties


# --- where it appears -----------------------------------------------------------------

def test_company_note_shows_offering_activity(con, tmp_path):
    from src.obsidian.sync import sync_vault
    from src.obsidian.writer import split_note
    add_buy(con, CIK, "f4-acme")
    load(con, tmp_path, recent=[f("p5", "424B5", "2024-08-20")])
    vault = tmp_path / "v"
    sync_vault(con, vault, AS_OF)
    front, body = split_note((vault / "Companies" / "ACME.md").read_text())
    front = dict(front)
    assert front["prospectus_90d"] == 1 and front["shelf_90d"] == 0
    assert "424B5" in body and "2024-08-20" in body
    assert sum(sync_vault(con, vault, AS_OF).written.values()) == 0


# --- review C1-C2 (Codex, ece31a7) ----------------------------------------------------

def test_a_dated_snapshot_without_the_issuer_leaves_its_counts_unknown(con, tmp_path):
    """C1: the archive holds the dating companies only, not ACME, so nothing about ACME was read."""
    path = make_zip(tmp_path / "s.zip", dating("2024-09-30"))
    load_nt_zip(con, path, SHA, published_on("2024-09-30"))
    load_offering_zip(con, path, SHA)
    r = row(con)
    assert (r["shelf_90d"], r["prospectus_90d"], r["offering_known_through"]) == (None, None, None)


def test_an_issuer_read_with_no_offering_filings_counts_zero(con, tmp_path):
    load(con, tmp_path, recent=[f("x1", "8-K", "2024-08-21")])
    r = row(con)
    assert (r["shelf_90d"], r["prospectus_90d"], r["offering_known_through"]) == (0, 0, AS_OF)


def test_an_issuer_absent_from_a_later_snapshot_keeps_its_earlier_date(con, tmp_path):
    """Read through 2024-08-14 in one archive, missing from a later one: counts run to 08-14 only."""
    load(con, tmp_path, recent=[f("p5", "424B5", "2024-08-01")], through="2024-08-15")
    later = make_zip(tmp_path / "later.zip", dating("2024-09-30"))
    load_nt_zip(con, later, "b" * 64, published_on("2024-09-30"))
    load_offering_zip(con, later, "b" * 64)
    r = row(con)
    assert r["prospectus_90d"] == 1 and r["offering_known_through"] == date(2024, 8, 14)


def test_note_frontmatter_dates_the_counts(con, tmp_path):
    """C2: the counts carry the day they are complete through, NULL when unknown."""
    from src.obsidian.sync import sync_vault
    from src.obsidian.writer import split_note
    add_buy(con, CIK, "f4-acme")
    vault = tmp_path / "v"
    sync_vault(con, vault, AS_OF)
    assert dict(split_note((vault / "Companies" / "ACME.md").read_text())[0])["offering_known_through"] is None
    load(con, tmp_path, recent=[f("p5", "424B5", "2024-08-01")], through="2024-08-15")
    sync_vault(con, vault, AS_OF)
    front = dict(split_note((vault / "Companies" / "ACME.md").read_text())[0])
    assert front["prospectus_90d"] == 1 and str(front["offering_known_through"]) == "2024-08-14"
