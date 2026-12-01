"""Shortlist fix 6b: which security each listed symbol is, from the filing's own cover page.

A 10-K or 10-Q cover lists each Section 12(b) security as dei:Security12bTitle with its
dei:TradingSymbol in the same XBRL context: one context per class on StatementClassOfStockAxis, or
the undimensioned context for a single class. Pairing them by context ties each symbol to its own
title in that exact filing (CHS 0000823277-26-000039: CHSCP is "8% Cumulative Redeemable Preferred
Stock" and there is no common stock). companyfacts carries no text facts, so the instance is read
through M10's reader: the filing's index.json, then its one *_htm.xml (DTDs refused).

One `security_reads` row per filing read (status ok | incomplete | not_found | error), and one
`security_covers` row per complete title + symbol pair. `incomplete`: some context has a title
without a symbol or the reverse; the complete pairs are kept, the half is never guessed.
`not_found`: no cover securities (nothing registered under 12(b)). `error` is read again next run.
"""
from __future__ import annotations

import json
import re
import xml.etree.ElementTree as ET
from collections import Counter
from datetime import date, datetime

import duckdb

from src.ingestion.filing_text import Sec, _doc_url, _submissions_url
from src.ingestion.related_party import _instance_name, _ns_local, _refuse_dtd, _XBRLI

FORMS = ("10-K", "10-K/A", "10-Q", "10-Q/A", "10-KT")
FINAL = ("ok", "incomplete", "not_found")
PARSER = 4                  # 2: titles from the 2026-11-30 full read; 3: contexts checked, rights
                            # only (Codex C3, C4); 4: 'conflict' (C5). Older reads are read again

_RIGHTS = re.compile(r"\bwarrants?\b|\brights\b|\bjunior\s+participating\s+preferred\b", re.I)
_DEBT = re.compile(r"\bnotes?\b|\bdebentures?\b|\bbonds?\b|\bdue\s+(\w+\s+)?(\d{1,2},?\s+)?\d{4}\b", re.I)
_PREFERRED = re.compile(r"\bpreferred\b|\bpref\b", re.I)
# "Units, each consisting of ..." (a SPAC unit); corporate or tangible equity units (mandatory
# convertibles: a purchase contract with a note or share, not the common).
_UNITS_FIRST = re.compile(r"^\s*units\b|\b(corporate|tangible\s+equity|equity\s+security)\s+units\b", re.I)
_COMMON = re.compile(
    r"\bcommon\s+(stock|shares?|units?)\b|\bordinary\s+shares?\b|\bcommon\b|"
    r"\bdepositary\s+(shares|units)\b|\bregistered\s+shares\b|\bsubordinate\s+voting\s+shares\b|"
    r"\bbeneficial\s+interests?\b|\b(limited\s+partner(ship)?|limited\s+liability\s+company)\s+interests?\b|"
    r"\bclass\s+[a-z]\s+shares\b|^\s*shares\b|\bcapital\s+stock\b", re.I)


def kind_of(title: str) -> str:
    """preferred | other | common | unknown, in this order (titles from the 2026-11-30 full read):
    rights and warrants ("Preferred Stock Purchase Rights", "Junior Participating Preferred" are a
    rights plan), then debt (notes, bonds, "due 2066"), then preferred, then a unit that is not
    equity ("Units, each consisting of ..."), then common equity in its many forms (common stock,
    common units of a partnership, ordinary or registered shares, shares of a SPAC "included as
    part of the units", ADSs of ordinary shares, beneficial interests), else unknown."""
    if _RIGHTS.search(title) or _DEBT.search(title):
        return "other"
    if _PREFERRED.search(title):
        return "preferred"
    if _UNITS_FIRST.search(title):
        return "other"
    if _COMMON.search(title):
        return "common"
    return "unknown"


# Rights that trade attached to the common under its symbol: "Preferred Stock Purchase Rights" (RGS)
# or the rights plan's "Junior Participating Preferred" (AVO). Not warrants.
_ATTACHED_RIGHTS = re.compile(r"\brights\b|\bjunior\s+participating\s+preferred\b", re.I)


def _contexts(root: ET.Element, cik: int) -> set[str]:
    """Ids of the instance's contexts whose entity is this issuer (scheme http://www.sec.gov/CIK)."""
    out = set()
    for ctx in root.iter(f"{_XBRLI}context"):
        ident = ctx.find(f"{_XBRLI}entity/{_XBRLI}identifier")
        if (ident is not None and ident.get("scheme") == "http://www.sec.gov/CIK"
                and (ident.text or "").strip().isdigit() and int(ident.text) == cik and ctx.get("id")):
            out.add(ctx.get("id"))
    return out


def symbol_kind(titles: set[str]) -> str:
    """The kind of one symbol listed under these titles. Rights attached to the common (RGS, AVO)
    leave it common (Codex C3: rights only, not notes, warrants or units). Two or more known kinds
    otherwise are a proven 'conflict' about what the symbol is, which blocks (Codex C5); an
    unclassified title beside one known kind is only 'unknown'."""
    kinds = {kind_of(t) for t in titles}
    if len(kinds) == 1:
        return kinds.pop()
    rest = {t for t in titles if kind_of(t) != "common"}
    attached = bool(rest) and all(_ATTACHED_RIGHTS.search(t) and kind_of(t) == "other"
                                  and not re.search(r"\bwarrants?\b", t, re.I) and not _DEBT.search(t)
                                  for t in rest)
    if "common" in kinds and attached:
        return "common"
    return "conflict" if len(kinds - {"unknown"}) >= 2 else "unknown"


def cover_securities(raw: bytes, cik: int) -> tuple[str, list[tuple[str, str, str]]]:
    """(status, [(symbol, title, kind)]) from the XBRL instance of a filing by `cik`. Raises on a
    DTD, malformed XML or a document that is not an instance.
    A title and a symbol pair only inside one context that exists and names this issuer (Codex C4).
    Anything else is a half: a fact with no context or an unknown one, another entity's context, a
    context with only one of the two, or one with conflicting values for either. Halves make the
    read `incomplete` and are never paired by guess."""
    _refuse_dtd(raw)
    root = ET.fromstring(raw)
    if root.tag != f"{_XBRLI}xbrl":
        raise ValueError(f"not an XBRL instance: root element {root.tag}")
    own = _contexts(root, cik)
    by: dict[str, dict[str, set[str]]] = {}
    half = False
    for el in root:
        ns, local = _ns_local(el.tag)
        if ns.startswith("http://xbrl.sec.gov/dei/") and local in ("Security12bTitle", "TradingSymbol"):
            ref = el.get("contextRef")
            if ref not in own:
                half = True
                continue
            by.setdefault(ref, {}).setdefault(local, set()).add(" ".join((el.text or "").split()))
    titles: dict[str, set[str]] = {}
    for d in by.values():
        ts, ss = d.get("Security12bTitle", set()) - {""}, d.get("TradingSymbol", set()) - {""}
        if len(ts) == 1 and len(ss) == 1:
            titles.setdefault(next(iter(ss)), set()).add(next(iter(ts)))
        else:
            half = True
    if not titles and not half:
        return "not_found", []
    rows = [(symbol, " | ".join(sorted(ts)), symbol_kind(ts)) for symbol, ts in sorted(titles.items())]
    return ("incomplete" if half else "ok"), rows


def store(con: duckdb.DuckDBPyConnection, cik: int, accn: str, filed: date, status: str,
          rows: list[tuple[str, str, str]], error: str | None) -> None:
    """One filing's read, replacing an earlier read of it, as one transaction."""
    con.begin()
    try:
        con.execute("DELETE FROM security_covers WHERE cik = ? AND accn = ?", [cik, accn])
        if rows:                                    # not_found and error reads have none
            con.executemany("INSERT INTO security_covers VALUES (?, ?, ?, ?, ?)",
                            [(cik, accn, s, t, k) for s, t, k in rows])
        con.execute("INSERT OR REPLACE INTO security_reads VALUES (?, ?, ?, ?, ?, ?, ?)",
                    [cik, accn, filed, status, error, datetime.now(), PARSER])
        con.commit()
    except BaseException:
        con.rollback()
        raise


def is_final(con: duckdb.DuckDBPyConnection, cik: int, accn: str) -> bool:
    """Read under the current PARSER with a final status: not read again."""
    return bool(con.execute("SELECT 1 FROM security_reads WHERE cik = ? AND accn = ? AND parser >= ? "
                            "AND list_contains(?, status)", [cik, accn, PARSER, list(FINAL)]).fetchall())


def latest_report(payload: bytes, as_of: date) -> dict | None:
    """The newest 10-K or 10-Q (amendments included) filed on or before as_of."""
    recent = json.loads(payload)["filings"]["recent"]
    for form, accn, filed in zip(recent["form"], recent["accessionNumber"], recent["filingDate"]):
        if form in FORMS and date.fromisoformat(filed) <= as_of:
            return {"form": form, "accn": accn, "filed": date.fromisoformat(filed)}
    return None


def fetch(con: duckdb.DuckDBPyConnection, sec: Sec, ciks: list[int], as_of: date) -> Counter:
    """Read the cover of each company's latest 10-K or 10-Q. A filing with a final read is not
    read again; an `error` read is. Every failure is stored as `error`, never as an answer."""
    got: Counter = Counter()
    for cik in sorted(ciks):
        try:
            f = latest_report(sec.get(_submissions_url(cik)), as_of)
        except Exception as e:                      # noqa: BLE001 - stored, retried
            got["error"] += 1
            continue
        if f is None:
            got["no_report"] += 1
            continue
        if is_final(con, cik, f["accn"]):
            got["kept"] += 1
            continue
        try:
            raw = sec.get(_doc_url(cik, f["accn"], _instance_name(sec.get(_doc_url(cik, f["accn"], "index.json")))))
            status, rows = cover_securities(raw, cik)
            error = None
        except Exception as e:                      # noqa: BLE001 - see docstring
            status, rows, error = "error", [], f"{type(e).__name__}: {e}"[:500]
        store(con, cik, f["accn"], f["filed"], status, rows, error)
        got[status] += 1
    return got
