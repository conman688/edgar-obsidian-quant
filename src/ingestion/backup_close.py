"""A backup for the closes Yahoo leaves out on a thin night: EODHD's free plan, one company at a time.

Source (docs read and one demo reply seen 2026-12-28): GET /api/eod/{SYMBOL}.US returns a company's daily bars.
`close` is the price as traded, `adjusted_close` is adjusted for splits and dividends. NYSE and Nasdaq are
updated within 15 minutes of the close. A free key allows 20 calls a day, so THIS CANNOT REPAIR A REALLY THIN
NIGHT: CONTROLS calls check EODHD against closes Yahoo did send that night and at most 15 closes are filled,
while such nights lacked about 2,400 to 4,100 and the month-end record allows 41.

EODHD says its prices "may not be accurate and may differ from the actual market price", so nothing is taken on
trust. A night is filled only if all CONTROLS agree with Yahoo on both sessions, and a company only if its own
previous close agrees, it traded, no split or dividend takes effect, and its close is a plausible next one.

It adds a close where a company has no row for the session. It never changes a row, never fills a past
session, and leaves price_status alone, so the next normal refresh asks Yahoo for the same days and
Yahoo's own close replaces the backup's. Rows carry source prices.BACKUP_SOURCE.
"""
from __future__ import annotations

import fcntl
import http.client
import json
import math
import os
import random
import re
import ssl
import threading
import time
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from typing import Callable, NamedTuple
from urllib.parse import urlencode

import duckdb
import requests

from src import config
from src.db.calendar import last_session
from src.ingestion.prices import BACKUP_SOURCE, SOURCE, universe

HOST = "eodhd.com"
USER_AGENT = "edgar-obsidian-quant research script"        # generic: never the SEC User-Agent
MAX_BYTES = 100_000                                        # an answer is about 300 bytes

# Every request takes one from this count first, whatever comes of it (EODHD bills a 404 too). The file is shared by
# every job on this data folder. A day is EODHD's, from midnight GMT: 17:00 in Denver, so the evening is one day.
DAILY_CALLS = 20
CALLS = config.DATA_DIR / "eodhd-calls.txt"
MIDNIGHT = 60                                              # seconds: EODHD's clock decides its day, and ours may differ a little

# Fixed before the first request with a key (2026-12-28). Two closes agree within a cent or 0.1%.
CONTROLS = 5
# Not filled when tonight's close is more than this many times the previous one, or less than one over it:
# that catches a 2-for-1 split nobody has reported yet.
MAX_MOVE = 1.5

UNKNOWN = "unknown to EODHD"


class BackupError(RuntimeError):
    """Nothing more is asked. The text is fixed: it never holds a reply, an address or the key."""


class CapReached(BackupError):
    """Today's calls are used."""


class NoAnswer(BackupError):
    """No usable answer for this one company."""


class Bar(NamedTuple):
    close: float            # as traded
    adjusted: float
    volume: float


def enabled() -> bool:
    return bool(os.environ.get("EODHD_API_TOKEN", "").strip())


def symbol(ticker: str) -> str | None:
    """EODHD's symbol for SEC's ticker, without '.US'. Both write a share class or a preferred share with a dash
    (BRK-B, PCG-PA; EODHD has no BRK.B). None for a ticker of another form: it is not guessed at."""
    s = ticker.replace(".", "-")
    return s if re.fullmatch(r"[A-Z0-9]+(-[A-Z0-9]+)*", s) else None


def _today() -> date:
    """EODHD's day. None within MIDNIGHT of its change: a call must be sent on the day it is counted for."""
    day, after = (datetime.fromtimestamp(time.time() + s, timezone.utc).date() for s in (-MIDNIGHT, MIDNIGHT))
    if day != after:
        raise BackupError("too near midnight GMT, when EODHD's day changes")
    return day


def _count(add: int, until: float) -> tuple[date, int]:
    """Today and its calls after adding `add`, kept in CALLS under a lock that is waited for until `until`. A count that
    cannot be read or is not from today or earlier stops every call, because more than the cap could follow."""
    CALLS.parent.mkdir(parents=True, exist_ok=True)
    with open(os.open(CALLS, os.O_RDWR | os.O_CREAT, 0o644), "r+b", buffering=0) as f:
        while True:
            try:
                fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.time() >= until:
                    raise BackupError("the count of today's calls is in use") from None
                time.sleep(0.05)
        today = _today()                                   # under the lock: the wait for it may have crossed midnight
        text, calls = f.read().decode("ascii", "replace"), 0
        if text:
            m = re.fullmatch(r"(\d{4}-\d{2}-\d{2}) (\d{2})\n", text)
            if not m or date.fromisoformat(m[1]) > today:
                raise BackupError("the count of today's calls cannot be read")
            calls = int(m[2]) if date.fromisoformat(m[1]) == today else 0
        if add:
            if calls + add > DAILY_CALLS:
                raise CapReached(f"{calls} of {DAILY_CALLS} calls used today")
            calls += add
            f.seek(0)
            f.write(f"{today} {calls:02d}\n".encode())     # always 14 bytes over the old ones: never an empty file on the way
            os.fsync(f.fileno())
    return today, calls


def _by(until: float, what: str, work: Callable):
    """work(), given up at `until` (time.time()), as prices._download_until does: neither a disk nor a connection
    bounds the whole of its work. A thread left behind holds no database connection, nobody reads what it finds, and
    it sends nothing any more (_get)."""
    out = {}

    def run():
        try:
            out["found"] = work()
        except Exception as e:
            out["error"] = e
    if time.time() >= until:
        raise BackupError(f"{what}: no time to ask")
    t = threading.Thread(target=run, daemon=True)
    t.start()
    while t.is_alive() and (left := until - time.time()) > 0:
        t.join(min(1, left))        # short: the wall clock can jump
    if time.time() >= until:
        raise BackupError(f"{what}: no complete answer in time")
    if "error" in out:
        raise out["error"]
    return out["found"]


def calls_left(until: float | None = None) -> int:
    """Until: 10 seconds from now if not given."""
    until = until or time.time() + 10
    return max(0, DAILY_CALLS - _by(until, "the count of today's calls", lambda: _count(0, until))[1])


def fetch(sym: str, first: date, last: date, until: float) -> dict[date, Bar]:
    """The bars of one symbol from `first` to `last`, in one request that is counted first and given up at `until`."""
    return _by(until, f"EODHD {sym}", lambda: _read(_get(sym, first, last, until, _count(1, until)[0]), first, last))


def _connection() -> http.client.HTTPSConnection:
    return http.client.HTTPSConnection(HOST, timeout=10, context=ssl.create_default_context(cafile=requests.certs.where()))


def _get(sym: str, first: date, last: date, until: float, counted: date) -> bytes:
    """One request, sent only before `until` and on the day it was `counted` for. EODHD takes the key only in the address.
    `requests` would log that address (urllib3, at DEBUG), repeat it in its errors, and connect and send in one step; http.client
    logs nothing, follows no redirect, reads no ~/.netrc, and lets the last look at the clock come after connecting."""
    what, body, c = f"EODHD {sym}", bytearray(), _connection()
    address = f"/api/eod/{sym}.US?" + urlencode({"api_token": os.environ["EODHD_API_TOKEN"].strip(), "fmt": "json",
                                                 "from": first.isoformat(), "to": last.isoformat()})
    try:
        c.set_debuglevel(0)                                # above 0 it prints what it sends
        c.connect()
        c.sock.settimeout(30)
        if _today() != counted:
            raise BackupError(f"{what}: EODHD's day changed before it was sent")
        if time.time() >= until:
            raise BackupError(f"{what}: no time to ask")
        c.request("GET", address, headers={"User-Agent": USER_AGENT})
        r = c.getresponse()
        if r.status == 404:
            raise NoAnswer(UNKNOWN)
        if r.status != 200:
            raise BackupError(f"{what}: HTTP {r.status}")
        while chunk := r.read1(1 << 16):
            body += chunk
            if time.time() >= until or len(body) > MAX_BYTES:
                raise BackupError(f"{what}: no complete answer in time, or too large")
        if r.length:                                       # fewer bytes than announced
            raise BackupError(f"{what}: the answer was cut off")
    except (OSError, http.client.HTTPException) as e:      # the type only: a message could hold the address
        raise BackupError(f"{what}: {type(e).__name__}") from None
    finally:
        c.close()
    return bytes(body)


def _read(body: bytes, first: date, last: date) -> dict[date, Bar]:
    """The bars in a reply, by day. One that is not what was asked for, or has a value that is no price, is not used at all."""
    def number(x, least: float) -> float:
        if type(x) not in (int, float) or not math.isfinite(x) or x < least:
            raise ValueError
        return x
    try:
        found = json.loads(body)
        bars = {date.fromisoformat(r["date"]): Bar(number(r["close"], 1e-9), number(r["adjusted_close"], 1e-9), number(r["volume"], 0))
                for r in found}
        if not isinstance(found, list) or len(bars) != len(found) or any(not first <= d <= last for d in bars):
            raise ValueError
        return bars
    except (ValueError, KeyError, TypeError):
        raise NoAnswer("unexpected answer") from None


def _agree(ours: float, theirs: float) -> bool:
    return abs(ours - theirs) <= max(0.01, 0.001 * ours) + 1e-9


def _stored(con: duckdb.DuckDBPyConnection, day: date, names: dict[int, str]) -> dict[int, float]:
    """{cik: Yahoo's stored close} for `day`, of the companies in `names` ({cik: ticker}), each under its own CIK
    and that ticker. `prices` has no key: one with two different closes has none."""
    found: dict[int, set[float]] = {}
    for cik, ticker, close in con.execute(
            "SELECT cik, ticker, close_raw FROM prices WHERE price_date = ? AND source = ?", [day, SOURCE]).fetchall():
        if names.get(cik) == ticker:
            found.setdefault(cik, set()).add(close)
    return {cik: c for cik, (c, *other) in found.items() if not other and math.isfinite(c) and c > 0}


def _refuse(bars: dict[date, Bar], ours: float, prev: date, session: date) -> str | None:
    """Why EODHD's close for the session is not used for a company whose stored previous close is `ours`."""
    if session not in bars:
        return "no close for the session"
    if prev not in bars:
        return "no close for the previous session"
    a, b = bars[prev], bars[session]
    if not b.volume:
        return "no trade that day"
    if not _agree(ours, a.close):
        return "previous close differs from Yahoo's"
    # Between two days without a split or dividend, adjusted / close stays the same but for the 4 decimals it is given in.
    if abs(a.adjusted - a.close * b.adjusted / b.close) > 1e-4 * (1 + a.close / b.close):
        return "a split or dividend takes effect"
    return None if 1 / MAX_MOVE <= b.close / ours <= MAX_MOVE else f"moved more than {MAX_MOVE} times"


def plan(con: duckdb.DuckDBPyConnection, session: date, missing: list[str],
         until: float) -> tuple[list[tuple[int, str, date, float]], str]:
    """The closes to add for `missing` (tickers from ops.closes, asked for in that order while calls are left), and
    what was left out and why. BackupError when EODHD does not prove itself on tonight's CONTROLS first."""
    prev = last_session(session - timedelta(days=1))
    covered = universe(con)
    shared = Counter(symbol(t) for _, t, _ in covered)      # two companies under one symbol: which is meant is unknown
    names = {cik: t for cik, t, _ in covered if symbol(t) and shared[symbol(t)] == 1}
    ours, tonight = _stored(con, prev, names), _stored(con, session, names)
    split = {c for (c,) in con.execute("SELECT cik FROM splits WHERE ex_date = ?", [session]).fetchall()}
    taken = split | {c for (c,) in con.execute("SELECT cik FROM prices WHERE price_date = ?", [session]).fetchall()}
    still = {c for (c,) in con.execute("SELECT cik FROM prices WHERE price_date IN (?, ?) AND volume_raw = 0", [prev, session]).fetchall()}

    both = sorted((ours.keys() & tonight.keys()) - split - still)
    if len(both) < CONTROLS:
        raise BackupError(f"only {len(both)} companies with a Yahoo close for both sessions to check against")
    if (left := calls_left(until)) <= CONTROLS:
        raise BackupError(f"{left} of {DAILY_CALLS} calls left today, and {CONTROLS} only check")
    for cik in random.Random(session.isoformat()).sample(both, CONTROLS):
        t = names[cik]
        try:
            bars = fetch(symbol(t), prev, session, until)
        except NoAnswer as e:
            raise BackupError(f"{t}, asked to check against: {e}") from None
        if not all(d in bars and _agree(c[cik], bars[d].close) for d, c in ((prev, ours), (session, tonight))):
            raise BackupError(f"{t}: EODHD does not have Yahoo's closes for {prev} and {session}")

    cik_of = {t: cik for cik, t in names.items()}
    wanted = [(cik_of[t], t) for t in missing if t in cik_of and cik_of[t] in ours and cik_of[t] not in taken]
    rows, out, stopped = [], {}, ""
    for i, (cik, t) in enumerate(wanted):
        try:
            bars = fetch(symbol(t), prev, session, until)
            why = _refuse(bars, ours[cik], prev, session)
        except NoAnswer as e:
            why = str(e)
        except BackupError as e:
            stopped = f"{len(wanted) - i:,} not asked: {e}"
            break
        if why:
            out.setdefault(why, []).append(t)
        else:
            rows.append((cik, t, session, bars[session].close))
    said = [f"{CONTROLS} of {CONTROLS} agree with Yahoo on both sessions"]
    said += [f"{len(ts)} {why} ({', '.join(ts)})" for why, ts in out.items()]
    said += [f"{n:,} not eligible"] if (n := len(missing) - len(wanted)) else []
    return rows, "; ".join(said + [stopped] * bool(stopped))


def fill(con: duckdb.DuckDBPyConnection, session: date, missing: list[str], until: float) -> str:
    """Store what `plan` found, all or nothing; returns the line for the log."""
    rows, said = plan(con, session, missing, until)
    if rows:
        con.begin()
        try:
            con.executemany("INSERT INTO prices (cik, ticker, price_date, close_raw, volume_raw, source) "
                            "VALUES (?, ?, ?, ?, NULL, ?)", [(*r, BACKUP_SOURCE) for r in rows])
            con.commit()
        except BaseException:
            con.rollback()
            raise
    return (f"{len(rows):,} of {len(missing):,} missing closes added from {BACKUP_SOURCE}, "
            f"{len(missing) - len(rows):,} left unfilled ({said})")
