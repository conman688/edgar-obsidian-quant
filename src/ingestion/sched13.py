"""Schedule 13D and 13G stakes of 5% or more (M12-B7), informational only.

Live facts (SEC, 2026-11-27; ROADMAP item 7):
- No bulk data set: filings are listed in the quarterly form.idx and fetched one by one. The
  form type is the first 17 characters of a line. Each filing is listed twice, under the
  subject company and under the filer; only the submission header says which is which.
- XML filings (SCHEDULE 13D, 13D/A, 13G, 13G/A) are the main form from 2025Q1; structured data
  became mandatory on 2024-12-18. Older 13D filings (SC 13D, SC 13D/A) are HTML or text cover
  pages. Legacy 13G is not loaded (user, 2026-11-27): most 13G(b) stakes repeat 13F.
- Known at the filing date, never the event date: 23 of 99 sampled initial XML 13Ds came more
  than 20 business days after their event.
"""
import html
import re
import xml.etree.ElementTree as ET
from collections.abc import Callable
from datetime import date, datetime

import duckdb

from src.ingestion import form_index
from src.ingestion.form13f import valid_cusip
from src.ingestion.form_index import FILING_URL, FORM_WIDTH, INDEX_URL, FetchStats  # noqa: F401
from src.ingestion.related_party import _refuse_dtd

SCHEMA_VERSION = 1
# form.idx type -> (schedule, amendment, source)
FORMS = {"SCHEDULE 13D": ("13D", False, "xml"), "SCHEDULE 13D/A": ("13D", True, "xml"),
         "SCHEDULE 13G": ("13G", False, "xml"), "SCHEDULE 13G/A": ("13G", True, "xml"),
         "SC 13D": ("13D", False, "text"), "SC 13D/A": ("13D", True, "text")}
COLUMNS = ("accn", "form", "amendment", "form_type", "source", "issuer_cik", "filer_cik", "filer_name", "cusip",
           "event_date", "filed", "accepted", "rule", "persons", "shares", "pct")


# --- parsing --------------------------------------------------------------------------

def _header(raw: str) -> dict:
    hdr = raw[:raw.find("</SEC-HEADER>")]
    subj = re.search(r"SUBJECT COMPANY:.*?CENTRAL INDEX KEY:\s*(\d+)", hdr, re.S)
    by = re.search(r"FILED BY:.*?COMPANY CONFORMED NAME:\s*([^\n]+).*?CENTRAL INDEX KEY:\s*(\d+)", hdr, re.S)
    acc = re.search(r"<ACCEPTANCE-DATETIME>(\d{14})", hdr)
    filed = re.search(r"FILED AS OF DATE:\s*(\d{8})", hdr)
    return {"form_type": re.search(r"CONFORMED SUBMISSION TYPE:\s*([^\n]+)", hdr).group(1).strip(),
            "subject": int(subj.group(1)) if subj else None,
            "filer_cik": int(by.group(2)) if by else None,
            "filer_name": by.group(1).strip() if by else None,
            "accepted": datetime.strptime(acc.group(1), "%Y%m%d%H%M%S") if acc else None,
            "filed": datetime.strptime(filed.group(1), "%Y%m%d").date()}


def _num(v: str | None) -> float | None:
    if v is None:
        return None
    v = v.strip().replace(",", "")
    return float(v) if re.fullmatch(r"\d+(\.\d+)?", v) else None


def _pct_ok(p: float | None) -> bool:
    """A percent of class is 0-100; anything else is a filer or parse error (live: 862,190 shares
    typed into classPercent), read as unknown."""
    return p is not None and 0 <= p <= 100


def _texts(root: ET.Element, *names: str) -> list[str]:
    want = {n.lower() for n in names}
    return [(e.text or "").strip() for e in root.iter() if e.tag.rsplit("}", 1)[-1].lower() in want]


def _parse_xml(doc: str) -> dict:
    raw = doc.encode()
    _refuse_dtd(raw)                    # no entity declaration is ever expanded
    root = ET.fromstring(raw)
    event = (_texts(root, "dateOfEvent", "eventDateRequiresFilingThisStatement") or [""])[0]
    shares = [x for x in map(_num, _texts(root, "aggregateAmountOwned",
                                          "reportingPersonBeneficiallyOwnedAggregateNumberOfShares")) if x is not None]
    pcts = [x for x in map(_num, _texts(root, "percentOfClass", "classPercent")) if _pct_ok(x)]
    issuer = (_texts(root, "issuerCik") or [""])[0]           # issuerCik (13G) and issuerCIK (13D)
    cusips = [c.upper() for c in _texts(root, "issuerCusipNumber", "issuerCUSIP") if c]
    rules = sorted({r.removeprefix("Rule ").strip() for r in _texts(root, "designateRulePursuantThisScheduleFiled") if r})
    return {"issuer_cik": int(issuer) if issuer.isdigit() else None,
            "cusip": cusips[0] if cusips else None,
            "event_date": datetime.strptime(event, "%m/%d/%Y").date() if re.fullmatch(r"\d\d/\d\d/\d{4}", event) else None,
            "rule": ",".join(rules) or None,
            "persons": len(_texts(root, "reportingPersonName")),
            "shares": max(shares) if shares else None, "pct": max(pcts) if pcts else None}


_DATE_FORMATS = ("%B %d, %Y", "%b %d, %Y", "%b. %d, %Y", "%m/%d/%Y", "%m/%d/%y")
_EVENT = re.compile(r"([A-Za-z]+\.? \d{1,2}, \d{4}|\d{1,2}/\d{1,2}/\d{2,4})\s*\(\s*Date of Event", re.I)
_PCT = re.compile(r"PERCENT OF CLASS REPRESENTED BY AMOUNT IN ROW\s*\(?\s*\d+\s*\)?\s*[:.]?\s*"
                  r"(?:\(?13\)?[.:]?\s+(?=\d))?(\d+(?:\.\d+)?)\s*%", re.I)
# The whole number, never a prefix of it, and never the next row's number ("12. CHECK BOX" when
# row 11 is empty; review C2) or a percent. Some filings print the row number after the heading
# ("... PERSON 11 2,466,421"; live: 128 filings read 11): it is skipped when a number follows.
_SHARES = re.compile(r"AGGREGATE AMOUNT BENEFICIALLY OWNED BY EACH REPORTING PERSON\s*[:.]?\s*"
                     r"(?:\(?11\)?[.:]?\s+(?=\d))?(\d[\d,]*(?:\.\d+)?)"
                     r"(?![\d,])(?!\.?\s*(?:CHECK|%))", re.I)
_CUSIP = re.compile(r"CUSIP\s*(?:No\.?|Number|#)?\s*[:.]?\s*([0-9A-Z]{6} ?[0-9A-Z]{2} ?[0-9A-Z])\b")
_PERSON = re.compile(r"NAMES? OF REPORTING PERSONS?", re.I)


def _plain(doc: str) -> str:
    t = html.unescape(re.sub(r"<[^>]+>", " ", doc)).replace("\xa0", " ")
    return re.sub(r"\s+", " ", t)


def _date(s: str) -> date | None:
    s = re.sub(r"\s+,", ",", s.strip())
    for fmt in _DATE_FORMATS:
        try:
            return datetime.strptime(s, fmt).date()
        except ValueError:
            pass
    return None


def _parse_text(doc: str) -> dict:
    """The cover pages of a legacy SC 13D: event date, CUSIP, and per person rows 11 (shares) and
    13 (percent). The largest person's stake stands for the filing: group members repeat it."""
    t = _plain(doc)
    t = re.sub(r"(\d) ,", r"\1,", t)
    ev = _EVENT.search(t)
    cusips = [c.replace(" ", "") for c in _CUSIP.findall(t)]
    cusip = next((c for c in cusips if valid_cusip(c)), None)
    shares = [float(x.replace(",", "")) for x in _SHARES.findall(t)]
    pcts = [p for p in map(float, _PCT.findall(t)) if _pct_ok(p)]
    return {"issuer_cik": None, "cusip": cusip, "event_date": _date(ev.group(1)) if ev else None, "rule": None,
            "persons": len(_PERSON.findall(t)), "shares": max(shares) if shares else None,
            "pct": max(pcts) if pcts else None}


def parse_submission(raw: bytes, accn: str, form_type: str) -> dict | None:
    """One stake row from a full submission (.txt), or None if it has no schedule document."""
    text = raw.decode("utf-8", "replace")
    form, amendment, source = FORMS[form_type]
    h = _header(text)
    if source == "xml":
        m = re.search(r"<XML>\s*(.*?)\s*</XML>", text, re.S)
        if not m or "edgarSubmission" not in m.group(1)[:400]:
            return None
        body = _parse_xml(m.group(1))
    else:
        docs = re.findall(r"<DOCUMENT>\s*<TYPE>([^\n]+)\n(.*?)</DOCUMENT>", text, re.S)
        doc = next((d for t, d in docs if t.strip().upper().startswith("SC 13D")), None)
        if doc is None:
            return None
        body = _parse_text(doc)
    issuer = body.pop("issuer_cik") or h["subject"]
    return {"accn": accn, "form": form, "amendment": amendment, "form_type": form_type, "source": source,
            "issuer_cik": issuer, "filer_cik": h["filer_cik"], "filer_name": h["filer_name"],
            "filed": h["filed"], "accepted": h["accepted"], **body}


# --- index and fetching (shared with Form 144: form_index) ---------------------------

SOURCE = form_index.Source("sched13", frozenset(FORMS), "sched13_stakes", COLUMNS, parse_submission,
                           "no schedule document")


def parse_form_index(text: str) -> list[tuple[str, int, str, date, str]]:
    """(accn, cik, form_type, filed, path) for the FORMS lines of a form.idx."""
    return form_index.parse_form_index(text, SOURCE.forms)


def load_index(con: duckdb.DuckDBPyConnection, quarter: str, text: str, now: datetime | None = None) -> int:
    return form_index.load_index(con, SOURCE, quarter, text, now)


def indexed_quarters(con: duckdb.DuckDBPyConnection) -> set[str]:
    return form_index.indexed_quarters(con, SOURCE)


def pending_filings(con: duckdb.DuckDBPyConnection, limit: int | None = None) -> list[tuple[str, str, str]]:
    return form_index.pending_filings(con, SOURCE, limit)


def fetch_filings(con: duckdb.DuckDBPyConnection, get: Callable[[str], bytes], limit: int | None = None,
                  batch_size: int = 50, progress: Callable[[FetchStats], None] | None = None) -> FetchStats:
    return form_index.fetch_filings(con, SOURCE, get, limit, batch_size, progress)
