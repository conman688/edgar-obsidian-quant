"""M13 step 5: EDGAR's quarterly full index as evidence for the NT and 8-K loads (plan
reports/m13-nt8k-plan-2026-12-04.md, part 1).

`ingest nt8k-index` reads each quarter's form.gz and keeps its NT 10-K, NT 10-Q, 8-K and 8-K/A
lines in `nt8k_index`, with one `nt8k_quarters` row per quarter read. It fetches no filing: the
rows it is compared with come from submissions.zip (`filings_nt`, `filings_8k`). The comparison
is src/nt8k_check.py.

A quarter's evidence is replaced only by a body proved whole (plan part 1, Codex C3): every byte
of the Content-Length, a gzip stream read to its end with its CRC-32 and length checked, the
form.idx header, and every line after the rule parsing into its five fields and dated inside the
quarter. Anything else raises BadIndex and changes nothing.

The plan also asked for a final newline. SEC's form.idx has none: its last line is padded with
spaces (2011q1, 2016q2 and 2026q4, read 2026-12-05). A cut inside a line still fails, because every
line, the last included, must end in its `.txt` path; a cut at a line boundary fails the gzip
trailer.
"""
from __future__ import annotations

import gzip
import hashlib
import re
import zlib
from dataclasses import dataclass
from datetime import date, datetime, timezone
from email.utils import parsedate_to_datetime

import duckdb

from src.db.queries.events import NT_NOTICE_FORMS
from src.ingestion import form_index
from src.ingestion.form_index import quarter_bounds

FIRST_QUARTER = "2011q1"
GZ_URL = "https://www.sec.gov/Archives/edgar/full-index/{year}/QTR{n}/form.gz"
EIGHT_K_FORMS = ("8-K", "8-K/A")
# form.idx type -> the M13 signal whose source it is
SOURCE_OF = {**{f: "late_filing" for f in NT_NOTICE_FORMS}, **{f: "8k_red_flag" for f in EIGHT_K_FORMS}}
# M13 item 9 (survivorship plan 2026-12-08): delisting (Form 25; 25-NSE when the exchange files) and
# deregistration (Form 15). Amendments and the foreign 15F are not exits the plan dates.
EXIT_FORMS = ("25", "25-NSE", "15-12B", "15-12G", "15-15D")


@dataclass(frozen=True)
class Spec:
    """Which form.idx lines a read keeps, and the tables it writes. The body proofs are the same."""
    index_table: str
    quarters_table: str
    forms: frozenset[str]


NT8K = Spec("nt8k_index", "nt8k_quarters", frozenset(SOURCE_OF))
EXITS = Spec("exit_index", "exit_quarters", frozenset(EXIT_FORMS))
# Survivorship re-check C8: an exchange registration under section 12(b) (Form 8-A12B, filed when a
# class lists) dates the start of a listing. The form type does not name the class.
ENTRY_FORMS = ("8-A12B", "8-A12B/A")
LISTINGS = Spec("listing_index", "listing_quarters", frozenset(ENTRY_FORMS))
_RULE = re.compile(r"^Form Type +Company Name +CIK +Date Filed +File Name *\r?\n-{20,}[ \t]*(\r?\n|$)", re.M)
_PATH = re.compile(r"edgar/data/\d+/[0-9-]+\.txt")


class BadIndex(ValueError):
    """A body not proved to be the quarter's whole form.idx: nothing is written."""


class EmptyQuarter(BadIndex):
    """A whole form.idx that lists no filing for a quarter that has ended (SEC's 2012q2-q4 since
    2026-12-05): `ingest nt8k-index` rebuilds the quarter from the daily index instead."""


def verified_text(quarter: str, raw: bytes, headers: dict) -> str:
    """The form.idx text of a form.gz body, or BadIndex."""
    h = {k.lower(): v for k, v in headers.items()}
    if h.get("content-encoding") not in (None, "", "identity"):
        raise BadIndex(f"{quarter}: Content-Encoding {h['content-encoding']!r}: the length proves nothing")
    if h.get("content-length") is None or not str(h["content-length"]).isdigit():
        raise BadIndex(f"{quarter}: no Content-Length")
    if int(h["content-length"]) != len(raw):
        raise BadIndex(f"{quarter}: {len(raw):,} bytes of {int(h['content-length']):,}")
    try:
        text = gzip.decompress(raw).decode("latin-1")
    except (OSError, EOFError, zlib.error) as e:      # BadGzipFile is an OSError
        raise BadIndex(f"{quarter}: not a whole gzip stream ({e})") from e
    check_lines(quarter, text)
    return text


def check_lines(quarter: str, text: str) -> None:
    """BadIndex unless the text is a form.idx whose every line parses and is dated in the quarter."""
    m = _RULE.search(text)
    if not m:
        raise BadIndex(f"{quarter}: not an EDGAR form.idx")
    start, end = quarter_bounds(quarter)
    for i, line in enumerate(form_index.index_lines(text[m.end():])):
        parts = line.rsplit(None, 3)
        ok = len(parts) == 4 and bool(line[:form_index.FORM_WIDTH].strip()) and parts[1].isdigit() \
            and _PATH.fullmatch(parts[3]) is not None
        try:
            filed = date.fromisoformat(parts[2]) if ok else None
        except ValueError:
            filed = None
        if filed is None:
            raise BadIndex(f"{quarter}: line {i + 1} does not parse: {line[:120]!r}")
        if not start <= filed <= end:
            raise BadIndex(f"{quarter}: line {i + 1} is dated {filed}, outside the quarter")


def _last_modified(value: str | None) -> datetime | None:
    try:
        t = parsedate_to_datetime(value) if value else None
    except (TypeError, ValueError):
        return None
    return t.astimezone(timezone.utc).replace(tzinfo=None) if t and t.tzinfo else None


def load_quarter(con: duckdb.DuckDBPyConnection, quarter: str, raw: bytes, headers: dict,
                 fetched_at: datetime, spec: Spec = NT8K) -> int:
    """Replace one quarter's evidence with a whole body, in one transaction; the lines kept.
    indexed_at is the coverage bound (plan part 1, Codex C5): the day after the newest line of
    any form, never later than the fetch. A header-only body for a quarter that has ended raises
    EmptyQuarter (form_index.check_lists_filings)."""
    text = verified_text(quarter, raw, headers)
    try:
        form_index.check_lists_filings(quarter, text, fetched_at)
    except form_index.EmptyIndex as e:
        raise EmptyQuarter(str(e)) from e
    return _store(con, spec, quarter, text, hashlib.sha256(raw).hexdigest(), len(raw),
                  _last_modified({k.lower(): v for k, v in headers.items()}.get("last-modified")),
                  fetched_at, "full-index")


def load_rebuilt(con: duckdb.DuckDBPyConnection, quarter: str, rebuilt, fetched_at: datetime,
                 spec: Spec = NT8K) -> int:
    """load_quarter for a quarter rebuilt from the daily index (daily_index.Rebuilt): its text
    passes the same line checks; gz_sha256 and gz_bytes then describe the daily files read."""
    check_lines(quarter, rebuilt.text)
    try:
        form_index.check_lists_filings(quarter, rebuilt.text, fetched_at)
    except form_index.EmptyIndex as e:
        raise BadIndex(f"daily index: {e}") from e
    return _store(con, spec, quarter, rebuilt.text, rebuilt.sha256, rebuilt.nbytes, rebuilt.last_modified,
                  fetched_at, "daily-index")


def _store(con: duckdb.DuckDBPyConnection, spec: Spec, quarter: str, text: str, sha256: str, nbytes: int,
           last_modified: datetime | None, fetched_at: datetime, source: str) -> int:
    rows = [(quarter, accn, cik, form, filed) for accn, cik, form, filed, _ in
            form_index.parse_form_index(text, spec.forms)]
    bound = min(form_index.covered_until(quarter, text), fetched_at)
    con.begin()
    try:
        con.execute(f"DELETE FROM {spec.index_table} WHERE quarter = ?", [quarter])
        if rows:
            con.executemany(f"INSERT INTO {spec.index_table} VALUES (?, ?, ?, ?, ?)", rows)
        con.execute(f"INSERT OR REPLACE INTO {spec.quarters_table} (quarter, lines, gz_sha256, gz_bytes, last_modified, "
                    "indexed_at, source) VALUES (?, ?, ?, ?, ?, ?, ?)",
                    [quarter, len(rows), sha256, nbytes, last_modified, bound, source])
        con.commit()
    except BaseException:
        con.rollback()
        raise
    return len(rows)


def read_through(con: duckdb.DuckDBPyConnection, spec: Spec = NT8K) -> set[str]:
    """Quarters whose bytes reach their end (no EDGAR business day left after the bound): the
    ingest does not read these again. A quarter rebuilt from the daily index is read again, so its
    quarterly form.gz replaces the rebuild once SEC serves it whole."""
    rebuilt = {q for (q,) in con.execute(f"SELECT quarter FROM {spec.quarters_table} "
                                         "WHERE source = 'daily-index'").fetchall()}
    return form_index.read_through(con, spec.quarters_table) - rebuilt


def fetch(client, quarter: str) -> tuple[bytes, dict]:
    return client.get_exact(GZ_URL.format(year=quarter[:4], n=quarter[-1]))
