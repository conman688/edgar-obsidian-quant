"""The daily's same-night price retry. On 2026-12-15, 12-17 and 12-22 the provider answered for every
company and left the newest session out for many or most of them; the next night's run had it. A
month-end is recorded only on its day, so a night like that on 2026-12-31 would lose the record."""
import argparse
from datetime import date, datetime, timedelta, timezone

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

    def __call__(self, tickers, start):
        self.asked.append(sorted(tickers))
        has = self.answers.pop(0) if len(self.answers) > 1 else self.answers[0]
        if isinstance(has, Exception):
            raise has
        return {t: yahoo([(WED.isoformat(), 10.0, 100.0, 0.0, 0.0)]
                         + ([(THU.isoformat(), 11.0, 100.0, 0.0, 0.0)] if t in has else [])) for t in tickers}


@pytest.fixture
def night(monkeypatch):
    """Runs the daily's price step on `con` against `provider`; returns (run result, waits in minutes)."""
    real, waits = prices.load, []
    monkeypatch.setattr(cli.time, "sleep", lambda s: waits.append(s / 60))

    def go(con, provider, today=THU, argv=("ingest", "prices", "--strict")):
        class Today(date):
            @classmethod
            def today(cls):
                return today
        monkeypatch.setattr(cli, "date", Today)
        monkeypatch.setattr(prices, "load", lambda *a, **k: real(*a, **{**k, "download": provider, "pause_s": 0}))
        step = (" ".join(argv), lambda: cli._step(cli.build_parser(), list(argv), con))
        return ops.run_steps(con, "daily", [step], today), waits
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


def test_a_run_before_the_session_ends_does_not_wait_for_closes_that_cannot_exist(night):
    """A daily missed while the Mac slept starts at the next wake, often the next morning."""
    ahead = date(2090, 1, 4)
    r, waits = night(seeded(3, 0), p := Provider(set()), today=ahead)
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


def test_the_waits_leave_the_month_end_record_time_to_follow():
    """`run forward` starts at 22:30 and waits FORWARD_LOCK_WAIT for the daily's lock. The waits must
    end at least 45 minutes before it gives up: five refreshes of about 4 minutes, Form 4 and the vault."""
    daily, forward = ops.SCHEDULE["daily"][0], ops.SCHEDULE["forward"]
    start = timedelta(hours=daily["Hour"], minutes=daily["Minute"])
    gives_up = timedelta(hours=forward["Hour"], minutes=forward["Minute"], seconds=cli.FORWARD_LOCK_WAIT)
    assert start + timedelta(minutes=sum(cli.PRICE_RETRY_WAITS)) <= gives_up - timedelta(minutes=45)
