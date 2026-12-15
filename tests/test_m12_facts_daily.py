"""M12 item 11: the daily facts refresh (plan reports/m12-11-facts-refresh-plan-2026-12-03.md, resolved
by Codex at e275c66). Each test is one of the plan's acceptance cases.

Discovery reads the EDGAR daily form index for every open business day; the daily path loads only
pending accessions that are not loaded, never replacing one; the weekly bulk replaces a row with
ordering history only when it is trusted (Last-Modified strictly after `ordered_at`), and a trusted
bulk always advances `ordered_at`; the step keeps to a time budget and never stops the daily.
"""
import json
import time
from collections import Counter
from datetime import date, datetime

import pytest

from src.db.schema import connect
from src.ingestion import companyfacts as cf
from src.ingestion import facts_daily as fd
from src.ingestion.sec import Throttled
from tests.test_m4_screen import doc_for

CIK, ACCN = 1234, "0000001234-26-000001"
DEBT = ("us-gaap", "LongTermDebt", "USD")


@pytest.fixture
def con():
    return connect(":memory:")


def q10(v, accn=ACCN, filed="2026-12-04", end="2026-09-30"):
    return {"end": end, "val": v, "filed": filed, "accn": accn, "form": "10-Q", "fy": 2027, "fp": "Q2"}


def debt_doc(*facts, cik=CIK):
    return doc_for(cik, {DEBT: list(facts)})


def debt(con, accn=ACCN, cik=CIK):
    return sorted(v for (v,) in con.execute("SELECT value FROM xbrl_facts WHERE cik = ? AND accn = ? AND tag = 'LongTermDebt'",
                                            [cik, accn]).fetchall())


def order(con, accn=ACCN, cik=CIK):
    return con.execute("SELECT source, ordered_at FROM loaded_filings WHERE cik = ? AND accn = ?", [cik, accn]).fetchone()


def idx(*rows):
    """An EDGAR daily company index: (form, company, cik, date, accn) rows."""
    head = ("Description: Daily Index of EDGAR Dissemination Feed by Company Name\n\n"
            "Company Name                                                  Form Type   CIK         Date Filed  File Name\n"
            + "-" * 140 + "\n")
    body = "".join(f"{name:<62}{form:<17}{cik:<12}{d:<12}edgar/data/{cik}/{accn}.txt\n" for form, name, cik, d, accn in rows)
    return (head + body).encode("latin-1")


class Sec:
    """Index and companyfacts responses by URL; a callable value raises or returns per call."""
    def __init__(self, docs=None, clock=None, latency=0.0):
        self.docs, self.calls, self.clock, self.latency = dict(docs or {}), [], clock, latency

    def get(self, url, retries=5, timeout=None):
        self.calls.append(url)
        if self.clock is not None:
            self.clock.t += self.latency
        v = self.docs.get(url)
        if v is None:
            raise OSError(f"404 {url}")
        return v() if callable(v) else v


class Clock:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t


def api(cik):
    return fd.FACTS_URL.format(cik=cik)


def index_of(day):
    return fd.index_url(day)


# --- C4: discovery reads the loader's forms --------------------------------------------------

def test_discovery_keeps_exactly_the_loaders_forms(con):
    day = date(2026, 12, 4)
    sec = Sec({index_of(day): idx(("20-F/A", "A PLC", 11, "20261204", "0000000011-26-000001"),
                                  ("10-KT", "B INC", 12, "20261204", "0000000012-26-000001"),
                                  ("8-K", "C INC", 13, "20261204", "0000000013-26-000001"),
                                  ("4", "D INC", 14, "20261204", "0000000014-26-000001"))})
    fd.discover(con, sec, today=day, now=datetime(2026, 12, 5, 4, 0))
    assert fd.FORMS is cf.KEEP_FORMS
    assert sorted(con.execute("SELECT cik, form FROM facts_pending").fetchall()) == [(11, "20-F/A"), (12, "10-KT")]


# --- C1: a day stays open until read on a later run ----------------------------------------

def test_a_friday_index_missing_on_friday_is_read_on_monday_once(con):
    fri, mon = date(2026, 12, 4), date(2026, 12, 7)
    sec = Sec()
    fd.discover(con, sec, today=fri, now=datetime(2026, 12, 5, 4, 0))
    assert con.execute("SELECT count(*) FROM facts_pending").fetchone() == (0,)
    sec.docs[index_of(fri)] = idx(("10-Q", "A INC", CIK, "20261204", ACCN))
    sec.docs[index_of(mon)] = idx()
    fd.discover(con, sec, today=mon, now=datetime(2026, 12, 8, 4, 0))
    assert con.execute("SELECT cik, accn, filed FROM facts_pending").fetchall() == [(CIK, ACCN, fri)]
    assert dict(con.execute("SELECT day, status FROM facts_index_days").fetchall())[fri] == "closed"
    fd.discover(con, sec, today=date(2026, 12, 8), now=datetime(2026, 12, 9, 4, 0))
    assert sec.calls.count(index_of(fri)) == 2                       # not read again once closed


def test_the_quarter_and_year_come_from_the_day(con):
    thu, mon = date(2026, 12, 31), date(2027, 1, 4)
    assert index_of(thu).endswith("/2026/QTR4/company.20261231.idx")
    assert index_of(mon).endswith("/2027/QTR1/company.20270104.idx")
    sec = Sec({index_of(mon): idx()})
    fd.discover(con, sec, today=thu, now=datetime(2027, 1, 1, 4, 0))              # 12-31 not out yet
    sec.docs[index_of(thu)] = idx(("10-Q", "A INC", CIK, "20261231", ACCN))
    sec.docs[index_of(date(2027, 1, 1))] = idx()
    fd.discover(con, sec, today=mon, now=datetime(2027, 1, 5, 4, 0))
    assert con.execute("SELECT accn, filed FROM facts_pending").fetchall() == [(ACCN, thu)]


def test_a_malformed_index_leaves_the_day_open(con):
    day = date(2026, 12, 4)
    sec = Sec({index_of(day): b"<html>Service unavailable</html>"})
    fd.discover(con, sec, today=day, now=datetime(2026, 12, 5, 4, 0))
    assert con.execute("SELECT status FROM facts_index_days WHERE day = ?", [day]).fetchone() == ("error",)
    assert day in fd.days_to_read(con, date(2026, 12, 7))


def test_a_skipped_run_s_days_are_read_by_the_next_run(con):
    sec = Sec({index_of(date(2026, 12, 1)): idx()})
    fd.discover(con, sec, today=date(2026, 12, 1), now=datetime(2026, 12, 2, 4, 0))
    assert fd.days_to_read(con, date(2026, 12, 4)) == [date(2026, 12, 1), date(2026, 12, 2), date(2026, 12, 3),
                                                       date(2026, 12, 4)]


# --- C2: the daily path never replaces ------------------------------------------------------

def test_the_daily_loads_only_pending_accessions_and_never_replaces(con):
    old = "0000001234-26-000000"
    cf.load_docs(con, [debt_doc(q10(100, accn=old, filed="2026-11-01", end="2026-06-30"))])
    con.execute("INSERT INTO facts_pending VALUES (?, ?, '10-Q', DATE '2026-12-04', DATE '2026-12-04', 0, NULL)", [CIK, ACCN])
    payload = json.dumps(debt_doc(q10(90, accn=old, filed="2026-11-01", end="2026-06-30"), q10(200))).encode()
    got = fd.fetch(con, Sec({api(CIK): payload}), now=datetime(2026, 12, 5, 4, 0))
    assert debt(con, old) == [100] and debt(con) == [200]
    assert order(con)[0] == "api" and order(con, old) == (None, None)
    assert got["loaded"] == 1 and con.execute("SELECT count(*) FROM facts_pending").fetchone() == (0,)


def test_an_accession_not_in_the_json_yet_stays_pending(con):
    con.execute("INSERT INTO facts_pending VALUES (?, ?, '10-Q', DATE '2026-12-04', DATE '2026-12-04', 0, NULL)", [CIK, ACCN])
    got = fd.fetch(con, Sec({api(CIK): json.dumps(debt_doc(q10(1, accn="other"))).encode()}),
                   now=datetime(2026, 12, 5, 4, 0))
    assert got["pending"] == 1
    assert con.execute("SELECT attempts, last_error FROM facts_pending").fetchone()[0] == 1


# --- C2, C5, C6: bulk replacement and ordering history ---------------------------------------

def api_load(con, v, at):
    con.execute("INSERT INTO facts_pending VALUES (?, ?, '10-Q', DATE '2026-12-04', DATE '2026-12-04', 0, NULL)", [CIK, ACCN])
    fd.fetch(con, Sec({api(CIK): json.dumps(debt_doc(q10(v))).encode()}), now=at)


def bulk(con, v, instant, sha="s"):
    return cf.load_docs(con, [debt_doc(q10(v))], bulk=(sha, instant))


def test_a_legacy_row_is_replaced_by_an_undated_bulk_as_today(con):
    cf.load_docs(con, [debt_doc(q10(100))])
    assert order(con) == (None, None)
    bulk(con, 110, None)
    assert debt(con) == [110] and order(con) == (None, None)


def test_an_api_row_is_replaced_only_by_a_later_dated_bulk(con):
    api_load(con, 100, datetime(2026, 12, 5, 4, 0))                    # 23:00 ET
    for instant in (None, datetime(2026, 12, 5, 4, 0), datetime(2026, 12, 5, 3, 0)):
        s = bulk(con, 90, instant)
        assert debt(con) == [100] and s.refused == 1
    assert con.execute("SELECT count(*) FROM facts_refused").fetchone() == (3,)
    bulk(con, 110, datetime(2026, 12, 5, 7, 0))                         # 02:00 ET
    assert debt(con) == [110] and order(con) == ("bulk", datetime(2026, 12, 5, 7, 0))


def test_ordering_history_survives_an_unseen_older_or_undated_archive(con):
    """API 23:00 (100) -> bulk 02:00 (110) -> unseen 21:00 (90), undated: refused -> 03:00 (120)."""
    api_load(con, 100, datetime(2026, 12, 5, 4, 0))
    bulk(con, 110, datetime(2026, 12, 5, 7, 0))
    bulk(con, 90, datetime(2026, 12, 5, 2, 0))
    bulk(con, 90, None)
    assert debt(con) == [110] and order(con) == ("bulk", datetime(2026, 12, 5, 7, 0))
    bulk(con, 120, datetime(2026, 12, 5, 8, 0))
    assert debt(con) == [120]


def test_a_trusted_unchanged_bulk_advances_ordering_history(con):
    """02:00 installs 110; 04:00 confirms it (ordered_at 04:00); unseen 03:00 (90) changes nothing
    and is refused; 05:00 (120) replaces."""
    api_load(con, 100, datetime(2026, 12, 5, 4, 0))
    bulk(con, 110, datetime(2026, 12, 5, 7, 0))
    bulk(con, 110, datetime(2026, 12, 5, 9, 0))
    assert order(con) == ("bulk", datetime(2026, 12, 5, 9, 0))
    assert bulk(con, 90, datetime(2026, 12, 5, 8, 0)).refused == 1 and debt(con) == [110]
    bulk(con, 120, datetime(2026, 12, 5, 10, 0))
    assert debt(con) == [120]


# --- C3: a bounded step that never stops the daily -------------------------------------------

def test_a_large_day_with_an_outage_ends_within_the_budget_and_retries_next_run(con):
    clock = Clock()
    ciks = list(range(10_000, 10_650))
    for c in ciks:
        con.execute("INSERT INTO facts_pending VALUES (?, ?, '10-Q', DATE '2026-12-04', DATE '2026-12-04', 0, NULL)",
                    [c, f"{c:010d}-26-000001"])
    docs = {api(c): json.dumps(debt_doc(q10(1, accn=f"{c:010d}-26-000001"), cik=c)).encode() for c in ciks}

    def outage():
        raise Throttled("SEC throttled after 1 attempts")
    for c in ciks[19:]:
        docs[api(c)] = outage
    sec = Sec(docs, clock=clock, latency=2.0)
    got = fd.fetch(con, sec, now=datetime(2026, 12, 5, 4, 0), budget_s=600, clock=clock)
    assert clock.t <= 600 + 2.0
    assert got["loaded"] == 19 and got["stopped"] == "throttled" and got["attempted"] == 22
    assert got["pending"] == 650 - 19
    for c in ciks[19:]:
        docs[api(c)] = json.dumps(debt_doc(q10(1, accn=f"{c:010d}-26-000001"), cik=c)).encode()
    got = fd.fetch(con, Sec(docs), now=datetime(2026, 12, 8, 4, 0), budget_s=600)
    assert got["loaded"] == 631 and got["pending"] == 0


def test_the_budget_stops_a_slow_day_and_counts_what_is_deferred(con):
    clock = Clock()
    for c in range(100):
        con.execute("INSERT INTO facts_pending VALUES (?, ?, '10-Q', DATE '2026-12-04', DATE '2026-12-04', 0, NULL)",
                    [c + 1, f"{c + 1:010d}-26-000001"])
    docs = {api(c + 1): json.dumps(debt_doc(q10(1, accn=f"{c + 1:010d}-26-000001"), cik=c + 1)).encode() for c in range(100)}
    got = fd.fetch(con, Sec(docs, clock=clock, latency=10.0), now=datetime(2026, 12, 5, 4, 0), budget_s=600, clock=clock)
    assert got["stopped"] == "budget" and got["loaded"] == 60 and got["pending"] == 40


def test_the_daily_step_never_fails_the_run(con, monkeypatch, capsys):
    from src import cli
    monkeypatch.setattr(cli, "_client", lambda: object())
    monkeypatch.setattr(fd, "run", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("index parser broke")))
    cli.ingest_facts_daily(con, None)                                  # no exception
    assert "index parser broke" in capsys.readouterr().out
    assert ["ingest", "facts-daily"] in cli.RUN_STEPS["daily"]
    steps = cli.RUN_STEPS["daily"]
    assert steps.index(["ingest", "facts-daily"]) < steps.index(["sync-vault"])


def test_unfinished_work_is_a_health_warning(con):
    from src import ops
    con.execute("INSERT INTO facts_pending VALUES (?, ?, '10-Q', DATE '2026-12-01', DATE '2026-12-01', 2, 'throttled')",
                [CIK, ACCN])
    con.execute("INSERT INTO facts_index_days VALUES (DATE '2026-12-02', 'error', TIMESTAMP '2026-12-03 04:00', NULL, 'x')")
    w = " ".join(ops.facts_daily_warnings(con, date(2026, 12, 4), datetime(2026, 12, 4, 21, 0)))
    assert "1 accession" in w and "2026-12-02" in w


# --- point in time --------------------------------------------------------------------------

def test_a_daily_loaded_fact_is_invisible_before_its_filing_date(con):
    from src.db.pit import concept
    api_load(con, 100, datetime(2026, 12, 5, 4, 0))
    con.execute("INSERT INTO concept_map VALUES ('ltd_test', 'us-gaap', 'LongTermDebt', 'USD', 1)")
    assert concept(con, "ltd_test", date(2026, 12, 3)).fetchall() == []
    assert [r[7] for r in concept(con, "ltd_test", date(2026, 12, 4)).fetchall()] == [100]


# --- review round 1 (Codex) ----------------------------------------------------------------

class Wall:
    """A wall clock that advances with each fake request."""
    def __init__(self, start):
        self.t = start

    def __call__(self):
        return self.t


def test_c1_an_api_load_is_stamped_with_its_response_time(con):
    from datetime import timedelta
    wall = Wall(datetime(2026, 12, 5, 4, 0))
    con.execute("INSERT INTO facts_pending VALUES (?, ?, '10-Q', DATE '2026-12-04', DATE '2026-12-04', 0, NULL)", [CIK, ACCN])

    def slow():
        wall.t += timedelta(minutes=5)                                 # the response lands at 04:05
        return json.dumps(debt_doc(q10(110))).encode()
    fd.fetch(con, Sec({api(CIK): slow}), now=datetime(2026, 12, 5, 4, 0), wall=wall)
    assert order(con) == ("api", datetime(2026, 12, 5, 4, 5))
    assert bulk(con, 90, datetime(2026, 12, 5, 4, 3)).refused == 1 and debt(con) == [110]
    bulk(con, 120, datetime(2026, 12, 5, 4, 6))
    assert debt(con) == [120]


def test_c2_the_listed_cik_is_queued_not_the_path_folder(con):
    day = date(2026, 12, 4)
    body = idx(("10-Q", "A INC", CIK, "20261204", ACCN)).replace(f"edgar/data/{CIK}/".encode(), b"edgar/data/920/")
    fd.discover(con, Sec({index_of(day): body}), today=day, now=datetime(2026, 12, 5, 4, 0))
    assert con.execute("SELECT cik FROM facts_pending").fetchall() == [(CIK,)]


def test_c2_a_payload_for_another_company_writes_nothing(con):
    con.execute("INSERT INTO facts_pending VALUES (?, ?, '10-Q', DATE '2026-12-04', DATE '2026-12-04', 0, NULL)", [CIK, ACCN])
    got = fd.fetch(con, Sec({api(CIK): json.dumps(debt_doc(q10(110), cik=2345)).encode()}), now=datetime(2026, 12, 5, 4, 0))
    assert con.execute("SELECT count(*) FROM xbrl_facts").fetchone() == (0,)
    assert got["failed"] == 1 and "2345" in con.execute("SELECT last_error FROM facts_pending").fetchone()[0]


def test_c3_a_malformed_body_fails_only_its_company(con):
    from src import ops
    other = 5678
    for c, a in ((CIK, ACCN), (other, "0000005678-26-000001")):
        con.execute("INSERT INTO facts_pending VALUES (?, ?, '10-Q', DATE '2026-12-04', DATE '2026-12-04', 0, NULL)", [c, a])
    got = fd.fetch(con, Sec({api(CIK): b"{not json", api(other): json.dumps(
        debt_doc(q10(5, accn="0000005678-26-000001"), cik=other)).encode()}), now=datetime(2026, 12, 5, 4, 0))
    assert got["loaded"] == 1 and got["failed"] == 1
    assert con.execute("SELECT cik, attempts FROM facts_pending").fetchall() == [(CIK, 1)]
    assert any("failed" in w for w in ops.facts_daily_warnings(con, date(2026, 12, 4), None))


def test_c3_work_never_attempted_is_a_warning_too(con):
    from src import ops
    con.execute("INSERT INTO facts_pending VALUES (?, ?, '10-Q', DATE '2026-12-04', DATE '2026-12-04', 0, NULL)", [CIK, ACCN])
    assert any("deferred" in w for w in ops.facts_daily_warnings(con, date(2026, 12, 4), None))


def test_c4_a_damaged_eligible_row_rejects_the_index_and_a_clean_empty_one_closes(con):
    day = date(2026, 12, 4)
    good = idx(("10-Q", "A INC", CIK, "20261204", ACCN))
    damaged = good[:good.rindex(b"edgar/")] + b"edgar/da\n"
    sec = Sec({index_of(day): damaged})
    fd.discover(con, sec, today=day, now=datetime(2026, 12, 5, 4, 0))
    fd.discover(con, sec, today=date(2026, 12, 7), now=datetime(2026, 12, 8, 4, 0))
    assert con.execute("SELECT status FROM facts_index_days WHERE day = ?", [day]).fetchone() == ("error",)
    assert con.execute("SELECT count(*) FROM facts_pending").fetchone() == (0,)
    sec.docs[index_of(day)] = good
    fd.discover(con, sec, today=date(2026, 12, 7), now=datetime(2026, 12, 8, 4, 0))
    assert con.execute("SELECT cik FROM facts_pending").fetchall() == [(CIK,)]
    con2 = connect(":memory:")
    clean = Sec({index_of(day): idx(("8-K", "B INC", 99, "20261204", "0000000099-26-000001")),
                 index_of(date(2026, 12, 7)): idx()})
    fd.discover(con2, clean, today=day, now=datetime(2026, 12, 5, 4, 0))
    fd.discover(con2, clean, today=date(2026, 12, 7), now=datetime(2026, 12, 8, 4, 0))
    assert con2.execute("SELECT status, n_filings FROM facts_index_days WHERE day = ?", [day]).fetchone() == ("closed", 0)


def test_c5_old_days_and_old_accessions_stay_eligible_until_read(con):
    day = date(2026, 11, 2)
    sec = Sec()
    fd.discover(con, sec, today=day, now=datetime(2026, 11, 3, 4, 0))
    fd.discover(con, sec, today=date(2026, 11, 20), now=datetime(2026, 11, 21, 4, 0))   # 18 days of 503s
    assert day in fd.days_to_read(con, date(2026, 11, 23))
    sec.docs[index_of(day)] = idx(("10-Q", "A INC", CIK, "20261102", ACCN))
    for d in fd.days_to_read(con, date(2026, 11, 23)):
        sec.docs.setdefault(index_of(d), idx())
    fd.discover(con, sec, today=date(2026, 11, 23), now=datetime(2026, 11, 24, 4, 0))
    got = fd.fetch(con, Sec({api(CIK): json.dumps(debt_doc(q10(1, filed="2026-11-02"))).encode()}),
                   now=datetime(2026, 12, 30, 4, 0))                      # 37 days after discovery
    assert got["loaded"] == 1 and debt(con) == [1]


def test_c5_edgar_holidays_are_not_requested(con):
    sec = Sec({index_of(date(2026, 11, 25)): idx(), index_of(date(2026, 11, 27)): idx()})
    fd.discover(con, sec, today=date(2026, 11, 25), now=datetime(2026, 11, 26, 4, 0))
    fd.discover(con, sec, today=date(2026, 11, 27), now=datetime(2026, 11, 28, 4, 0))
    assert index_of(date(2026, 11, 26)) not in sec.calls                  # Thanksgiving
    assert fd.days_to_read(con, date(2026, 11, 30)) == [date(2026, 11, 27), date(2026, 11, 30)]


def test_c6_one_deadline_covers_discovery_and_fetch(con):
    clock = Clock()
    days = fd._weekdays(date(2026, 11, 23), date(2026, 12, 4))
    con.execute("INSERT INTO facts_index_days VALUES (DATE '2026-11-20', 'closed', TIMESTAMP '2026-11-21 04:00', 0, NULL)")
    con.execute("INSERT INTO facts_pending VALUES (?, ?, '10-Q', DATE '2026-11-20', DATE '2026-11-20', 0, NULL)", [CIK, ACCN])
    sec = Sec({index_of(d): idx() for d in days}, clock=clock, latency=90.0)
    r = fd.run(con, sec, date(2026, 12, 4), now=datetime(2026, 12, 5, 4, 0), budget_s=600, clock=clock)
    assert clock.t <= 600 + 90
    assert r["discover"]["stopped"] == "budget" and api(CIK) not in sec.calls
    assert con.execute("SELECT count(*) FROM facts_pending").fetchone() == (1,)


def test_c6_a_request_never_waits_past_the_deadline(con):
    clock = Clock()
    seen = []

    class Timed(Sec):
        def get(self, url, retries=5, timeout=None):
            seen.append(timeout)
            return super().get(url, retries)
    con.execute("INSERT INTO facts_pending VALUES (?, ?, '10-Q', DATE '2026-12-04', DATE '2026-12-04', 0, NULL)", [CIK, ACCN])
    clock.t = 590.0
    fd.fetch(con, Timed({api(CIK): json.dumps(debt_doc(q10(1))).encode()}), now=datetime(2026, 12, 5, 4, 0),
             deadline=600.0, clock=clock)
    assert seen and seen[-1] <= 10.0


def test_c7_a_refusal_keeps_both_payload_hashes(con):
    api_load(con, 100, datetime(2026, 12, 5, 4, 0))
    prior = con.execute("SELECT source_sha256 FROM loaded_filings").fetchone()[0]
    bulk(con, 90, None, sha="refused")
    bulk(con, 120, datetime(2026, 12, 5, 8, 0), sha="later")
    assert con.execute("SELECT prior_sha256, bulk_sha256 FROM facts_refused").fetchall() == [(prior, "refused")]


def test_c6_the_real_client_passes_the_shorter_timeout():
    from src.ingestion.sec import SecClient
    c, seen = SecClient("test test@example.com"), []

    class Raw:
        def __init__(self):
            self.left = [b"{}"]

        def read1(self, n, decode_content=None):
            return self.left.pop() if self.left else b""

    class R:
        status_code, content = 200, b"{}"

        def __init__(self):
            self.raw = Raw()

        def raise_for_status(self):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False
    c._session.get = lambda url, headers=None, stream=False, timeout=None: seen.append(timeout) or R()
    c.get("https://www.sec.gov/x", retries=1, timeout=7.5)
    c.get("https://www.sec.gov/x", retries=1, timeout=900)
    assert seen == [7.5, 60]


# --- review round 2 (Codex) ----------------------------------------------------------------

@pytest.fixture
def drip():
    """A localhost server sending an 8-byte body one byte every 130 ms (each read within any
    inactivity timeout above 0.13 s, the whole body ~1 s)."""
    import http.server
    import threading

    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            import time as t
            self.send_response(200)
            self.send_header("Content-Length", "8")
            self.end_headers()
            for b in b"{}      ":
                self.wfile.write(bytes([b]))
                self.wfile.flush()
                t.sleep(0.13)

        def log_message(self, *a):
            pass
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_address[1]}/x"
    srv.shutdown()


def test_c6_the_deadline_covers_the_whole_body(drip):
    import time as t
    from src.ingestion.sec import SecClient
    c = SecClient("test test@example.com")
    t0 = t.monotonic()
    with pytest.raises(TimeoutError):
        c.get(drip, retries=1, timeout=0.25)
    assert t.monotonic() - t0 < 0.6
    assert c.get(drip, retries=1, timeout=5) == b"{}      "


def test_c6_no_backoff_after_the_last_attempt(monkeypatch):
    from src.ingestion import sec as s
    c, slept = s.SecClient("test test@example.com"), []

    class R:
        status_code = 429

        def close(self):
            pass
    c._session.get = lambda *a, **k: R()
    monkeypatch.setattr(s.time, "sleep", lambda x: slept.append(x))
    with pytest.raises(Throttled):
        c.get("https://www.sec.gov/x", retries=1, timeout=0.2)
    assert [x for x in slept if x >= 1] == []


def test_c6_a_short_time_left_is_not_rounded_up(con):
    seen = []

    class Timed(Sec):
        def get(self, url, retries=5, timeout=None):
            seen.append(timeout)
            return super().get(url, retries)
    clock = Clock()
    clock.t = 599.8
    con.execute("INSERT INTO facts_pending VALUES (?, ?, '10-Q', DATE '2026-12-04', DATE '2026-12-04', 0, NULL)", [CIK, ACCN])
    fd.fetch(con, Timed({api(CIK): json.dumps(debt_doc(q10(1))).encode()}), now=datetime(2026, 12, 5, 4, 0),
             deadline=600.0, clock=clock)
    assert seen and seen[-1] <= 0.2 + 1e-9


def test_c6_throttled_discovery_stops_the_facts_phase(con):
    def refused():
        raise Throttled("SEC throttled after 1 attempts")
    con.execute("INSERT INTO facts_index_days VALUES (DATE '2026-11-27', 'closed', TIMESTAMP '2026-11-28 04:00', 0, NULL)")
    con.execute("INSERT INTO facts_pending VALUES (?, ?, '10-Q', DATE '2026-11-27', DATE '2026-11-27', 0, NULL)", [CIK, ACCN])
    days = fd._business_days(date(2026, 11, 30), date(2026, 12, 4))
    sec = Sec({**{index_of(d): refused for d in days}, api(CIK): json.dumps(debt_doc(q10(1))).encode()})
    r = fd.run(con, sec, date(2026, 12, 4), now=datetime(2026, 12, 5, 4, 0))
    assert r["discover"]["stopped"] == "throttled" and api(CIK) not in sec.calls
    assert r["fetch"]["stopped"] == "throttled" and r["fetch"]["pending"] == 1


def test_c8_an_unresolved_company_does_not_keep_the_first_turn(con):
    low, high = 1000, 2000
    for c in (low, high):
        con.execute("INSERT INTO facts_pending VALUES (?, ?, '10-Q', DATE '2026-12-04', DATE '2026-12-04', 0, NULL)",
                    [c, f"{c:010d}-26-000001"])
    docs = {api(low): json.dumps(debt_doc(q10(1, accn="other"), cik=low)).encode(),
            api(high): json.dumps(debt_doc(q10(2, accn=f"{high:010d}-26-000001"), cik=high)).encode()}
    for day in range(3):
        clock = Clock()
        sec = Sec(docs, clock=clock, latency=10.0)
        fd.fetch(con, sec, now=datetime(2026, 12, 5 + day, 4, 0), budget_s=5, clock=clock)
    assert con.execute("SELECT cik FROM facts_pending").fetchall() == [(low,)]
    assert debt(con, f"{high:010d}-26-000001", high) == [2]


# --- review round 3 (Codex): the deadline also covers the wait for headers -------------------

@pytest.fixture
def slow_server():
    """Mode 'headers': status and headers one line every 0.12 s, empty body (~0.5 s in all).
    Mode 'first': headers after 0.2 s, then the first body byte after another 0.2 s."""
    import http.server
    import threading
    import time as t

    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path == "/headers":
                for ln in (b"HTTP/1.1 200 OK\r\n", b"Content-Length: 0\r\n", b"X-A: 1\r\n", b"X-B: 2\r\n", b"\r\n"):
                    self.wfile.write(ln)
                    self.wfile.flush()
                    t.sleep(0.12)
            else:
                t.sleep(0.2)
                self.wfile.write(b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\n\r\n")
                self.wfile.flush()
                t.sleep(0.2)
                self.wfile.write(b"{}")

        def log_message(self, *a):
            pass
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_address[1]}"
    srv.shutdown()


@pytest.mark.parametrize("path", ["/headers", "/first"])
def test_c6_the_deadline_covers_the_wait_for_headers(slow_server, path):
    import time as t
    from src.ingestion.sec import SecClient
    c = SecClient("test test@example.com")
    t0 = t.monotonic()
    with pytest.raises(TimeoutError):
        c.get(slow_server + path, retries=1, timeout=0.25)
    assert t.monotonic() - t0 < 0.33


# --- SEC's wrapped column header (Codex LINE 2026-12-10 14:31) ----------------------------------

WRAPPED_HEAD = ("Description:           Daily Index of EDGAR Dissemination Feed by Company Name\n"
                "Last Data Received:    Dec 7, 2026\n"
                "Comments:              webmaster@sec.gov\n"
                "Anonymous FTP:         ftp://ftp.sec.gov/edgar/\n \n \n \n \n"
                "Company Name                                                  Form Type   CIK\n"
                "      Date Filed  File Name\n" + "-" * 145 + "\n")


def wrapped_idx(*rows):
    """company.20261207.idx as SEC served it (read 2026-12-12): the header wraps after CIK."""
    body = "".join(f"{name:<62}{form:<17}{cik:<12}{d:<12}edgar/data/{cik}/{accn}.txt\n"
                   for form, name, cik, d, accn in rows)
    return (WRAPPED_HEAD + body).encode("latin-1")


def test_an_index_whose_header_wraps_after_cik_is_read(con):
    """Every facts-daily run from Dec 4 to Dec 10 read no index day: parse_index wanted Form Type
    and File Name on one line."""
    body = wrapped_idx(("10-Q", "A INC", CIK, "20261204", ACCN), ("1-A", "B LLC", 944130, "20261204",
                                                                   "0000944130-26-000031"))
    assert fd.parse_index(body) == [("10-Q", CIK, ACCN)]
    day = date(2026, 12, 4)
    sec = Sec({index_of(day): body})
    fd.discover(con, sec, today=day, now=datetime(2026, 12, 4, 23, 0))
    assert con.execute("SELECT status FROM facts_index_days WHERE day = ?", [day]).fetchone() == ("open",)   # was error
    assert con.execute("SELECT accn FROM facts_pending").fetchall() == [(ACCN,)]
    sec.docs[index_of(date(2026, 12, 7))] = wrapped_idx()
    fd.discover(con, sec, today=date(2026, 12, 7), now=datetime(2026, 12, 8, 4, 0))
    assert con.execute("SELECT status FROM facts_index_days WHERE day = ?", [day]).fetchone() == ("closed",)


def test_a_wrapped_header_with_a_damaged_eligible_row_still_fails(con):
    body = WRAPPED_HEAD.encode() + b"A INC                                                         10-Q             1234   2026120\n"
    with pytest.raises(ValueError, match="damaged index row"):
        fd.parse_index(body)


def test_a_separator_without_the_column_header_is_not_an_index():
    with pytest.raises(ValueError, match="no column header"):
        fd.parse_index(b"<html><pre>Company Name list\n" + b"-" * 40 + b"\nx  10-Q  1 20261204 y</pre></html>")


@pytest.mark.parametrize("head", [
    "Company Name                                                  Form Type   CIK\n      File Name\n",
    "<html><pre>Company Name catalogue\nList by File Name</pre></html>\n",
    "Company Name   Form Type   Date Filed   CIK   File Name\n",                    # out of order
    "Company Name   Form Type\n   CIK   Date Filed  File Name\n",                   # wrapped elsewhere
    "Form Type   Company Name                                                  CIK\n      Date Filed  File Name\n",  # the form index
])
def test_a_header_without_the_five_ordered_labels_is_not_an_index_and_the_day_stays_open(con, head):
    """Codex, early review of #129: these returned [] and would close a past day with no filings."""
    body = (head + "-" * 141 + "\n").encode()
    with pytest.raises(ValueError, match="no column header"):
        fd.parse_index(body)
    day = date(2026, 12, 4)
    fd.discover(con, Sec({index_of(day): body}), today=day, now=datetime(2026, 12, 5, 4, 0))
    assert con.execute("SELECT status FROM facts_index_days WHERE day = ?", [day]).fetchone() == ("error",)


# --- SEC stopped the daily form index after Dec 4 (Codex LINE 2026-12-12) ------------------------

def test_discovery_reads_the_daily_company_index():
    """form.20261207.idx was never published; the QTR4 listing has company.20261207.idx onward."""
    assert fd.index_url(date(2026, 12, 7)) == "https://www.sec.gov/Archives/edgar/daily-index/2026/QTR4/company.20261207.idx"


REAL_ROWS = (   # company.20261207.idx, read 2026-12-12 (rows as sent)
    "10x Genomics, Inc.                                            SCHEDULE 13G/A   1770787     20261207    "
    "edgar/data/1770787/0000080255-26-000749.txt\n"
    "Birdie Win Corp                                               10-Q             1873213     20261207    "
    "edgar/data/1873213/0001493152-26-055535.txt\n"
    "FAMILY OFFICE OF AMERICA, INC.                                10-K/A           1871181     20261207    "
    "edgar/data/1871181/0001493152-26-055555.txt\n")


def test_real_company_index_rows_are_read():
    body = (WRAPPED_HEAD + REAL_ROWS).encode("latin-1")
    assert fd.parse_index(body) == [("10-Q", 1873213, "0001493152-26-055535"), ("10-K/A", 1871181, "0001493152-26-055555")]


def test_a_company_named_like_a_form_is_read_by_its_form():
    body = wrapped_idx(("D", "10-Q HOLDINGS  LLC", 21, "20261207", "0000000021-26-000001"),
                       ("10-Q", "10-K  PARTNERS LP", 22, "20261207", "0000000022-26-000001"))
    assert fd.parse_index(body) == [("10-Q", 22, "0000000022-26-000001")]


def test_a_damaged_row_of_an_ineligible_form_is_skipped():
    body = WRAPPED_HEAD.encode() + b"B INC                                                         D                99   2026120\n"
    assert fd.parse_index(body) == []


def test_the_dec_11_run_reads_the_days_whose_form_index_sec_never_published(con, monkeypatch):
    """The Dec 11 daily through the real client, against SEC as it answered on 2026-12-12: each
    form.YYYYMMDD.idx after Dec 4 a 403 with S3's AccessDenied (which the client counts as a
    throttle, so discovery stopped 'throttled' before Dec 10), each company.YYYYMMDD.idx a 200."""
    import requests
    from src.ingestion import sec as s
    from tests.test_sec_access_denied import S3_DENIED
    days = [date(2026, 12, d) for d in (7, 8, 9, 10, 11)]
    have = {fd.index_url(d): wrapped_idx(("10-Q", "A INC", CIK, f"{d:%Y%m%d}", f"0000001234-26-00000{d.day - 6}"))
            for d in days}
    c, asked = s.SecClient("test test@example.com"), []

    class Body:
        def __init__(self, status, body):
            self.status_code, self.content, self.headers = status, body, {}
            self.raw = type("Raw", (), {"left": [body], "read1": lambda me, n, decode_content=None:
                                         me.left.pop() if me.left else b""})()

        def close(self):
            pass

        def raise_for_status(self):
            if self.status_code >= 400:
                raise requests.HTTPError(str(self.status_code), response=self)

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    def get(url, **k):
        asked.append(url)
        return Body(200, have[url]) if url in have else Body(403, S3_DENIED)
    c._session.get = get
    monkeypatch.setattr(s.time, "sleep", lambda x: None)
    con.execute("INSERT INTO facts_index_days VALUES (DATE '2026-12-04', 'closed', TIMESTAMP '2026-12-05 04:05', 25, NULL)")
    for d in days[:3]:
        con.execute("INSERT INTO facts_index_days VALUES (?, 'error', TIMESTAMP '2026-12-11 04:05', NULL, 'Throttled')", [d])
    got = fd.discover(con, c, today=date(2026, 12, 11), now=datetime(2026, 12, 12, 4, 5),
                      deadline=time.monotonic() + 30)
    assert "stopped" not in got and (got["read"], got["error"], c.throttled) == (5, 0, 0)
    assert asked == [fd.index_url(d) for d in days] and all("/company." in u for u in asked)
    assert con.execute("SELECT count(*) FROM facts_pending").fetchone() == (5,)
    assert con.execute("SELECT status, count(*) FROM facts_index_days WHERE day > DATE '2026-12-04' "
                       "GROUP BY 1 ORDER BY 1").fetchall() == [("closed", 4), ("open", 1)]


# --- Codex PR #130 C1: the form is read at the Form Type column ---------------------------------

LONG = "LONG  " + "X" * 54     # 60 characters, two spaces inside the name


def test_c1_the_form_starts_at_the_form_type_column():
    """Every row of company.20261201-11.idx (seven files, 27,427 rows) starts its form at the Form
    Type label's column, 63. Read from the right, a row one padding space short took the name's
    tail as part of the form and dropped the 10-Q."""
    good = wrapped_idx(("10-Q", LONG, CIK, "20261207", ACCN))
    assert fd.parse_index(good) == [("10-Q", CIK, ACCN)]
    short = good.replace(LONG.encode() + b"  10-Q", LONG.encode() + b" 10-Q")
    assert short != good
    with pytest.raises(ValueError, match="damaged index row"):
        fd.parse_index(short)


def test_c1_a_day_with_a_row_one_space_short_stays_in_error(con):
    day = date(2026, 12, 7)
    good = wrapped_idx(("10-Q", LONG, CIK, "20261207", ACCN))
    short = good.replace(LONG.encode() + b"  10-Q", LONG.encode() + b" 10-Q")
    con.execute("INSERT INTO facts_index_days VALUES (DATE '2026-12-04', 'closed', TIMESTAMP '2026-12-05 04:05', 25, NULL)")
    fd.discover(con, Sec({index_of(day): short, index_of(date(2026, 12, 8)): wrapped_idx()}), today=date(2026, 12, 8), now=datetime(2026, 12, 9, 4, 0))
    assert con.execute("SELECT status FROM facts_index_days WHERE day = ?", [day]).fetchone() == ("error",)
    assert con.execute("SELECT count(*) FROM facts_pending").fetchone() == (0,)
    fd.discover(con, Sec({index_of(day): good, index_of(date(2026, 12, 8)): wrapped_idx()}),
                today=date(2026, 12, 8), now=datetime(2026, 12, 9, 5, 0))
    assert con.execute("SELECT status FROM facts_index_days WHERE day = ?", [day]).fetchone() == ("closed",)
    assert con.execute("SELECT accn FROM facts_pending").fetchall() == [(ACCN,)]
