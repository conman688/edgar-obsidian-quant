"""The backup for a thin night: closes Yahoo left out, from EODHD's free plan, one request a company and 20 a day.
Every price here is invented: none may be copied from a provider's reply (AGENTS.md)."""
import fcntl
import http.client
import json
import logging
import os
import ssl
import threading
import time
from datetime import date, datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from src import cli, ops
from src.ingestion import backup_close, prices
from tests.test_price_coverage import THU, WED, gap
from tests.test_price_coverage import seeded as _seeded
from tests.test_price_retry import ALL, FULL, Provider, clock, closes, night, one_retry, rows, with_history  # noqa: F401
from tests.test_prices import yahoo

KEY = "k3y-that-must-not-leak"
FIVE = {f"T{i}" for i in range(1, 6)}                                 # the companies Yahoo sends on most nights here


def seeded(*a):
    """test_price_coverage's companies, with their closes from Yahoo."""
    con = _seeded(*a)
    con.execute("UPDATE prices SET source = 'yahoo'")
    return con


def bar(day, close, adjusted=None, volume=100):
    return {"date": day.isoformat(), "open": close, "high": close, "low": close, "close": close,
            "adjusted_close": close if adjusted is None else adjusted, "volume": volume}


def reply(now=11.0, before=10.0):
    """Agrees with seeded()'s 10.0 on WED; `now` on THU, which is Yahoo's 11.0 unless said otherwise."""
    return [bar(WED, before), bar(THU, now)]


class Eodhd:
    """In place of the request itself: {symbol: rows, or an exception to raise}; any other symbol is unknown.
    Counting the calls and reading the reply stay the real ones."""
    def __init__(self, answers):
        self.answers, self.asked = answers, []

    def __call__(self, symbol, first, last, until, counted):
        self.asked.append(symbol)
        a = self.answers.get(symbol, backup_close.NoAnswer(backup_close.UNKNOWN))
        if isinstance(a, Exception):
            raise a
        return json.dumps(a).encode()


@pytest.fixture(autouse=True)
def counter(monkeypatch, tmp_path):
    monkeypatch.setattr(backup_close, "CALLS", tmp_path / "data" / "eodhd-calls.txt")
    return backup_close.CALLS


@pytest.fixture
def eodhd(monkeypatch, clock):  # noqa: F811
    """Turns the backup on with the given answers."""
    def use(answers):
        e = Eodhd(answers)
        monkeypatch.setenv("EODHD_API_TOKEN", KEY)
        monkeypatch.setattr(backup_close, "time", clock)
        monkeypatch.setattr(backup_close, "_get", e)
        return e
    return use


def good(n, now=11.0):
    """T1 to T5 as Yahoo has them, `now` for the rest."""
    return {f"T{i}": reply(11.0 if i <= 5 else now) for i in range(1, n + 1)}


def session_rows(con, d=THU):
    return con.execute("SELECT ticker, close_raw, source FROM prices WHERE price_date = ? ORDER BY cik", [d]).fetchall()


def filled(con, d=THU) -> set[str]:
    return {t for t, _, s in session_rows(con, d) if s == "eodhd"}


def backup_line(capsys) -> str:
    out = capsys.readouterr().out
    assert KEY not in out
    return [x for x in out.splitlines() if "backup" in x][-1]


def yahoo_tonight(con, *ciks, close=11.0):
    """Yahoo's own close for tonight, for these companies."""
    for c in ciks:
        con.execute("INSERT INTO prices VALUES (?, ?, ?, ?, NULL, 'yahoo')", [c, f"T{c}", THU, close])
    return con


# --- a thin night ------------------------------------------------------------------------------------

def test_a_thin_night_is_filled_after_the_last_retry_and_says_where_from(night, eodhd, capsys):  # noqa: F811
    con, e = seeded(8, 0), eodhd(good(8, 11.5))
    r, waits = night(con, Provider(FIVE))                             # Yahoo never sends T6 to T8
    assert waits == list(cli.PRICE_RETRY_WAITS)                       # Yahoo keeps every retry
    assert set(e.asked[:5]) == FIVE and e.asked[5:] == ["T6", "T7", "T8"]     # checked first, then one call each
    assert session_rows(con) == [(f"T{i}", 11.0, "yahoo") for i in range(1, 6)] + [(f"T{i}", 11.5, "eodhd") for i in (6, 7, 8)]
    assert r["status"] == "ok"
    assert "3 of 3 missing closes added from eodhd, 0 left unfilled" in backup_line(capsys)


def test_the_filled_night_passes_the_forward_gate_and_health_names_the_backup(night, eodhd):  # noqa: F811
    con, sent = seeded(100, 0), {f"T{i}" for i in range(1, 86)}
    night(con, Provider(sent))                                        # no key: as before
    assert "85 of 100 companies" in cli._forward_prices_problem(con, THU)
    answers = good(99)                                                # and T100 is one neither source has
    eodhd(answers)
    r, _ = night(con, Provider(sent))
    assert cli._forward_prices_problem(con, THU) is None and gap(r) == []
    assert "99 of 100 companies have a close for the 2026-12-17 session, 1 missing, 14 of them from the backup (eodhd)" \
        in ops.render_health(r)


@pytest.mark.parametrize("token", [None, "", "  "])
def test_without_a_key_nothing_is_asked_and_an_old_massive_key_turns_nothing_on(night, eodhd, monkeypatch, token):  # noqa: F811
    con, e = seeded(8, 0), eodhd(good(8))
    monkeypatch.setenv("MASSIVE_API_KEY", KEY)
    monkeypatch.delenv("EODHD_API_TOKEN") if token is None else monkeypatch.setenv("EODHD_API_TOKEN", token)
    night(con, Provider(FIVE))
    assert e.asked == [] and filled(con) == set()


def test_a_normal_night_asks_nothing(night, eodhd):  # noqa: F811
    e = eodhd(good(200))
    night(seeded(200, 0), Provider({f"T{i}" for i in range(3, 201)}))   # 1% missing: within the limit
    night(seeded(8, 0), Provider(FIVE, FIVE | {"T6", "T7", "T8"}))      # thin, then Yahoo's retry has them
    assert e.asked == []


def test_a_past_session_is_never_filled(night, eodhd, clock, capsys):  # noqa: F811
    """A Saturday run expects Friday's session: a missed day is not filled in afterwards, nor even looked at."""
    fri, sat = date(2026, 12, 18), date(2026, 12, 19)
    con, e = seeded(8, 0, fri, THU), eodhd(good(8))
    clock.set(sat, 21)
    night(con, Provider(set()), today=sat)
    assert e.asked == [] and session_rows(con, fri) == []
    assert "backup" not in capsys.readouterr().out


def test_a_run_before_the_close_asks_nothing(night, eodhd, clock):  # noqa: F811
    e = eodhd(good(8))
    clock.set(THU, 6)
    night(seeded(8, 0), Provider(FIVE))
    assert e.asked == []


def test_only_the_whole_strict_refresh_uses_the_backup(night, eodhd):  # noqa: F811
    e = eodhd(good(8))
    night(seeded(8, 0), Provider(FIVE), argv=("ingest", "prices"))
    night(seeded(8, 0), Provider(set()), argv=("ingest", "prices", "--strict", "--ticker", "T1"))
    assert e.asked == []


# --- 20 calls a day ----------------------------------------------------------------------------------

def test_the_cap_stops_the_night_and_the_log_says_how_many_are_left(night, eodhd, capsys):  # noqa: F811
    con, e = seeded(100, 0), eodhd(good(100))
    night(con, Provider(FIVE))
    assert len(e.asked) == 20 and len(filled(con)) == 15              # 5 to check, 15 to fill
    said = backup_line(capsys)
    assert "15 of 95 missing closes added from eodhd, 80 left unfilled" in said and "80 not asked: 20 of 20 calls used today" in said
    with pytest.raises(backup_close.BackupError, match="0 of 20 calls left"):
        backup_close.fill(con, THU, [f"T{i}" for i in range(50, 100)], cli.time.time() + 60)
    assert len(e.asked) == 20


@pytest.mark.parametrize("used, asked", [(12, 8), (14, 6), (15, 0), (20, 0)])
def test_calls_already_made_today_count_and_too_few_left_are_not_wasted(night, eodhd, capsys, used, asked):  # noqa: F811
    """The comparison and the night share one count. Five calls or fewer could only check, not fill."""
    con, e = seeded(100, 0), eodhd(good(100))
    for _ in range(used):
        backup_close._count(1, backup_close.time.time() + 60)
    night(con, Provider(FIVE))
    assert len(e.asked) == asked and len(filled(con)) == max(0, asked - 5)
    assert f"{95 - max(0, asked - 5)} left unfilled" in backup_line(capsys)


def test_the_count_is_kept_in_a_file_and_starts_again_at_midnight_gmt(monkeypatch, counter):
    """EODHD's day, not ours: midnight GMT is 17:00 in Denver, so a comparison at 18:00 and the night at 23:00 share one."""
    at = lambda *a: monkeypatch.setattr(backup_close, "time", type("T", (), {"time": staticmethod(
        lambda: datetime(*a, tzinfo=timezone.utc).timestamp())}))
    at(2026, 12, 29, 0, 1, 1)
    for _ in range(20):
        backup_close._count(1, backup_close.time.time() + 60)
    assert counter.read_text() == "2026-12-29 20\n"
    at(2026, 12, 29, 23, 58, 58)
    assert backup_close.calls_left() == 0
    with pytest.raises(backup_close.CapReached):
        backup_close._count(1, backup_close.time.time() + 60)
    assert counter.read_text() == "2026-12-29 20\n"
    at(2026, 12, 30, 0, 1, 1)
    assert backup_close.calls_left() == 20
    backup_close._count(1, backup_close.time.time() + 60)
    assert counter.read_text() == "2026-12-30 01\n"


def test_two_jobs_at_once_cannot_pass_the_cap():
    done = []

    def ask():
        try:
            done.append(backup_close._count(1, backup_close.time.time() + 60))
        except backup_close.CapReached:
            pass
    ts = [threading.Thread(target=ask) for _ in range(40)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert len(done) == 20 and backup_close.calls_left() == 0


@pytest.mark.parametrize("text", ["nonsense\n", "2026-12-17\n", "2026-12-17 -3\n", "2999-01-01 03\n"])
def test_a_count_that_cannot_be_read_stops_every_call(night, eodhd, counter, capsys, text):  # noqa: F811
    counter.parent.mkdir()
    counter.write_text(text)
    con, e = seeded(8, 0), eodhd(good(8))
    night(con, Provider(FIVE))
    assert e.asked == [] and filled(con) == set() and counter.read_text() == text
    assert "count of today's calls" in backup_line(capsys)


@pytest.mark.parametrize("error", [backup_close.NoAnswer(backup_close.UNKNOWN), backup_close.BackupError("EODHD T1: HTTP 500")])
def test_a_call_that_fails_is_counted_too(eodhd, error, clock):  # noqa: F811
    eodhd({"T1": error})
    with pytest.raises(backup_close.BackupError):
        backup_close.fetch("T1", WED, THU, clock.now + 60)
    assert backup_close.calls_left() == 19


# --- it proves itself first --------------------------------------------------------------------------

@pytest.mark.parametrize("wrong", [
    reply(now=11.02), reply(before=10.02), [bar(WED, 10.0)], [bar(THU, 11.0)], [],
    backup_close.NoAnswer(backup_close.UNKNOWN), backup_close.BackupError("EODHD T3: HTTP 500"), ValueError(KEY),
], ids=["tonight", "the day before", "no bar tonight", "no bar before", "empty", "unknown", "HTTP 500", "any other error"])
def test_one_of_the_five_that_does_not_agree_with_yahoo_stops_the_night(night, eodhd, capsys, wrong):  # noqa: F811
    con, e = seeded(8, 0), eodhd({**good(8), "T3": wrong})
    r, _ = night(con, Provider(FIVE))
    assert filled(con) == set() and set(e.asked) <= FIVE and r["status"] == "ok" and len(gap(r)) == 1
    assert "3 left unfilled" in backup_line(capsys)


def test_a_cent_or_a_thousandth_is_agreement(night, eodhd):  # noqa: F811
    con = seeded(8, 0)
    eodhd({**good(8), "T3": reply(11.011, 9.99)})
    night(con, Provider(FIVE))
    assert filled(con) == {"T6", "T7", "T8"}


@pytest.mark.parametrize("sent, used", [(0, False), (4, False), (5, True)])
def test_a_night_with_too_few_yahoo_closes_to_check_against_spends_no_call(eodhd, clock, sent, used):  # noqa: F811
    con, e = yahoo_tonight(seeded(9, 0), *range(1, sent + 1)), eodhd(good(9))
    if used:
        assert len(backup_close.plan(con, THU, ["T8", "T9"], clock.now + 60)[0]) == 2
    else:
        with pytest.raises(backup_close.BackupError, match=f"only {sent} companies"):
            backup_close.plan(con, THU, ["T8", "T9"], clock.now + 60)
        assert e.asked == [] and backup_close.calls_left() == 20


def test_companies_without_a_trade_or_with_a_split_are_not_the_ones_to_check_against(eodhd, clock):  # noqa: F811
    con, e = yahoo_tonight(seeded(9, 0), *range(1, 8)), eodhd(good(9))
    con.execute("UPDATE prices SET volume_raw = 0 WHERE cik = 1 AND price_date = ?", [THU])
    con.execute("INSERT INTO splits VALUES (2, ?, 1.25, 'yahoo')", [THU])
    backup_close.plan(con, THU, ["T8"], clock.now + 60)
    assert set(e.asked[:5]) == {"T3", "T4", "T5", "T6", "T7"}


def test_the_five_change_from_night_to_night_but_not_within_one(eodhd, clock):  # noqa: F811
    """One company that always differs must not stop every night; a second look at a night must be the same look."""
    con, e = yahoo_tonight(seeded(200, 0), *range(1, 101)), eodhd(good(200))
    picks = []
    for d in (THU, THU, date(2026, 12, 18)):
        con.execute("UPDATE prices SET price_date = CASE close_raw WHEN 11 THEN ? ELSE ? END", [d, WED if d == THU else THU])
        del e.asked[:]
        try:
            backup_close.plan(con, d, ["T150"], clock.now + 60)
        except backup_close.BackupError:                              # the third night's bars are not in the reply
            pass
        picks.append(e.asked[0])
    assert picks[0] == picks[1] != picks[2]


# --- which companies ---------------------------------------------------------------------------------

@pytest.mark.parametrize("answer, why", [
    (reply(before=10.02), "previous close differs from Yahoo's"),
    (reply(15.1), "moved more than 1.5 times"),
    (reply(6.6), "moved more than 1.5 times"),
    ([bar(WED, 10.0)], "no close for the session"),
    ([bar(THU, 11.0)], "no close for the previous session"),
    ([], "no close for the session"),
    ([bar(WED, 10.0), bar(THU, 10.0, volume=0)], "no trade that day"),
    ([bar(WED, 10.0, 7.5), bar(THU, 7.5)], "a split or dividend takes effect"),         # 4-for-3: within 1.5 times
    ([bar(WED, 10.0, 9.9), bar(THU, 10.5)], "a split or dividend takes effect"),        # a dividend of 0.10
    ([bar(WED, 10.0), {"date": THU.isoformat(), "close": None}], "unexpected answer"),
    (backup_close.NoAnswer(backup_close.UNKNOWN), "unknown to EODHD"),
])
def test_a_company_is_left_empty_unless_its_own_closes_fit_and_the_next_is_still_asked(night, eodhd, capsys, answer, why):  # noqa: F811
    con = seeded(8, 0)
    e = eodhd({**good(8), "T6": answer})
    night(con, Provider(FIVE))
    assert filled(con) == {"T7", "T8"} and e.asked[5:] == ["T6", "T7", "T8"]
    assert f"1 {why} (T6)" in backup_line(capsys)


@pytest.mark.parametrize("now", [14.9, 6.7])
def test_a_large_move_that_is_allowed(night, eodhd, now):  # noqa: F811
    con = seeded(8, 0)
    eodhd(good(8, now))
    night(con, Provider(FIVE))
    assert filled(con) == {"T6", "T7", "T8"}


def test_an_old_adjustment_that_both_days_share_is_no_split_tonight(night, eodhd):  # noqa: F811
    """adjusted_close is rounded, so its ratio to the close is only nearly the same on two days."""
    con = seeded(8, 0)
    eodhd({**good(8), "T6": [bar(WED, 10.0, 9.8713), bar(THU, 11.0, 10.8585)]})   # 0.98713 on both
    night(con, Provider(FIVE))
    assert "T6" in filled(con)


def test_no_call_is_spent_on_a_company_that_cannot_be_filled(eodhd, clock):  # noqa: F811
    con = yahoo_tonight(seeded(12, 0), 1, 2, 3, 4, 5)
    con.execute("DELETE FROM prices WHERE cik = 6")                    # no previous close to compare
    con.execute("UPDATE prices SET source = 'eodhd' WHERE cik = 7")    # last night's backup is no check on itself
    con.execute("INSERT INTO splits VALUES (8, ?, 1.25, 'other')", [THU])
    con.execute("UPDATE prices SET cik = 99 WHERE ticker = 'T9'")      # another issuer's close under the same ticker (Codex C1)
    con.execute("INSERT INTO prices VALUES (10, 'T10', ?, 10.005, NULL, 'yahoo')", [WED])     # two closes that differ
    con.execute("INSERT INTO prices VALUES (11, 'OLD', ?, 9, NULL, 'yahoo')", [THU])          # a row for the session
    e = eodhd(good(12))
    found, said = backup_close.plan(con, THU, [f"T{i}" for i in range(6, 13)], clock.now + 60)
    assert [r[1] for r in found] == ["T12"] and e.asked[5:] == ["T12"]
    assert "6 not eligible" in said


def test_the_check_does_not_use_another_issuers_close_under_the_same_ticker(eodhd, clock):  # noqa: F811
    con = yahoo_tonight(seeded(9, 0), 1, 2, 3, 4, 5)
    con.execute("UPDATE prices SET cik = 99 WHERE ticker = 'T1' AND price_date = ?", [THU])
    eodhd(good(9))
    with pytest.raises(backup_close.BackupError, match="only 4 companies"):
        backup_close.plan(con, THU, ["T8"], clock.now + 60)


def rename(con, cik, ticker):
    con.execute("UPDATE tickers SET ticker = ? WHERE cik = ?", [ticker, cik])
    con.execute("UPDATE companies SET tickers = ? WHERE cik = ?", [[ticker], cik])
    con.execute("UPDATE prices SET ticker = ? WHERE cik = ?", [ticker, cik])


@pytest.mark.parametrize("ours, theirs", [("AAPL", "AAPL"), ("BRK-B", "BRK-B"), ("BF.B", "BF-B"), ("PCG-PA", "PCG-PA"),
                                          ("ABC/WS", None), ("ABC B", None), ("", None), ("../user", None)])
def test_a_ticker_is_written_eodhds_way_or_not_asked_for(ours, theirs):
    """EODHD lists BRK-B.US, BF-B.US and PCG-PA.US, and has no BRK.B.US (its site, 2026-12-28)."""
    assert backup_close.symbol(ours) == theirs


def test_two_companies_that_read_as_one_symbol_are_not_asked_for(eodhd, clock):  # noqa: F811
    con = yahoo_tonight(seeded(9, 0), 1, 2, 3, 4, 5)
    rename(con, 6, "BF-B")
    e = eodhd({**good(9), "BF-B": reply()})
    ask = lambda *missing: [r[:2] for r in backup_close.plan(con, THU, list(missing), clock.now + 60)[0]]
    assert ask("BF-B", "T8") == [(6, "BF-B"), (8, "T8")]
    rename(con, 7, "BF.B")
    del e.asked[:]
    assert ask("BF-B", "BF.B", "T9") == [(9, "T9")] and e.asked[5:] == ["T9"]


def test_an_error_that_is_not_about_one_company_stops_the_asking_and_keeps_what_was_proved(night, eodhd, capsys):  # noqa: F811
    con = seeded(9, 0)
    e = eodhd({**good(9), "T7": backup_close.BackupError("EODHD T7: HTTP 402")})
    night(con, Provider(FIVE))
    assert filled(con) == {"T6"} and e.asked[5:] == ["T6", "T7"]
    said = backup_line(capsys)
    assert "1 of 4 missing closes added from eodhd, 3 left unfilled" in said and "3 not asked: EODHD T7: HTTP 402" in said


def test_a_write_that_fails_stores_nothing_and_the_night_goes_on(night, eodhd, monkeypatch):  # noqa: F811
    con = seeded(8, 0)
    eodhd(good(8))
    real = backup_close.plan

    def twice(*a, **k):
        found, text = real(*a, **k)
        return found + [(8, "T8", THU, None)], text                   # the last row cannot be stored
    monkeypatch.setattr(backup_close, "plan", twice)
    r, _ = night(con, Provider(FIVE))
    assert filled(con) == set() and r["status"] == "ok" and len(gap(r)) == 1


def test_a_company_is_filled_once(eodhd, clock):  # noqa: F811
    """The prices table has no key of its own: a second run the same night must not add a second row."""
    con = yahoo_tonight(seeded(8, 0), 1, 2, 3, 4, 5)
    eodhd(good(8))
    for _ in range(2):
        backup_close.fill(con, THU, ["T6", "T7", "T8"], clock.now + 60)
    assert len(session_rows(con)) == 8


# --- the next night ----------------------------------------------------------------------------------

def test_yahoos_own_close_replaces_the_backups_the_next_night(night, eodhd, clock):  # noqa: F811
    con, fri = seeded(8, 0), date(2026, 12, 18)
    eodhd(good(8))
    night(con, Provider(FIVE))
    assert filled(con) == {"T6", "T7", "T8"}
    status = con.execute("SELECT last_date FROM price_status WHERE cik > 5").fetchall()
    assert status == [(WED,)] * 3                                     # the next refresh still starts from Yahoo's last day
    clock.set(fri, 21)

    def yahoo_has_both(tickers, start, until=None):
        return {t: rows(WED, THU, fri)["T1"] for t in tickers}
    night(con, yahoo_has_both, today=fri)
    assert session_rows(con) == [(f"T{i}", 10.0, "yahoo") for i in range(1, 9)]


def test_a_backup_close_does_not_make_yahoos_next_answer_incomplete():
    """A retry's answer is set aside when it lacks a stored close. Yahoo never had this one."""
    con = with_history(seeded(1, 0))
    con.execute("UPDATE prices SET source = 'eodhd' WHERE price_date = ?", [WED])
    s, _ = one_retry(con, rows(*[d for d in FULL if d != WED], THU))
    assert s.priced == 1 and closes(con) == {"T1"}


# --- time --------------------------------------------------------------------------------------------

def test_the_cutoff_leaves_the_month_end_record_time_to_follow():
    forward = ops.SCHEDULE["forward"]
    gives_up = timedelta(hours=forward["Hour"], minutes=forward["Minute"], seconds=cli.FORWARD_LOCK_WAIT)
    until = timedelta(hours=cli.BACKUP_UNTIL.hour, minutes=cli.BACKUP_UNTIL.minute)
    assert cli.PRICE_RETRY_UNTIL < cli.BACKUP_UNTIL and until <= gives_up - timedelta(minutes=20)


def test_nothing_is_asked_after_the_cutoff_and_no_call_is_counted(night, eodhd, clock):  # noqa: F811
    e = eodhd(good(8))
    clock.set(THU, 23, 10)
    night(seeded(8, 0), Provider(FIVE))
    assert e.asked == [] and backup_close.calls_left() == 20


def test_the_cutoff_in_the_middle_keeps_what_was_proved(eodhd, clock, monkeypatch):  # noqa: F811
    con, e = yahoo_tonight(seeded(9, 0), 1, 2, 3, 4, 5), eodhd(good(9))

    def slow(*a):
        clock.now += 10
        return e(*a)
    monkeypatch.setattr(backup_close, "_get", slow)
    found, said = backup_close.plan(con, THU, ["T6", "T7", "T8", "T9"], clock.now + 65)
    assert [r[1] for r in found] == ["T6"] and len(e.asked) == 7 and "3 not asked" in said


# --- raw closes --------------------------------------------------------------------------------------

def test_eodhds_close_is_the_raw_close_this_project_stores_also_across_a_split(eodhd, clock):  # noqa: F811
    """An invented 4-for-1 split on THU, in both providers' form: EODHD's `close` is as traded, Yahoo's column is
    split-adjusted and prices.to_raw undoes that. That EODHD's `close` is as traded was seen in its demo reply (2026-12-28)."""
    eodhd({"T1": [bar(WED, 400.0, 100.0), bar(THU, 102.0)]})
    theirs = backup_close.fetch("T1", WED, THU, clock.now + 60)
    ours, _ = prices.to_raw(yahoo([(WED.isoformat(), 100.0, 4000.0, 0.0, 0.0), (THU.isoformat(), 102.0, 4000.0, 0.0, 4.0)]))
    assert {d: b.close for d, b in theirs.items()} == {WED: 400.0, THU: 102.0}
    assert list(ours["close_raw"]) == pytest.approx([400.0, 102.0])
    assert backup_close._refuse(theirs, 400.0, WED, THU) == "a split or dividend takes effect"


def test_the_stored_close_is_the_raw_one_not_the_adjusted_one(night, eodhd):  # noqa: F811
    con = seeded(8, 0)
    eodhd({**good(8), "T6": [bar(WED, 10.0, 5.0), bar(THU, 11.0, 5.5)]})
    night(con, Provider(FIVE))
    assert ("T6", 11.0, "eodhd") in session_rows(con)


# --- the request itself, against a local server --------------------------------------------------------

@pytest.fixture
def server(monkeypatch):
    """serve(body, status, headers) answers one kind of reply and records (path, headers) of each request."""
    seen, reply_ = [], {}

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            seen.append((self.path, dict(self.headers)))
            time.sleep(reply_["stall"])
            self.send_response(reply_["status"])
            for k, v in reply_["headers"].items():
                self.send_header(k, v)
            if "Content-Length" not in reply_["headers"]:
                self.send_header("Content-Length", str(len(reply_["body"])))
            self.end_headers()
            for part in ([reply_["body"]] if not reply_["drip"] else [reply_["body"][i:i + 1] for i in range(len(reply_["body"]))]):
                try:
                    self.wfile.write(part)
                except OSError:                                       # the other side has given up
                    return
                time.sleep(reply_["drip"])

        def log_message(self, *a):
            pass
    s = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    s.daemon_threads, s.block_on_close = True, False
    threading.Thread(target=s.serve_forever, daemon=True).start()
    monkeypatch.setenv("EODHD_API_TOKEN", KEY)
    monkeypatch.setattr(backup_close, "_connection", lambda: http.client.HTTPConnection("127.0.0.1", s.server_port, timeout=10))

    def serve(body, status=200, headers=None, stall=0, drip=0):
        """stall: seconds before the first byte. drip: seconds after each byte of the body."""
        reply_.update(body=body if isinstance(body, bytes) else json.dumps(body).encode(), status=status, headers=headers or {},
                      stall=stall, drip=drip)
        return seen
    yield serve
    s.shutdown()
    s.server_close()


def soon():
    return datetime.now().timestamp() + 30


def test_the_request_asks_for_two_days_of_one_company_and_says_nothing_about_the_user(server, monkeypatch, tmp_path):
    netrc = tmp_path / "netrc"
    netrc.write_text("machine 127.0.0.1 login me password other\n")
    monkeypatch.setenv("NETRC", str(netrc))
    monkeypatch.setenv("SEC_USER_AGENT", "Some Body body@example.com")
    seen = server(reply())
    assert backup_close.fetch("BRK-B", WED, THU, soon()) == {WED: (10.0, 10.0, 100), THU: (11.0, 11.0, 100)}
    (path, headers), = seen
    assert path == f"/api/eod/BRK-B.US?api_token={KEY}&fmt=json&from=2026-12-16&to=2026-12-17"
    assert "Authorization" not in headers and headers["User-Agent"] == "edgar-obsidian-quant research script"
    assert "body@example.com" not in str(headers)


def test_a_404_is_an_unknown_ticker_and_costs_a_call(server):
    seen = server(b"Ticker Not Found.", 404)
    with pytest.raises(backup_close.NoAnswer, match="unknown to EODHD"):
        backup_close.fetch("T1", WED, THU, soon())
    assert len(seen) == 1 and backup_close.calls_left() == 19


@pytest.mark.parametrize("body, status, headers", [
    (reply(), 401, None), (reply(), 402, None), (reply(), 429, None), (reply(), 500, None),
    (reply(), 302, {"Location": "/eod/again"}),
    (reply(), 200, {"Content-Length": "100000"}),                     # cut off
], ids=["key", "limit", "too fast", "server", "redirect", "cut-off"])
def test_a_refused_request_stops_everything_without_the_key_in_the_error(server, body, status, headers):
    seen = server(body, status, headers)
    with pytest.raises(backup_close.BackupError) as e:
        backup_close.fetch("T1", WED, THU, soon())
    assert type(e.value) is backup_close.BackupError and len(seen) == 1
    assert KEY not in repr(e.value) and e.value.__cause__ is None


def test_a_request_that_does_not_connect_does_not_name_the_key(monkeypatch):
    monkeypatch.setenv("EODHD_API_TOKEN", KEY)
    monkeypatch.setattr(backup_close, "_connection", lambda: http.client.HTTPConnection("127.0.0.1", 1, timeout=10))
    with pytest.raises(backup_close.BackupError) as e:
        backup_close.fetch("T1", WED, THU, soon())
    assert KEY not in repr(e.value) and e.value.__cause__ is None and e.value.__suppress_context__


@pytest.mark.parametrize("body", [
    b"<html>maintenance</html>", {"code": 1}, ["x"], [{"close": 5}],
    reply() + [bar(THU, 11.0)],                                       # a day twice
    reply() + [bar(date(2026, 12, 15), 11.0)],                        # a day that was not asked for
    [bar(WED, 10.0), bar(THU, 0)], [bar(WED, 10.0), bar(THU, -1)], [bar(WED, 10.0), bar(THU, float("nan"))],
    [bar(WED, 10.0), bar(THU, "11")], [bar(WED, 10.0), bar(THU, True)], [bar(WED, 10.0), bar(THU, 11.0, 0)],
    [bar(WED, 10.0), bar(THU, 11.0, volume=None)], [bar(WED, 10.0), bar(THU, 11.0, volume=-5)],
])
def test_a_reply_that_is_not_what_was_asked_is_not_used(server, body):
    server(body)
    with pytest.raises(backup_close.NoAnswer, match="unexpected answer"):
        backup_close.fetch("T1", WED, THU, soon())


def test_no_request_starts_after_the_deadline(server):
    seen = server(reply())
    with pytest.raises(backup_close.BackupError):
        backup_close.fetch("T1", WED, THU, datetime.now().timestamp() - 1)
    time.sleep(0.3)                                                   # a request from a thread left behind would be in by now
    assert seen == [] and backup_close.calls_left() == 20


@pytest.mark.parametrize("slow", [{"drip": 0.02}, {"stall": 3}, {"drip": 0.02, "headers": {"Transfer-Encoding": "identity", "Connection": "close"}}],
                         ids=["body", "first byte", "body of unknown length"])
def test_a_slow_answer_is_given_up_at_the_cutoff_and_nothing_more_is_asked(server, slow):
    """Codex C2, #144: a socket's timeout bounds the wait for each byte, not the whole answer. The scheduled lock must not be held for it."""
    con = yahoo_tonight(seeded(8, 0), 1, 2, 3, 4, 5)
    before, seen = con.execute("SELECT * FROM prices ORDER BY ALL").fetchall(), server(reply(), **slow)
    threads, began = set(threading.enumerate()), time.time()
    with pytest.raises(backup_close.BackupError):
        backup_close.fill(con, THU, ["T6", "T7"], began + 0.4)
    assert time.time() - began < 1 and len(seen) == 1
    assert all(t.daemon for t in set(threading.enumerate()) - threads)          # one left behind does not keep the process, and its lock
    assert con.execute("SELECT * FROM prices ORDER BY ALL").fetchall() == before


def test_an_answer_that_is_whole_only_after_the_cutoff_is_not_taken(server, monkeypatch):
    """The Mac slept while waiting: the thread has the answer, but it is past the time."""
    server(reply())
    real, late = time.time, []
    monkeypatch.setattr(backup_close, "time", type("T", (), {"time": staticmethod(lambda: real() + (100 if late else 0))}))
    read = backup_close._read
    monkeypatch.setattr(backup_close, "_read", lambda *a: (late.append(1), read(*a))[1])
    with pytest.raises(backup_close.BackupError, match="in time"):
        backup_close.fetch("T1", WED, THU, real() + 30)


# --- Codex's findings C4 to C7 on Request 2 ------------------------------------------------------------

@pytest.mark.parametrize("day", [WED, THU])
def test_only_closes_from_yahoo_check_eodhd(eodhd, clock, day):  # noqa: F811
    """C4: five closes of another source that happen to agree are no check against Yahoo."""
    con, e = yahoo_tonight(seeded(9, 0), 1, 2, 3, 4, 5), eodhd(good(9))
    con.execute("UPDATE prices SET source = 'unverified' WHERE price_date = ?", [day])
    with pytest.raises(backup_close.BackupError, match="only 0 companies"):
        backup_close.fill(con, THU, ["T6", "T7", "T8"], clock.now + 60)
    assert e.asked == [] and backup_close.calls_left() == 20 and filled(con) == set()


def test_a_previous_close_that_is_not_yahoos_is_no_anchor(eodhd, clock):  # noqa: F811
    con, e = yahoo_tonight(seeded(9, 0), 1, 2, 3, 4, 5), eodhd(good(9))
    con.execute("UPDATE prices SET source = 'unverified' WHERE cik = 6")
    backup_close.fill(con, THU, ["T6", "T7"], clock.now + 60)
    assert filled(con) == {"T7"} and "T6" not in e.asked


@pytest.fixture
def locked(counter):
    """The count's file, locked by another job. Call it to let go."""
    counter.parent.mkdir()
    f = open(counter, "a+b")
    fcntl.flock(f, fcntl.LOCK_EX)
    yield f.close
    f.close()


def test_a_count_in_use_past_the_cutoff_ends_the_wait_and_sends_nothing(server, locked, counter):
    """C5: the wait for the lock kept the caller past its cutoff, and the request went out once the lock was free."""
    seen, began = server(reply()), time.time()
    with pytest.raises(backup_close.BackupError):
        backup_close.fetch("T1", WED, THU, began + 0.3)
    with pytest.raises(backup_close.BackupError):
        backup_close.calls_left(time.time() + 0.3)
    assert time.time() - began < 1.5
    locked()
    time.sleep(0.5)
    assert seen == [] and counter.read_text() == ""


def test_a_night_does_not_wait_past_its_cutoff_to_see_how_many_calls_are_left(server, locked):
    con, seen, began = yahoo_tonight(seeded(8, 0), 1, 2, 3, 4, 5), server(reply()), time.time()
    with pytest.raises(backup_close.BackupError):
        backup_close.fill(con, THU, ["T6"], began + 0.3)
    assert time.time() - began < 1 and seen == []


def test_a_disk_that_hangs_does_not_hold_the_caller_and_nothing_is_sent_late(server, monkeypatch):
    """C5: the count's own writing has no limit, so it is waited for like the answer."""
    seen, real = server(reply()), os.fsync
    monkeypatch.setattr(backup_close.os, "fsync", lambda fd: (time.sleep(0.8), real(fd)))
    began = time.time()
    with pytest.raises(backup_close.BackupError):
        backup_close.fetch("T1", WED, THU, began + 0.3)
    assert time.time() - began < 0.7
    time.sleep(1)
    assert seen == [] and backup_close.calls_left() == 19             # counted, never sent


def test_a_connection_that_is_ready_only_after_the_cutoff_sends_nothing(server, monkeypatch):
    seen, make = server(reply()), backup_close._connection

    def slow():
        time.sleep(0.6)
        return make()
    monkeypatch.setattr(backup_close, "_connection", slow)
    with pytest.raises(backup_close.BackupError):
        backup_close.fetch("T1", WED, THU, time.time() + 0.3)
    time.sleep(0.8)
    assert seen == []


@pytest.fixture
def gmt(monkeypatch):
    """gmt(hour, minute, second, day) sets the module's clock; it then runs on by itself."""
    real, off = time.time, [0.0]

    def set_(h, m, s=0, day=29):
        off[0] = datetime(2026, 12, day, h, m, s, tzinfo=timezone.utc).timestamp() - real()
    monkeypatch.setattr(backup_close, "time", type("T", (), {"time": staticmethod(lambda: real() + off[0]), "sleep": staticmethod(time.sleep)}))
    return set_


@pytest.mark.parametrize("pause", ["writing the count", "waiting for the count", "connecting"])
def test_a_call_counted_before_midnight_is_never_sent_after_it(server, gmt, monkeypatch, counter, pause):
    """C6: one more than 20 went out on a day, because the first was counted on the day before."""
    seen, make, sync, lock = server(reply()), backup_close._connection, os.fsync, fcntl.flock
    gmt(23, 58)
    over = lambda result=None: (gmt(0, 2, day=30), result)[1]
    if pause == "writing the count":
        monkeypatch.setattr(backup_close.os, "fsync", lambda fd: over(sync(fd)))
    elif pause == "connecting":
        monkeypatch.setattr(backup_close, "_connection", lambda: over(make()))
    else:
        monkeypatch.setattr(backup_close.fcntl, "flock", lambda *a: over(lock(*a)))
    until = datetime(2026, 12, 30, 1, tzinfo=timezone.utc).timestamp()
    for _ in range(20 if pause == "waiting for the count" else 21):        # the day is read after the wait: no call is wasted
        try:
            backup_close.fetch("T1", WED, THU, until)
        except backup_close.BackupError:
            pass
    monkeypatch.undo()
    assert len(seen) == 20 and counter.read_text() == "2026-12-30 20\n"


@pytest.mark.parametrize("at, sent", [((23, 58, 50), 1), ((23, 59, 10), 0), ((0, 0, 30), 0), ((0, 1, 10), 1)])
def test_nothing_is_sent_or_counted_within_a_minute_of_midnight(server, gmt, counter, at, sent):
    """EODHD's clock decides its day, and ours may differ a little from it."""
    seen = server(reply())
    gmt(*at)
    until = datetime(2026, 12, 31, tzinfo=timezone.utc).timestamp()
    if sent:
        backup_close.fetch("T1", WED, THU, until)
    else:
        with pytest.raises(backup_close.BackupError, match="midnight"):
            backup_close.fetch("T1", WED, THU, until)
    assert len(seen) == sent and (counter.read_text()[-3:] == "01\n" if sent else not counter.exists() or counter.read_text() == "")


@pytest.mark.parametrize("status", [200, 404, 500, None])
def test_no_log_shows_the_key_or_the_address_however_much_is_logged(server, monkeypatch, caplog, capfd, status):
    """C7: urllib3 logs the whole path at DEBUG, also when all goes well, and http.client prints it when told to."""
    server(reply(), status or 200)
    if status is None:
        monkeypatch.setattr(backup_close, "_connection", lambda: http.client.HTTPConnection("127.0.0.1", 1, timeout=10))
    monkeypatch.setattr(http.client.HTTPConnection, "debuglevel", 1)
    for name in ("", "urllib3", "urllib3.connectionpool", "requests", "http.client"):
        caplog.set_level(logging.DEBUG, logger=name)
    try:
        backup_close.fetch("T1", WED, THU, soon())
    except backup_close.BackupError:
        assert status != 200
    said = caplog.text + "".join(capfd.readouterr())
    assert KEY not in said and "api_token" not in said and "/api/eod" not in said


def test_the_real_connection_is_encrypted_and_checks_who_answers():
    c = backup_close._connection()                                    # made, not opened
    assert isinstance(c, http.client.HTTPSConnection) and (c.host, c.port, c.timeout) == ("eodhd.com", 443, 10)
    assert c._context.verify_mode == ssl.CERT_REQUIRED and c._context.check_hostname and c._context.get_ca_certs()
