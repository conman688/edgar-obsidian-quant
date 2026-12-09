"""A quarter's form.idx rebuilt from EDGAR's daily index, for a quarter whose quarterly form.idx SEC
serves header only (2012q2-q4 since its 2026-12-05 regeneration; form_index.EmptyIndex).

EDGAR publishes one form file a business day (daily-index/{year}/QTR{n}/form.YYYYMMDD.idx, .idx.gz
from 2013). A daily file lists what was disseminated that day, so it can carry lines dated earlier:
the quarter is rebuilt from the daily files of the quarter and of the next one, keeping each filing
(form, CIK, path) once, as the latest file lists it, when that date is in the quarter. Checked against the whole quarterly files of 2011q4 and 2012q1
(2026-12-08): every NT 10-K, NT 10-Q, 8-K and 8-K/A line is there; the extra lines are filings SEC
has since removed (5 and 6), which the quarterly file no longer lists. For SC 13D/13G the rebuild
misses 2 of 36,694 lines in 2012q1 (amendments filed in 2015, dated 2012-02-02).

Proved whole or refused (nt8k_index.BadIndex), as a quarterly body is:
- every EDGAR business day of both quarters has a daily form file (through yesterday, for a next
  quarter still running), except a closure listed in CLOSED;
- each file's ETag is the MD5 of the file as stored (true of all 62 files of 2012q1), the
  transfer's Content-Length and gzip trailer hold when it is gzipped, and so does the file's own
  gzip trailer for .idx.gz;
- every line after the column rule parses: form, CIK, an eight-digit date, an edgar/data path.
The result is rendered as a quarterly form.idx, so the ingests read it unchanged.
"""
from __future__ import annotations

import gzip
import hashlib
import json
import re
import zlib
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from src.db.calendar import edgar_holidays
from src.ingestion import form_index
from src.ingestion.form_index import quarter_bounds
from src.ingestion.nt8k_index import _PATH, BadIndex, _last_modified

DIR_URL = "https://www.sec.gov/Archives/edgar/daily-index/{year}/QTR{n}/"
# Business days with no daily file because EDGAR disseminated nothing: filings dated that day are
# listed in the next file (214 dated 2012-12-24 are in form.20121226.idx).
CLOSED = {date(2012, 12, 24): "federal closure, Executive Order 13631"}
_NAME = re.compile(r"form\.(\d{8})\.idx(\.gz)?")
_RULE = re.compile(r"^-{20,}[ \t]*\r?\n", re.M)
_COLUMNS = re.compile(r"^(Form Type +)Company Name", re.M)
_HEADER = ("Description:           Form Index of EDGAR Dissemination Feed, rebuilt from the daily index\n"
           "Comments:              rebuilt from {files} daily-index form files ({first} to {last})\n\n\n\n"
           "Form Type   Company Name                                                  CIK         Date Filed  File Name\n"
           + "-" * 141 + "\n")


@dataclass(frozen=True)
class Rebuilt:
    text: str                         # the quarter's form.idx
    sha256: str                       # of the daily files as stored, in the order read
    nbytes: int                       # their total size
    last_modified: datetime | None    # the newest Last-Modified (UTC) among them
    files: int


def _next(quarter: str) -> str:
    y, n = int(quarter[:4]), int(quarter[-1])
    return f"{y + 1}q1" if n == 4 else f"{y}q{n + 1}"


def _files(client, quarter: str, through: date) -> list[tuple[str, str]]:
    """(url, name) of the quarter's daily form files, oldest first; BadIndex if a business day up
    to `through` has none."""
    url = DIR_URL.format(year=quarter[:4], n=quarter[-1])
    items = json.loads(client.get(url + "index.json"))["directory"]["item"]
    days = {}
    for name in (i["name"] for i in items):
        m = _NAME.fullmatch(name)
        if m:
            days[datetime.strptime(m[1], "%Y%m%d").date()] = name
    start, end = quarter_bounds(quarter)
    hol = set(edgar_holidays(start.year))
    d = start
    while d <= min(end, through):
        if d.weekday() < 5 and d not in hol and d not in CLOSED and d not in days:
            raise BadIndex(f"{quarter}: no daily form file for {d}: the daily index is not whole")
        d += timedelta(days=1)
    return [(url + days[d], days[d]) for d in sorted(days)]


def _body(client, url: str, name: str, quarter: str) -> tuple[bytes, str, datetime | None]:
    """The file as stored, its text, and its Last-Modified; BadIndex unless proved whole."""
    raw, headers = client.get_exact(url)
    h = {k.lower(): v for k, v in headers.items()}
    if str(h.get("content-length", len(raw))) != str(len(raw)):
        raise BadIndex(f"{quarter}: {name}: {len(raw):,} bytes of {h['content-length']}")
    try:
        enc = h.get("content-encoding") or "identity"
        if enc not in ("identity", "gzip"):
            raise BadIndex(f"{quarter}: {name}: Content-Encoding {enc!r}")
        stored = gzip.decompress(raw) if enc == "gzip" else raw
        tag = h.get("etag", "").removeprefix("W/").strip('"')
        if not tag:
            raise BadIndex(f"{quarter}: {name}: no ETag: the file cannot be proved whole")
        if tag != hashlib.md5(stored).hexdigest():
            raise BadIndex(f"{quarter}: {name}: ETag {tag} is not the MD5 of the {len(stored):,} bytes read")
        text = (gzip.decompress(stored) if name.endswith(".gz") else stored).decode("latin-1")
    except (OSError, EOFError, zlib.error) as e:       # BadGzipFile is an OSError
        raise BadIndex(f"{quarter}: {name}: not a whole gzip stream ({e})") from e
    return stored, text, _last_modified(h.get("last-modified"))


def _lines(text: str, name: str, quarter: str):
    """(form, name, cik, filed, path) for each line of a daily form file."""
    head = _COLUMNS.search(text)        # "by Form Type" in the Description line is not it
    rule = _RULE.search(text, head.end()) if head else None
    if rule is None:
        raise BadIndex(f"{quarter}: {name}: not an EDGAR daily form index")
    width = len(head[1])
    for i, line in enumerate(form_index.index_lines(text[rule.end():])):
        if not line.strip():
            continue
        form, parts = line[:width].strip(), line[width:].rsplit(None, 3)
        company, rest = (parts[0], parts[1:]) if len(parts) == 4 else ("", parts)
        try:
            ok = bool(form) and len(rest) == 3 and rest[0].isdigit() and len(rest[1]) == 8 \
                and _PATH.fullmatch(rest[2]) is not None
            filed = datetime.strptime(rest[1], "%Y%m%d").date() if ok else None
        except ValueError:
            filed = None
        if filed is None or len(form) >= form_index.FORM_WIDTH:
            raise BadIndex(f"{quarter}: {name}: line {i + 1} does not parse: {line[:120]!r}")
        yield form, company.strip(), int(rest[0]), filed, rest[2]


def rebuild(client, quarter: str, now: datetime) -> Rebuilt:
    """The quarter's form.idx from the daily form files of the quarter and the next one."""
    start, end = quarter_bounds(quarter)
    if end >= now.date():
        raise BadIndex(f"{quarter} has not ended: its daily index is still growing")
    yesterday = now.date() - timedelta(days=1)
    files = _files(client, quarter, end) + _files(client, _next(quarter), yesterday)
    digest, nbytes, newest, latest = hashlib.sha256(), 0, None, {}
    for url, name in files:
        stored, text, modified = _body(client, url, name, quarter)
        digest.update(stored)
        nbytes += len(stored)
        newest = max(newest, modified) if newest and modified else newest or modified
        # Files are read oldest first. EDGAR lists a filing again when its date is corrected, and the
        # quarterly form.idx carries the later date (all 16 such filings of 2012q1): the latest
        # file's line wins, and it counts in this quarter only if that date is in it.
        for form, company, cik, filed, path in _lines(text, name, quarter):
            latest[(form, cik, path)] = (filed, company)
    # A space after the name and the CIK even when they fill their columns: lines are read from the right.
    lines = [f"{form:<17}{company:<61} {cik:<11} {filed.isoformat()}  {path}"
             for (form, cik, filed, path), company in sorted(
                 ((form, cik, filed, path), company) for (form, cik, path), (filed, company) in latest.items()
                 if start <= filed <= end)]
    text = _HEADER.format(files=len(files), first=files[0][1] if files else "-",
                          last=files[-1][1] if files else "-") + "".join(line + "\n" for line in lines)
    return Rebuilt(text, digest.hexdigest(), nbytes, newest, len(files))
