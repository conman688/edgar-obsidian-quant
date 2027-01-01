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
from src.ingestion.reply_close import Header, Headers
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
    def __init__(self, sent=SENT, day=THU, prev=WED, **heads):
        self.sent, self.day, self.prev, self.heads, self.collected = sent, day, prev, heads, []

    def __call__(self, tickers, start, until=None, headers=None):
        self.collected.append(headers is not None)
        for t in tickers if headers is not None else ():
            if h := self.heads.get(t, Header(11.0, at(self.day))):
                headers[t] = h
        return {t: yahoo([(self.prev.isoformat(), 10.0, 100.0, 0.0, 0.0)]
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
    (Header(11.0, at(THU, 16, 5, 1)), "last trade too long after the close"),
    (Header(11.0, at(THU, 20, 0, 0)), "last trade too long after the close"),
    (Header(15.1, at(THU)), "too far from the previous close"),     # over 1.5 times 10
    (Header(6.6, at(THU)), "too far from the previous close"),      # under 10 / 1.5
])
def test_a_header_that_does_not_prove_the_close_is_left_out_and_counted(night, on, capsys, head, why):
    con = seeded(100, 0)
    r, _ = night(con, Provider(T50=head))
    assert set(filled(con)) == set(T[30:]) - {"T50"}
    assert f"1 {why}" in capsys.readouterr().out


def test_the_closing_window_ends_five_minutes_after_the_close(night, on):
    con = seeded(100, 0)
    night(con, Provider(T50=Header(11.0, at(THU, 16, 5, 0)), T51=Header(11.0, at(THU, 16, 0, 0))))
    assert {"T50", "T51"} <= set(filled(con))


def test_headers_from_after_the_closing_window_vouch_for_nothing(night, on, capsys):
    """Codex C1: the companies compared are held to the same times as those filled."""
    con = seeded(100, 0)
    night(con, Provider(**{t: Header(11.0, at(THU, 20)) for t in SENT}))
    assert filled(con) == {} and "headers not used: only 0 companies" in capsys.readouterr().out


@pytest.mark.parametrize("now", [at(THU, 8), at(THU, 15, 59, 59)])
def test_a_run_before_the_close_fills_nothing(night, on, clock, capsys, now):
    """Codex C1: at 06:00 Mountain the retries were skipped and 70 closes dated ten hours ahead were stored."""
    con = seeded(100, 0)
    clock.now = now.timestamp()
    r, _ = night(con, Provider())
    assert filled(con) == {} and "70 missing" in gap(r)[0] and "the session has not closed yet" in capsys.readouterr().out


@pytest.mark.parametrize("trade, n", [(at(date(2026, 12, 24), 13), 70), (at(date(2026, 12, 24), 12, 59, 59), 0),
                                      (at(date(2026, 12, 24), 13, 5, 1), 0), (at(date(2026, 12, 24), 16), 0)])
def test_a_half_day_closes_at_13_00(night, on, clock, trade, n):
    day, prev = date(2026, 12, 24), date(2026, 12, 23)
    con = seeded(100, 0, session=day, before=prev)
    clock.now = at(day, 23).timestamp()
    night(con, Provider(day=day, prev=prev, **{t: Header(11.0, trade) for t in T[30:]} | {t: Header(11.0, at(day, 13)) for t in SENT}), today=day)
    assert len(filled(con, day)) == n


@pytest.mark.parametrize("now, n", [((13, 4, 59), 0), ((13, 5, 0), 70)])
def test_nothing_is_filled_before_the_closing_window_ends(night, on, clock, now, n):
    """On a half day, when the retries do not wait until then: they go by 16:00."""
    day, prev = date(2026, 12, 24), date(2026, 12, 23)
    con = seeded(100, 0, session=day, before=prev)
    clock.now = at(day, *now).timestamp()
    night(con, Provider(day=day, prev=prev, **{t: Header(11.0, at(day, 13)) for t in T}), today=day)
    assert len(filled(con, day)) == n


NAN = float("nan")


def reporting(p, *answers, ticker="T50"):
    """Provider p, but its answers for `ticker` are these, one per ask, the last repeated (None: p's own)."""
    left = list(answers)

    def provider(tickers, start, until=None, headers=None):
        frames = p(tickers, start, until, headers)
        if ticker in tickers and (rows := left.pop(0) if len(left) > 1 else left[0]):
            frames[ticker] = yahoo(rows)
        return frames
    return provider


SPLIT = [(WED.isoformat(), 7.5, 100.0, 0.0, 0.0), (THU.isoformat(), NAN, 0.0, 0.0, 4 / 3)]


@pytest.mark.parametrize("answers", [
    (None, SPLIT),                                                                                  # Codex C2
    (None, SPLIT, None),                                                                            # a later answer is silent about it
    (None, [(WED.isoformat(), 7.5, 100.0, 0.0, 4 / 3)]),                                            # dated the session before
    (None, [(WED.isoformat(), 9.9, 100.0, 0.0, 0.0), (THU.isoformat(), NAN, 0.0, 0.1, 0.0)]),       # a dividend
    ([(WED.isoformat(), NAN, 0.0, 0.0, 0.0), (THU.isoformat(), NAN, 0.0, 0.0, 4 / 3)], None),       # the first refresh, no close in it
], ids=["split", "split, then silent", "split on Wednesday", "dividend", "first refresh"])
def test_a_split_or_dividend_in_an_answer_that_was_not_stored_leaves_the_gap(night, on, capsys, answers):
    """Codex C2: the answer was set aside and its split with it, and the header's $7.50 was stored beside a $10 close."""
    con = seeded(100, 0)
    r, _ = night(con, reporting(Provider(T50=Header(7.5, at(THU))), *answers))
    assert set(filled(con)) == set(T[30:]) - {"T50"} and "1 missing" in ops.render_health(r)
    assert con.execute("SELECT count(*) FROM splits").fetchall() == con.execute("SELECT count(*) FROM dividends").fetchall() == [(0,)]
    assert "1 a split or dividend that is not stored" in capsys.readouterr().out


def test_a_split_with_another_ratio_than_the_stored_one_leaves_the_gap(night, on):
    con = seeded(100, 0)
    first = [(WED.isoformat(), 10.0, 100.0, 0.0, 2.0)]
    night(con, reporting(Provider(), first, [(WED.isoformat(), 10.0, 100.0, 0.0, 3.0)]))
    assert con.execute("SELECT ratio FROM splits").fetchall() == [(2.0,)] and "T50" not in filled(con)


def test_a_dividend_that_was_stored_does_not_keep_the_close_out(night, on):
    con = seeded(100, 0)
    night(con, reporting(Provider(), [(WED.isoformat(), 10.0, 100.0, 0.0, 0.0), (THU.isoformat(), NAN, 0.0, 0.1, 0.0)]))
    assert con.execute("SELECT count(*) FROM dividends").fetchall() == [(1,)] and filled(con)["T50"] == 11.0


TUE = date(2026, 12, 15)


@pytest.mark.parametrize("later", [0.9, 0.05], ids=["raised", "halved"])
def test_a_dividend_with_another_amount_than_the_stored_one_leaves_the_gap(night, on, capsys, later):
    """Codex C4: $0.90 in an answer set aside passed for the $0.10 that is stored, because only the date was compared."""
    con = seeded(100, 0)
    says = lambda amount: [(WED.isoformat(), 10.0, 100.0, 0.0, 0.0), (THU.isoformat(), NAN, 0.0, amount, 0.0)]
    night(con, reporting(Provider(), says(0.1), says(later), says(0.1)))
    assert con.execute("SELECT amount_raw FROM dividends").fetchall() == [(0.1,)] and set(filled(con)) == set(T[30:]) - {"T50"}
    assert "1 a split or dividend that is not stored" in capsys.readouterr().out


def test_dividends_are_compared_as_paid_not_as_adjusted_for_a_later_split(night, on):
    """Yahoo gives half of Tuesday's $0.10 once Wednesday's 2-for-1 is in; $0.10 is what is stored."""
    con = seeded(100, 0)
    night(con, reporting(Provider(), [(TUE.isoformat(), 9.0, 100.0, 0.05, 0.0), (WED.isoformat(), 10.0, 100.0, 0.0, 2.0)]))
    assert con.execute("SELECT amount_raw FROM dividends").fetchall() == [(0.1,)] and filled(con)["T50"] == 11.0


def expiring(monkeypatch, clock, retry):
    """prices._download for a thin night whose first retry runs into the deadline: `retry(headers)` is what came before it."""
    p, asks = Provider(T50=Header(7.5, at(THU))), []

    def download(tickers, start, headers=None):
        asks.append(tickers)
        if len(asks) <= 2:                                          # two batches: the first refresh
            return p(tickers, start, headers=headers)
        retry(headers)
        clock.now = at(THU, 23).timestamp() + 2 * 3600 + 1          # 23:00 Mountain has passed
        return {}
    monkeypatch.setattr(prices, "_download", download)
    return asks


def test_a_split_that_came_before_the_deadline_counts_although_its_batch_ran_out_of_time(night, on, clock, monkeypatch, capsys):
    """Codex C3: another ticker kept the batch open, the split was lost with it, and $7.50 was stored beside a $10 close."""
    def retry(headers):
        headers.report("T50", {prices.action("split", THU, 4 / 3)})
        headers["T51"] = Header(12.0, at(THU))
    asks = expiring(monkeypatch, clock, retry)
    con = seeded(100, 0)
    night(con, None)
    out = capsys.readouterr().out
    assert len(asks) == 3 and set(filled(con)) == set(T[30:]) - {"T50"} and "1 a split or dividend that is not stored" in out
    assert filled(con)["T51"] == 11.0                               # its header is not taken: it may have come too late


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
            if callable(body):
                body = body()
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
    heads = Headers()
    frames = prices._download_with_retry(["T1", "T2"], WED, headers=heads)
    assert [d.date() for d in frames["T1"]["Close"].dropna().index] == [WED]        # the library shows no THU close
    assert heads == {"T1": Header(11.0, at(THU)), "T2": Header(7.5, at(THU))}
    assert len(web.asked) == 2                                      # not one request more
    plain = prices._download_with_retry(["T1", "T2"], WED)
    pd.testing.assert_frame_equal(plain["T1"], frames["T1"])        # collecting does not change the bars


@pytest.mark.parametrize("meta", [
    {"symbol": "OTHER"}, {"currency": "CAD"}, {"regularMarketPrice": None}, {"regularMarketPrice": 0}, {"regularMarketPrice": -1},
    {"regularMarketPrice": True}, {"regularMarketPrice": "11"}, {"regularMarketPrice": float("nan")},
    {"regularMarketTime": None}, {"regularMarketTime": 4_102_444_800}])        # the last: a trade in 2100
def test_a_header_that_is_not_a_price_is_not_kept_and_the_bars_are(web, meta):
    web.answers["T1"], heads = reply(**meta), Headers()
    frames = prices._download_with_retry(["T1"], WED, headers=heads)
    assert isinstance(frames["T1"], pd.DataFrame) and heads == {}


@pytest.mark.parametrize("body", [
    None, [], "text", {}, {"chart": None}, {"chart": {"result": None}}, {"chart": {"result": []}}, {"chart": {"result": [{}]}},
    reply(regularMarketTime=True), reply(regularMarketTime=10**20), reply(regularMarketTime="1"), reply(regularMarketPrice=[1])])
def test_a_reply_that_is_not_a_chart_disturbs_nothing(monkeypatch, body):
    """yfinance itself judges the reply; what cannot be read here is only not kept."""
    r = SimpleNamespace(status_code=200, json=lambda: body)
    monkeypatch.setattr("yfinance.multi.new_session", lambda: SimpleNamespace(get=lambda url: r))
    heads = Headers()
    s = reply_close.session(heads)
    assert s.get("https://query2.finance.yahoo.com/v8/finance/chart/T1") is r and heads == {}
    assert s.get(url="https://query1.finance.yahoo.com/v1/test/getcrumb") is r and heads == {}


EVENTS = {"splits": {"1": {"date": int(at(THU, 9, 30, 0).timestamp()), "numerator": 4, "denominator": 3, "splitRatio": "4:3"}},
          "dividends": {"1": {"date": int(at(WED, 9, 30, 0).timestamp()), "amount": 0.1}}}


def with_events(events, *a, **k):
    r = reply(*a, **k)
    r["chart"]["result"][0]["events"] = events
    return r


@pytest.mark.parametrize("until", [None, 60])
def test_the_splits_and_dividends_of_a_reply_are_kept_even_when_yfinance_gives_no_frame(web, until):
    """Codex C2: with no close at all in the reply its split is in no frame."""
    import time
    some, none = reply(), reply("T2")
    for r in (some, none):
        r["chart"]["result"][0]["events"] = EVENTS
    none["chart"]["result"][0]["indicators"]["quote"][0]["close"] = [None, None]
    web.answers |= {"T1": some, "T2": none, "T3": reply("T3")}
    heads = Headers()
    frames = prices._download_with_retry(["T1", "T2", "T3"], WED, until=until and time.time() + until, headers=heads)
    both = {("split", THU, 1.333333), ("dividend", WED, 0.133333)}      # as paid: before the split
    assert "T2" not in frames and set(heads) == {"T1", "T2", "T3"}
    assert heads.actions == {"T1": both, "T2": both, "T3": set()} and prices.reported(frames["T1"]) == both


def test_actions_add_up_over_the_replies_of_a_night():
    night, later = Headers(), Headers()
    night.report("T1", {("split", THU, 2.0)})
    later.report("T1", {("dividend", THU, 0.1)})
    later["T1"] = Header(11.0, at(THU))
    night.note(later)
    assert night == {} and night.actions == {"T1": {("split", THU, 2.0), ("dividend", THU, 0.1)}}


def test_a_ticker_that_failed_has_no_header(web, clock):
    from yfinance.exceptions import YFRateLimitError
    web.answers |= {"T1": reply(), "T2": YFRateLimitError()}
    heads = Headers()
    frames = prices._download_with_retry(["T1", "T2"], WED, headers=heads)
    assert isinstance(frames["T2"], prices.TickerError) and set(heads) == {"T1"}


BAD = {"code": "Bad Request", "description": "Data doesn't exist for startDate"}


EMPTY = {       # an error of null, and no bars: yfinance calls the first "possibly delisted; no price data found"
    "empty quote": lambda r: r["indicators"].update(quote=[{}]), "null quote": lambda r: r["indicators"].update(quote=[None]),
    "no quote": lambda r: r["indicators"].update(quote=[]), "no indicators": lambda r: r.pop("indicators"),
    "no closes": lambda r: r["indicators"]["quote"][0].pop("close"), "no days": lambda r: r.pop("timestamp")}


def failed(how, symbol="T50", events=None, **meta):
    """A chart reply with a price in its header that is no answer: Yahoo or yfinance says it failed."""
    r = with_events(events or {}, symbol, **meta)
    if how == "status_code":
        return {**r, "status_code": 500}
    if how == "broken bars":
        r["chart"]["result"][0]["indicators"]["quote"][0]["close"] = [10.0]     # two days, one close
    elif how == "no error field":
        del r["chart"]["error"]
    elif how in EMPTY:
        EMPTY[how](r["chart"]["result"][0])
    else:
        r["chart"]["error"] = {"error": BAD, "delisted": {"code": "Not Found", "description": "No data found, symbol may be delisted"}, "empty error": {}}[how]
    return r


@pytest.mark.parametrize("how", ["error", "delisted", "empty error", "no error field", "status_code", "broken bars", *EMPTY])
def test_a_reply_that_failed_proves_no_close_and_replaces_none(web, clock, how):
    """Codex C5, over the real yfinance: status 200 and a price in the header, but the reply says that it failed."""
    web.answers |= {"T1": reply(regularMarketPrice=12.0), "T50": failed(how, regularMarketPrice=13.0)}
    heads, earlier = Headers(), Headers()
    earlier["T50"] = Header(11.0, at(THU))
    for h in (heads, earlier):
        prices._download_with_retry(["T1", "T50"], WED, headers=h)
    assert heads == {"T1": Header(12.0, at(THU))}
    assert earlier == {"T1": Header(12.0, at(THU)), "T50": Header(11.0, at(THU))}


@pytest.mark.parametrize("answer, gets", [
    (failed("error", regularMarketPrice=13.0), None), (reply("T50", regularMarketPrice=13.0), 13.0),
    (failed("error", events={"splits": {"1": {"date": int(at(THU, 9, 30, 0).timestamp()), "numerator": 4, "denominator": 3}}}), "vetoed")])
def test_only_a_good_reply_fills_the_gap_and_a_failed_one_can_still_keep_it_open(web, clock, answer, gets):
    """The same through the fill, with 30 companies whose bar agrees. An action in a failed reply keeps out even the close an
    earlier good reply proved; the failure alone does not."""
    con, heads = seeded(100, 0), Headers()
    con.executemany("INSERT INTO prices VALUES (?, ?, ?, 11, NULL, 'yahoo')", [(i, f"T{i}", THU) for i in range(1, 31)])
    heads.update({t: Header(11.0, at(THU)) for t in T if t != "T50" or gets == "vetoed"})
    web.answers["T50"] = answer
    prices._download_with_retry(["T50"], WED, headers=heads)
    reply_close.fill(con, THU, T[30:], heads, at(THU, 21))
    assert filled(con).get("T50") == (None if gets == "vetoed" else gets) and len(filled(con)) == 69 + (gets == 13.0)


@pytest.mark.parametrize("why", ["possibly delisted; no price data found", "ValueError('x')", "two\nlines", "\nlines"])
def test_whatever_yfinance_calls_the_refusal_the_header_goes(monkeypatch, why):
    import logging

    def download(tickers, session, **k):
        logging.getLogger("yfinance").error(f"['T1', 'T3']: {why}")
    monkeypatch.setattr("yfinance.download", download)
    monkeypatch.setattr(reply_close, "session", lambda heads: heads.update({t: Header(13.0, at(THU)) for t in ("T1", "T2", "T3")}))
    heads = Headers()
    prices._download(["T1", "T2", "T3"], WED, heads)
    assert set(heads) == {"T2"}


@pytest.mark.parametrize("before, gets", [(None, None), (11.0, 11.0)])
def test_a_reply_without_a_quote_fills_nothing_and_leaves_an_earlier_close(web, clock, before, gets):
    """Codex C6: yfinance reports it as no data, which is no TickerError, and its $13 was stored."""
    con, heads = seeded(100, 0), Headers()
    con.executemany("INSERT INTO prices VALUES (?, ?, ?, 11, NULL, 'yahoo')", [(i, f"T{i}", THU) for i in range(1, 31)])
    heads.update({t: Header(11.0, at(THU)) for t in T if t != "T50" or before})
    web.answers["T50"] = failed("empty quote", regularMarketPrice=13.0)
    assert prices._download_with_retry(["T50"], WED, headers=heads) == {} and len(web.asked) == 1      # no data, as before: not asked again
    reply_close.fill(con, THU, T[30:], heads, at(THU, 21))
    assert filled(con).get("T50") == gets and len(filled(con)) == 69 + (gets is not None)


def test_a_header_from_a_reply_that_came_too_late_is_not_used(monkeypatch):
    import threading, time
    release, done = threading.Event(), threading.Event()

    def slow(tickers, start, headers=None):
        release.wait(30)
        headers["T1"] = Header(11.0, at(THU))
        done.set()
        return {}
    monkeypatch.setattr(prices, "_download", slow)
    heads = Headers()
    with pytest.raises(prices.OutOfTime):
        prices._download_until(["T1"], WED, time.time() + 0.2, heads)
    release.set()
    assert done.wait(10) and heads == {}


def test_a_deadline_keeps_the_actions_that_came_but_no_header_and_waits_for_nobody(web):
    """Codex C3, over the real yfinance: T1 answers at once, T2 only when the test is over."""
    import threading, time
    release = threading.Event()
    web.answers |= {"T1": with_events(EVENTS, regularMarketPrice=7.5), "T2": lambda: release.wait(30) and reply("T2")}
    heads, began = Headers(), time.time()
    heads["T1"] = Header(11.0, at(THU))
    try:
        with pytest.raises(prices.OutOfTime):
            prices._download_until(["T1", "T2"], WED, began + 1.5, heads)
        assert time.time() - began < 4
        assert heads == {"T1": Header(11.0, at(THU))} and heads.actions["T1"] == {("split", THU, 1.333333), ("dividend", WED, 0.133333)}
    finally:
        release.set()


@pytest.mark.parametrize("until", [None, 60])
def test_a_batch_that_fails_as_a_whole_keeps_the_actions_that_came(monkeypatch, until):
    import time

    def fails(tickers, start, headers=None):
        headers["T1"] = Header(7.5, at(THU))
        headers.report("T1", {prices.action("split", THU, 4 / 3)})
        raise RuntimeError("rate limited")
    monkeypatch.setattr(prices, "_download", fails)
    heads = Headers()
    with pytest.raises(RuntimeError):
        prices._download_until(["T1"], WED, until and time.time() + until, heads)
    assert heads == {} and heads.actions == {"T1": {("split", THU, 1.333333)}}


def test_two_dividends_of_one_day_are_one_as_in_the_frame(web):
    stamp = int(at(WED, 9, 30, 0).timestamp())
    web.answers["T1"], heads = with_events({"dividends": {"1": {"date": stamp, "amount": 0.1}, "2": {"date": stamp + 1, "amount": 0.5}}}), Headers()
    frames = prices._download_with_retry(["T1"], WED, headers=heads)
    assert heads.actions["T1"] == {("dividend", WED, 0.6)} == prices.reported(frames["T1"])


def test_a_dividend_on_the_day_of_a_split_is_the_same_in_the_reply_and_the_frame(web):
    day = {"date": int(at(WED, 9, 30, 0).timestamp())}
    web.answers["T1"], heads = with_events({"splits": {"1": {**day, "numerator": 2, "denominator": 1}}, "dividends": {"1": {**day, "amount": 0.1}}}), Headers()
    frames = prices._download_with_retry(["T1"], WED, headers=heads)
    assert heads.actions["T1"] == {("split", WED, 2.0), ("dividend", WED, 0.1)} == prices.reported(frames["T1"])


@pytest.mark.parametrize("events", [{"splits": {"1": {"date": 1, "numerator": 4, "denominator": 0}}}, {"splits": {"1": {"date": 1}}}, {"dividends": {"1": {"date": 1}}},
                                    {"dividends": {"1": {"date": 1, "amount": None}}}, {"dividends": {"1": {"date": 1, "amount": NAN}}}, {"splits": [1]}, "text"])
def test_an_action_that_cannot_be_read_keeps_the_close_out(monkeypatch, events):
    """The header of an earlier reply must not be used as if this one had said nothing."""
    r = SimpleNamespace(status_code=200, json=lambda: with_events(events, "T50"))
    monkeypatch.setattr("yfinance.multi.new_session", lambda: SimpleNamespace(get=lambda url: r))
    con, heads = seeded(100, 0), Headers()
    con.executemany("INSERT INTO prices VALUES (?, ?, ?, 11, NULL, 'yahoo')", [(i, f"T{i}", THU) for i in range(1, 31)])
    heads.update({t: Header(11.0, at(THU)) for t in T})
    reply_close.session(heads).get("https://query2.finance.yahoo.com/v8/finance/chart/T50")
    said = reply_close.fill(con, THU, T[30:], heads, at(THU, 21))
    assert set(filled(con)) == set(T[30:]) - {"T50"} and "1 a split or dividend that is not stored" in said
