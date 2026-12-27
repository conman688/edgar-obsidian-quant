"""The backup for a thin night: closes Yahoo left out, from Massive's daily market summary. On 2026-12-31
a night like 12-22 (4,116 of 4,166 missing) would lose the first forward month-end for good."""
import json
import threading
import time
from datetime import date, datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from zoneinfo import ZoneInfo

import pytest

from src import cli, ops
from src.ingestion import backup_close, prices
from tests.test_price_coverage import THU, WED, gap, seeded
from tests.test_price_retry import ALL, FULL, Provider, clock, closes, night, one_retry, rows, with_history  # noqa: F401

KEY = "k3y-that-must-not-leak"


class Massive:
    """In place of backup_close.fetch: {session: {symbol: close}}, or an exception to raise."""
    def __init__(self, answers, clock):
        self.answers, self.clock, self.asked = answers, clock, []

    def __call__(self, session, adjusted, until):
        if self.clock.now >= until:                                   # as the real one does
            raise backup_close.BackupError("no time to ask")
        self.asked.append((session, adjusted))
        if isinstance(self.answers, Exception):
            raise self.answers
        return dict(self.answers[session])


@pytest.fixture
def massive(monkeypatch, clock):  # noqa: F811
    """Turns the backup on with the given answers; three companies, and one tonight, are enough to compare."""
    def use(answers):
        m = Massive(answers, clock)
        monkeypatch.setenv("MASSIVE_API_KEY", KEY)
        monkeypatch.setattr(backup_close, "time", clock)
        monkeypatch.setattr(backup_close, "MIN_COMPARED", 3)
        monkeypatch.setattr(backup_close, "MIN_TONIGHT", 1)
        monkeypatch.setattr(backup_close, "fetch", m)
        return m
    return use


def good(n=3, close=11.0):
    """Agrees with seeded()'s 10.0 on WED; `close` on THU."""
    return {WED: {f"T{i}": 10.0 for i in range(1, n + 1)}, THU: {f"T{i}": close for i in range(1, n + 1)}}


def session_rows(con, d=THU):
    return con.execute("SELECT ticker, close_raw, source FROM prices WHERE price_date = ? ORDER BY 1", [d]).fetchall()


# --- a thin night ------------------------------------------------------------------------------------

def test_a_thin_night_is_filled_after_the_last_retry_and_says_where_from(night, massive, capsys):  # noqa: F811
    a = good(close=11.5)
    a[THU]["T1"] = 11.01                                              # a cent from Yahoo's 11.0: they agree
    con, m = seeded(3, 0), massive(a)
    p = Provider({"T1"})                                              # Yahoo never sends T2 and T3
    r, waits = night(con, p)
    assert waits == list(cli.PRICE_RETRY_WAITS)                       # Yahoo keeps every retry
    assert m.asked == [(WED, True), (THU, False)]
    # T1 keeps Yahoo's own close.
    assert session_rows(con) == [("T1", 11.0, "yahoo"), ("T2", 11.5, "massive"), ("T3", 11.5, "massive")]
    assert r["status"] == "ok"


def test_the_filled_night_passes_the_forward_gate_and_health_names_the_backup(night, massive):  # noqa: F811
    con = seeded(100, 0)
    night(con, Provider({"T1"}))                                      # no key: as before
    assert "1 of 100 companies" in cli._forward_prices_problem(con, THU)
    massive(good(99))                                                 # and one company neither source has
    r, _ = night(con, Provider({"T1"}))
    assert cli._forward_prices_problem(con, THU) is None and gap(r) == []
    assert "99 of 100 companies have a close for the 2026-12-17 session, 1 missing, 98 of them from the backup (massive)" \
        in ops.render_health(r)


def test_without_a_key_nothing_is_asked(night, massive, monkeypatch):  # noqa: F811
    con, m = seeded(3, 0), massive(good())
    monkeypatch.delenv("MASSIVE_API_KEY")
    night(con, Provider(set()))
    assert m.asked == [] and session_rows(con) == []


def test_a_normal_night_asks_nothing(night, massive):  # noqa: F811
    m = massive(good(200))
    night(seeded(200, 0), Provider({f"T{i}" for i in range(3, 201)}))   # 1% missing: within the limit
    night(seeded(3, 0), Provider(set(), ALL))                          # thin, then Yahoo's retry has them
    assert m.asked == []


def test_a_past_session_is_never_filled(night, massive, clock):  # noqa: F811
    """A Saturday run expects Friday's session: a missed day is not filled in afterwards."""
    fri, sat = date(2026, 12, 18), date(2026, 12, 19)
    con, m = seeded(3, 0, fri, THU), massive({THU: {}, fri: {}})
    clock.set(sat, 21)
    night(con, Provider(set()), today=sat)
    assert m.asked == [] and session_rows(con, fri) == []


def test_a_run_before_the_close_asks_nothing(night, massive, clock):  # noqa: F811
    m = massive(good())
    clock.set(THU, 6)
    night(seeded(3, 0), Provider(set()))
    assert m.asked == []


def test_only_the_whole_strict_refresh_uses_the_backup(night, massive):  # noqa: F811
    m = massive(good())
    night(seeded(3, 0), Provider(set()), argv=("ingest", "prices"))
    night(seeded(3, 0), Provider(set()), argv=("ingest", "prices", "--strict", "--ticker", "T1"))
    assert m.asked == []


# --- it proves itself first --------------------------------------------------------------------------

def refused(night, massive, capsys, answers, n=3):  # noqa: F811
    con = seeded(n, 0)
    massive(answers)
    r, _ = night(con, Provider({f"T{n}"}))                            # one close to check tonight's answer against
    assert session_rows(con) == [(f"T{n}", 11.0, "yahoo")] and r["status"] == "ok" and len(gap(r)) == 1
    out = capsys.readouterr().out
    assert KEY not in out
    return [x for x in out.splitlines() if "backup" in x][-1]


def test_too_few_companies_to_compare(night, massive, capsys):  # noqa: F811
    a = good()
    del a[WED]["T3"]
    assert "2 of 3 companies" in refused(night, massive, capsys, a)


def test_a_previous_session_that_disagrees_stops_it(night, massive, capsys):  # noqa: F811
    a = good(400)
    for i in range(1, 4):                                             # 3 of 400: over 0.5%
        a[WED][f"T{i}"] = 10.1
    assert "3 of 400" in refused(night, massive, capsys, a, 400)


def test_one_far_off_close_stops_it_when_that_is_over_a_thousandth(night, massive, capsys):  # noqa: F811
    a = good(400)
    a[WED]["T1"] = 10.3                                               # over 2%
    assert "1 of 400 companies differ on 2026-12-16, 1 by over 2%" in refused(night, massive, capsys, a, 400)


def test_tonights_own_closes_must_agree_too(night, massive):  # noqa: F811
    """Yesterday's answer can be right and tonight's not final yet: Yahoo's few closes tonight show it."""
    con = seeded(100, 0)
    massive(good(100, close=11.5))                                    # Yahoo says 11.0
    night(con, Provider({"T1", "T2", "T3"}))
    assert [t for t, *_ in session_rows(con)] == ["T1", "T2", "T3"]


def test_a_cent_on_a_penny_stock_is_agreement_though_it_is_over_two_percent():
    """2026-12-09 with Yahoo's real gaps of 12-23: 0 of 1,749 companies differed, yet 4 penny stocks counted as far off."""
    ours, theirs = {f"T{i}": 0.30 for i in range(1000)}, {f"T{i}": 0.309 for i in range(1000)}
    assert "0 of 1,000 companies differ on 2026-12-17, 0 by over 2%" in backup_close._check(ours, theirs, THU, 20)
    theirs |= {"T1": 0.311, "T2": 0.311}                              # over a cent and over 2%: two of 1,000 are too many
    with pytest.raises(backup_close.BackupError, match="2 of 1,000 companies differ on 2026-12-17, 2 by over 2%"):
        backup_close._check(ours, theirs, THU, 20)


def yahoo_tonight(con, *ciks, close=11.0):
    """Yahoo's own close for tonight, for these companies."""
    for c in ciks:
        con.execute("INSERT INTO prices VALUES (?, ?, ?, ?, NULL, 'yahoo')", [c, f"T{c}", THU, close])
    return con


def test_an_answer_without_the_companies_yahoo_did_send_tonight_is_refused(massive, clock):  # noqa: F811
    """Codex C3, #144: T1 is all Yahoo sent; an answer with only T2 and T3 cannot be checked, and is not agreement."""
    con, a = yahoo_tonight(seeded(3, 0), 1), good()
    del a[THU]["T1"]
    massive(a)
    with pytest.raises(backup_close.BackupError, match="0 of 1 companies to compare on 2026-12-17"):
        backup_close.plan(con, THU, ["T2", "T3"], clock.now + 60)


@pytest.mark.parametrize("sent, used", [(0, False), (19, False), (20, True)])
def test_a_night_with_too_few_yahoo_closes_to_check_against_is_not_filled(massive, monkeypatch, clock, sent, used):  # noqa: F811
    """The real limit. Zero is a night on which Yahoo sent nothing at all: yesterday's agreement does not vouch for tonight."""
    con = yahoo_tonight(seeded(100, 0), *range(1, sent + 1))
    real = backup_close.MIN_TONIGHT
    massive(good(100))
    monkeypatch.setattr(backup_close, "MIN_TONIGHT", real)
    missing = [f"T{i}" for i in range(sent + 1, 101)]
    if used:
        rows_, said = backup_close.plan(con, THU, missing, clock.now + 60)
        assert len(rows_) == 80 and "0 of 20 companies differ on 2026-12-17" in said
    else:
        with pytest.raises(backup_close.BackupError, match=f"only {sent} of {sent} companies to compare"):
            backup_close.plan(con, THU, missing, clock.now + 60)


@pytest.mark.parametrize("day", [WED, THU])
@pytest.mark.parametrize("held, used", [(90, True), (89, False)])
def test_an_answer_that_lacks_more_than_a_tenth_of_yahoos_companies_is_refused(massive, clock, day, held, used):  # noqa: F811
    con, a = yahoo_tonight(seeded(101, 0), *range(1, 101)), good(101)
    con.execute("DELETE FROM prices WHERE cik = 101 AND price_date = ?", [WED])
    for i in range(held + 1, 101):
        del a[day][f"T{i}"]
    massive(a)
    if used:
        assert f"0 of 90 companies differ on {day}" in backup_close.plan(con, THU, ["T101"], clock.now + 60)[1]
    else:
        with pytest.raises(backup_close.BackupError, match=f"only 89 of 100 companies to compare on {day}"):
            backup_close.plan(con, THU, ["T101"], clock.now + 60)


@pytest.mark.parametrize("error", [backup_close.BackupError("Massive 2026-12-17: HTTP 429"), ValueError(KEY),
                                   KeyError(KEY)])
def test_an_error_leaves_the_night_as_it_was(night, massive, capsys, error):  # noqa: F811
    refused(night, massive, capsys, error)


def test_a_write_that_fails_stores_nothing_and_the_night_goes_on(night, massive, monkeypatch):  # noqa: F811
    con = seeded(3, 0)
    massive(good())
    real = backup_close.plan

    def twice(*a, **k):
        found, text = real(*a, **k)
        return found + [(3, "T3", THU, None)], text                   # the last row cannot be stored
    monkeypatch.setattr(backup_close, "plan", twice)
    r, _ = night(con, Provider({"T1"}))
    assert [t for t, *_ in session_rows(con)] == ["T1"] and r["status"] == "ok" and len(gap(r)) == 1


# --- which companies ---------------------------------------------------------------------------------

def test_a_company_is_left_empty_unless_its_own_closes_fit(night, massive):  # noqa: F811
    """400 companies agree, so the answer is used; these are still not."""
    a, con = good(400), seeded(400, 0)
    a[WED]["T1"] = 10.1                                               # its previous close differs: another security, or a split tonight
    a[THU]["T2"], a[THU]["T3"] = 15.1, 6.6                            # moved by more than 1.5 times
    con.execute("INSERT INTO splits VALUES (4, ?, 1.25, 'other')", [THU])
    del a[THU]["T5"], a[WED]["T6"]
    a[THU]["T8"], a[THU]["T9"] = 14.9, 6.7                            # a large move that is allowed
    massive(a)
    night(con, Provider({"T400"}))
    assert {f"T{i}" for i in range(1, 401)} - {t for t, *_ in session_rows(con)} == {"T1", "T2", "T3", "T4", "T5", "T6"}


def test_a_company_without_yesterdays_yahoo_close_is_left_empty(massive, clock):  # noqa: F811
    con = yahoo_tonight(seeded(6, 0), 6)
    con.execute("DELETE FROM prices WHERE cik = 4")
    con.execute("UPDATE prices SET source = 'massive' WHERE cik = 5")  # last night's backup is no check on itself
    massive(good(6))
    found, _ = backup_close.plan(con, THU, ["T1", "T4", "T5"], clock.now + 60)
    assert [r[1] for r in found] == ["T1"]


@pytest.mark.parametrize("day", [WED, THU])
def test_another_issuers_close_under_the_same_ticker_is_no_evidence(massive, clock, day):  # noqa: F811
    """Codex C1, #144: the stored T1 close belongs to CIK 99, so CIK 1 has none of its own."""
    con = yahoo_tonight(seeded(4, 0), 1, 4)
    con.execute("UPDATE prices SET cik = 99 WHERE ticker = 'T1' AND price_date = ?", [day])
    if day == WED:
        con.execute("DELETE FROM prices WHERE ticker = 'T1' AND price_date = ?", [THU])
    massive(good(4))
    found, said = backup_close.plan(con, THU, ["T1", "T2", "T3"], clock.now + 60)
    assert [r[:2] for r in found] == ([(2, "T2"), (3, "T3")] if day == WED else [(1, "T1"), (2, "T2"), (3, "T3")])
    assert f"0 of {3 if day == WED else 4} companies differ on 2026-12-16" in said
    assert "0 of 1 companies differ on 2026-12-17" in said            # only T4 is Yahoo's close of a covered company


@pytest.mark.parametrize("second, filled", [(10.0, True), (10.005, False), (0.0, False)])
def test_two_stored_closes_that_differ_are_no_evidence(massive, clock, second, filled):  # noqa: F811
    """`prices` has no key: a second row for a company and day is possible, and neither may win by luck."""
    con = yahoo_tonight(seeded(5, 0), 5)
    con.execute("INSERT INTO prices VALUES (1, 'T1', ?, ?, NULL, 'yahoo')", [WED, second])
    massive(good(5))
    found, said = backup_close.plan(con, THU, ["T1", "T2"], clock.now + 60)
    assert [r[1] for r in found] == (["T1", "T2"] if filled else ["T2"])
    assert f"0 of {5 if filled else 4} companies differ on 2026-12-16" in said


def rename(con, cik, ticker):
    con.execute("UPDATE tickers SET ticker = ? WHERE cik = ?", [ticker, cik])
    con.execute("UPDATE companies SET tickers = ? WHERE cik = ?", [[ticker], cik])
    con.execute("UPDATE prices SET ticker = ? WHERE cik = ?", [ticker, cik])


def test_a_share_class_is_filled_but_not_when_two_companies_read_as_one_symbol(massive, clock):  # noqa: F811
    con, a = yahoo_tonight(seeded(6, 0), 6), good(6)
    rename(con, 1, "BF-B")
    for day in a:
        a[day]["BF.B"] = a[day].pop("T1")
    massive(a)
    ask = lambda missing: backup_close.plan(con, THU, missing, clock.now + 60)
    assert [r[:2] for r in ask(["BF-B", "T2"])[0]] == [(1, "BF-B"), (2, "T2")]
    rename(con, 2, "BF.B")                                            # now both are BF.B to Massive
    found, said = ask(["BF-B", "BF.B", "T3"])
    assert [r[:2] for r in found] == [(3, "T3")] and "0 of 4 companies differ on 2026-12-16" in said


@pytest.mark.parametrize("ours, theirs", [("BF-B", "BF.B"), ("AAPL", "AAPL"), ("PCG-PA", "PCGpA"), ("PHXE-P", "PHXEp"),
                                          ("ABC-UN", "ABC-UN"), ("ABC-WT", "ABC-WT"), ("ABC-WS", "ABC-WS"), ("P-PA", "PpA")])
def test_share_classes_and_preferred_shares_are_written_massives_way(ours, theirs):
    """Seen in Massive's replies for 2026-12-08 and 12-09. Units and warrants are left as they are and stay empty."""
    assert backup_close.symbol(ours) == theirs


def test_a_preferred_share_is_filled_and_never_from_the_common(massive, clock):  # noqa: F811
    con, a = yahoo_tonight(seeded(6, 0), 6), good(6)
    rename(con, 1, "ACME-PA")
    for day in a:
        a[day]["ACMEpA"] = a[day].pop("T1")
        a[day]["ACME"] = 50.0
    massive(a)
    found, _ = backup_close.plan(con, THU, ["ACME-PA"], clock.now + 60)
    assert found == [(1, "ACME-PA", THU, a[THU]["ACMEpA"])]


def test_a_company_is_filled_once(night, massive):  # noqa: F811
    """The prices table has no key of its own: a second run the same night must not add a second row."""
    con = yahoo_tonight(seeded(4, 0), 4)
    massive(good(4))
    for _ in range(2):
        backup_close.fill(con, THU, ["T1", "T2", "T3"], cli.time.time() + 60)
    assert len(session_rows(con)) == 4


def test_a_row_yahoo_already_has_for_the_session_is_never_touched(night, massive):  # noqa: F811
    con = yahoo_tonight(seeded(4, 0), 4)
    con.execute("INSERT INTO prices VALUES (1, 'OLD', ?, 9, NULL, 'yahoo'), (2, 'T2', ?, 0, NULL, 'yahoo')", [THU, THU])
    massive(good(4))
    found, _ = backup_close.plan(con, THU, ["T1", "T2", "T3"], cli.time.time() + 60)
    assert [r[1] for r in found] == ["T3"]


# --- the next night ----------------------------------------------------------------------------------

def test_yahoos_own_close_replaces_the_backups_the_next_night(night, massive, clock):  # noqa: F811
    con, fri = seeded(3, 0), date(2026, 12, 18)
    massive(good())
    night(con, Provider({"T1"}))
    assert [s for *_, s in session_rows(con)] == ["yahoo", "massive", "massive"]
    status = con.execute("SELECT last_date FROM price_status").fetchall()
    assert sorted(status) == [(WED,), (WED,), (THU,)]                 # the next refresh still starts from Yahoo's last day
    clock.set(fri, 21)

    def yahoo_has_both(tickers, start, until=None):
        return {t: rows(WED, THU, fri)["T1"] for t in tickers}
    night(con, yahoo_has_both, today=fri)
    assert session_rows(con) == [(t, 10.0, "yahoo") for t in ("T1", "T2", "T3")]
    assert closes(con, WED) == ALL == closes(con, fri)


def test_a_backup_close_does_not_make_yahoos_next_answer_incomplete():
    """A retry's answer is set aside when it lacks a stored close. Yahoo never had this one."""
    con = with_history(seeded(1, 0))
    con.execute("UPDATE prices SET source = 'massive' WHERE price_date = ?", [WED])
    s, _ = one_retry(con, rows(*[d for d in FULL if d != WED], THU))
    assert s.priced == 1 and closes(con) == {"T1"}


# --- time --------------------------------------------------------------------------------------------

def test_the_cutoff_leaves_the_month_end_record_time_to_follow():
    forward = ops.SCHEDULE["forward"]
    gives_up = timedelta(hours=forward["Hour"], minutes=forward["Minute"], seconds=cli.FORWARD_LOCK_WAIT)
    until = timedelta(hours=cli.BACKUP_UNTIL.hour, minutes=cli.BACKUP_UNTIL.minute)
    assert cli.PRICE_RETRY_UNTIL < cli.BACKUP_UNTIL and until <= gives_up - timedelta(minutes=20)


def test_nothing_is_asked_after_the_cutoff(night, massive, clock):  # noqa: F811
    m = massive(good())
    clock.set(THU, 23, 10)
    night(seeded(3, 0), Provider(set()))
    assert m.asked == []


# --- the request itself, against a local server --------------------------------------------------------

def stamp(d: date) -> int:
    return int(datetime(d.year, d.month, d.day, 16, tzinfo=ZoneInfo("America/New_York")).timestamp() * 1000)


def answer(session=THU, **over):
    found = [{"T": "T1", "c": 11, "t": stamp(session)}, {"T": "BF.B", "c": 25.5, "t": stamp(session)}]
    return {"status": "OK", "adjusted": False, "resultsCount": len(found), "results": found, **over}


@pytest.fixture
def server(monkeypatch):
    """serve(body, status, headers) answers one kind of reply and records (path, headers) of each request."""
    seen, reply = [], {}

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            seen.append((self.path, dict(self.headers)))
            time.sleep(reply["stall"])
            self.send_response(reply["status"])
            for k, v in reply["headers"].items():
                self.send_header(k, v)
            if "Content-Length" not in reply["headers"]:
                self.send_header("Content-Length", str(len(reply["body"])))
            self.end_headers()
            for part in ([reply["body"]] if not reply["drip"] else [reply["body"][i:i + 1] for i in range(len(reply["body"]))]):
                try:
                    self.wfile.write(part)
                except OSError:                                       # the other side has given up
                    return
                time.sleep(reply["drip"])

        def log_message(self, *a):
            pass
    s = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    s.daemon_threads, s.block_on_close = True, False
    threading.Thread(target=s.serve_forever, daemon=True).start()
    monkeypatch.setenv("MASSIVE_API_KEY", KEY)
    monkeypatch.setattr(backup_close, "API", f"http://127.0.0.1:{s.server_port}/day/")

    def serve(body, status=200, headers=None, stall=0, drip=0):
        """stall: seconds before the first byte. drip: seconds after each byte of the body."""
        reply.update(body=body if isinstance(body, bytes) else json.dumps(body).encode(), status=status, headers=headers or {},
                     stall=stall, drip=drip)
        return seen
    yield serve
    s.shutdown()
    s.server_close()


def soon():
    return datetime.now().timestamp() + 30


def test_the_request_carries_the_key_in_a_header_only_and_nothing_about_the_user(server, monkeypatch, tmp_path):
    netrc = tmp_path / "netrc"
    netrc.write_text("machine 127.0.0.1 login me password other\n")
    monkeypatch.setenv("NETRC", str(netrc))                           # requests would send this in place of the key
    monkeypatch.setenv("SEC_USER_AGENT", "Some Body body@example.com")
    seen = server(answer())
    assert backup_close.fetch(THU, False, soon()) == {"T1": 11.0, "BF.B": 25.5}
    (path, headers), = seen
    assert path == "/day/2026-12-17?adjusted=false&include_otc=false"
    assert headers["Authorization"] == f"Bearer {KEY}"
    assert headers["User-Agent"] == "edgar-obsidian-quant research script" and "body@example.com" not in str(headers)


@pytest.mark.parametrize("body, status, headers", [
    (answer(), 429, None),
    (answer(), 302, {"Location": "/day/again"}),
    (answer(), 200, {"Content-Length": "100000"}),                    # cut off
    (b"<html>maintenance</html>", 200, None),
    (answer(status="ERROR"), 200, None),
    (answer(adjusted=True), 200, None),                               # not what was asked
    (answer(resultsCount=3), 200, None),                              # rows are missing
    ({"status": "OK", "adjusted": False, "resultsCount": 0}, 200, None),   # the day is not there yet
    ([], 200, None),
], ids=["limit", "redirect", "cut-off", "html", "status", "adjusted", "count", "empty", "list"])
def test_a_bad_reply_is_refused_without_the_key_in_the_error(server, body, status, headers):
    seen = server(body, status, headers)
    with pytest.raises(backup_close.BackupError) as e:
        backup_close.fetch(THU, False, soon())
    assert KEY not in repr(e.value) and e.value.__cause__ is None and len(seen) == 1


def test_rows_that_cannot_be_this_sessions_close_are_dropped(server):
    bad = [{"T": "OLD", "c": 5, "t": stamp(WED)}, {"T": "ZERO", "c": 0, "t": stamp(THU)}, {"T": "NEG", "c": -1, "t": stamp(THU)},
           {"T": "NAN", "c": float("nan"), "t": stamp(THU)}, {"T": "TEXT", "c": "5", "t": stamp(THU)}, {"T": "NONE", "t": stamp(THU)},
           {"T": "TWICE", "c": 5, "t": stamp(THU)}, {"T": "TWICE", "c": 6, "t": stamp(THU)}, {"T": "OK", "c": 7, "t": stamp(THU)}]
    server(answer(results=bad, resultsCount=len(bad)))
    assert backup_close.fetch(THU, False, soon()) == {"OK": 7.0}


def test_no_request_starts_after_the_deadline(server):
    seen = server(answer())
    with pytest.raises(backup_close.BackupError):
        backup_close.fetch(THU, False, datetime.now().timestamp() - 1)
    time.sleep(0.3)                                                   # a request from a thread left behind would be in by now
    assert seen == []


@pytest.mark.parametrize("slow", [{"drip": 0.02}, {"stall": 3}, {"drip": 0.02, "headers": {"Transfer-Encoding": "identity", "Connection": "close"}}],
                         ids=["body", "first byte", "body of unknown length"])
def test_a_slow_answer_is_given_up_at_the_cutoff_and_not_asked_for_again(server, monkeypatch, slow):
    """Codex C2, #144: requests bounds the wait for each byte, not the whole answer. The scheduled lock must not be held for it."""
    con = yahoo_tonight(seeded(3, 0), 1)
    monkeypatch.setattr(backup_close, "MIN_COMPARED", 1)
    before, seen = con.execute("SELECT * FROM prices ORDER BY ALL").fetchall(), server(answer(), **slow)
    threads, began = set(threading.enumerate()), time.time()
    with pytest.raises(backup_close.BackupError):
        backup_close.fill(con, THU, ["T2", "T3"], began + 0.4)
    assert time.time() - began < 1 and len(seen) == 1
    assert all(t.daemon for t in set(threading.enumerate()) - threads)          # one left behind does not keep the process, and its lock
    assert con.execute("SELECT * FROM prices ORDER BY ALL").fetchall() == before


def test_an_answer_that_is_whole_only_after_the_cutoff_is_not_taken(server, monkeypatch):
    """The Mac slept while waiting: the thread has the answer, but it is past the time."""
    server(answer())
    real, late = time.time, []
    monkeypatch.setattr(backup_close, "time", type("T", (), {"time": staticmethod(lambda: real() + (100 if late else 0))}))
    read = backup_close._read
    monkeypatch.setattr(backup_close, "_read", lambda *a: (late.append(1), read(*a))[1])
    with pytest.raises(backup_close.BackupError, match="in time"):
        backup_close.fetch(THU, False, real() + 30)
