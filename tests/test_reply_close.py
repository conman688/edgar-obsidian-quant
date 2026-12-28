"""The close in the header of Yahoo's own reply, for a night its daily bars leave out. Off by default."""
import json
from datetime import date, datetime
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pandas as pd
import pytest
import requests

from src import cli, config, ops
from src.db.calendar import close_time
from src.ingestion import prices, reply_close
from src.ingestion.reply_close import Header
from tests.test_price_coverage import THU, WED, gap, seeded
from tests.test_price_retry import clock, night  # noqa: F401  (fixtures)
from tests.test_prices import yahoo

NY = ZoneInfo("America/New_York")
at = lambda d, h=16, m=0, s=1: datetime(d.year, d.month, d.day, h, m, s, tzinfo=NY)
T = [f"T{i}" for i in range(1, 101)]
SENT = set(T[:30])                      # the bars Yahoo did send tonight


class Provider:
    """In place of yfinance: bars of `day` at 11 for SENT, and a header for every ticker (11 at 16:00:01),
    except as `heads` says; None leaves the header out."""
    def __init__(self, sent=SENT, day=THU, **heads):
        self.sent, self.day, self.heads, self.collected = sent, day, heads, []

    def __call__(self, tickers, start, until=None, headers=None):
        self.collected.append(headers is not None)
        for t in tickers if headers is not None else ():
            if h := self.heads.get(t, Header(11.0, at(self.day))):
                headers[t] = h
        return {t: yahoo([(WED.isoformat(), 10.0, 100.0, 0.0, 0.0)]
                         + ([(self.day.isoformat(), 11.0, 100.0, 0.0, 0.0)] if t in self.sent else [])) for t in tickers}


@pytest.fixture
def on(monkeypatch):
    monkeypatch.setattr(config, "REPLY_CLOSE", True)


def filled(con, d=THU) -> dict[str, float]:
    return dict(con.execute("SELECT ticker, close_raw FROM prices WHERE price_date = ? AND source = ?",
                            [d, prices.HEADER_SOURCE]).fetchall())


def test_off_by_default_nothing_is_collected_or_filled(night):
    assert config.REPLY_CLOSE is False
    con, p = seeded(100, 0), Provider()
    r, waits = night(con, p)
    assert not any(p.collected) and filled(con) == {} and "70 missing" in gap(r)[0]


def test_a_thin_night_is_filled_from_the_headers_after_the_last_retry(night, on, capsys):
    con, p = seeded(100, 0), Provider()
    before = con.execute("SELECT cik, last_date FROM price_status ORDER BY cik").fetchall()
    r, waits = night(con, p)
    assert waits == list(cli.PRICE_RETRY_WAITS)                     # Yahoo's own bars are still asked for first
    assert filled(con) == {t: 11.0 for t in T[30:]} and gap(r) == []
    assert "70 of them from the header of Yahoo's reply" in ops.render_health(r)
    assert "70 of 70 missing closes added" in capsys.readouterr().out
    after = con.execute("SELECT cik, last_date FROM price_status ORDER BY cik").fetchall()
    assert [d for c, d in after if c > 30] == [d for c, d in before if c > 30]    # the next refresh asks for the day again


def test_a_normal_night_is_not_touched(night, on):
    con = seeded(100, 0)
    night(con, Provider(sent=set(T[1:])))                           # 1%: within ops.PRICE_GAP
    assert filled(con) == {}


@pytest.mark.parametrize("head, why", [
    (None, "no header"),
    (Header(11.0, at(WED)), "no trade that day"),
    (Header(11.0, at(THU, 15, 59, 59)), "last trade before the close"),
    (Header(11.0, at(date(2026, 12, 18), 9, 31)), "of a later day"),
    (Header(15.1, at(THU)), "too far from the previous close"),     # over 1.5 times 10
    (Header(6.6, at(THU)), "too far from the previous close"),      # under 10 / 1.5
])
def test_a_header_that_does_not_prove_the_close_is_left_out_and_counted(night, on, capsys, head, why):
    con = seeded(100, 0)
    r, _ = night(con, Provider(T50=head))
    assert set(filled(con)) == set(T[30:]) - {"T50"}
    assert f"1 {why}" in capsys.readouterr().out


def test_a_split_that_day_is_left_out(night, on, capsys):
    con = seeded(100, 0)
    con.execute("INSERT INTO splits VALUES (50, ?, 1.2, 'yahoo')", [THU])
    p = Provider()
    split = lambda ts, s, until=None, headers=None: {
        t: (f if t != "T50" else yahoo([(WED.isoformat(), 10.0, 100.0, 0.0, 0.0), (THU.isoformat(), float("nan"), 0.0, 0.0, 1.2)]))
        for t, f in p(ts, s, until, headers).items()}
    night(con, split)
    assert "T50" not in filled(con) and len(filled(con)) == 69 and "1 split that day" in capsys.readouterr().out


def test_a_company_without_an_earlier_close_under_its_ticker_is_left_out(night, on, capsys):
    """A renamed ticker: the previous close belongs to the old one, so nothing vouches for the new."""
    con = seeded(100, 0)
    con.execute("UPDATE prices SET ticker = 'OLD' WHERE cik = 50")
    p = Provider()
    night(con, lambda ts, s, until=None, headers=None: {t: f for t, f in p(ts, s, until, headers).items() if t != "T50"})
    assert "T50" not in filled(con) and "1 no recent close to compare" in capsys.readouterr().out


def test_headers_that_disagree_with_the_bars_yahoo_did_send_are_not_used(night, on, capsys):
    """One may differ; two of 30 say the header is not the close tonight."""
    con = seeded(100, 0)
    r, _ = night(con, Provider(T1=Header(11.5, at(THU))))
    assert len(filled(con)) == 70
    con = seeded(100, 0)
    r, _ = night(con, Provider(T1=Header(11.5, at(THU)), T2=Header(11.02, at(THU))))
    assert filled(con) == {} and r["status"] == "ok" and "70 missing" in gap(r)[0]
    assert "headers not used: 2 of 30 differ" in capsys.readouterr().out


def test_a_night_with_too_few_bars_to_compare_is_not_filled(night, on, capsys):
    con = seeded(100, 0)
    night(con, Provider(sent=set(T[:19])))
    assert filled(con) == {} and "headers not used: only 19" in capsys.readouterr().out
    con = seeded(100, 0)
    night(con, Provider(sent=set(T[:20])))
    assert len(filled(con)) == 80


def test_a_past_session_is_never_filled(night, on, clock):
    fri, sat = date(2026, 12, 18), date(2026, 12, 19)
    for today, n in ((fri, 70), (sat, 0)):                          # on Saturday the expected session is Friday's
        clock.set(today, 21)
        con = seeded(100, 0)
        night(con, Provider(day=fri), today=today)
        assert len(filled(con, fri)) == n


def test_the_newest_reply_counts(night, on):
    """A refresh that began before the close; the retries' replies have the closing trade."""
    con, p = seeded(100, 0), Provider(**{t: Header(10.5, at(THU, 15)) for t in T[30:]})
    def provider(*a, **k):
        if len(p.collected) == 2:                                   # two batches: the first refresh is done
            p.heads = {}
        return p(*a, **k)
    night(con, provider)
    assert filled(con) == {t: 11.0 for t in T[30:]}


def test_a_header_of_another_day_is_not_compared_with_tonights_bar(night, on):
    late = Header(11.5, at(date(2026, 12, 18), 16))
    con = seeded(100, 0)
    night(con, Provider(T1=late, T2=late, T3=late))
    assert len(filled(con)) == 70


def test_a_stored_row_that_is_no_close_is_not_doubled(night, on, capsys):
    con, p = seeded(100, 0), Provider()
    con.execute("INSERT INTO prices VALUES (50, 'T50', ?, 0, NULL, 'yahoo')", [THU])
    empty = yahoo([(WED.isoformat(), 10.0, 100.0, 0.0, 0.0), (THU.isoformat(), float("nan"), 0.0, 0.0, 0.0)])
    night(con, lambda ts, s, until=None, headers=None: {t: empty if t == "T50" else f for t, f in p(ts, s, until, headers).items()})
    assert len(filled(con)) == 69 and "1 a row that is not a close" in capsys.readouterr().out


def test_a_problem_in_the_fill_does_not_fail_the_night(night, on, monkeypatch, capsys):
    monkeypatch.setattr(reply_close, "plan", lambda *a: 1 / 0)
    con = seeded(100, 0)
    r, _ = night(con, Provider())
    assert r["status"] == "ok" and "70 missing" in gap(r)[0] and "ZeroDivisionError" in capsys.readouterr().out


def test_yahoos_own_bar_replaces_the_header_close_at_the_next_refresh(night, on):
    con, load = seeded(100, 0), prices.load                         # `night` replaces prices.load
    night(con, Provider())
    # The bar arrives the next day, but T50's quote is null, T60's has another value and T70's day is left out.
    def later(tickers, start, until=None, headers=None):
        f = {t: yahoo([(WED.isoformat(), 10.0, 1.0, 0.0, 0.0), (THU.isoformat(), 11.0, 1.0, 0.0, 0.0),
                       ("2026-12-18", 12.0, 1.0, 0.0, 0.0)]) for t in tickers}
        for t, close in (("T50", float("nan")), ("T60", 11.25)):
            if t in f:
                f[t].loc["2026-12-17", "Close"] = close
        if "T70" in f:
            f["T70"] = f["T70"].drop(pd.Timestamp(THU))
        return f
    load(con, pause_s=0, download=later)
    assert filled(con) == {"T50": 11.0}
    assert con.execute("SELECT close_raw, source FROM prices WHERE ticker = 'T60' AND price_date = ?", [THU]).fetchall() == [(11.25, "yahoo")]
    assert con.execute("SELECT count(*) FROM prices WHERE ticker = 'T70' AND price_date = ?", [THU]).fetchall() == [(0,)]
    assert con.execute("SELECT max(n) FROM (SELECT count(*) n FROM prices GROUP BY cik, price_date)").fetchall() == [(1,)]


def test_a_header_close_is_not_something_yahoo_must_send_again():
    """prices.stored is what a retry's answer has to contain; Yahoo may still leave the day out."""
    con = seeded(1, 0)
    con.execute("INSERT INTO prices VALUES (1, 'T1', ?, 11, NULL, ?)", [THU, prices.HEADER_SOURCE])
    assert prices.stored(con) == {1: {("close", WED)}}


@pytest.mark.parametrize("day, hour", [
    (date(2026, 12, 24), 13), (date(2026, 11, 27), 13), (date(2025, 7, 3), 13), (date(2024, 7, 3), 13),
    (date(2026, 12, 23), 16), (date(2026, 11, 20), 16), (date(2027, 7, 2), 16), (date(2022, 7, 1), 16)])
def test_the_close_is_at_13_00_on_a_half_day(day, hour):
    assert close_time(day) == datetime(day.year, day.month, day.day, hour, tzinfo=NY)


# --- reading the header: the real yfinance over invented replies, no network

def reply(symbol="T1", **meta):
    stamps = [int(at(d, 9, 30, 0).timestamp()) for d in (WED, THU)]
    col = lambda v: [v, None]                                       # tonight's bar is there, but empty
    return {"chart": {"error": None, "result": [{
        "meta": {"symbol": symbol, "currency": "USD", "exchangeTimezoneName": "America/New_York", "timezone": "EST",
                 "instrumentType": "EQUITY", "gmtoffset": -18000, "priceHint": 2, "dataGranularity": "1d", "range": "",
                 "validRanges": ["1d"], "regularMarketPrice": 11.0, "regularMarketTime": int(at(THU).timestamp()), **meta},
        "timestamp": stamps,
        "indicators": {"quote": [{k: col(10.0) for k in ("open", "high", "low", "close")} | {"volume": col(100)}],
                       "adjclose": [{"adjclose": col(10.0)}]}}]}}


@pytest.fixture
def web(monkeypatch):
    """yf.download against `answers` ({ticker: body}); any other address is an error."""
    answers, asked = {}, []

    class Session(requests.Session):
        def get(self, url, **k):
            asked.append(url)
            body = answers[url.split("/v8/finance/chart/")[1]]
            if isinstance(body, Exception):
                raise body
            text = body if isinstance(body, str) else json.dumps(body)
            return SimpleNamespace(status_code=200, url=url, text=text, content=text.encode(), json=lambda: json.loads(text))
    monkeypatch.setattr("yfinance.multi.new_session", Session)
    monkeypatch.setattr("yfinance.data.YfData._get_cookie_and_crumb", lambda self, *a, **k: (None, "basic"))
    monkeypatch.setattr("yfinance.base.TickerBase._get_ticker_tz", lambda self, *a, **k: "America/New_York")
    return SimpleNamespace(answers=answers, asked=asked)


def test_the_header_is_read_from_the_reply_whose_bar_yfinance_drops(web):
    web.answers |= {"T1": reply(), "T2": reply("T2", regularMarketPrice=7.5)}
    heads = {}
    frames = prices._download_with_retry(["T1", "T2"], WED, headers=heads)
    assert [d.date() for d in frames["T1"]["Close"].dropna().index] == [WED]        # the library shows no THU close
    assert heads == {"T1": Header(11.0, at(THU)), "T2": Header(7.5, at(THU))}
    assert len(web.asked) == 2                                      # not one request more
    plain = prices._download_with_retry(["T1", "T2"], WED)
    pd.testing.assert_frame_equal(plain["T1"], frames["T1"])        # collecting does not change the bars


@pytest.mark.parametrize("meta", [
    {"symbol": "OTHER"}, {"currency": "CAD"}, {"regularMarketPrice": None}, {"regularMarketPrice": 0}, {"regularMarketPrice": -1},
    {"regularMarketPrice": True}, {"regularMarketPrice": "11"}, {"regularMarketPrice": float("nan")},
    {"regularMarketTime": None}])
def test_a_header_that_is_not_a_price_is_not_kept_and_the_bars_are(web, meta):
    web.answers["T1"], heads = reply(**meta), {}
    frames = prices._download_with_retry(["T1"], WED, headers=heads)
    assert isinstance(frames["T1"], pd.DataFrame) and heads == {}


@pytest.mark.parametrize("body", [
    None, [], "text", {}, {"chart": None}, {"chart": {"result": None}}, {"chart": {"result": []}}, {"chart": {"result": [{}]}},
    reply(regularMarketTime=True), reply(regularMarketTime=10**20), reply(regularMarketTime="1"), reply(regularMarketPrice=[1])])
def test_a_reply_that_is_not_a_chart_disturbs_nothing(monkeypatch, body):
    """yfinance itself judges the reply; what cannot be read here is only not kept."""
    r = SimpleNamespace(status_code=200, json=lambda: body)
    monkeypatch.setattr("yfinance.multi.new_session", lambda: SimpleNamespace(get=lambda url: r))
    heads = {}
    s = reply_close.session(heads)
    assert s.get("https://query2.finance.yahoo.com/v8/finance/chart/T1") is r and heads == {}
    assert s.get(url="https://query1.finance.yahoo.com/v1/test/getcrumb") is r and heads == {}


def test_a_ticker_that_failed_has_no_header(web, clock):
    from yfinance.exceptions import YFRateLimitError
    web.answers |= {"T1": reply(), "T2": YFRateLimitError()}
    heads = {}
    frames = prices._download_with_retry(["T1", "T2"], WED, headers=heads)
    assert isinstance(frames["T2"], prices.TickerError) and set(heads) == {"T1"}


def test_a_header_from_a_reply_that_came_too_late_is_not_used(monkeypatch):
    import threading, time
    release, done = threading.Event(), threading.Event()

    def slow(tickers, start, headers=None):
        release.wait(30)
        headers["T1"] = Header(11.0, at(THU))
        done.set()
        return {}
    monkeypatch.setattr(prices, "_download", slow)
    heads = {}
    with pytest.raises(prices.OutOfTime):
        prices._download_until(["T1"], WED, time.time() + 0.2, heads)
    release.set()
    assert done.wait(10) and heads == {}
