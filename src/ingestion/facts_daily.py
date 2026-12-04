"""M12 item 11: the daily facts refresh (plan reports/m12-11-facts-refresh-plan-2026-12-03.md).

The weekly bulk `companyfacts.zip` leaves a filing up to six days off the screen. Each weekday run:

1. Discover. Read the EDGAR daily form index of every open business day, from the oldest open one
   through today (`facts_index_days`). A day read on its own date stays open and is read again by
   the next run; it closes once read on a later date. A missing (404) or unreadable index leaves it
   open; one still missing after ABSENT_AFTER_DAYS is `absent` (a holiday or SEC gap: the weekly bulk
   covers it). Every accession of a form the loader keeps (companyfacts.KEEP_FORMS) that is not loaded
   becomes a `facts_pending` row.
2. Fetch. One companyfacts API GET per company with a pending accession, one attempt each (no long
   backoff). It stops after STOP_AFTER consecutive throttled answers (403/429/503) or once the step
   has used its budget; whatever is not loaded stays pending for the next run.
3. Load. Only the payload's rows of that company's pending accessions that are not loaded, through
   the bulk loader's path with `api=`: never a replacement, and each gets its ordering history.
   A pending accession not in the JSON yet (API lag) stays pending; after EXPIRE_DAYS it is dropped
   and left to the weekly bulk.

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

from src.ingestion.companyfacts import KEEP_FORMS, _insert_batch, iter_fact_rows
from src.ingestion.sec import Throttled

FORMS = KEEP_FORMS
INDEX_URL = "https://www.sec.gov/Archives/edgar/daily-index/{y}/QTR{q}/form.{d}.idx"
FACTS_URL = "https://data.sec.gov/api/xbrl/companyfacts/CIK{cik:010d}.json"
BUDGET_S = 600
STOP_AFTER = 3
ABSENT_AFTER_DAYS = 7
EXPIRE_DAYS = 14
_ROW = re.compile(r"^(\S+(?: \S+)*?)\s{2,}.*?\s(\d{1,10})\s+(\d{8})\s+edgar/data/(\d+)/(\d{10}-\d{2}-\d{6})\.txt\s*$")


def index_url(day: date) -> str:
    return INDEX_URL.format(y=day.year, q=(day.month - 1) // 3 + 1, d=f"{day:%Y%m%d}")


def parse_index(body: bytes) -> list[tuple[str, int, str]]:
    """(form, cik, accession) of every row whose form the loader keeps. A body without the index's
    column header is not an index (an error page): ValueError."""
    text = body.decode("latin-1")
    if "Form Type" not in text or "File Name" not in text:
        raise ValueError("not an EDGAR form index (no column header)")
    out = []
    for line in text.splitlines():
        m = _ROW.match(line)
        if m and m.group(1) in FORMS:
            out.append((m.group(1), int(m.group(4)), m.group(5)))
    return out


def _weekdays(start: date, end: date) -> list[date]:
    return [start + timedelta(n) for n in range((end - start).days + 1) if (start + timedelta(n)).weekday() < 5]


def days_to_read(con: duckdb.DuckDBPyConnection, today: date) -> list[date]:
    """Every weekday from the oldest day not closed or absent (or, with none, the day after the
    newest one; with an empty ledger, today) through today, skipping closed and absent days."""
    rows = dict(con.execute("SELECT day, status FROM facts_index_days").fetchall())
    still = [d for d, s in rows.items() if s not in ("closed", "absent")]
    start = min(still) if still else (max(rows) + timedelta(1) if rows else today)
    return [d for d in _weekdays(start, today) if rows.get(d) not in ("closed", "absent")]


def discover(con: duckdb.DuckDBPyConnection, sec, today: date, now: datetime) -> Counter:
    got: Counter = Counter()
    for day in days_to_read(con, today):
        try:
            rows = parse_index(sec.get(index_url(day), retries=1))
        except Exception as e:                                   # noqa: BLE001 - the day stays open
            gone = (today - day).days > ABSENT_AFTER_DAYS
            con.execute("INSERT OR REPLACE INTO facts_index_days VALUES (?, ?, ?, NULL, ?)",
                        [day, "absent" if gone else "error", now, f"{type(e).__name__}: {e}"[:300]])
            got["absent" if gone else "error"] += 1
            continue
        con.execute("""INSERT OR IGNORE INTO facts_pending (cik, accn, form, filed, discovered_on)
                       SELECT r.cik, r.accn, r.form, ?, ? FROM (SELECT unnest(?) AS cik, unnest(?) AS accn,
                                                                       unnest(?) AS form) r
                       ANTI JOIN loaded_filings l ON l.cik = r.cik AND l.accn = r.accn""",
                    [day, today, [c for _, c, _ in rows], [a for _, _, a in rows], [f for f, _, _ in rows]])
        con.execute("INSERT OR REPLACE INTO facts_index_days VALUES (?, ?, ?, ?, NULL)",
                    [day, "closed" if today > day else "open", now, len(rows)])
        got["read"] += 1
    return got


def fetch(con: duckdb.DuckDBPyConnection, sec, now: datetime, budget_s: float = BUDGET_S,
          clock: Callable[[], float] = time.monotonic) -> Counter:
    """Load the pending accessions, company by company, within the budget. Counts: attempted
    (requests started), loaded (accessions), pending (left), stopped ('budget' or 'throttled')."""
    t0, got, throttled = clock(), Counter(), 0
    con.execute("DELETE FROM facts_pending p USING loaded_filings l WHERE l.cik = p.cik AND l.accn = p.accn")
    expired = con.execute("DELETE FROM facts_pending WHERE discovered_on < ?",
                          [now.date() - timedelta(EXPIRE_DAYS)]).fetchall()[0][0]
    got["expired"] = expired
    ciks = [c for (c,) in con.execute("SELECT DISTINCT cik FROM facts_pending ORDER BY cik").fetchall()]
    for cik in ciks:
        if clock() - t0 >= budget_s:
            got["stopped"] = "budget"
            break
        got["attempted"] += 1
        try:
            body = sec.get(FACTS_URL.format(cik=cik), retries=1)
        except Throttled as e:
            throttled += 1
            _missed(con, cik, f"throttled: {e}")
            if throttled >= STOP_AFTER:
                got["stopped"] = "throttled"
                break
            continue
        except Exception as e:                                   # noqa: BLE001 - stays pending
            throttled = 0
            _missed(con, cik, f"{type(e).__name__}: {e}")
            continue
        throttled = 0
        want = {a for (a,) in con.execute("SELECT accn FROM facts_pending WHERE cik = ?", [cik]).fetchall()}
        doc = json.loads(body)
        doc.setdefault("cik", cik)
        rows = [r for r in iter_fact_rows(doc) if r[11] in want]
        if rows:
            _load_rows(con, rows, hashlib.sha256(body).hexdigest(), now)
        loaded = {a for (a,) in con.execute("SELECT p.accn FROM facts_pending p JOIN loaded_filings l "
                                            "ON l.cik = p.cik AND l.accn = p.accn WHERE p.cik = ?", [cik]).fetchall()}
        got["loaded"] += len(loaded)
        con.execute("DELETE FROM facts_pending p USING loaded_filings l "
                    "WHERE p.cik = ? AND l.cik = p.cik AND l.accn = p.accn", [cik])
        _missed(con, cik, "not in companyfacts yet")
    got["pending"] = con.execute("SELECT count(*) FROM facts_pending").fetchall()[0][0]
    return got


def _load_rows(con: duckdb.DuckDBPyConnection, rows: list[tuple], sha: str, now: datetime) -> None:
    _insert_batch(con, rows, api=(sha, now))


def _missed(con: duckdb.DuckDBPyConnection, cik: int, why: str) -> None:
    con.execute("UPDATE facts_pending SET attempts = attempts + 1, last_error = ? WHERE cik = ?", [why[:300], cik])


def run(con: duckdb.DuckDBPyConnection, sec, today: date, now: datetime | None = None,
        budget_s: float = BUDGET_S, clock: Callable[[], float] = time.monotonic) -> dict:
    now = now or datetime.utcnow()
    t0 = clock()
    d = discover(con, sec, today, now)
    f = fetch(con, sec, now, max(0.0, budget_s - (clock() - t0)), clock)
    return {"discover": dict(d), "fetch": dict(f)}
