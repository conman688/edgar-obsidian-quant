"""The close in the header of Yahoo's own chart reply, for a night its daily bars leave out.

Each chart reply carries, beside the bars, `meta.regularMarketPrice` and `meta.regularMarketTime`: the
last regular trade. Others report days whose bar is empty while the header has the close (yfinance issue
2925). yfinance drops the empty bar and yf.download does not return the header, so it is read here from
the replies the refresh receives anyway: no other source and not one request more.

Whether the header is right on our own thin nights is not known (2026-12-27), so this is off unless
EOQ_REPLY_CLOSE=1, and nothing is taken on trust. The night's headers are used only if they agree with the
bars Yahoo did send that night, and a company's only if its last regular trade is of that session, within
CLOSING of its close, and the price is a plausible next one. A header stuck earlier in the day cannot be told
from a stock that stopped trading then, so both are left out. So is a company for which any reply of the night
reported a split or dividend that is not stored with that amount, or one that cannot be read: a retry's answer set aside
takes its actions with it (Codex C2 to C4, #157).

It adds a close where a company has no row for the session. It never changes a row, never fills a past
session, and leaves price_status alone, so the next refresh asks for the same days and Yahoo's own bar
replaces the header's close (a day that answer leaves out goes, as any close does; a null bar keeps it). Rows carry source prices.HEADER_SOURCE.
"""
from __future__ import annotations

import math
import threading
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from typing import NamedTuple
from zoneinfo import ZoneInfo

import duckdb

from src.db.calendar import close_time
from src.ingestion.prices import HEADER_SOURCE, REFRESH_OVERLAP, SOURCE, USABLE, action, universe

CHART = "/v8/finance/chart/"
# Fixed before any thin night's headers were seen (2026-12-27). Two closes agree within a cent or 0.1%.
MIN_COMPARED = 20          # companies with both a bar and a header tonight; the thinnest night so far had 50 bars
MAX_OFF = 0.005            # of those, at most this share may disagree (one company is always allowed)
# Left out when tonight's close is more than this many times the previous one, or less than one over it:
# that catches a 2-for-1 split Yahoo has not reported yet.
MAX_MOVE = 1.5
# A closing price is dated at the close or up to this much later, and nothing is filled before then (Codex C1, #157).
# NYSE's and Nasdaq's closing auctions both run at the close (NBER conference paper f145281, section 2). How late their
# prints can come was in no source found, so this is a choice, fixed 2026-12-28; a later one is left out and counted.
CLOSING = timedelta(minutes=5)
UNREADABLE = action("unreadable", date.max, 0)      # a reply's splits and dividends could not be read: never stored, so it keeps the close out


class Header(NamedTuple):
    price: float
    traded: datetime        # the last regular trade, New York time


class Headers(dict):
    """{ticker: Header} of the night's replies, the newest one of each. `actions`: every split and dividend that any of
    them reported, by ticker (prices.action), whether or not that answer was stored."""

    def __init__(self):
        super().__init__()
        self.actions: dict[str, set[tuple]] = {}
        self.lock = threading.Lock()        # the replies of a batch come in threads, and one given up may still be reporting

    def report(self, ticker: str, actions: set[tuple]) -> None:
        with self.lock:
            self.actions[ticker] = self.actions.get(ticker, set()) | actions

    def note(self, other: Headers) -> None:
        """Adds the actions of `other` so far, not its headers."""
        with other.lock:
            actions = dict(other.actions)
        for ticker, found in actions.items():
            self.report(ticker, found)


class NotUsed(RuntimeError):
    """Tonight's headers are not used."""


def _day(stamp: int) -> datetime:
    return datetime.fromtimestamp(stamp, ZoneInfo("America/New_York"))


def _actions(result: dict) -> set[tuple]:
    """The splits and dividends of a chart reply. Read here too, not only from the frames: yfinance gives no frame, and so
    no split, when every close of the reply is empty. Two of one day are one, as in the frames. Dividends come
    adjusted for the later splits of the same reply, and are turned back to dollars as paid, as prices.to_raw does."""
    def by_day(kind: str, value) -> dict[date, list[float]]:
        out: dict[date, list[float]] = {}
        for e in (events.get(kind) or {}).values():
            x = float(value(e))
            if not (math.isfinite(x) and x > 0):
                raise ValueError(f"not a {kind} amount")
            out.setdefault(_day(e["date"]).date(), []).append(x)
        return out
    try:
        events = result.get("events") or {}
        splits = {d: math.prod(x) for d, x in by_day("splits", lambda e: e["numerator"] / e["denominator"]).items()}
        return {action("split", d, r) for d, r in splits.items()} \
            | {action("dividend", d, sum(x) * math.prod(r for ex, r in splits.items() if ex > d))
               for d, x in by_day("dividends", lambda e: e["amount"]).items()}
    except (LookupError, ValueError, TypeError, AttributeError, OverflowError, OSError, ZeroDivisionError):
        return {UNREADABLE}


def _answers(body: dict) -> bool:
    """Whether a reply with status 200 is an answer: Yahoo says so with an error of null (Codex C5, #157). yfinance
    takes a `status_code` in the body for a failure too."""
    return "status_code" not in body and body["chart"]["error"] is None


def _header(ticker: str, result: dict) -> Header | None:
    """The header of a chart reply, or None if it is not a dollar price of that ticker at a time already past."""
    meta = result["meta"]
    price, traded = meta["regularMarketPrice"], meta["regularMarketTime"]
    if (meta["symbol"] != ticker or meta["currency"] != "USD" or type(price) not in (int, float)
            or type(traded) is not int or not math.isfinite(price) or price <= 0
            or traded > datetime.now(timezone.utc).timestamp()):
        return None
    return Header(float(price), _day(traded))


def session(headers: Headers):
    """The session yfinance would make itself, which also keeps the header and the actions of each chart
    reply in `headers`. A reply that reports a failure gives its actions only: they can keep a close out, never
    bring one in. Reading a reply never disturbs the download it came with."""
    from yfinance.multi import new_session
    s = new_session()
    get = s.get

    def keeping(*args, **kwargs):
        r = get(*args, **kwargs)
        try:
            ticker = (args[0] if args else kwargs["url"]).split(CHART)[1]
            if r.status_code == 200:
                body = r.json()
                result = body["chart"]["result"][0]
                headers.report(ticker, _actions(result))
                if _answers(body) and (h := _header(ticker, result)):
                    headers[ticker] = h
        except (LookupError, ValueError, TypeError, AttributeError, OverflowError, OSError, ZeroDivisionError):
            pass                    # not a chart, or no usable header: the company counts as without one
        return r
    s.get = keeping
    return s


def _agree(a: float, b: float) -> bool:
    return abs(a - b) <= max(0.01, 0.001 * a) + 1e-9


def plan(con: duckdb.DuckDBPyConnection, day: date, missing: list[str],
         headers: Headers, now: datetime) -> tuple[list[tuple[int, str, date, float]], str]:
    """The closes to add for `missing` (tickers from ops.closes) for the session `day`, and what to log.
    `now`: timezone-aware."""
    close = close_time(day)
    if now < close + CLOSING:
        raise NotUsed("the session has not closed yet, or only just")
    proves = lambda h: h is not None and close <= h.traded <= close + CLOSING
    names = {cik: t for cik, t, _ in universe(con)}
    bars = [(c, headers[t].price) for cik, t, c in con.execute(
                f"SELECT cik, ticker, close_raw FROM prices WHERE price_date = ? AND source = ? AND {USABLE}", [day, SOURCE]).fetchall()
            if names.get(cik) == t and proves(headers.get(t))]
    off = sum(not _agree(bar, head) for bar, head in bars)
    if len(bars) < MIN_COMPARED:
        raise NotUsed(f"only {len(bars):,} companies with both a bar and a header to compare")
    said = f"{off:,} of {len(bars):,} differ from the bar Yahoo sent"
    if off > max(1, MAX_OFF * len(bars)):
        raise NotUsed(said)
    before = {(cik, t): c for cik, t, c in con.execute(
        f"SELECT cik, ticker, arg_max(close_raw, price_date) FROM prices WHERE price_date < $day AND price_date >= $day - $days::INTEGER "
        f"AND {USABLE} GROUP BY cik, ticker", {"day": day, "days": REFRESH_OVERLAP.days}).fetchall()}
    split = {c for (c,) in con.execute("SELECT cik FROM splits WHERE ex_date = ?", [day]).fetchall()}
    since = day - 2 * REFRESH_OVERLAP            # as far back as prices.stored
    known: dict[int, set[tuple]] = {}
    for cik, kind, d, amount in con.execute("SELECT cik, 'split', ex_date, ratio FROM splits WHERE ex_date >= $since UNION ALL "
                                           "SELECT cik, 'dividend', ex_date, amount_raw FROM dividends WHERE ex_date >= $since", {"since": since}).fetchall():
        known.setdefault(cik, set()).add(action(kind, d, amount))
    stored = {c for (c,) in con.execute("SELECT cik FROM prices WHERE price_date = ?", [day]).fetchall()}

    def refuse(cik: int, t: str) -> str | None:
        h, last = headers.get(t), before.get((cik, t))
        if h is None:
            return "no header"
        if h.traded.date() != day:
            return "no trade that day" if h.traded.date() < day else "of a later day"
        if not proves(h):
            return "last trade before the close" if h.traded < close else "last trade too long after the close"
        if cik in stored:
            return "a row that is not a close"
        if cik in split:
            return "split that day"
        if {a for a in headers.actions.get(t, ()) if a[1] >= since} - known.get(cik, set()):
            return "a split or dividend that is not stored"
        if last is None:
            return "no recent close to compare"
        return None if 1 / MAX_MOVE <= h.price / last <= MAX_MOVE else "too far from the previous close"

    wanted = set(missing)
    asked = [(cik, t, refuse(cik, t)) for cik, t in names.items() if t in wanted]
    rows = [(cik, t, day, headers[t].price) for cik, t, why in asked if why is None]
    left = Counter(why for *_, why in asked if why)
    return rows, "; ".join([said] + [f"left out: {', '.join(f'{n:,} {why}' for why, n in left.most_common())}"] * bool(left))


def fill(con: duckdb.DuckDBPyConnection, day: date, missing: list[str], headers: Headers, now: datetime) -> str:
    """Store what `plan` found, all or nothing; returns the line for the log."""
    rows, said = plan(con, day, missing, headers, now)
    if rows:
        con.begin()
        try:
            con.executemany("INSERT INTO prices (cik, ticker, price_date, close_raw, volume_raw, source) "
                            "VALUES (?, ?, ?, ?, NULL, ?)", [(*r, HEADER_SOURCE) for r in rows])
            con.commit()
        except BaseException:
            con.rollback()
            raise
    return f"{len(rows):,} of {len(missing):,} missing closes added from the header of Yahoo's reply ({said})"
