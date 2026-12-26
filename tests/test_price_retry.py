"""The daily's same-night price retry. On 2026-12-15, 12-17 and 12-22 the provider answered for every
company and left the newest session out for many or most of them; the next night's run had it. A
month-end is recorded only on its day, so a night like that on 2026-12-31 would lose the record."""
import threading
import time
from datetime import date, datetime, timedelta, timezone

import pandas as pd
import pytest

from src import cli, ops
from src.db.calendar import session_over
from src.ingestion import prices
from tests.test_price_coverage import THU, WED, gap, seeded
from tests.test_prices import yahoo


class Provider:
    """In place of yfinance: one answer per call, the last one repeated. An answer is the set of
    tickers whose THU close it has (every ticker has WED's), or an exception to raise."""
    def __init__(self, *answers):
        self.answers, self.asked = list(answers), []

    def __call__(self, tickers, start, until=None):
        self.asked.append(sorted(tickers))
        has = self.answers.pop(0) if len(self.answers) > 1 else self.answers[0]
        if isinstance(has, Exception):
            raise has
        return {t: yahoo([(WED.isoformat(), 10.0, 100.0, 0.0, 0.0)]
                         + ([(THU.isoformat(), 11.0, 100.0, 0.0, 0.0)] if t in has else [])) for t in tickers}


class Clock:
    """In place of the `time` module in cli and prices: a wall clock that only sleeping moves."""
    def __init__(self, day: date, hour: int = 21, minute: int = 7):
        self.set(day, hour, minute)
        self.slept = []

    def set(self, day, hour, minute=0):
        self.now = datetime(day.year, day.month, day.day, hour, minute).timestamp()

    def time(self):
        return self.now

    def sleep(self, s):
        self.slept.append(s)
        self.now += s

    def __getattr__(self, name):
        return getattr(time, name)


@pytest.fixture
def clock(monkeypatch):
    c = Clock(THU)
    monkeypatch.setattr(cli, "time", c)
    monkeypatch.setattr(prices, "time", c)
    return c


@pytest.fixture
def night(monkeypatch, clock):
    """Runs the daily's price step on `con` against `provider` (None: the real download and its retries,
    over a patched prices._download); returns (run result, waits in minutes)."""
    real = prices.load
    monkeypatch.delenv("MASSIVE_API_KEY", raising=False)            # never the backup's real source

    def go(con, provider, today=THU, argv=("ingest", "prices", "--strict")):
        class Today(date):
            @classmethod
            def today(cls):
                return today
        monkeypatch.setattr(cli, "date", Today)
        if provider:
            monkeypatch.setattr(prices, "load", lambda *a, **k: real(*a, **{**k, "download": provider, "pause_s": 0}))
        step = (" ".join(argv), lambda: cli._step(cli.build_parser(), list(argv), con))
        r = ops.run_steps(con, "daily", [step], today)
        return r, [s / 60 for s in clock.slept if s >= 600]
    return go


ALL = {"T1", "T2", "T3"}


def closes(con, d=THU) -> set[str]:
    return {t for (t,) in con.execute("SELECT ticker FROM prices WHERE price_date = ?", [d]).fetchall()}


def test_a_thin_night_asks_again_for_the_missing_companies_only_and_stops_when_they_come(night):
    con, p = seeded(3, 0), Provider({"T1"}, {"T1"}, ALL)
    r, waits = night(con, p)
    assert p.asked == [["T1", "T2", "T3"], ["T2", "T3"], ["T2", "T3"]]
    assert waits == list(cli.PRICE_RETRY_WAITS[:2])
    assert closes(con) == ALL and closes(con, WED) == ALL
    assert r["status"] == "ok" and gap(r) == []
    assert "3 of 3 companies" in ops.render_health(r)             # the count is taken after the retries


def test_closes_that_never_come_end_the_retries_and_health_still_warns(night):
    con, p = seeded(3, 0), Provider({"T1"})
    r, waits = night(con, p)
    assert waits == list(cli.PRICE_RETRY_WAITS) and len(p.asked) == 1 + len(waits)
    assert r["status"] == "ok" and closes(con, WED) == ALL        # published as before, stored closes kept
    assert gap(r) == ["price coverage: 1 of 3 companies have a close for the 2026-12-17 session, 2 missing"]


def test_a_normal_night_with_a_few_quiet_stocks_does_not_wait(night):
    tickers = {f"T{i}" for i in range(1, 201)}
    p = Provider(tickers - {"T1", "T2"})                           # 1%: within ops.PRICE_GAP
    r, waits = night(seeded(200, 0), p)
    assert waits == [] and sorted(sum(p.asked, [])) == sorted(tickers) and gap(r) == []


def test_only_the_whole_strict_refresh_retries(night):
    for argv in (("ingest", "prices"), ("ingest", "prices", "--strict", "--ticker", "T1")):
        p = Provider(set())
        r, waits = night(seeded(3, 0), p, argv=argv)
        assert waits == [] and len(p.asked) == 1 and r["status"] == "ok", argv


def test_a_run_before_the_session_ends_does_not_wait_for_closes_that_cannot_exist(night, clock):
    """A daily missed while the Mac slept starts at the next wake, often the next morning."""
    clock.set(THU, 6)
    r, waits = night(seeded(3, 0), p := Provider(set()))
    assert waits == [] and len(p.asked) == 1 and len(gap(r)) == 1


def test_a_provider_that_fails_on_a_retry_does_not_fail_the_night_and_is_asked_again(night):
    con, p = seeded(3, 0), Provider({"T1"}, ConnectionError("Yahoo unreachable"), ALL)
    r, waits = night(con, p)
    assert r["status"] == "ok" and len(waits) == 2 and closes(con) == ALL and gap(r) == []
    assert con.execute("SELECT DISTINCT status FROM price_status").fetchall() == [("ok",)]


def test_a_retry_that_still_fails_keeps_the_stored_closes_and_is_named_in_health(night):
    con, p = seeded(3, 0), Provider({"T1"}, ConnectionError("Yahoo unreachable"))
    r, _ = night(con, p)
    assert r["status"] == "ok" and closes(con, WED) == ALL and closes(con) == {"T1"}
    assert "2 companies failed their price refresh" in r["warnings"] and len(gap(r)) == 1


def test_an_error_inside_a_retry_is_reported_and_the_night_goes_on(night, monkeypatch, capsys):
    """The first refresh stood on its own; what a retry adds must not take it away."""
    con, real, n = seeded(3, 0), prices._store, []

    def store(*a):
        n.append(1)
        if len(n) == 2:
            raise MemoryError("no room")
        return real(*a)
    monkeypatch.setattr(prices, "_store", store)
    r, waits = night(con, Provider({"T1"}, ALL))
    assert r["status"] == "ok" and len(waits) == 2 and closes(con) == ALL
    assert "MemoryError: no room" in capsys.readouterr().out


def test_coverage_that_cannot_be_measured_ends_the_retries_not_the_run(night, monkeypatch):
    def broken(con, today):
        raise RuntimeError("no memory")
    monkeypatch.setattr(ops, "closes", broken)
    r, waits = night(seeded(3, 0), Provider({"T1"}))
    assert waits == [] and r["status"] == "ok"
    assert gap(r) == ["price coverage: not measured, RuntimeError: no memory"]


def test_a_failed_first_refresh_still_fails_the_step_without_waiting(night):
    r, waits = night(seeded(3, 0), Provider(ConnectionError("Yahoo unreachable")))
    assert r["status"] == "failed" and waits == []


@pytest.mark.parametrize("utc, over", [((2026, 12, 17, 20, 59), False), ((2026, 12, 17, 21, 0), True),    # EST: UTC-5
                                       ((2026, 12, 18, 4, 0), True)])
def test_a_session_is_over_at_16_00_new_york(utc, over):
    assert session_over(THU, datetime(*utc, tzinfo=timezone.utc)) is over


def test_a_session_is_over_an_hour_earlier_in_utc_in_summer():
    assert session_over(date(2026, 7, 1), datetime(2026, 7, 1, 20, 0, tzinfo=timezone.utc))
    assert not session_over(date(2026, 7, 1), datetime(2026, 7, 1, 19, 59, tzinfo=timezone.utc))


# --- Codex C2: retries stop at a time of day, whatever the provider does ---------------------------

def test_the_cutoff_leaves_the_month_end_record_time_to_follow():
    """`run forward` waits for the daily's lock until 23:30. After the cutoff the daily still runs
    facts-daily and sync-vault (185 s at most in December's runs) and closes the database."""
    daily, forward = ops.SCHEDULE["daily"][0], ops.SCHEDULE["forward"]
    start = timedelta(hours=daily["Hour"], minutes=daily["Minute"])
    gives_up = timedelta(hours=forward["Hour"], minutes=forward["Minute"], seconds=cli.FORWARD_LOCK_WAIT)
    until = timedelta(hours=cli.PRICE_RETRY_UNTIL.hour, minutes=cli.PRICE_RETRY_UNTIL.minute)
    assert until <= gives_up - timedelta(minutes=30)
    # An ordinary bad night still gets every retry: Form 4 and five refreshes of about 4 minutes.
    assert start + timedelta(minutes=sum(cli.PRICE_RETRY_WAITS) + 27) <= until


def cutoff(day=THU) -> float:
    return datetime.combine(day, cli.PRICE_RETRY_UNTIL).timestamp()


def test_a_retry_pass_stops_at_the_cutoff_between_batches_and_inside_backoffs(night, clock, monkeypatch):
    """The real load and _download_with_retry. From the retries on, one ticker of each batch errors
    twice, so every batch spends its backoffs, and each request takes 100 s."""
    con, began, in_time = seeded(300, 0), [], set()

    def slow(tickers, start):
        began.append(clock.now)
        if clock.now < at_retry:
            return Provider(set())(tickers, start)
        clock.now += 100
        out = Provider({f"T{i}" for i in range(1, 301)})(tickers, start)
        if len(tickers) > 1 or len(began) % 3:
            out[min(tickers)] = prices.TickerError("timed out")
        if clock.now < cutoff():
            in_time.update(t for t, v in out.items() if not isinstance(v, prices.TickerError))
        return out
    clock.set(THU, 22, 40)
    at_retry = clock.now + 600                                      # the first refresh itself is quick
    monkeypatch.setattr(prices, "_download", slow)
    r, waits = night(con, None)
    assert waits == [10]
    assert max(began) < cutoff() and clock.now <= cutoff() + 100     # nothing starts, or sleeps, past it
    got = len(closes(con))
    assert 0 < got < 300 and closes(con) == in_time                  # and no reply from after it is stored
    assert r["status"] == "ok" and gap(r) == [
        f"price coverage: {got} of 300 companies have a close for the 2026-12-17 session, {300 - got} missing"]


def test_a_ticker_backoff_does_not_sleep_past_the_cutoff_and_keeps_the_healthy_answers(clock, monkeypatch):
    good = Provider({"T1"})(["T1"], WED)["T1"]
    monkeypatch.setattr(prices, "_download", lambda tickers, start: {"T1": good, "T2": prices.TickerError("timed out")})
    frames = prices._download_with_retry(["T1", "T2"], WED, until=clock.now + 12)    # room for 5 s, not for 10 s more
    assert clock.slept == [5] and frames["T1"] is good and isinstance(frames["T2"], prices.TickerError)


def test_a_whole_batch_backoff_does_not_sleep_past_the_cutoff(night, clock, monkeypatch):
    con, n = seeded(3, 0), []

    def down(tickers, start):
        n.append(clock.now)
        if len(n) == 1:
            return Provider({"T1"})(tickers, start)
        raise ConnectionError("Yahoo unreachable")
    clock.set(THU, 22, 49)
    monkeypatch.setattr(prices, "_download", down)
    r, _ = night(con, None)
    assert len(n) == 3 and clock.now < cutoff()       # 22:59:00 and 22:59:30; 60 s more would pass 23:00
    assert r["status"] == "ok"
    # Not answered in time is not an error: the first refresh's status stands.
    assert con.execute("SELECT DISTINCT status FROM price_status").fetchall() == [("ok",)]


@pytest.mark.parametrize("hour, minute", [(22, 51), (23, 20)])
def test_no_wait_starts_that_would_end_after_the_cutoff(night, clock, hour, minute):
    clock.set(THU, hour, minute)
    r, waits = night(seeded(3, 0), p := Provider(set()))
    assert waits == [] and len(p.asked) == 1 and r["status"] == "ok" and len(gap(r)) == 1


def test_a_wait_that_ends_after_the_cutoff_asks_nothing(night, clock, monkeypatch):
    """The Mac slept through the wait."""
    monkeypatch.setattr(clock, "sleep", lambda s: clock.set(date(2026, 12, 18), 7))
    r, _ = night(seeded(3, 0), p := Provider(set()))
    assert len(p.asked) == 1 and r["status"] == "ok"


def test_a_request_that_hangs_is_abandoned_at_the_cutoff(monkeypatch):
    """yfinance bounds each request, not the batch. Real clock."""
    release, con = threading.Event(), seeded(3, 0)
    monkeypatch.setattr(prices, "_download", lambda tickers, start: release.wait(30))
    t0 = time.monotonic()
    try:
        s = prices.load(con, pause_s=0, retry=prices.Retry(THU, time.time() + 0.3, prices.stored(con)))
    finally:
        release.set()
    assert time.monotonic() - t0 < 5
    assert s.not_attempted == 3 and s.errors == 0 and closes(con, WED) == ALL
    assert con.execute("SELECT DISTINCT status FROM price_status").fetchall() == [("ok",)]


def oversleep(clock, monkeypatch, extra=8):
    """Every sleep ends `extra` seconds late, as after the Mac slept or under load."""
    nap = clock.sleep
    monkeypatch.setattr(clock, "sleep", lambda s: nap(s + extra))


def replies(clock, monkeypatch, *answers):
    """prices._download gives one (seconds taken, frames or an exception) per call; returns the times asked."""
    asked, left = [], list(answers)

    def download(tickers, start):
        asked.append(clock.now)
        took, answer = left.pop(0)
        clock.now += took
        if isinstance(answer, Exception):
            raise answer
        return answer
    monkeypatch.setattr(prices, "_download", download)
    return asked


GOOD, LATE = (Provider({"T1", "T2"})(["T1", "T2"], WED) for _ in range(2))
TIMED_OUT = prices.TickerError("timed out")


def test_a_ticker_backoff_that_overslept_the_cutoff_asks_nothing_more(clock, monkeypatch):
    t0 = clock.now
    oversleep(clock, monkeypatch)
    asked = replies(clock, monkeypatch, (0, {"T1": GOOD["T1"], "T2": TIMED_OUT}), (0, LATE))
    frames = prices._download_with_retry(["T1", "T2"], WED, until=t0 + 10)
    assert asked == [t0]
    # The healthy answer stands, and the other ticker keeps the error the provider gave it.
    assert frames["T1"] is GOOD["T1"] and frames["T2"] is TIMED_OUT


def test_a_batch_backoff_that_overslept_the_cutoff_asks_nothing_more(clock, monkeypatch):
    t0 = clock.now
    oversleep(clock, monkeypatch)
    asked = replies(clock, monkeypatch, (0, ConnectionError("Yahoo unreachable")), (0, GOOD))
    with pytest.raises(prices.OutOfTime):
        prices._download_with_retry(["T1", "T2"], WED, until=t0 + 35)       # room for 30 s, not for 38
    assert asked == [t0]


@pytest.mark.parametrize("took, in_time", [(9, True), (10, False), (11, False)])
def test_a_first_reply_counts_only_before_the_cutoff(clock, monkeypatch, took, in_time):
    replies(clock, monkeypatch, (took, GOOD))
    if in_time:
        assert prices._download_with_retry(["T1", "T2"], WED, until=clock.now + 10) is GOOD
    else:
        with pytest.raises(prices.OutOfTime):
            prices._download_with_retry(["T1", "T2"], WED, until=clock.now + 10)


@pytest.mark.parametrize("answer", [GOOD, ConnectionError("Yahoo unreachable")], ids=["frames", "error"])
def test_a_late_reply_leaves_every_company_as_it_was(clock, monkeypatch, answer):
    con = seeded(2, 0)
    replies(clock, monkeypatch, (11, answer))
    s = prices.load(con, pause_s=0, retry=prices.Retry(THU, clock.now + 10, prices.stored(con)))
    assert (s.not_attempted, s.priced, s.errors) == (2, 0, 0) and closes(con) == set()
    assert con.execute("SELECT DISTINCT status, message FROM price_status").fetchall() == [("ok", None)]


def test_an_error_after_the_cutoff_is_out_of_time_on_the_last_attempt_too(clock, monkeypatch):
    replies(clock, monkeypatch, (11, ConnectionError("Yahoo unreachable")))
    with pytest.raises(prices.OutOfTime):
        prices._download_with_retry(["T1", "T2"], WED, retries=1, until=clock.now + 10)


def test_a_late_reply_to_a_ticker_retry_is_dropped_and_the_healthy_answers_are_stored(clock, monkeypatch):
    con = seeded(2, 0)
    asked = replies(clock, monkeypatch, (0, {"T1": GOOD["T1"], "T2": TIMED_OUT}), (6, LATE))    # asked at 5 s, in at 11
    s = prices.load(con, pause_s=0, retry=prices.Retry(THU, clock.now + 10, prices.stored(con)))
    assert len(asked) == 2 and closes(con) == {"T1"} and closes(con, WED) == {"T1", "T2"}
    assert (s.priced, s.errors, s.not_attempted) == (1, 1, 0)
    assert con.execute("SELECT status, message FROM price_status WHERE ticker = 'T2'").fetchall() == [("error", "timed out")]


def test_a_reply_a_moment_after_the_cutoff_is_not_taken(monkeypatch):
    """Real clock and thread: there is no grace period."""
    def download(tickers, start):
        time.sleep(0.6)
        return GOOD
    monkeypatch.setattr(prices, "_download", download)
    with pytest.raises(prices.OutOfTime):
        prices._download_until(["T1", "T2"], WED, time.time() + 0.3)
    assert prices._download_until(["T1", "T2"], WED, time.time() + 30) is GOOD


def test_the_first_refresh_has_no_cutoff(night, clock):
    clock.set(THU, 23, 50)
    r, waits = night(seeded(3, 0), Provider(ALL))
    assert waits == [] and r["status"] == "ok" and gap(r) == []


# --- Codex C3: a retry only ever adds ---------------------------------------------------------------

DIVIDEND = date(2026, 11, 30)


def with_history(con):
    """seeded(1, 0) plus every session from 2026-11-18 and a dividend Yahoo reported on 11-30."""
    for d in pd.bdate_range("2026-11-18", "2026-12-15"):
        if d.date() != date(2026, 11, 26):                           # Thanksgiving
            con.execute("INSERT INTO prices VALUES (1, 'T1', ?, 10, NULL, 't')", [d.date()])
    con.execute("INSERT INTO dividends VALUES (1, ?, 0.5, ?)", [DIVIDEND, prices.SOURCE])
    return con


def days(con) -> set[date]:
    return {d for (d,) in con.execute("SELECT price_date FROM prices WHERE cik = 1").fetchall()}


def last(con) -> date:
    return con.execute("SELECT last_date FROM price_status WHERE cik = 1").fetchall()[0][0]


def rows(*ds, dividend=None):
    return {"T1": yahoo([(d.isoformat(), 10.0, 100.0, 0.5 if d == dividend else 0.0, 0.0) for d in sorted(ds)])}


def test_partial_answers_cannot_walk_the_window_back_or_pass_as_a_recovery(night):
    """Each answer holds only the first day asked for; the fourth retry's adds the session."""
    con, starts = with_history(seeded(1, 0)), []

    def partial(tickers, start, until=None):
        starts.append(start)
        return rows(start, *([THU] if len(starts) == 5 else []))
    before = days(con)
    r, waits = night(con, partial)
    assert len(starts) == 5 and len(set(starts[1:])) == 1            # one step, by the first refresh; no more
    assert {d for d in before if d <= starts[0]} <= days(con)
    assert con.execute("SELECT ex_date, amount_raw FROM dividends").fetchall() == [(DIVIDEND, 0.5)]
    assert THU not in days(con) and len(gap(r)) == 1                 # not certified by a sparse answer
    # What the first refresh removed is still inside the next normal refresh's window.
    assert last(con) - prices.REFRESH_OVERLAP <= starts[0]


def test_a_complete_late_answer_is_stored(night):
    con, n = with_history(seeded(1, 0)), []
    before = days(con)

    def late(tickers, start, until=None):
        n.append(start)
        full = [d for d in before if d >= start]
        return rows(*full, *([THU] if len(n) == 3 else []), dividend=DIVIDEND)
    r, _ = night(con, late)
    assert len(n) == 3 and gap(r) == [] and days(con) == before | {THU} and last(con) == THU


def test_a_complete_late_answer_restores_what_a_partial_first_refresh_removed(night):
    con, n = with_history(seeded(1, 0)), []
    before = days(con)

    def answer(tickers, start, until=None):
        n.append(start)
        return rows(start) if len(n) == 1 else rows(*[d for d in before if d >= start], THU, dividend=DIVIDEND)
    r, _ = night(con, answer)
    assert gap(r) == [] and days(con) == before | {THU}


def test_an_answer_without_the_days_the_first_refresh_removed_is_not_stored(night):
    """Those days are no longer in the database; only the state before the night's refreshes shows them."""
    con, n = with_history(seeded(1, 0)), []
    before = days(con)

    def answer(tickers, start, until=None):
        n.append(start)
        return rows(start) if len(n) == 1 else rows(*[d for d in before if start <= d <= n[0]], THU)
    r, _ = night(con, answer)
    assert len(n) == 5 and THU not in days(con) and len(gap(r)) == 1
    assert last(con) - prices.REFRESH_OVERLAP <= n[0]                # the next normal refresh asks for them again


def one_retry(con, answer, before=None):
    p = prices.load(con, pause_s=0, download=lambda t, s, until=None: answer,
                    retry=prices.Retry(THU, time.time() + 60, before or prices.stored(con)))
    return p, con.execute("SELECT status, message, last_date FROM price_status WHERE cik = 1").fetchall()[0]


FULL = [d.date() for d in pd.bdate_range("2026-12-09", "2026-12-16")]


@pytest.mark.parametrize("answer", [
    rows(*FULL[:2], *FULL[3:], THU),          # a stored day is missing
    rows(*FULL),                              # the session is missing
    {},                                       # no data
    {"T1": yahoo([])},                        # an empty frame
], ids=["day", "session", "no-data", "empty"])
def test_an_incomplete_retry_answer_changes_nothing_but_the_message(answer):
    con = with_history(seeded(1, 0))
    before = con.execute("SELECT * FROM prices ORDER BY ALL").fetchall()
    s, (status, message, last_date) = one_retry(con, answer)
    assert con.execute("SELECT * FROM prices ORDER BY ALL").fetchall() == before
    assert (s.set_aside, s.priced, s.no_data) == (1, 0, 0)
    assert status == "ok" and last_date == WED and "not stored" in message


@pytest.mark.parametrize("table, value", [("dividends", 0.5), ("splits", 2.0)])
def test_an_answer_that_lost_a_stored_action_is_not_stored(table, value):
    con = with_history(seeded(1, 0))
    con.execute(f"INSERT INTO {table} VALUES (1, DATE '2026-12-11', ?, ?)", [value, prices.SOURCE])
    s, _ = one_retry(con, rows(*FULL, THU))
    assert s.set_aside == 1 and THU not in days(con)
    assert con.execute(f"SELECT count(*) FROM {table} WHERE ex_date = DATE '2026-12-11'").fetchall() == [(1,)]
    df = yahoo([(d.isoformat(), 10.0, 100.0, value if table == "dividends" and d == date(2026, 12, 11) else 0.0,
                 value if table == "splits" and d == date(2026, 12, 11) else 0.0) for d in FULL + [THU]])
    s, _ = one_retry(con, {"T1": df})
    assert s.priced == 1 and THU in days(con)


def test_a_stored_day_whose_quote_is_null_keeps_its_close_and_is_no_gap():
    con = with_history(seeded(1, 0))
    df = rows(*FULL, THU)["T1"]
    df.loc["2026-12-11", "Close"] = float("nan")
    s, _ = one_retry(con, {"T1": df})
    assert s.priced == 1 and {date(2026, 12, 11), THU} <= days(con)
    df.loc["2026-12-17", "Close"] = float("nan")                      # the session itself must have a close
    con = with_history(seeded(1, 0))
    s, _ = one_retry(con, {"T1": df})
    assert s.set_aside == 1


def test_a_day_that_was_never_stored_does_not_block_a_recovery():
    """A quiet stock with no trade that day: nothing is lost by storing the answer."""
    con = with_history(seeded(1, 0))
    con.execute("DELETE FROM prices WHERE price_date = DATE '2026-12-11'")
    s, _ = one_retry(con, rows(*[d for d in FULL if d != date(2026, 12, 11)], THU))
    assert s.priced == 1 and THU in days(con)


# --- Codex C4: a close that cannot be a price proves nothing ----------------------------------------

UNUSABLE = [0.0, -10.0, float("inf"), float("-inf")]


def with_close(value, *ds):
    """The complete answer (FULL and THU), its closes on `ds` replaced by `value`."""
    df = rows(*FULL, THU)["T1"]
    df.loc[[d.isoformat() for d in ds], "Close"] = value
    return {"T1": df}


@pytest.mark.parametrize("value", UNUSABLE)
@pytest.mark.parametrize("bad", [[THU], [FULL[2]], [*FULL, THU]], ids=["session", "history", "all"])
def test_an_unusable_close_in_a_retry_answer_sets_it_aside(value, bad):
    con = with_history(seeded(1, 0))
    before = con.execute("SELECT * FROM prices ORDER BY ALL").fetchall()
    s, (status, message, _) = one_retry(con, with_close(value, *bad))
    assert (s.set_aside, s.priced) == (1, 0) and status == "ok" and "not stored" in message
    assert con.execute("SELECT * FROM prices ORDER BY ALL").fetchall() == before
    assert cli._forward_prices_problem(con, THU)


def test_an_unusable_close_on_a_day_never_stored_is_not_added():
    con = with_history(seeded(1, 0))
    con.execute("DELETE FROM prices WHERE price_date = ?", [FULL[2]])
    s, _ = one_retry(con, with_close(0.0, FULL[2]))
    assert s.set_aside == 1 and FULL[2] not in days(con)


@pytest.mark.parametrize("value", [*UNUSABLE, float("nan")])
def test_a_stored_close_that_is_unusable_is_no_coverage(value):
    """Whoever wrote it, the first refresh included: Health, the retries and the forward gate share ops.closes."""
    con = seeded(1, 1)
    assert cli._forward_prices_problem(con, THU) is None
    con.execute("UPDATE prices SET close_raw = ? WHERE price_date = ?", [value, THU])
    assert ops.closes(con, THU) == ({"session": "2026-12-17", "companies": 1, "fresh": 0, "missing": 1}, ["T1"])
    assert "0 of 1 companies" in cli._forward_prices_problem(con, THU)


def test_an_unusable_close_from_the_first_refresh_is_asked_for_again_and_replaced(night):
    con, n = with_history(seeded(1, 0)), []
    before = days(con)

    def answer(tickers, start, until=None):
        n.append(start)
        full = rows(*[d for d in before if d >= start], THU, dividend=DIVIDEND)
        if len(n) == 1:
            full["T1"].loc[[WED.isoformat(), THU.isoformat()], "Close"] = 0.0
        elif len(n) == 2:                                           # the stored 0 is no close to keep
            full["T1"].loc[WED.isoformat(), "Close"] = float("nan")
        return full
    r, waits = night(con, answer)
    assert len(waits) == 2 and gap(r) == [] and days(con) == before | {THU}
    assert con.execute("SELECT DISTINCT close_raw FROM prices").fetchall() == [(10.0,)]
