"""A backup for the closes Yahoo leaves out on a thin night: Massive's daily market summary.

Source (docs read 2026-12-24): GET /v2/aggs/grouped/locale/us/market/stocks/{date} returns the close of
every US stock for one session in one answer; a free key allows 5 requests a minute. Massive says its
close "usually equals the official close but is calculated separately and can differ", so nothing is
taken on trust. Each night's answer is used only if it agrees with the closes Yahoo did send, and each
company's only if its own previous close agrees and tonight's is a plausible next one. A night on which
Yahoo sent fewer than MIN_TONIGHT closes cannot be checked, so it is not filled.

It adds a close where a company has no row for the session. It never changes a row, never fills a past
session, and leaves price_status alone, so the next normal refresh asks Yahoo for the same days and
Yahoo's own close replaces the backup's. Rows carry source 'massive'.
"""
from __future__ import annotations

import json
import math
import os
import re
import threading
import time
from collections import Counter
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import duckdb
import requests

from src.db.calendar import last_session
from src.ingestion.prices import BACKUP_SOURCE, universe

API = "https://api.massive.com/v2/aggs/grouped/locale/us/market/stocks/"
USER_AGENT = "edgar-obsidian-quant research script"        # generic: never the SEC User-Agent
MAX_BYTES = 20_000_000                                     # an answer is about 1.5 MB

# Fixed before the first request to Massive (2026-12-24; MIN_TONIGHT and MIN_SHARE 2026-12-26, still
# before it). Two closes agree within a cent or 0.1%.
MIN_COMPARED = 3000        # companies with both closes for the previous session
MIN_TONIGHT = 20           # and for tonight's: on the thinnest night so far (2026-12-22) Yahoo sent 50
MIN_SHARE = 0.9            # and of the companies with a Yahoo close for a session, the share Massive must also have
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
    """Massive's symbol for SEC's ticker: a share class is BF.B, not BF-B; a preferred share is PCGpA, not PCG-PA
    (seen 2026-12-26: nine covered companies are priced by one). Units and warrants match nothing and stay empty."""
    if m := re.fullmatch(r"([A-Z]+)-P([A-Z]?)", ticker):
        return f"{m[1]}p{m[2]}"
    return re.sub(r"^([A-Z]+)-([A-Z])$", r"\1.\2", ticker)


def fetch(session: date, adjusted: bool, until: float) -> dict[str, float]:
    """{symbol: close} for one session, in one request that is given up at `until` (time.time()), as
    prices._download_until does: requests bounds the wait for each byte, not the answer. A thread left
    behind only finishes its request; it holds no database connection and nobody reads what it finds."""
    what, out = f"Massive {session}", {}
    if time.time() >= until:
        raise BackupError(f"{what}: no time to ask")

    def work():
        try:
            out["closes"] = _read(_get(session, adjusted, until, what), session, adjusted, what)
        except Exception as e:
            out["error"] = e
    t = threading.Thread(target=work, daemon=True)
    t.start()
    while t.is_alive() and (left := until - time.time()) > 0:
        t.join(min(1, left))        # short: the wall clock can jump
    if time.time() >= until:
        raise BackupError(f"{what}: no complete answer in time")
    if "error" in out:
        raise out["error"]
    return out["closes"]


def _get(session: date, adjusted: bool, until: float, what: str) -> bytes:
    body = bytearray()
    try:
        with requests.Session() as s:
            s.trust_env = False                            # a ~/.netrc entry would replace the key's header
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
    return bytes(body)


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
    """What the comparison of a session's closes says, or BackupError if there is too little to compare
    or they do not agree well enough. `ours`: Yahoo's, by Massive's symbol."""
    both = [(p, theirs[s]) for s, p in ours.items() if s in theirs]
    differ = [(a, b) for a, b in both if not _agree(a, b)]      # a cent on a penny stock is agreement, also when over FAR
    off, far = len(differ), sum(abs(a - b) > FAR * a for a, b in differ)
    if len(both) < max(at_least, MIN_SHARE * len(ours)):
        raise BackupError(f"only {len(both):,} of {len(ours):,} companies to compare on {session}")
    said = (f"{off:,} of {len(both):,} companies differ on {session}, {far:,} by over {FAR:.0%} "
            f"({len(ours):,} had a Yahoo close)")
    if off > max(1, MAX_OFF * len(both)) or far > MAX_FAR * len(both):
        raise BackupError(said)
    return said


def _stored(con: duckdb.DuckDBPyConnection, day: date, names: dict[int, str]) -> dict[str, float]:
    """{Massive's symbol: Yahoo's stored close} for `day`, of the companies in `names` ({cik: ticker}), each
    under its own CIK and that ticker. `prices` has no key: one with two different closes has none."""
    found: dict[int, set[float]] = {}
    for cik, ticker, close in con.execute(
            "SELECT cik, ticker, close_raw FROM prices WHERE price_date = ? AND source <> ?", [day, BACKUP_SOURCE]).fetchall():
        if names.get(cik) == ticker:
            found.setdefault(cik, set()).add(close)
    return {symbol(names[cik]): c for cik, (c, *other) in found.items() if not other and math.isfinite(c) and c > 0}


def plan(con: duckdb.DuckDBPyConnection, session: date, missing: list[str],
         until: float) -> tuple[list[tuple[int, str, date, float]], str]:
    """The closes to add for `missing` (tickers from ops.closes), and what the comparison showed. Two
    requests. The previous session is asked for split-adjusted: a split that takes effect tonight then
    makes the company's previous close disagree, and it is left out."""
    prev = last_session(session - timedelta(days=1))
    before, now = fetch(prev, True, until), fetch(session, False, until)
    covered = universe(con)
    shared = Counter(symbol(t) for _, t, _ in covered)      # two companies under one symbol: which is meant is unknown
    names = {cik: t for cik, t, _ in covered if shared[symbol(t)] == 1}
    ours, tonight = _stored(con, prev, names), _stored(con, session, names)
    said = _check(ours, before, prev, MIN_COMPARED) + "; " + _check(tonight, now, session, MIN_TONIGHT)
    taken = {c for (c,) in con.execute("SELECT cik FROM prices WHERE price_date = ? UNION "
                                       "SELECT cik FROM splits WHERE ex_date = ?", [session, session]).fetchall()}
    rows, wanted = [], set(missing)
    for cik, t in names.items():
        s = symbol(t)
        if (t in wanted and cik not in taken and s in ours and s in now and s in before
                and _agree(ours[s], before[s]) and 1 / MAX_MOVE <= now[s] / ours[s] <= MAX_MOVE):
            rows.append((cik, t, session, now[s]))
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
