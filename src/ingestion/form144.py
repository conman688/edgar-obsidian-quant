"""Form 144 notices of proposed sales by affiliates (M12-B8), informational only.

Live facts (SEC, 2026-11-28; ROADMAP item 8):
- No bulk data set (SEC's Insider Transactions Data Sets cover Forms 3, 4 and 5 only): filings
  are listed in the quarterly form.idx and fetched one by one, as for 13D/13G (form_index).
- XML era only (user, 2026-11-28): electronic filing in full from 2023-05-01, when weekly
  notices went from about 250 to 645. Earlier EDGAR holds 40-100 a quarter, HTML before 2022Q4.
- The submission header names SUBJECT COMPANY (the issuer) and REPORTING-OWNER (the seller).
  The XML filer CIK is a filing agent's in 23 of 280 sampled notices, so the seller comes from
  the header. The XML issuer CIK equals the subject CIK in 280 of 280 (one without zeros).
- Known at the filing date: the approximate sale date equals it in 268 of 280.
"""
import re
import xml.etree.ElementTree as ET
from collections.abc import Callable
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

import duckdb

from src.ingestion import form_index
from src.ingestion.form_index import FetchStats
from src.ingestion.related_party import _refuse_dtd

SCHEMA_VERSION = 1
FORMS = {"144": False, "144/A": True}          # form.idx type -> amendment
FIRST_QUARTER = "2023q2"
COLUMNS = ("accn", "form_type", "amendment", "previous_accn", "issuer_cik", "seller_cik", "seller_name",
           "relationships", "filed", "accepted", "units", "market_value", "units_outstanding",
           "approx_sale_date", "plan_adopted", "acquired_how")


def _header(raw: str) -> dict:
    hdr = raw[:raw.find("</SEC-HEADER>")]
    owner = re.search(r"REPORTING-OWNER:.*?COMPANY CONFORMED NAME:\s*([^\n]+).*?CENTRAL INDEX KEY:\s*(\d+)", hdr, re.S)
    subj = re.search(r"SUBJECT COMPANY:.*?CENTRAL INDEX KEY:\s*(\d+)", hdr, re.S)
    acc = re.search(r"<ACCEPTANCE-DATETIME>(\d{14})", hdr)
    filed = re.search(r"FILED AS OF DATE:\s*(\d{8})", hdr)
    return {"subject": int(subj.group(1)) if subj else None,
            "seller_cik": int(owner.group(2)) if owner else None,
            "seller_name": owner.group(1).strip() if owner else None,
            "accepted": datetime.strptime(acc.group(1), "%Y%m%d%H%M%S") if acc else None,
            "filed": datetime.strptime(filed.group(1), "%Y%m%d").date()}


def _texts(root: ET.Element, name: str) -> list[str]:
    return [(e.text or "").strip() for e in root.iter() if e.tag.rsplit("}", 1)[-1] == name]


def _dec(v: str) -> Decimal | None:
    try:
        return Decimal(v.replace(",", "").replace("$", "").strip())
    except InvalidOperation:
        return None


def _date(v: str) -> date | None:
    try:
        return datetime.strptime(v.strip(), "%m/%d/%Y").date()
    except ValueError:
        return None


def _sum(values: list[Decimal | None]) -> Decimal | None:
    known = [v for v in values if v is not None]
    return sum(known, Decimal(0)) if known else None


MAX_VALUE = Decimal("1e16")            # DECIMAL(18, 2) holds up to 9,999,999,999,999,999.99


def _market_value(texts: list[str]) -> Decimal | None:
    """The summed aggregate market value, in cents. NaN, Infinity or a sum past DECIMAL(18, 2)
    raises, so that notice fails and is retried (review C3): inserted, it aborted the whole batch.
    Rounded half away from zero first, as DuckDB's cast does (ROUND_HALF_UP in Python), so
    9999999999999999.995 is out of range and 9999999999999999.994 stores as ...99.99."""
    v = _sum([_dec(x) for x in texts])
    if v is None:
        return None
    if v.is_finite() and abs(v) < MAX_VALUE:       # quantize needs the digits to fit
        v = v.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    if not (v.is_finite() and abs(v) < MAX_VALUE):
        raise ValueError(f"market value {v} is not a storable amount")
    return v


def _parse_xml(doc: str) -> dict:
    raw = doc.encode()
    _refuse_dtd(raw)                    # no entity declaration is ever expanded
    root = ET.fromstring(raw)
    issuer = (_texts(root, "issuerCik") or [""])[0]
    units = _sum([_dec(v) for v in _texts(root, "noOfUnitsSold")])
    outstanding = [d for d in map(_dec, _texts(root, "noOfUnitsOutstanding")) if d is not None]
    sales = [d for d in map(_date, _texts(root, "approxSaleDate")) if d]
    plans = [d for d in map(_date, _texts(root, "planAdoptionDate")) if d]
    how = list(dict.fromkeys(a.upper() for a in _texts(root, "natureOfAcquisitionTransaction") if a))
    return {"issuer_cik": int(issuer) if issuer.isdigit() else None,
            "xml_seller_name": (_texts(root, "nameOfPersonForWhoseAccountTheSecuritiesAreToBeSold") or [None])[0],
            "relationships": ", ".join(r for r in _texts(root, "relationshipToIssuer") if r) or None,
            "previous_accn": (_texts(root, "previousAccessionNumber") or [None])[0] or None,
            "units": float(units) if units is not None else None,
            "market_value": _market_value(_texts(root, "aggregateMarketValue")),
            "units_outstanding": float(max(outstanding)) if outstanding else None,
            "approx_sale_date": min(sales) if sales else None,
            "plan_adopted": min(plans) if plans else None,
            "acquired_how": "; ".join(how) or None}


def parse_submission(raw: bytes, accn: str, form_type: str) -> dict | None:
    """One notice from a full submission (.txt), or None if it has no Form 144 XML."""
    text = raw.decode("utf-8", "replace")
    m = re.search(r"<XML>\s*(.*?)\s*</XML>", text, re.S)
    if not m or "edgarSubmission" not in m.group(1)[:400]:
        return None
    h, body = _header(text), _parse_xml(m.group(1))
    name = body.pop("xml_seller_name")
    return {"accn": accn, "form_type": form_type, "amendment": FORMS[form_type],
            "issuer_cik": body.pop("issuer_cik") or h["subject"], "seller_cik": h["seller_cik"],
            "seller_name": name or h["seller_name"], "filed": h["filed"], "accepted": h["accepted"], **body}


SOURCE = form_index.Source("form144", frozenset(FORMS), "form144_notices", COLUMNS, parse_submission,
                           "no Form 144 XML")


def parse_form_index(text: str) -> list[tuple[str, int, str, date, str]]:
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
