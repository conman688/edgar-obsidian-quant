"""A backup for the closes Yahoo leaves out on a thin night: Massive's daily market summary.

Source (docs read 2026-12-24): GET /v2/aggs/grouped/locale/us/market/stocks/{date} returns the close of
every US stock for one session in one answer; a free key allows 5 requests a minute. Massive says its
close "usually equals the official close but is calculated separately and can differ", so nothing is
taken on trust. Each night's answer is used only if it agrees with the closes Yahoo did send, and each
company's only if its own previous close agrees and tonight's is a plausible next one.

It adds a close where a company has no row for the session. It never changes a row, never fills a past
session, and leaves price_status alone, so the next normal refresh asks Yahoo for the same days and
Yahoo's own close replaces the backup's. Rows carry source 'massive'.
"""
from __future__ import annotations

import json
import math
import os
import re
import time
from collections import Counter
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import duckdb
import requests

from src.db.calendar import last_session
from src.ingestion.prices import BACKUP_SOURCE, USABLE, universe

API = "https://api.massive.com/v2/aggs/grouped/locale/us/market/stocks/"
USER_AGENT = "edgar-obsidian-quant research script"        # generic: never the SEC User-Agent
MAX_BYTES = 20_000_000                                     # an answer is about 1.5 MB

# Fixed before the first request to Massive (2026-12-24). Two closes agree within a cent or 0.1%.
MIN_COMPARED = 3000        # companies with both closes for the previous session
MAX_OFF = 0.005            # of those compared, at most this share may disagree (one company is always allowed)
MAX_FAR = 0.001            # and at most this share by more than FAR
FAR = 0.02
# Not filled when tonight's close is more than this many times the previous one, or less than one over it:
# that catches a 2-for-1 split Yahoo has not reported yet. In 2026 it would have left out 9 companies on a
# median night and 25 on the worst; the forward record allows 41 missing.
MAX_MOVE = 1.5


class BackupError(RuntimeError):
    """The backup is not used tonight. The text is fixed: it never holds a reply, a URL or the key."""


def enabled() -> bool:
    return bool(os.environ.get("MASSIVE_API_KEY", "").strip())


def symbol(ticker: str) -> str:
    """Massive's symbol for SEC's ticker: a share class is BF.B, not BF-B. Preferred shares (KIMpL), units
    and warrants are written in other ways and match nothing, so they stay empty."""
    return re.sub(r"^([A-Z]+)-([A-Z])$", r"\1.\2", ticker)


def fetch(session: date, adjusted: bool, until: float) -> dict[str, float]:
    """{symbol: close} for one session, in one request that is given up at `until` (time.time())."""
    what, body = f"Massive {session}", bytearray()
    try:
        with requests.Session() as s:
            s.trust_env = False                            # a ~/.netrc entry would replace the key's header
            if time.time() >= until:
                raise BackupError(f"{what}: no time to ask")
            with s.get(API + session.isoformat(), timeout=(10, 30), allow_redirects=False, stream=True,
                       params={"adjusted": str(adjusted).lower(), "include_otc": "false"},
                       headers={"Authorization": f"Bearer {os.environ['MASSIVE_API_KEY'].strip()}",
                                "User-Agent": USER_AGENT}) as r:
                if r.status_code != 200:
                    raise BackupError(f"{what}: HTTP {r.status_code}")
                for chunk in r.iter_content(1 << 16):
                    body += chunk
                    if time.time() >= until or len(body) > MAX_BYTES:
                        raise BackupError(f"{what}: no complete answer in time, or too large")
    except requests.RequestException as e:
        raise BackupError(f"{what}: {type(e).__name__}") from None
    return _read(bytes(body), session, adjusted, what)


def _read(body: bytes, session: date, adjusted: bool, what: str) -> dict[str, float]:
    """The closes in a reply that is whole and is what was asked for. A row of another day, without a
    usable close, or of a symbol listed twice is dropped."""
    ny = ZoneInfo("America/New_York")
    try:
        d = json.loads(body)
        found = d["results"]
        if d["status"] != "OK" or d["adjusted"] is not adjusted or d["resultsCount"] != len(found):
            raise BackupError(f"{what}: not a complete answer to what was asked")
        times = Counter(x["T"] for x in found)
        return {x["T"]: float(x["c"]) for x in found
                if times[x["T"]] == 1 and type(x.get("c")) in (int, float) and math.isfinite(x["c"]) and x["c"] > 0
                and datetime.fromtimestamp(x["t"] / 1000, ny).date() == session}
    except (ValueError, KeyError, TypeError, AttributeError, OverflowError, OSError):
        raise BackupError(f"{what}: unexpected answer") from None


def _agree(ours: float, theirs: float) -> bool:
    return abs(ours - theirs) <= max(0.01, 0.001 * ours) + 1e-9


def _check(ours: dict[str, float], theirs: dict[str, float], session: date, at_least: int) -> str:
    """What the comparison of a session's closes says, or BackupError if they do not agree well enough."""
    both = [(p, theirs[symbol(t)]) for t, p in ours.items() if symbol(t) in theirs]
    off = sum(not _agree(a, b) for a, b in both)
    far = sum(abs(a - b) > FAR * a for a, b in both)
    said = f"{off:,} of {len(both):,} companies differ on {session}, {far:,} by over {FAR:.0%}"
    if len(both) < at_least:
        raise BackupError(f"only {len(both):,} companies to compare on {session}")
    if off > max(1, MAX_OFF * len(both)) or far > MAX_FAR * len(both):
        raise BackupError(said)
    return said


def plan(con: duckdb.DuckDBPyConnection, session: date, missing: list[str],
         until: float) -> tuple[list[tuple[int, str, date, float]], str]:
    """The closes to add for `missing` (tickers from ops.closes), and what the comparison showed. Two
    requests. The previous session is asked for split-adjusted: a split that takes effect tonight then
    makes the company's previous close disagree, and it is left out."""
    prev = last_session(session - timedelta(days=1))
    before, now = fetch(prev, True, until), fetch(session, False, until)
    targets = {t: cik for cik, t, _ in universe(con)}
    ours: dict[date, dict[str, float]] = {prev: {}, session: {}}
    for t, day, close in con.execute(
            f"SELECT ticker, price_date, close_raw FROM prices WHERE price_date IN (?, ?) AND source <> ? AND {USABLE}",
            [prev, session, BACKUP_SOURCE]).fetchall():
        if t in targets:
            ours[day][t] = close
    said = _check(ours[prev], before, prev, MIN_COMPARED) + "; " + _check(ours[session], now, session, 0)
    taken = {c for (c,) in con.execute("SELECT cik FROM prices WHERE price_date = ? UNION "
                                       "SELECT cik FROM splits WHERE ex_date = ?", [session, session]).fetchall()}
    rows = []
    for t in missing:
        s, last = symbol(t), ours[prev].get(t)
        if (t in targets and targets[t] not in taken and last and s in now and s in before
                and _agree(last, before[s]) and 1 / MAX_MOVE <= now[s] / last <= MAX_MOVE):
            rows.append((targets[t], t, session, now[s]))
    return rows, said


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
    return f"{len(rows):,} of {len(missing):,} missing closes added from {BACKUP_SOURCE} ({said})"
