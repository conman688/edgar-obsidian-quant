"""M12-B9: NT 10-K / NT 10-Q late-filing notices, informational only (user, 2026-11-28).

Live facts (ROADMAP item 9, verified 2026-11-28):
- submissions.zip lists every NT form with its filing date: 48,147 NT 10-K and 80,280 NT 10-Q
  from 1994 for profiled companies. No per-filing fetch.
- The notice is known from its filing date. Its report date can be wrong (Spire Global), so the
  first flag is the notice itself, not "report still missing".
- Rule 12b-25 (C&DI 135.02-135.04): a notice is due for any late report; the 15/5-day extension
  is conditional and runs from the report's due date.
"""
from datetime import date, datetime

import pytest

from src.db.schema import connect
from src.ingestion import reference
from src.ingestion.events_8k import load_8k_zip, load_nt_zip, load_offering_zip
from src.obsidian.sync import sync_vault
from src.obsidian.writer import split_note
from tests.test_failure_modes import CIK
from tests.test_m4_screen import (AS_OF, add_buy, add_company, cheap_company, screen_rows, add_tied,
                                  assert_screen_unchanged, screen_list)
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


DATING = 20                                   # companies that must have filed by a day (review C2)


def dating(filed, n=DATING, first=9_000_000):
    """n unprofiled company files whose newest filing is `filed`: they date the archive."""
    return {first + i: ([newest(filed)], [], "") for i in range(n)}


def published_on(day):
    """SEC's Last-Modified for a snapshot built late on `day` (Eastern time)."""
    from zoneinfo import ZoneInfo
    return datetime.fromisoformat(f"{day}T23:21:09").replace(tzinfo=ZoneInfo("America/New_York"))


def load(con, tmp_path, recent, pages=(), sha=SHA, sic="3571", through="2024-09-30", extra=None,
         published="same"):
    """`through`: the day DATING companies last filed. `published`: the snapshot's provenance
    (default: late that day; None: unknown). Complete through the day before the earlier."""
    companies = {CIK: (list(recent), list(pages), sic), **(dating(through) if through else {}), **(extra or {})}
    path = make_zip(tmp_path / f"submissions-{sha[:4]}.zip", companies)
    if published == "same":
        published = published_on(through) if through else None
    return load_nt_zip(con, path, sha, published), path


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
    load_offering_zip(con, path, SHA)               # M13 item 2: the fourth stage of the same snapshot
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
        add_tied(c)
        if with_nt:
            load(c, tmp_path, [nt("n1", "2024-08-15")])
        return screen_list(c, lambda r: (r["status"], r["failed_filters"], r["issues"], r["flags"],
                    [x for x in r["signals"] if x != "late_filing"]))
    assert_screen_unchanged(build)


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
    assert ("The count of late-filing notices (NT 10-K, NT 10-Q) is unknown: no dated SEC list is loaded."
            in (tmp_path / "v1" / "Companies" / "ACME.md").read_text())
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


def test_a_local_archive_is_dated_only_by_matching_download_metadata(con, tmp_path, monkeypatch):
    """`ingest companies --zip`: provenance is the download's Last-Modified, used only when its
    sha256 matches the archive. Without it coverage stays unknown, whatever day the replay runs."""
    import json
    from types import SimpleNamespace
    from src import cli, config
    from src.ingestion.sec import sha256_file
    monkeypatch.setattr(config, "RAW_DIR", tmp_path / "raw")
    path = make_zip(tmp_path / "old.zip", {CIK: ([ev("a1", "2024-07-01", "8.01")], [], "3571"), **dating("2024-08-03")})
    cli.ingest_companies(con, SimpleNamespace(zip=str(path), keep_raw=True))
    assert row(con)["nt_known_through"] is None
    meta = {"sha256": sha256_file(path), "last_modified": "Sun, 04 Aug 2024 04:21:09 GMT"}
    (tmp_path / "old.zip.meta.json").write_text(json.dumps({**meta, "sha256": "0" * 64}))   # another file
    c2 = connect(":memory:")
    add_company(c2, CIK, "ACME", cheap_company())
    cli.ingest_companies(c2, SimpleNamespace(zip=str(path), keep_raw=True))
    assert row(c2)["nt_known_through"] is None
    (tmp_path / "old.zip.meta.json").write_text(json.dumps(meta))
    c3 = connect(":memory:")
    add_company(c3, CIK, "ACME", cheap_company())
    cli.ingest_companies(c3, SimpleNamespace(zip=str(path), keep_raw=True))
    assert row(c3)["nt_known_through"] == date(2024, 8, 2)        # Sat 00:21 ET -> Aug 3, less a day

# --- a trustworthy snapshot date (review C2) -------------------------------------------

def test_a_malformed_date_outside_the_load_scope_breaks_neither_loader(con, tmp_path):
    bad = {8_000_000: ([("b1", "4", "not-a-date", "", "", "")], [], "")}           # an unprofiled filer
    n, path = load(con, tmp_path, [ev("a1", "2024-08-03", "4.02")], through="2024-08-03", extra=bad)
    assert n == 0 and load_8k_zip(con, path, SHA) == 1
    assert row(con)["nt_known_through"] == date(2024, 8, 2)


def test_an_isolated_future_date_does_not_advance_coverage(con, tmp_path):
    odd = {8_000_000: ([newest("2099-01-01")], [], "")}
    load(con, tmp_path, [ev("a1", "2024-07-01", "8.01")], through="2024-08-03", extra=odd,
         published=published_on("2099-01-02"))                    # provenance alone would allow it
    r = row(con)
    assert (r["nt_count_2y"], r["nt_known_through"]) == (0, date(2024, 8, 2))


def test_coverage_never_runs_past_the_publication_date(con, tmp_path):
    load(con, tmp_path, [ev("a1", "2024-07-01", "8.01")], through="2099-01-01", published=published_on("2024-08-10"))
    assert row(con)["nt_known_through"] == date(2024, 8, 9)


def test_without_provenance_coverage_is_unknown(con, tmp_path):
    load(con, tmp_path, [nt("n1", "2024-08-15")], published=None)
    r = row(con)
    assert (r["nt_count_2y"], r["nt_known_through"]) == (None, None) and "late_filing" in r["signals"]
    assert (r["nt_last_filed"], r["nt_last_form"]) == (date(2024, 8, 15), "NT 10-K")    # observed


def test_replaying_identical_bytes_later_never_extends_coverage(con, tmp_path):
    """No wall clock: the same archive and provenance give the same date on any day."""
    _, path = load(con, tmp_path, [ev("a1", "2024-07-01", "8.01")], through="2024-08-03")
    first = row(con)["nt_known_through"]
    assert load_nt_zip(con, path, SHA, published_on("2024-08-03")) == 0          # ledger: skipped
    con.execute("DELETE FROM ledger WHERE stage = 'filings_nt'")
    load_nt_zip(con, path, SHA, published_on("2024-08-03"))
    assert row(con)["nt_known_through"] == first == date(2024, 8, 2)


def test_too_few_dated_companies_leave_coverage_unknown(con, tmp_path):
    """No trustworthy date: counts stay unknown, a loaded notice is still a signal."""
    load(con, tmp_path, [nt("n1", "2024-08-15")], through=None, extra=dating("2024-09-30", n=DATING - 1))
    r = row(con)
    assert (r["nt_count_2y"], r["nt_known_through"]) == (None, None)
    assert "late_filing" in r["signals"]


# --- review round 3 (Codex re-check round 2: C3, C4) --------------------------------------

def _local(con, path, keep_raw=True):
    from types import SimpleNamespace
    from src import cli
    cli.ingest_companies(con, SimpleNamespace(zip=str(path), keep_raw=keep_raw))


def _sidecar(path, last_modified, sha=None, raw=None):
    import json
    from src.ingestion.sec import sha256_file
    body = raw if raw is not None else {"sha256": sha or sha256_file(path), "last_modified": last_modified}
    (path.parent / (path.name + ".meta.json")).write_text(json.dumps(body))


@pytest.mark.parametrize("meta", [
    {"last_modified": "not-a-date"},                      # unparseable
    {"raw": ["not", "an", "object"]},                     # not a JSON object
    {"last_modified": "Sun, 04 Aug 2024 02:00:00"},       # no zone: host-dependent, so unusable
])
def test_c3_unusable_provenance_still_loads_the_notices_with_unknown_coverage(con, tmp_path, monkeypatch, meta):
    from src import config
    monkeypatch.setattr(config, "RAW_DIR", tmp_path / "raw")
    path = make_zip(tmp_path / "s.zip", {CIK: ([nt("n1", "2024-08-01")], [], "3571"), **dating("2024-08-04")})
    _sidecar(path, meta.get("last_modified"), raw=meta.get("raw"))
    _local(con, path)
    assert con.sql("SELECT accn FROM filings_nt").fetchall() == [("n1",)]
    assert row(con)["nt_known_through"] is None


def test_c3_valid_provenance_gives_the_same_eastern_cutoff_on_any_host(tmp_path, monkeypatch):
    import os, time
    from src import config
    monkeypatch.setattr(config, "RAW_DIR", tmp_path / "raw")
    path = make_zip(tmp_path / "s.zip", {CIK: ([nt("n1", "2024-08-01")], [], "3571"), **dating("2024-08-04")})
    _sidecar(path, "Sun, 04 Aug 2024 04:21:09 GMT")
    got = []
    for tz in ("UTC", "America/Denver"):
        monkeypatch.setenv("TZ", tz)
        time.tzset()
        c = connect(":memory:")
        add_company(c, CIK, "ACME", cheap_company())
        _local(c, path)
        got.append(row(c)["nt_known_through"])
    monkeypatch.delenv("TZ")
    time.tzset()
    assert got == [date(2024, 8, 3), date(2024, 8, 3)]


def test_c4_a_snapshot_first_loaded_without_provenance_is_dated_on_replay(con, tmp_path, monkeypatch):
    from src import config
    monkeypatch.setattr(config, "RAW_DIR", tmp_path / "raw")
    path = make_zip(tmp_path / "s.zip", {CIK: ([nt("n1", "2024-08-01")], [], "3571"), **dating("2024-08-04")})
    _local(con, path)
    assert row(con)["nt_known_through"] is None
    _sidecar(path, "Sun, 04 Aug 2024 04:21:09 GMT")
    _local(con, path)
    assert row(con)["nt_known_through"] == date(2024, 8, 3)
    _local(con, path)
    assert con.sql("SELECT count(*) FROM filings_nt").fetchall() == [(1,)]
    assert con.sql("SELECT complete_through FROM filings_nt_snapshots").fetchall() == [(date(2024, 8, 3),)]


def test_c4_the_weekly_check_treats_an_undated_snapshot_as_not_loaded_when_provenance_exists(con, tmp_path, monkeypatch):
    import json
    from src import config
    from src.ingestion import reference
    from src.ingestion.sec import sha256_file
    monkeypatch.setattr(config, "RAW_DIR", tmp_path / "raw")
    path = make_zip(tmp_path / "s.zip", {CIK: ([nt("n1", "2024-08-01")], [], "3571"), **dating("2024-08-04")})
    _local(con, path)
    sha = sha256_file(path)
    assert reference.is_loaded(con, sha)                      # no provenance anywhere: nothing to gain
    (tmp_path / "raw").mkdir()
    (tmp_path / "raw" / "submissions.zip.meta.json").write_text(
        json.dumps({"sha256": sha, "last_modified": "Sun, 04 Aug 2024 04:21:09 GMT"}))
    assert not reference.is_loaded(con, sha)                  # dated evidence exists: load again to date it


@pytest.mark.parametrize("cached", ["[]", "{unterminated"])
def test_c3_scheduled_fetch_ignores_a_malformed_standard_sidecar(con, tmp_path, monkeypatch, cached):
    """Re-check C3: the no-`--zip` path reads the standard sidecar in SecClient.download first.
    Unusable cache metadata is ignored; the full response dates the snapshot itself."""
    import calendar, functools, http.server, os, threading
    from types import SimpleNamespace
    from src import cli, config
    from src.ingestion.sec import SecClient
    srv_dir = tmp_path / "srv"
    srv_dir.mkdir()
    path = make_zip(srv_dir / "submissions.zip", {CIK: ([nt("n1", "2024-08-01")], [], "3571"), **dating("2024-08-04")})
    t = calendar.timegm((2024, 8, 4, 4, 21, 9))               # Sun 04:21 GMT = Sat 00:21 ET
    os.utime(path, (t, t))
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(srv_dir))
    handler.log_message = lambda *a, **k: None
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        monkeypatch.setattr(config, "RAW_DIR", tmp_path / "raw")
        monkeypatch.setattr(config, "SUBMISSIONS_ZIP_URL", f"http://127.0.0.1:{srv.server_address[1]}/submissions.zip")
        monkeypatch.setattr(cli, "_client", lambda: SecClient("test test@example.com", rate_per_s=1000))
        (tmp_path / "raw").mkdir()
        (tmp_path / "raw" / "submissions.zip.meta.json").write_text(cached)
        cli.ingest_companies(con, SimpleNamespace(zip=None, keep_raw=False))
    finally:
        srv.shutdown()
    assert con.sql("SELECT accn FROM filings_nt").fetchall() == [("n1",)]
    assert row(con)["nt_known_through"] == date(2024, 8, 3)
    assert not (tmp_path / "raw" / "submissions.zip").exists()           # deleted after load
