"""The backup for a thin night: closes Yahoo left out, from Massive's daily market summary. On 2026-12-31
a night like 12-22 (4,116 of 4,166 missing) would lose the first forward month-end for good."""
import json
import threading
from datetime import date, datetime, timedelta
from http.server import BaseHTTPRequestHandler, HTTPServer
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
    """Turns the backup on with the given answers; three companies are enough to compare."""
    def use(answers):
        m = Massive(answers, clock)
        monkeypatch.setenv("MASSIVE_API_KEY", KEY)
        monkeypatch.setattr(backup_close, "time", clock)
        monkeypatch.setattr(backup_close, "MIN_COMPARED", 3)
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
    r, _ = night(con, Provider(set()))
    assert session_rows(con) == [] and r["status"] == "ok" and len(gap(r)) == 1
    out = capsys.readouterr().out
    assert KEY not in out
    return [x for x in out.splitlines() if "backup" in x][-1]


def test_too_few_companies_to_compare(night, massive, capsys):  # noqa: F811
    a = good()
    del a[WED]["T3"]
    assert "2 companies" in refused(night, massive, capsys, a)


def test_a_previous_session_that_disagrees_stops_it(night, massive, capsys):  # noqa: F811
    a = good(400)
    for i in range(1, 4):                                             # 3 of 400: over 0.5%
        a[WED][f"T{i}"] = 10.1
    assert "3 of 400" in refused(night, massive, capsys, a, 400)


def test_one_far_off_close_stops_it_when_that_is_over_a_thousandth(night, massive, capsys):  # noqa: F811
    a = good(400)
    a[WED]["T1"] = 10.3                                               # over 2%
    refused(night, massive, capsys, a, 400)


def test_tonights_own_closes_must_agree_too(night, massive):  # noqa: F811
    """Yesterday's answer can be right and tonight's not final yet: Yahoo's few closes tonight show it."""
    con = seeded(100, 0)
    massive(good(100, close=11.5))                                    # Yahoo says 11.0
    night(con, Provider({"T1", "T2", "T3"}))
    assert [t for t, *_ in session_rows(con)] == ["T1", "T2", "T3"]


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
    r, _ = night(con, Provider(set()))
    assert session_rows(con) == [] and r["status"] == "ok" and len(gap(r)) == 1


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
    night(con, Provider(set()))
    assert {f"T{i}" for i in range(1, 401)} - {t for t, *_ in session_rows(con)} == {"T1", "T2", "T3", "T4", "T5", "T6"}


def test_a_company_without_yesterdays_yahoo_close_is_left_empty(massive, clock):  # noqa: F811
    con = seeded(5, 0)
    con.execute("DELETE FROM prices WHERE cik = 4")
    con.execute("UPDATE prices SET source = 'massive' WHERE cik = 5")  # last night's backup is no check on itself
    massive(good(5))
    found, _ = backup_close.plan(con, THU, ["T1", "T4", "T5"], clock.now + 60)
    assert [r[1] for r in found] == ["T1"]


@pytest.mark.parametrize("ours, theirs", [("BF-B", "BF.B"), ("AAPL", "AAPL"), ("KIM-PL", "KIM-PL"), ("ABC-UN", "ABC-UN"),
                                          ("ABC-WT", "ABC-WT")])
def test_only_a_one_letter_share_class_is_rewritten(ours, theirs):
    """Massive writes a preferred share KIMpL and a unit ABC.U: neither matches, so both stay empty."""
    assert backup_close.symbol(ours) == theirs


def test_a_company_is_filled_once(night, massive):  # noqa: F811
    """The prices table has no key of its own: a second run the same night must not add a second row."""
    con = seeded(3, 0)
    massive(good())
    for _ in range(2):
        backup_close.fill(con, THU, ["T1", "T2", "T3"], cli.time.time() + 60)
    assert len(session_rows(con)) == 3


def test_a_row_yahoo_already_has_for_the_session_is_never_touched(night, massive):  # noqa: F811
    con = seeded(3, 0)
    con.execute("INSERT INTO prices VALUES (1, 'OLD', ?, 9, NULL, 'yahoo'), (2, 'T2', ?, 0, NULL, 'yahoo')", [THU, THU])
    massive(good())
    found, _ = backup_close.plan(con, THU, ["T1", "T2", "T3"], cli.time.time() + 60)
    assert [r[1] for r in found] == ["T3"]


# --- the next night ----------------------------------------------------------------------------------

def test_yahoos_own_close_replaces_the_backups_the_next_night(night, massive, clock):  # noqa: F811
    con, fri = seeded(3, 0), date(2026, 12, 18)
    massive(good())
    night(con, Provider(set()))
    assert {s for *_, s in session_rows(con)} == {"massive"}
    status = con.execute("SELECT last_date FROM price_status").fetchall()
    assert status == [(WED,)] * 3                                     # the next refresh still starts from Yahoo's last day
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
            self.send_response(reply["status"])
            for k, v in reply["headers"].items():
                self.send_header(k, v)
            if "Content-Length" not in reply["headers"]:
                self.send_header("Content-Length", str(len(reply["body"])))
            self.end_headers()
            self.wfile.write(reply["body"])

        def log_message(self, *a):
            pass
    s = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    monkeypatch.setenv("MASSIVE_API_KEY", KEY)
    monkeypatch.setattr(backup_close, "API", f"http://127.0.0.1:{s.server_port}/day/")

    def serve(body, status=200, headers=None):
        reply.update(body=body if isinstance(body, bytes) else json.dumps(body).encode(), status=status, headers=headers or {})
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
    assert seen == []
