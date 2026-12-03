"""M11 Phase 2b (P2-1): cover shares per class, from the latest 10-K or 10-Q instance.

companyfacts drops `dei:EntityCommonStockSharesOutstanding` when it is tagged per share class, so
a multi-class filer has no cover count (Phase 1 reason `no_cover_count`). For each such
quarantined name, two requests: the filing folder's `index.json`, to find its one `*_htm.xml`,
then the instance (the same lookup as M10). Raw files are not kept.

Read, in contexts of the filer itself (entity identifier = its CIK):
- `shares`: each EntityCommonStockSharesOutstanding whose context has exactly one dimension,
  `StatementClassOfStockAxis`, with its member, DEI date (the context's instant) and decimals.
  A count with no class dimension is not a class count. A class count that cannot be used (another
  dimension beside the class, no instant, a value that is not a finite count of zero or more)
  voids the whole read: dropping it would hide a class (review round 2, C2 and C6).
- `symbol`: each TradingSymbol, with its class member whenever its context has the class
  dimension, with or without others (round 2, C4), else member NULL.
Duplicate contexts are kept as rows, so the screen sees any disagreement.

The ledger is `quarantine_checks`, family `m11_cover`, one row per filing:
- `ok`: at least one class count. `not_found`: the instance parsed and has none. `invalid`: a
  class count that cannot be used, with the reason; no rows are kept and the screen never reads
  it. All three are final at this PARSER.
- `error`: a request failed, the index lists no or several `*_htm.xml`, or the response is not a
  well-formed, DTD-free XBRL instance. Retried on every run and listed in the health warnings.

How the screen uses the rows (market cap only in the two proved cases, C2) is in
`src/db/queries.py`, `cover_cls`.
"""
from __future__ import annotations

import math
import xml.etree.ElementTree as ET
from collections import Counter
from datetime import date, datetime

import duckdb

from src.ingestion.filing_text import Sec, _doc_url
from src.ingestion.related_party import _XBRLI, _instance_name, _ns_local, _own, _refuse_dtd
from src.issue_checks import SHARE_ISSUES

FAMILY = "m11_cover"
PARSER = 1
FINAL = ("ok", "not_found", "invalid")   # an `error` row is fetched again
CLASS_AXIS = "StatementClassOfStockAxis"
_XBRLDI = "{http://xbrl.org/2006/xbrldi}"


class InvalidCover(Exception):
    """The instance parsed, but a class count in it cannot be used: the read proves nothing."""


def _contexts(root: ET.Element, cik: int) -> dict[str, tuple[str | None, list[tuple[str, str]], str | None]]:
    """id -> (class member or None, every (dimension, member), instant), for the filer's own contexts.
    The class member is the StatementClassOfStockAxis member, whatever other dimensions there are."""
    out = {}
    for c in root.iter(f"{_XBRLI}context"):
        if not _own((c.findtext(f"{_XBRLI}entity/{_XBRLI}identifier") or "").strip(), cik):
            continue
        dims = [((m.get("dimension") or "").rpartition(":")[2], (m.text or "").strip())
                for m in c.iter(f"{_XBRLDI}explicitMember")]
        dims += [((m.get("dimension") or "").rpartition(":")[2], "typed") for m in c.iter(f"{_XBRLDI}typedMember")]
        member = next((m for d, m in dims if d == CLASS_AXIS), None)
        instant = c.findtext(f"{_XBRLI}period/{_XBRLI}instant")
        out[c.get("id")] = (member, dims, instant.strip() if instant else None)
    return out


def parse_cover(raw: bytes, cik: int) -> tuple[str, list[dict]]:
    """('ok' | 'not_found', rows). Raises on a DTD, malformed XML or a document that is not an
    XBRL instance: the caller stores those as `error`, never as an absent count. Raises
    InvalidCover on a class count that cannot be used (stored as `invalid`)."""
    _refuse_dtd(raw)
    root = ET.fromstring(raw)
    if root.tag != f"{_XBRLI}xbrl":
        raise ValueError(f"not an XBRL instance: root element {root.tag}")
    ctx = _contexts(root, cik)
    rows = []
    for el in root:
        ns, local = _ns_local(el.tag)
        if not ns.startswith("http://xbrl.sec.gov/dei/") or el.get("contextRef") not in ctx:
            continue
        member, dims, instant = ctx[el.get("contextRef")]
        text = (el.text or "").strip()
        if local == "EntityCommonStockSharesOutstanding" and member:
            rows.append({"fact": "shares", "member": member, "shares": _count(text, dims, instant, member),
                         "symbol": None, "dei_date": date.fromisoformat(instant), "decimals": el.get("decimals")})
        elif local == "TradingSymbol" and text:
            rows.append({"fact": "symbol", "member": member, "shares": None, "symbol": text,
                         "dei_date": None, "decimals": None})
    return ("ok" if any(r["fact"] == "shares" for r in rows) else "not_found"), rows


def _count(text: str, dims: list[tuple[str, str]], instant: str | None, member: str) -> float:
    """A class count's value, or InvalidCover."""
    if len(dims) != 1:
        raise InvalidCover(f"{member}: a class count with other dimensions {[d for d, _ in dims if d != CLASS_AXIS]}")
    if not instant:
        raise InvalidCover(f"{member}: a class count with no instant")
    try:
        value = float(text)
    except ValueError:
        raise InvalidCover(f"{member}: class count {text!r} is not a number") from None
    if not math.isfinite(value) or value < 0:
        raise InvalidCover(f"{member}: class count {text!r} is not a count of zero or more")
    return value


def store(con: duckdb.DuckDBPyConnection, cik: int, accn: str, filed: date, status: str,
          error: str | None, rows: list[dict]) -> None:
    """The filing's ledger row and its facts, in one transaction: replaced whole or not at all."""
    con.execute("BEGIN TRANSACTION")
    try:
        con.execute("DELETE FROM cover_shares WHERE cik = ? AND accn = ?", [cik, accn])
        if rows:
            con.executemany("INSERT INTO cover_shares VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                            [(cik, accn, filed, r["fact"], r["member"], r["shares"], r["symbol"], r["dei_date"],
                              r["decimals"]) for r in rows])
        con.execute("INSERT OR REPLACE INTO quarantine_checks VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                    [cik, accn, FAMILY, filed, PARSER, status, error, datetime.now()])
        con.execute("COMMIT")
    except Exception:
        con.execute("ROLLBACK")
        raise


def read_filing(sec: Sec, cik: int, accn: str) -> tuple[str, str | None, list[dict]]:
    """(status, error, rows). Every failure to read the filing is `error`, with the error."""
    try:
        name = _instance_name(sec.get(_doc_url(cik, accn, "index.json")))
        status, rows = parse_cover(sec.get(_doc_url(cik, accn, name)), cik)
    except InvalidCover as e:                       # final: the same bytes give the same answer
        return "invalid", str(e)[:500], []
    except Exception as e:                          # noqa: BLE001 - see docstring
        return "error", f"{type(e).__name__}: {e}"[:500], []
    return status, None, rows


def fetch_cover(con: duckdb.DuckDBPyConnection, sec: Sec, targets: list[tuple[int, str, date]]) -> Counter:
    """Read each target filing (cik, accn, filed) not already complete at this PARSER.
    Returns the statuses written."""
    got: Counter = Counter()
    for cik, accn, filed in targets:
        done = con.execute("SELECT 1 FROM quarantine_checks WHERE cik = ? AND accn = ? AND family = ? "
                           "AND parser >= ? AND list_contains(?, status)",
                           [cik, accn, FAMILY, PARSER, list(FINAL)]).fetchone()
        if done:
            continue
        status, error, rows = read_filing(sec, cik, accn)
        store(con, cik, accn, filed, status, error, rows)
        got[status] += 1
    return got


def targets(rows: list[dict]) -> list[tuple[int, str, date]]:
    """Eligibility (C6): screen rows with status quarantine and a share issue whose reason is
    `no_cover_count`; the filing is the one that check names (the latest 10-K or 10-Q filed by
    as_of). A failed name is never fetched."""
    out = set()
    for r in rows:
        if r["status"] != "quarantine":
            continue
        for c in r.get("issue_checks") or []:
            if c["issue"] in SHARE_ISSUES and c["reason"] == "no_cover_count" and c["accn"]:
                out.add((r["cik"], c["accn"], c["filed"]))
    return sorted(out)
