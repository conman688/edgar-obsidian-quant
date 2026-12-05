"""M12-A2: Forms 8-K and 8-K/A from submissions.zip, the snapshot `ingest companies` downloads.
M12-B9: NT 10-K and NT 10-Q late-filing notices from the same snapshot, in `filings_nt`, under a
ledger stage of their own (a snapshot whose 8-Ks are loaded still loads its notices).
M13 item 2: S-3 and 424B filings from the same snapshot, in `filings_offering`, under a stage of
their own as well.

Each company file lists its newest filings under `filings.recent` and older ones in paged
files (`filings.files`, CIK##########-submissions-001.json ...) inside the same zip; both are
read. Only the companies `companies` profiles are kept (an SIC code or a ticker), so the
~900k individual filers are skipped. Rows are keyed by (accession, CIK): a replay of the
same snapshot is skipped by the ledger, and a newer snapshot inserts only filings not yet
stored. Filings are never revised in place (an amendment is a new 8-K/A), so stored rows
are not updated.
"""
from __future__ import annotations

import json
import zipfile
from collections import Counter
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo
from pathlib import Path

import duckdb
import pyarrow as pa

from src.db import ledger

SCHEMA_VERSION = 1
STAGE = "filings_8k"
FORMS = ("8-K", "8-K/A")
NT_STAGE = "filings_nt"
NT_FORMS = ("NT 10-K", "NT 10-K/A", "NT 10-Q", "NT 10-Q/A")
# M13 item 2: shelf registrations and Rule 424(b) prospectuses (not 424A, S-1, S-8 or S-3D/S-3MEF).
OFFERING_STAGE = "filings_offering"
SHELF_FORMS = ("S-3", "S-3/A", "S-3ASR")
PROSPECTUS_FORMS = tuple(f"424B{i}" for i in range(1, 9))
OFFERING_FORMS = SHELF_FORMS + PROSPECTUS_FORMS
# The archive's horizon: the newest day by which this many company files had filed (review C2).
# One filer's stray date cannot move it; the live 2026-11-28 archive has 1,466 at its newest day.
DATING_QUORUM = 20
EASTERN = ZoneInfo("America/New_York")
BATCH = 200_000

SCHEMA = pa.schema([
    ("accn", pa.string()), ("cik", pa.int32()), ("form", pa.string()), ("filed", pa.date32()),
    ("accepted", pa.timestamp("us")), ("report_date", pa.date32()), ("items", pa.string()),
    ("primary_doc", pa.string()),
])


def key(sha256: str) -> str:
    return f"submissions@{sha256[:16]}"


def is_loaded(con: duckdb.DuckDBPyConnection, sha256: str | None) -> bool:
    return bool(sha256) and ledger.is_done(con, key(sha256), STAGE, SCHEMA_VERSION)


def nt_is_loaded(con: duckdb.DuckDBPyConnection, sha256: str | None, published: datetime | None = None) -> bool:
    """Notices loaded, and nothing left to gain: either the snapshot is dated, or no usable
    provenance exists to date it (review re-check C4)."""
    if not (sha256 and ledger.is_done(con, key(sha256), NT_STAGE, SCHEMA_VERSION)):
        return False
    return published is None or _dated(con, sha256)


def _dated(con: duckdb.DuckDBPyConnection, sha256: str) -> bool:
    return bool(con.execute("SELECT 1 FROM filings_nt_snapshots WHERE sha256 = ?", [sha256]).fetchall())


def provenance(meta_paths, sha256: str | None) -> datetime | None:
    """SEC's Last-Modified for exactly these bytes, from a download's `.meta.json`: only a JSON
    object whose sha256 matches and whose Last-Modified parses with a time zone. Anything else is
    no provenance, so coverage stays unknown and the notices still load (review re-check C3)."""
    import email.utils
    for meta_path in meta_paths:
        try:
            meta = json.loads(Path(meta_path).read_text())
        except (OSError, ValueError):
            continue
        if not isinstance(meta, dict) or not sha256 or meta.get("sha256") != sha256:
            continue
        raw = meta.get("last_modified")
        if not isinstance(raw, str):
            continue
        try:
            when = email.utils.parsedate_to_datetime(raw)
        except (TypeError, ValueError, IndexError):
            continue
        if when.tzinfo is None:            # no zone: the day would depend on the host
            continue
        return when
    return None


def _date(v) -> date | None:
    return date.fromisoformat(v[:10]) if v else None


def _ts(v) -> datetime | None:
    return datetime.fromisoformat(v.replace("Z", "+00:00")).replace(tzinfo=None) if v else None


def rows_from(cik: int, cols: dict, keep: tuple[str, ...] = FORMS) -> list[tuple]:
    """Rows of the `keep` forms from SEC's column arrays (all arrays are the same length)."""
    out = []
    forms = cols.get("form") or []
    for i, form in enumerate(forms):
        if form not in keep:
            continue
        get = lambda k: (cols.get(k) or [None] * len(forms))[i]   # noqa: E731
        out.append((get("accessionNumber"), cik, form, _date(get("filingDate")), _ts(get("acceptanceDateTime")),
                    _date(get("reportDate")), (get("items") or "").strip() or None, get("primaryDocument") or None))
    return out


class IncompleteSnapshot(RuntimeError):
    """A company file declares an archive page the zip does not hold. SEC's snapshots hold
    every declared page (2026-11-25: 5,435 of 5,435), so this is a broken download."""


def _profiled(doc: dict) -> bool:
    """The rule `reference.load_companies_zip` keeps a company profile by."""
    return str(doc.get("sic") or "").strip().isdigit() or any(doc.get("tickers") or [])


def load_8k_zip(con: duckdb.DuckDBPyConnection, path: Path, sha256: str) -> int:
    """Insert the snapshot's 8-Ks not stored yet. Returns rows inserted (0 when done before)."""
    return _load_zip(con, path, sha256, STAGE, "filings_8k", FORMS)


def load_nt_zip(con: duckdb.DuckDBPyConnection, path: Path, sha256: str,
                published: datetime | None = None) -> int:
    """Insert the snapshot's NT 10-K / NT 10-Q notices not stored yet (M12-B9). `published` is
    the snapshot's provenance (SEC's Last-Modified, matched to this sha256). The snapshot is
    recorded as complete through the day before the earlier of its quorum horizon and that
    publication date (Eastern). With no provenance or no quorum it is not recorded, so counts
    stay unknown; the notices still load (review C2)."""
    return _load_zip(con, path, sha256, NT_STAGE, "filings_nt", NT_FORMS, published)


def load_offering_zip(con: duckdb.DuckDBPyConnection, path: Path, sha256: str) -> int:
    """Insert the snapshot's S-3 and 424B filings not stored yet (M13 item 2). The snapshot's
    date comes from its NT stage (filings_nt_snapshots, same sha256). Each issuer read is recorded
    (filings_offering_read): only those have counts through the snapshot's date (review C1)."""
    return _load_zip(con, path, sha256, OFFERING_STAGE, "filings_offering", OFFERING_FORMS)


def offering_is_loaded(con: duckdb.DuckDBPyConnection, sha256: str | None) -> bool:
    return bool(sha256) and ledger.is_done(con, key(sha256), OFFERING_STAGE, SCHEMA_VERSION)


def _filing_day(v) -> date | None:
    try:
        return date.fromisoformat(v[:10]) if isinstance(v, str) and v else None
    except ValueError:
        return None


def _horizon(newest_by_company: Counter) -> date | None:
    """The newest day such that DATING_QUORUM company files have their newest filing on or after it."""
    seen = 0
    for day in sorted(newest_by_company, reverse=True):
        seen += newest_by_company[day]
        if seen >= DATING_QUORUM:
            return day
    return None


def _load_zip(con: duckdb.DuckDBPyConnection, path: Path, sha256: str, stage: str, table: str,
              keep: tuple[str, ...], published: datetime | None = None) -> int:
    assert table in ("filings_8k", "filings_nt", "filings_offering"), table
    date_only = False
    if ledger.is_done(con, key(sha256), stage, SCHEMA_VERSION):
        # Notices already stored. A snapshot first loaded without provenance is dated now if
        # provenance has since appeared; nothing is inserted again (review re-check C4).
        if table != "filings_nt" or published is None or _dated(con, sha256):
            return 0
        date_only = True
    inserted = 0
    newest = Counter()                  # NT only: each company file's newest filing day
    read: list[int] = []                # offering only: issuers read in full (review C1)
    batch: list[tuple] = []

    def flush() -> None:
        nonlocal inserted
        if not batch:
            return
        rows = pa.Table.from_arrays([pa.array(c, type=f.type) for c, f in zip(zip(*batch), SCHEMA)], schema=SCHEMA)
        con.register("rows_8k", rows)
        try:
            before = con.execute(f"SELECT count(*) FROM {table}").fetchall()[0][0]
            con.execute(f"INSERT OR IGNORE INTO {table} SELECT * FROM rows_8k")
            inserted += con.execute(f"SELECT count(*) FROM {table}").fetchall()[0][0] - before
        finally:
            con.unregister("rows_8k")
        batch.clear()

    con.begin()
    try:
        with zipfile.ZipFile(path) as z:
            names = set(z.namelist())
            for name in sorted(names):
                if not (name.startswith("CIK") and name.endswith(".json") and "-submissions-" not in name):
                    continue
                doc = json.loads(z.read(name))
                if table == "filings_nt":       # every company file dates the archive, profiled or not
                    days = [d for d in map(_filing_day, ((doc.get("filings") or {}).get("recent") or {}).get("filingDate") or [])
                            if d]
                    if days:
                        newest[max(days)] += 1
                if date_only or not _profiled(doc):
                    continue
                cik = int(doc["cik"])
                filings = doc.get("filings") or {}
                batch.extend(rows_from(cik, filings.get("recent") or {}, keep))
                for f in filings.get("files") or []:
                    if f.get("name") not in names:
                        raise IncompleteSnapshot(f"{name} declares {f.get('name')}, which is not in {path.name}")
                    batch.extend(rows_from(cik, json.loads(z.read(f["name"])), keep))
                read.append(cik)
                if len(batch) >= BATCH:
                    flush()
        flush()
        if table == "filings_offering" and read:
            con.executemany("INSERT OR IGNORE INTO filings_offering_read VALUES (?, ?)", [(sha256, c) for c in read])
        horizon = _horizon(newest) if table == "filings_nt" else None
        if horizon and published:
            day = min(horizon, published.astimezone(EASTERN).date())
            con.execute("INSERT OR REPLACE INTO filings_nt_snapshots VALUES (?, ?, ?, now())",
                        [sha256, day - timedelta(days=1), published.astimezone(EASTERN).replace(tzinfo=None)])
        if not date_only:
            ledger.mark(con, key(sha256), stage, SCHEMA_VERSION, "done", sha256, output_ref=f"{table}+={inserted}")
        con.commit()
    except BaseException:
        con.rollback()
        raise
    return inserted
