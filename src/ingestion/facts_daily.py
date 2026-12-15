"""M12 item 11: the daily facts refresh (plan reports/m12-11-facts-refresh-plan-2026-12-03.md).

The weekly bulk `companyfacts.zip` leaves a filing up to six days off the screen. Each weekday run,
within one deadline shared by both phases:

1. Discover. Read the EDGAR daily company index of every open EDGAR business day (weekdays that are not
   EDGAR holidays, src/db/calendar.py), from the oldest open one through today (`facts_index_days`).
   A day read on its own date stays open and is read again by the next run; it closes once read on a
   later date. A missing, unreadable or damaged index (an eligible row that does not parse) leaves the
   day `error`: read again every run until it succeeds, and a health warning meanwhile (Codex C4, C5).
   Every accession of a form the loader keeps (companyfacts.KEEP_FORMS), under the CIK the index
   lists for it (C2), that is not loaded becomes a `facts_pending` row.
2. Fetch. One companyfacts API GET per company with a pending accession, one attempt each, each
   request's timeout no longer than the time left (C6). It stops after STOP_AFTER consecutive
   throttled answers (403/429/503) or at the deadline; what is not loaded stays pending.
3. Load. A payload must name the company requested, or nothing of it is written (C2). Only its rows
   of that company's pending accessions that are not loaded are kept, through the loader's `api=`
   path: never a replacement, and each stamped with the time its response arrived (C1). A company
   whose payload fails (a bad body, a bad fact) is recorded and the queue goes on (C3). A pending
   accession stays pending until it is loaded by either path, however old (C5).

Point in time is unchanged: every fact keeps its own `filed` date.
"""
from __future__ import annotations

import hashlib
import json
import re
import time
from collections import Counter
from datetime import date, datetime, timedelta
from typing import Callable

import duckdb

from src.db.calendar import edgar_holidays
from src.ingestion.companyfacts import KEEP_FORMS, _insert_batch, iter_fact_rows
from src.ingestion.sec import Throttled

FORMS = KEEP_FORMS
# The company index, not form.{d}.idx: SEC published no daily form index after 2026-12-04 (the QTR4
# listing, read 2026-12-12), and on Dec 1 and Dec 4 the two listed the same rows, every form.
INDEX_URL = "https://www.sec.gov/Archives/edgar/daily-index/{y}/QTR{q}/company.{d}.idx"
FACTS_URL = "https://data.sec.gov/api/xbrl/companyfacts/CIK{cik:010d}.json"
BUDGET_S = 600
STOP_AFTER = 3
NOT_YET = "not in companyfacts yet"
_HEADER = re.compile(r"\s*Company Name\s+Form Type\s+CIK\s+Date Filed\s+File Name\s*")
_HEAD_TOP, _HEAD_TAIL = re.compile(r"\s*Company Name\s+Form Type\s+CIK\s*"), re.compile(r"\s*Date Filed\s+File Name\s*")
# A row from the Form Type label's column on: SEC pads every company name to that column (column 63
# in all 27,427 rows of company.20261201-11.idx), so a name, even one holding double spaces or a
# form's name, never decides the form (Codex #130 C1).
_ROW = re.compile(r"(\S+(?: \S+)*?)\s+(\d{1,10})\s+(\d{8})\s+edgar/data/(\d+)/(\d{10}-\d{2}-\d{6})\.txt\s*")


def index_url(day: date) -> str:
    return INDEX_URL.format(y=day.year, q=(day.month - 1) // 3 + 1, d=f"{day:%Y%m%d}")


def parse_index(body: bytes) -> list[tuple[str, int, str]]:
    """(form, listed CIK, accession) of every row whose form the loader keeps. ValueError for a
    body that is not an index (no column header and separator) or that has a row of an eligible
    form that does not parse (a truncated or damaged index, Codex C4)."""
    lines = body.decode("latin-1").splitlines()
    sep = next((i for i, ln in enumerate(lines) if ln.startswith("-----")), None)
    # The five column labels, in order, just above the separator: on one line, or wrapped after CIK
    # onto two (SEC's form.20261204.idx, read 2026-12-11). Anything else is not an index (#129 C1).
    above = lines[max(0, sep - 2):sep] if sep is not None else []
    one_line = bool(above) and _HEADER.fullmatch(above[-1])
    wrapped = len(above) == 2 and _HEAD_TOP.fullmatch(above[0]) and _HEAD_TAIL.fullmatch(above[1])
    if not (one_line or wrapped):
        raise ValueError("not an EDGAR company index (no column header)")
    col = (above[0] if wrapped else above[-1]).index("Form Type")
    out = []
    for ln in lines[sep + 1:]:
        if not ln.strip():
            continue
        m = _ROW.fullmatch(ln, col) if ln[col - 1:col] == " " and ln[:col].strip() else None
        if not m:
            # A row that does not parse may hide an eligible filing: damaged if any of its words
            # spell one of the loader's forms (in a damaged row, the name cannot be told apart from the form).
            if FORMS & set(ln.split()):
                raise ValueError(f"damaged index row: {ln[:120]!r}")
            continue
        if m.group(1) in FORMS:
            out.append((m.group(1), int(m.group(2)), m.group(5)))   # the listed CIK, not the path folder (C2)
    return out


def _business_days(start: date, end: date) -> list[date]:
    hol = {h for y in range(start.year, end.year + 1) for h in edgar_holidays(y)}
    days = (start + timedelta(n) for n in range((end - start).days + 1))
    return [d for d in days if d.weekday() < 5 and d not in hol]


_weekdays = _business_days


def days_to_read(con: duckdb.DuckDBPyConnection, today: date) -> list[date]:
    """Every EDGAR business day from the oldest day not closed (or, with none, the day after the
    newest one; with an empty ledger, today) through today, skipping closed days."""
    rows = dict(con.execute("SELECT day, status FROM facts_index_days").fetchall())
    still = [d for d, s in rows.items() if s != "closed"]
    start = min(still) if still else (max(rows) + timedelta(1) if rows else today)
    return [d for d in _business_days(start, today) if rows.get(d) != "closed"]


def discover(con: duckdb.DuckDBPyConnection, sec, today: date, now: datetime, deadline: float | None = None,
             clock: Callable[[], float] = time.monotonic) -> Counter:
    got, throttled = Counter(), 0
    for day in days_to_read(con, today):
        left = None if deadline is None else deadline - clock()
        if left is not None and left <= 0:
            got["stopped"] = "budget"
            break
        try:
            rows = parse_index(_get(sec, index_url(day), left))
        except Exception as e:                                   # noqa: BLE001 - the day stays open
            con.execute("INSERT OR REPLACE INTO facts_index_days VALUES (?, 'error', ?, NULL, ?)",
                        [day, now, f"{type(e).__name__}: {e}"[:300]])
            got["error"] += 1
            throttled = throttled + 1 if isinstance(e, Throttled) else 0
            if throttled >= STOP_AFTER:
                got["stopped"] = "throttled"
                break
            continue
        throttled = 0
        con.execute("""INSERT OR IGNORE INTO facts_pending (cik, accn, form, filed, discovered_on)
                       SELECT r.cik, r.accn, r.form, ?, ? FROM (SELECT unnest(?) AS cik, unnest(?) AS accn,
                                                                       unnest(?) AS form) r
                       ANTI JOIN loaded_filings l ON l.cik = r.cik AND l.accn = r.accn""",
                    [day, today, [c for _, c, _ in rows], [a for _, _, a in rows], [f for f, _, _ in rows]])
        con.execute("INSERT OR REPLACE INTO facts_index_days VALUES (?, ?, ?, ?, NULL)",
                    [day, "closed" if today > day else "open", now, len(rows)])
        got["read"] += 1
    return got


def _get(sec, url: str, left: float | None) -> bytes:
    """One attempt; the request may not outlast the deadline (Codex C6)."""
    if left is None:
        return sec.get(url, retries=1)
    return sec.get(url, retries=1, timeout=left)


def fetch(con: duckdb.DuckDBPyConnection, sec, now: datetime | None = None, budget_s: float = BUDGET_S,
          clock: Callable[[], float] = time.monotonic, wall: Callable[[], datetime] | None = None,
          deadline: float | None = None) -> Counter:
    """Load the pending accessions, company by company, until the deadline (budget_s from now when
    none is given). Counts: attempted (requests started), loaded (accessions), failed (companies whose
    request or payload failed), pending (left), stopped ('budget' or 'throttled'). `wall` gives each
    response's arrival time (default: `now`, else the UTC clock)."""
    deadline = clock() + budget_s if deadline is None else deadline
    stamp = wall or ((lambda: now) if now else datetime.utcnow)
    got, throttled = Counter(), 0
    con.execute("DELETE FROM facts_pending p USING loaded_filings l WHERE l.cik = p.cik AND l.accn = p.accn")
    # Least-tried company first, then CIK (Codex C8): an unresolved company cannot keep the first
    # turn on every run while another one's payload waits.
    ciks = [c for (c,) in con.execute("SELECT cik FROM facts_pending GROUP BY cik ORDER BY min(attempts), cik").fetchall()]
    for cik in ciks:
        left = deadline - clock()
        if left <= 0:
            got["stopped"] = "budget"
            break
        got["attempted"] += 1
        try:
            body = _get(sec, FACTS_URL.format(cik=cik), left)
        except Throttled as e:
            throttled += 1
            _missed(con, cik, f"throttled: {e}")
            if throttled >= STOP_AFTER:
                got["stopped"] = "throttled"
                break
            continue
        except Exception as e:                                   # noqa: BLE001 - stays pending
            throttled = 0
            got["failed"] += 1
            _missed(con, cik, f"{type(e).__name__}: {e}")
            continue
        arrived, throttled = stamp(), 0                           # C1: the response's own time
        try:
            n = _load(con, cik, body, arrived)
        except Exception as e:                                   # noqa: BLE001 - C3: this company only
            got["failed"] += 1
            _missed(con, cik, f"{type(e).__name__}: {e}")
            continue
        got["loaded"] += n
        _missed(con, cik, NOT_YET)
    got["pending"] = con.execute("SELECT count(*) FROM facts_pending").fetchall()[0][0]
    return got


def _load(con: duckdb.DuckDBPyConnection, cik: int, body: bytes, arrived: datetime) -> int:
    """The payload's rows of this company's pending accessions; the number of accessions loaded."""
    doc = json.loads(body)
    named = doc.get("cik")
    if named is None or int(named) != cik:
        raise ValueError(f"payload names CIK {named}, requested {cik}")
    want = {a for (a,) in con.execute("SELECT accn FROM facts_pending WHERE cik = ?", [cik]).fetchall()}
    rows = [r for r in iter_fact_rows(doc) if r[11] in want]
    if rows:
        _insert_batch(con, rows, api=(hashlib.sha256(body).hexdigest(), arrived))
    n = con.execute("SELECT count(*) FROM facts_pending p JOIN loaded_filings l ON l.cik = p.cik AND l.accn = p.accn "
                    "WHERE p.cik = ?", [cik]).fetchall()[0][0]
    con.execute("DELETE FROM facts_pending p USING loaded_filings l WHERE p.cik = ? AND l.cik = p.cik AND l.accn = p.accn",
                [cik])
    return n


def _missed(con: duckdb.DuckDBPyConnection, cik: int, why: str) -> None:
    con.execute("UPDATE facts_pending SET attempts = attempts + 1, last_error = ? WHERE cik = ?", [why[:300], cik])


def run(con: duckdb.DuckDBPyConnection, sec, today: date, now: datetime | None = None,
        budget_s: float = BUDGET_S, clock: Callable[[], float] = time.monotonic,
        wall: Callable[[], datetime] = datetime.utcnow) -> dict:
    """Discovery then fetch, under one deadline (Codex C6)."""
    deadline = clock() + budget_s
    d = discover(con, sec, today, now or wall(), deadline, clock)
    if d.get("stopped") == "throttled":                          # SEC is refusing: no API phase (C6)
        f = Counter(stopped="throttled", pending=con.execute("SELECT count(*) FROM facts_pending").fetchall()[0][0])
    else:
        f = fetch(con, sec, now=None, clock=clock, wall=(lambda: now) if now else wall, deadline=deadline)
    return {"discover": dict(d), "fetch": dict(f)}
