"""Filings listed one by one in EDGAR's quarterly form.idx and fetched as full submissions:
Schedules 13D/13G (M12-B7) and Form 144 (M12-B8).

Each source has four tables, named by its prefix: `{prefix}_index` (one row per listed
accession and CIK; a filing is listed under each company it names), `{prefix}_quarters` (each
quarter read, and when), `{prefix}_filings` (the fetch ledger: done, skipped or failed) and its
own table of parsed rows. Counts are known only for dates the index covers; see
queries.index_known_sql.
"""
import re
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime, timedelta

import duckdb

FILING_URL = "https://www.sec.gov/Archives/{path}"
FORM_WIDTH = 17                         # the form type is the first 17 characters of a line
PREFIXES = ("sched13", "form144")       # table names are built from these only
# The column header and rule every form.idx has, before its first line.
_HEADER = re.compile(r"^Form Type +Company Name +CIK +Date Filed +File Name *\r?\n-{20,}", re.M)


@dataclass(frozen=True)
class Source:
    prefix: str                          # in PREFIXES
    forms: frozenset[str]                # form.idx types loaded
    table: str                           # parsed rows, keyed by accn
    columns: tuple[str, ...]
    parse: Callable[[bytes, str, str], dict | None]    # (raw, accn, form_type) -> row, or None to skip
    empty: str                           # the ledger's reason when parse returns None

    def __post_init__(self):
        assert self.prefix in PREFIXES, self.prefix


@dataclass
class FetchStats:
    pending: int = 0
    done: int = 0
    skipped: int = 0
    failed: int = 0
    seconds: float = 0.0


_LINE_DATE = re.compile(r"\s(\d{4}-\d{2}-\d{2})\s+edgar/\S+\s*$", re.M)


def is_form_index(text: str) -> bool:
    return bool(_HEADER.search(text))


def newest_filed(text: str) -> date | None:
    """The newest Date Filed on any line of a form.idx, whatever the form: how far these bytes reach.
    When they were fetched proves nothing about that (shortlist fix 5, Codex C1)."""
    return max((date.fromisoformat(m) for m in _LINE_DATE.findall(text)), default=None)


def quarter_bounds(quarter: str) -> tuple[date, date]:
    """A quarter's first and last day."""
    start = date(int(quarter[:4]), 3 * int(quarter[-1]) - 2, 1)
    after = date(start.year + 1, 1, 1) if start.month == 10 else date(start.year, start.month + 3, 1)
    return start, after - timedelta(days=1)


class EmptyIndex(ValueError):
    """A form.idx listing no filing for a quarter that has ended: not that quarter's index. The
    ingests then rebuild the quarter from EDGAR's daily index (src/ingestion/daily_index.py)."""


def check_lists_filings(quarter: str, text: str, now: datetime) -> None:
    """Raise when a form.idx lists no filing (of any form) for a quarter that ended before `now`.
    EDGAR takes thousands of filings a day, so that body is not the quarter's index: SEC served
    2012q2-q4 header only from its 2026-12-05 regeneration, and read as 0 lines it deleted those
    quarters' rows. A quarter still running may list none yet."""
    end = quarter_bounds(quarter)[1]
    if newest_filed(text) is None and end < now.date():
        raise EmptyIndex(f"{quarter}: the form.idx lists no filing, and the quarter ended {end}: "
                         "not its index; nothing changed")


def covered_until(quarter: str, text: str) -> datetime:
    """The index lists the filings before this moment: the day after its newest line, or the
    quarter's start when it has none."""
    newest = newest_filed(text)
    if newest is None:
        return datetime(int(quarter[:4]), 3 * int(quarter[-1]) - 2, 1)
    return datetime.combine(newest + timedelta(days=1), datetime.min.time())


def index_lines(text: str) -> list[str]:
    """The lines of a form.idx. Only \n ends one: str.splitlines() also splits on \x85, \x0b,
    \x0c and \x1c-\x1e, which a UTF-8 company name read as latin-1 can hold ('Å' is c3 85)."""
    lines = text.split("\n")
    if lines and lines[-1] == "":
        lines.pop()
    return [line.removesuffix("\r") for line in lines]


def parse_form_index(text: str, forms: frozenset[str]) -> list[tuple[str, int, str, date, str]]:
    """(accn, cik, form_type, filed, path) for the lines of a form.idx whose type is in forms."""
    out = []
    for line in index_lines(text):
        form = line[:FORM_WIDTH].strip()
        if form not in forms:
            continue
        _, cik, filed, path = line.rsplit(None, 3)
        accn = path.rsplit("/", 1)[1].removesuffix(".txt")
        out.append((accn, int(cik), form, date.fromisoformat(filed), path))
    return out


def load_index(con: duckdb.DuckDBPyConnection, src: Source, quarter: str, text: str,
               now: datetime | None = None) -> int:
    """Replace one quarter's lines. The quarter is covered up to the day after the newest line of
    any form in these bytes, never later than `now` (when it was read): the fetch clock proves
    nothing about how far a stale snapshot reaches (Codex #61 C1). Bytes with no line cover none of
    the quarter. Counts are unknown past that until the quarter is read again.
    A body that is not a form.idx (an HTML error page served with 200) raises before anything is
    changed: read as 0 lines, it would delete the quarter and pass false zeros (review M12-B8). So
    does a header-only body for a quarter that has ended (check_lists_filings)."""
    if not _HEADER.search(text):
        raise ValueError(f"{src.prefix} {quarter}: the response is not an EDGAR form.idx")
    now = now or datetime.now()
    check_lists_filings(quarter, text, now)
    rows = [(quarter, *r) for r in parse_form_index(text, src.forms)]
    con.begin()
    try:
        con.execute(f"DELETE FROM {src.prefix}_index WHERE quarter = ?", [quarter])
        if rows:                        # a quarter can list none of the forms
            con.executemany(f"INSERT OR IGNORE INTO {src.prefix}_index VALUES (?, ?, ?, ?, ?, ?)", rows)
        con.execute(f"INSERT OR REPLACE INTO {src.prefix}_quarters VALUES (?, ?, ?)",
                    [quarter, len(rows), min(covered_until(quarter, text), now)])
        con.commit()
    except BaseException:
        con.rollback()
        raise
    return len(rows)


def indexed_quarters(con: duckdb.DuckDBPyConnection, src: Source) -> set[str]:
    """Quarters read through their end: no EDGAR business day (a weekday not in edgar_holidays)
    from the coverage bound to the quarter's last day. The bounded ingest skips these and reads
    every other quarter again, a stale or partial snapshot included (Codex, #61 C1 follow-up)."""
    return read_through(con, f"{src.prefix}_quarters")


def read_through(con: duckdb.DuckDBPyConnection, table: str) -> set[str]:
    """indexed_quarters for any table of (quarter, ..., indexed_at): also nt8k_quarters and exit_quarters."""
    assert table in tuple(f"{p}_quarters" for p in PREFIXES) + ("nt8k_quarters", "exit_quarters", "listing_quarters"), table
    return {r[0] for r in con.execute(f"""
        SELECT quarter FROM (
            SELECT quarter, CAST(indexed_at AS DATE) AS read_on,
                   CAST(make_date(CAST(left(quarter, 4) AS INTEGER), 3 * CAST(right(quarter, 1) AS INTEGER) - 2, 1)
                        + INTERVAL 3 MONTH - INTERVAL 1 DAY AS DATE) AS q_end
            FROM {table}) q
        WHERE NOT EXISTS (SELECT 1 FROM (SELECT CAST(unnest(generate_series(
                              CAST(q.read_on AS TIMESTAMP), CAST(q.q_end AS TIMESTAMP), INTERVAL 1 DAY)) AS DATE) AS d)
                          WHERE isodow(d) < 6 AND d NOT IN (SELECT day FROM edgar_holidays))""").fetchall()}


def pending_filings(con: duckdb.DuckDBPyConnection, src: Source,
                    limit: int | None = None) -> list[tuple[str, str, str]]:
    """Indexed filings that list a priced company and are not loaded yet. The path is a priced
    company's when one is listed, else any listed one."""
    p = src.prefix
    return con.execute(f"""
        SELECT i.accn, arg_min(i.path, i.cik NOT IN (SELECT cik FROM price_status)), min(i.form_type)
        FROM {p}_index i
        WHERE i.accn IN (SELECT accn FROM {p}_index WHERE cik IN (SELECT cik FROM price_status))
          AND i.accn NOT IN (SELECT accn FROM {p}_filings WHERE status IN ('done', 'skipped'))
        GROUP BY i.accn ORDER BY min(i.filed), i.accn {f'LIMIT {int(limit)}' if limit else ''}
    """).fetchall()


def is_submission(raw: bytes, accn: str) -> bool:
    """Whether a body is the whole submission of `accn`: an SEC header naming that accession,
    and the closing </SEC-DOCUMENT> (a body cut short would read as "no XML"; review M12-B8 C1).
    Filings to about 2010 wrap it in a "-----BEGIN PRIVACY-ENHANCED MESSAGE-----" envelope,
    which ends after the close. All 1,234 sampled real submissions (2001-2026) pass."""
    head = raw[:4000].decode("latin-1")
    return ("<SEC-DOCUMENT>" in head and b"</SEC-DOCUMENT>" in raw[-1000:]
            and re.search(rf"ACCESSION NUMBER:\s*{re.escape(accn)}\s", head) is not None)


def fetch_filings(con: duckdb.DuckDBPyConnection, src: Source, get: Callable[[str], bytes],
                  limit: int | None = None, batch_size: int = 50,
                  progress: Callable[[FetchStats], None] | None = None) -> FetchStats:
    """Fetch and store pending filings. Each batch commits on its own, so a stopped run resumes
    where it left off; failures are retried on the next run."""
    t0, stats = time.monotonic(), FetchStats()
    todo = pending_filings(con, src, limit)
    stats.pending = len(todo)
    for i in range(0, len(todo), batch_size):
        rows, ledger_rows = [], []
        for accn, path, form_type in todo[i:i + batch_size]:
            now = datetime.now()
            try:
                raw = get(FILING_URL.format(path=path))
                if not is_submission(raw, accn):
                    # A 200 body that is not this filing (an upstream HTML error page): a skip
                    # would be permanent and read as a known 0, so it fails and is retried.
                    raise ValueError(f"{accn}: the response is not the SEC submission")
                r = src.parse(raw, accn, form_type)
                if r is None:
                    ledger_rows.append((accn, "skipped", src.empty, now))
                    stats.skipped += 1
                    continue
                rows.append(r)
                ledger_rows.append((accn, "done", None, now))
                stats.done += 1
            except Exception as e:
                if getattr(getattr(e, "response", None), "status_code", None) == 404:
                    # SEC no longer serves it (live: 0000940180-01-500261): retrying never helps,
                    # and a pending filing holds coverage back.
                    ledger_rows.append((accn, "skipped", "404 at SEC", now))
                    stats.skipped += 1
                    continue
                ledger_rows.append((accn, "failed", repr(e)[:300], now))
                stats.failed += 1
        con.begin()
        try:
            if rows:
                ph = ",".join("?" * len(src.columns))
                con.executemany(f"INSERT OR REPLACE INTO {src.table} ({','.join(src.columns)}) VALUES ({ph})",
                                [[r[c] for c in src.columns] for r in rows])
            con.executemany(f"INSERT OR REPLACE INTO {src.prefix}_filings VALUES (?, ?, ?, ?)", ledger_rows)
            con.commit()
        except BaseException:
            con.rollback()
            raise
        if progress:
            progress(stats)
    stats.seconds = time.monotonic() - t0
    return stats
