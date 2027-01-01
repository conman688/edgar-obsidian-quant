"""NYSE full-day holidays, by rule (shortlist fix 5): the expected trading session for a date. Also
the days EDGAR is closed (edgar_holidays), for index coverage.

Rules as NYSE publishes them: New Year's Day, Martin Luther King Jr. Day (from 1998), Washington's
Birthday, Good Friday, Memorial Day, Juneteenth (from 2022), Independence Day, Labor Day,
Thanksgiving, Christmas. A Saturday holiday is observed the Friday before, except New Year's Day
(NYSE stays open on Dec 31); a Sunday holiday the Monday after. One-off closures (2001-09-11..14,
2012-10-29..30, state funerals) are listed by hand.
"""
from __future__ import annotations

from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

ONE_OFF = [date(2001, 9, 11), date(2001, 9, 12), date(2001, 9, 13), date(2001, 9, 14),
           date(2004, 6, 11), date(2007, 1, 2), date(2012, 10, 29), date(2012, 10, 30),
           date(2018, 12, 5), date(2025, 1, 9)]


def _easter(y: int) -> date:
    """Gregorian Easter Sunday (anonymous Gregorian algorithm)."""
    a, b, c = y % 19, y // 100, y % 100
    d, e = b // 4, b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = c // 4, c % 4
    l_ = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l_) // 451
    month = (h + l_ - 7 * m + 114) // 31
    day = (h + l_ - 7 * m + 114) % 31 + 1
    return date(y, month, day)


def _nth_weekday(y: int, month: int, weekday: int, n: int) -> date:
    d = date(y, month, 1)
    d += timedelta(days=(weekday - d.weekday()) % 7)
    return d + timedelta(weeks=n - 1)


def _last_weekday(y: int, month: int, weekday: int) -> date:
    d = date(y + (month == 12), month % 12 + 1, 1) - timedelta(days=1)
    return d - timedelta(days=(d.weekday() - weekday) % 7)


def _observed(d: date, new_year: bool = False) -> date | None:
    if d.weekday() == 5:
        return None if new_year else d - timedelta(days=1)
    if d.weekday() == 6:
        return d + timedelta(days=1)
    return d


def nyse_holidays(year: int) -> list[date]:
    days = [_observed(date(year, 1, 1), new_year=True),
            _nth_weekday(year, 1, 0, 3) if year >= 1998 else None,
            _nth_weekday(year, 2, 0, 3),
            _easter(year) - timedelta(days=2),
            _last_weekday(year, 5, 0),
            _observed(date(year, 6, 19)) if year >= 2022 else None,
            _observed(date(year, 7, 4)),
            _nth_weekday(year, 9, 0, 1),
            _nth_weekday(year, 11, 3, 4),
            _observed(date(year, 12, 25))]
    return sorted({d for d in days if d} | {d for d in ONE_OFF if d.year == year})


def last_session(d: date) -> date:
    """The market session a date's closes come from: the latest weekday on or before d that is not
    an NYSE holiday (the screen's feed_expected, in Python)."""
    while d.weekday() > 4 or d in nyse_holidays(d.year):
        d -= timedelta(days=1)
    return d


def close_time(session: date) -> datetime:
    """The session's scheduled close in New York: 16:00, or 13:00 on NYSE's half days (the day after
    Thanksgiving, and December 24 and July 3 when they are sessions)."""
    half = (session == _nth_weekday(session.year, 11, 3, 4) + timedelta(days=1)
            or (session.month, session.day) in ((7, 3), (12, 24)))
    return datetime.combine(session, time(13 if half else 16), ZoneInfo("America/New_York"))


def session_over(session: date, now: datetime) -> bool:
    """Whether the session's 16:00 New York close has passed at `now` (timezone-aware)."""
    return now >= datetime.combine(session, time(16), ZoneInfo("America/New_York"))


def holidays(first: int = 1990, last: int = 2045) -> list[date]:
    return [d for y in range(first, last + 1) for d in nyse_holidays(y)]


def _federal(d: date) -> date:
    """5 U.S.C. 6103(b): a Saturday holiday is observed the Friday before (New Year's Day too), a
    Sunday holiday the Monday after."""
    return d - timedelta(days=1) if d.weekday() == 5 else d + timedelta(days=1) if d.weekday() == 6 else d


def edgar_holidays(year: int) -> list[date]:
    """Weekdays EDGAR accepts no filings: the federal holidays (5 U.S.C. 6103(a)), observed. Unlike
    the NYSE, EDGAR is open on Good Friday and closed on Columbus Day and Veterans Day (shortlist
    fix 5, Codex C1). One-off federal closures are left out on purpose: a closed day counted as open
    can only leave a coverage window unknown, never certify a day nobody read."""
    days = [_federal(date(year, 1, 1)), _federal(date(year + 1, 1, 1)),
            _nth_weekday(year, 1, 0, 3) if year >= 1986 else None,
            _nth_weekday(year, 2, 0, 3),
            _last_weekday(year, 5, 0),
            _federal(date(year, 6, 19)) if year >= 2021 else None,
            _federal(date(year, 7, 4)),
            _nth_weekday(year, 9, 0, 1),
            _nth_weekday(year, 10, 0, 2),
            _federal(date(year, 11, 11)),
            _nth_weekday(year, 11, 3, 4),
            _federal(date(year, 12, 25))]
    return sorted({d for d in days if d and d.year == year})


def edgar_closed(first: int = 1990, last: int = 2045) -> list[date]:
    return [d for y in range(first, last + 1) for d in edgar_holidays(y)]
