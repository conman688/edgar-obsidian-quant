"""M11 Phase 2c (P2-2): debt confirmed zero, from the filing's own balance sheet.

For a quarantined name whose debt is missing or stale (Phase 1 reason `none_found` or
`tag_candidates`), read the latest 10-K or 10-Q filed by as_of: four requests, `index.json` (the
one `*_htm.xml`), `FilingSummary.xml` (the one consolidated balance-sheet report), that R page
(rows, their order and column dates) and the instance (values and `decimals`). Raw files are not
kept.

Debt is 0 only when all of these hold (ROADMAP M11 2c, C3):
- the R page has a column dated the screen's bs_date;
- the liability rows are the rows after `Assets` up to `Liabilities`; there must be a
  `Liabilities` row;
- every row with a value at bs_date is a us-gaap element on NON_DEBT, or a subtotal
  (`LiabilitiesCurrent`, `LiabilitiesNoncurrent`) whose own rows reconcile to it; a subtotal
  without rows of its own proves nothing; an extension element, an aggregate ("other",
  "accrued and other", by element or by a label with "other", Codex C1) or a debt-like element
  keeps the quarantine, and is listed as a candidate;
- a row the page shows in the bs_date column (a number or a dash) must have its fact there; a
  row blank in that column is not part of it (Codex C2);
- every fact is in the currency the page's title shows, resolved from its unit (Codex C4);
- every value comes from the filer's own instance, in a context with no dimension at bs_date; a
  row with a value at bs_date only in a dimensioned context (segment, VIE) keeps the quarantine;
  duplicate facts must agree in value and decimals;
- the rows reconcile to `Liabilities`, and each subtotal's rows to it, within a budget of
  0.5 x 10^(-decimals) per fact used (INF counts 0). A fact with no `decimals` keeps the
  quarantine.
No interest expense, a "no borrowings" sentence or an empty debt note is ever enough.

The ledger is `quarantine_checks`, family `m11_balance_sheet`, one row per filing:
- `ok`: proved; the proof is in `debt_zero` (accession, filing date, column date, method
  `balance_sheet_no_debt`, the rows used).
- `not_found`: read, not proved; the reason and the candidate rows are in `error`. Final.
- `error`: a request failed, or the index, summary, page or instance cannot be read. Retried.

The screen reads a proof only for the latest 10-K or 10-Q filed by as_of and its bs_date column
(`src/db/queries.py`, `debt_zero_sql`).
"""
from __future__ import annotations

import html
import io
import json
import math
import re
import xml.etree.ElementTree as ET
from collections import Counter
from dataclasses import dataclass
from datetime import date, datetime

import duckdb

from src.ingestion.filing_text import Sec, _doc_url
from src.ingestion.related_party import _XBRLI, _instance_name, _ns_local, _own, _refuse_dtd
from src.issue_checks import DEBT_ISSUES, DEBT_TAG, DEBT_TAG_EXCLUDED

FAMILY = "m11_balance_sheet"
PARSER = 1
FINAL = ("ok", "not_found")
METHOD = "balance_sheet_no_debt"
REASONS = ("none_found", "tag_candidates")
GAAP = "us-gaap_"
_US_GAAP_NS = "http://fasb.org/us-gaap/"
_XBRLDI = "{http://xbrl.org/2006/xbrldi}"
_ISO4217 = "http://www.xbrl.org/2003/iso4217"

# us-gaap liabilities that are not an amount borrowed: payables, accruals, compensation, taxes,
# deferred revenue and customer liabilities, operating leases, dividends declared. Never an
# aggregate with "other" in its definition, a finance lease, interest payable or a related-party
# balance (which can be a loan).
NON_DEBT = frozenset({
    "AccountsPayableCurrent", "AccountsPayableNoncurrent", "AccountsPayableTradeCurrent",
    "AccountsPayableAndAccruedLiabilitiesCurrent", "AccountsPayableAndAccruedLiabilitiesNoncurrent",
    "AccruedLiabilitiesCurrent", "AccruedLiabilitiesNoncurrent",
    "EmployeeRelatedLiabilitiesCurrent", "EmployeeRelatedLiabilitiesNoncurrent",
    "AccruedSalariesCurrent", "AccruedEmployeeBenefitsCurrent", "AccruedBonusesCurrent",
    "AccruedSalesCommissionCurrent", "AccruedPayrollTaxesCurrent", "AccruedVacationCurrent",
    "AccruedIncomeTaxesCurrent", "AccruedIncomeTaxesNoncurrent", "TaxesPayableCurrent",
    "SalesAndExciseTaxPayableCurrent", "DeferredIncomeTaxLiabilitiesNet", "DeferredTaxLiabilitiesNoncurrent",
    "DeferredRevenueCurrent", "DeferredRevenueNoncurrent",
    "ContractWithCustomerLiabilityCurrent", "ContractWithCustomerLiabilityNoncurrent",
    "OperatingLeaseLiabilityCurrent", "OperatingLeaseLiabilityNoncurrent", "OperatingLeaseLiability",
    "DividendsPayableCurrent",
})
SUBTOTALS = ("LiabilitiesCurrent", "LiabilitiesNoncurrent")
TOTAL = "Liabilities"


class Unreadable(Exception):
    """A document that cannot be read as expected: the row is `error` and retried."""


def balance_sheet_report(summary: bytes) -> str:
    """The HTML file of the one consolidated balance-sheet statement in FilingSummary.xml. Not a
    parenthetical and not a parent-company-only statement."""
    _refuse_dtd(summary)
    root = ET.fromstring(summary)
    found = []
    for r in root.iter("Report"):
        name = " ".join((r.findtext(t) or "") for t in ("LongName", "ShortName")).lower()
        if (r.findtext("MenuCategory") or "").strip() != "Statements":
            continue
        if not re.search(r"balance sheet|financial position|financial condition", name):
            continue
        if re.search(r"parenthetical|parent compan|parent only|registrant", name):
            continue
        found.append((r.findtext("HtmlFileName") or "").strip())
    found = [f for f in dict.fromkeys(found) if f]
    if len(found) != 1:
        raise ValueError(f"FilingSummary lists {len(found)} consolidated balance sheet reports" +
                         (f": {', '.join(found)}" if found else ""))
    return found[0]


@dataclass(frozen=True)
class Row:
    element: str            # prefix_Local
    label: str              # as shown on the page
    shown: tuple[bool, ...]  # per column: the cell shows something (a number, a dash)


@dataclass(frozen=True)
class Page:
    cols: list[date | None]  # the column headers, None where a header is not a date
    currency: str | None     # ISO code from the title ("... - USD ($)"), None if not shown
    rows: list[Row]


_CELL = re.compile(r'<td class="(?!pl\b)[^"]*"[^>]*>(.*?)</td>', re.S)


def _text(fragment: str) -> str:
    return html.unescape(re.sub(r"<[^>]+>", "", fragment)).replace("\xa0", " ").strip()


def read_page(raw: bytes) -> Page:
    """The column dates, the currency and the rows (element, label, which cells show a value) of a
    balance-sheet R page."""
    text = raw.decode("utf-8", errors="replace")
    cols = []
    for d in re.findall(r'<th class="th"[^>]*>\s*<div>([^<]+)</div>', text):
        try:
            cols.append(datetime.strptime(html.unescape(d).replace(".", "").strip(), "%b %d, %Y").date())
        except ValueError:
            cols.append(None)
    title = re.search(r'<th class="tl"[^>]*>(.*?)</th>', text, re.S)
    cur = re.search(r"-\s*([A-Z]{3})\s*\(", _text(title.group(1))) if title else None
    # Each statement row is a <tr> whose label links its element; the definitions SEC appends
    # below the table also name elements and are not rows.
    rows = []
    for tr in re.findall(r"<tr\b[^>]*>(.*?)</tr>", text, re.S):
        m = re.search(r"defref_([A-Za-z0-9\-]+_[A-Za-z0-9]+)", tr)
        if not m:
            continue
        label = re.search(r'<td class="pl\b[^>]*>(.*?)</td>', tr, re.S)
        rows.append(Row(m.group(1), _text(label.group(1)) if label else "",
                        tuple(bool(_text(c)) for c in _CELL.findall(tr))))
    if not rows:
        raise ValueError("the balance-sheet page has no rows")
    return Page(cols, cur.group(1) if cur else None, rows)


def _units(raw: bytes, root: ET.Element) -> dict[str, str | None]:
    """unit id -> ISO 4217 code, None for any unit that is not one plain currency measure."""
    prefixes: dict[str, set[str]] = {}
    for _, (prefix, uri) in ET.iterparse(io.BytesIO(raw), events=("start-ns",)):
        prefixes.setdefault(prefix, set()).add(uri)
    out = {}
    for u in root.iter(f"{_XBRLI}unit"):
        measures = [m.text or "" for m in u.iter(f"{_XBRLI}measure")]
        code = None
        if len(measures) == 1 and u.find(f"{_XBRLI}divide") is None:
            prefix, _, local = measures[0].strip().rpartition(":")
            if prefixes.get(prefix) == {_ISO4217} and re.fullmatch(r"[A-Z]{3}", local):
                code = local
        out[u.get("id")] = code
    return out


def instance_facts(raw: bytes, cik: int) -> dict[str, list[tuple[float, float | None, bool, date, str | None]]]:
    """us-gaap local name -> (value, decimals (inf for INF, None if absent), dimensioned, instant,
    ISO currency or None) for every numeric us-gaap fact in the filer's own instant contexts."""
    _refuse_dtd(raw)
    root = ET.fromstring(raw)
    units = _units(raw, root)
    ctx = {}
    for c in root.iter(f"{_XBRLI}context"):
        if not _own((c.findtext(f"{_XBRLI}entity/{_XBRLI}identifier") or "").strip(), cik):
            continue
        instant = c.findtext(f"{_XBRLI}period/{_XBRLI}instant")
        if not instant:
            continue
        dims = any(True for _ in c.iter(f"{_XBRLDI}explicitMember")) or any(True for _ in c.iter(f"{_XBRLDI}typedMember"))
        ctx[c.get("id")] = (date.fromisoformat(instant.strip()[:10]), dims)
    out: dict[str, list] = {}
    for el in root:
        ns, local = _ns_local(el.tag)
        if not ns.startswith(_US_GAAP_NS) or el.get("contextRef") not in ctx:
            continue
        try:
            value = float((el.text or "").strip())
        except ValueError:
            continue
        dec = el.get("decimals")
        decimals = None if dec is None else (math.inf if dec.strip() == "INF" else float(dec))
        day, dims = ctx[el.get("contextRef")]
        out.setdefault(local, []).append((value, decimals, dims, day, units.get(el.get("unitRef"))))
    return out


def _half_unit(decimals: float) -> float:
    return 0.0 if decimals == math.inf else 0.5 * 10 ** (-decimals)


def _role(element: str) -> str:
    local = element.removeprefix(GAAP)
    if not element.startswith(GAAP):
        return "debt_like" if re.search(DEBT_TAG, local) and not re.search(DEBT_TAG_EXCLUDED, local) else "unlisted"
    if local == TOTAL:
        return "total"
    if local in SUBTOTALS:
        return "subtotal"
    if local in NON_DEBT:
        return "row"
    return "debt_like" if re.search(DEBT_TAG, local) and not re.search(DEBT_TAG_EXCLUDED, local) else "unlisted"


def prove(page: Page, facts: dict, bs_date: date) -> tuple[bool, str, list[dict]]:
    """(proved, reason, the rows of the bs_date column with their role). See the module docstring."""
    cols, elements = page.cols, [r.element for r in page.rows]
    if bs_date not in cols:
        return False, f"no balance-sheet column dated {bs_date} (columns {', '.join(map(str, cols))})", []
    if cols.count(bs_date) != 1:
        return False, f"{cols.count(bs_date)} balance-sheet columns dated {bs_date}", []
    if page.currency is None:
        return False, "the balance-sheet page shows no currency", []
    col = cols.index(bs_date)
    starts = [i for i, e in enumerate(elements) if e == GAAP + "Assets"]
    ends = [i for i, e in enumerate(elements) if e == GAAP + TOTAL]
    if not starts:
        return False, "no Assets row to bound the liabilities", []
    ends = [i for i in ends if i > starts[-1]]
    if not ends:
        return False, "no Liabilities total: coverage cannot be shown", []
    # Each element once; its labels and whether any of its rows shows a value in the bs_date column.
    section: dict[str, tuple[list[str], bool | None]] = {}
    for r in page.rows[starts[-1] + 1: ends[0] + 1]:
        if r.element.endswith("Abstract"):
            continue
        labels, shown = section.get(r.element, ([], False))
        cell = r.shown[col] if len(r.shown) == len(cols) else None    # None: cells do not match columns
        section[r.element] = (labels + [r.label], None if shown is None or cell is None else shown or cell)
    used, problems = [], []
    for e, (labels, shown) in section.items():
        role = _role(e)
        local = e.removeprefix(GAAP)
        mixed = [lb for lb in labels if re.search(r"\bother\b", lb, re.I)]
        if role == "row" and mixed:
            role = "aggregate"
        at = [f for f in facts.get(local, []) if f[3] == bs_date] if e.startswith(GAAP) else []
        plain = [f for f in at if not f[2]]
        # The page's cell and the instance's fact must agree (Codex C2, C5): a fact is used only
        # for a row the page shows in the bs_date column, and a row is left out only when its
        # cell there is blank and it has no fact there.
        if shown is None:
            problems.append(f"{e}: its cells do not match the page's {len(cols)} columns")
            used.append({"element": e, "value": None, "decimals": None, "role": role})
            continue
        if e.startswith(GAAP) and not at:
            if not shown:
                continue                                # blank in the bs_date column
            problems.append(f"{e} shows a value at {bs_date} that has no fact in the instance")
            used.append({"element": e, "value": None, "decimals": None, "role": role})
            continue
        if at and not shown:
            problems.append(f"{e} has a fact at {bs_date} but its cell in that column is blank")
            used.append({"element": e, "value": None, "decimals": None, "role": role})
            continue
        if e.startswith(GAAP) and not plain:
            problems.append(f"{e} has a value at {bs_date} only in a dimensioned context")
            used.append({"element": e, "value": None, "decimals": None, "role": role})
            continue
        if not e.startswith(GAAP):
            problems.append(f"{e} is an extension element")
            used.append({"element": e, "value": None, "decimals": None, "role": role})
            continue
        if len({(v, d, u) for v, d, _, _, u in plain}) != 1:
            problems.append(f"{e} has disagreeing facts at {bs_date}")
            used.append({"element": e, "value": None, "decimals": None, "role": role})
            continue
        value, decimals, unit = plain[0][0], plain[0][1], plain[0][4]
        used.append({"element": e, "value": value, "decimals": None if decimals is None else
                     ("INF" if decimals == math.inf else int(decimals)), "role": role})
        if role in ("debt_like", "unlisted"):
            problems.append(f"{e} is not on the non-debt list ({role})")
        if role == "aggregate":
            problems.append(f"{e} is labelled {mixed[0]!r}: an aggregate whose contents are not shown")
        if decimals is None:
            problems.append(f"{e} has no decimals")
        if unit != page.currency:
            problems.append(f"{e} is in {unit or 'no currency'}, the page in {page.currency}")
    if problems:
        return False, "; ".join(problems), used
    if not any(u["role"] == "total" for u in used):
        return False, f"no Liabilities total at {bs_date}: coverage cannot be shown", used
    group, leaves = [], []
    for u in used:
        if u["role"] == "row":
            group.append(u)
            leaves.append(u)
        elif u["role"] == "subtotal":
            if not group:
                return False, f"{u['element']} has no rows of its own: it proves nothing", used
            ok, gap, budget = _reconciles(group, u)
            if not ok:
                return False, f"{u['element']}: its rows miss it by {gap:,.0f}, budget {budget:,.0f}", used
            group = []
        elif u["role"] == "total":
            ok, gap, budget = _reconciles(leaves, u)
            if not ok:
                return False, f"Liabilities residual {gap:,.0f} beyond the rounding budget {budget:,.0f}", used
    return True, f"{len(leaves)} non-debt rows reconcile to Liabilities", used


def _reconciles(rows: list[dict], total: dict) -> tuple[bool, float, float]:
    dec = lambda u: math.inf if u["decimals"] == "INF" else u["decimals"]
    budget = sum(_half_unit(dec(u)) for u in rows) + _half_unit(dec(total))
    gap = abs(sum(u["value"] for u in rows) - total["value"])
    return gap <= budget + 1e-6, gap, budget


def store(con: duckdb.DuckDBPyConnection, cik: int, accn: str, filed: date, status: str,
          error: str | None, bs_date: date | None, rows: list[dict]) -> None:
    """The filing's ledger row and its proof, in one transaction: replaced whole or not at all."""
    con.execute("BEGIN TRANSACTION")
    try:
        con.execute("DELETE FROM debt_zero WHERE cik = ? AND accn = ?", [cik, accn])
        if status == "ok":
            con.execute("INSERT INTO debt_zero VALUES (?, ?, ?, ?, ?, ?)",
                        [cik, accn, filed, bs_date, METHOD, json.dumps(rows)])
        con.execute("INSERT OR REPLACE INTO quarantine_checks VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                    [cik, accn, FAMILY, filed, PARSER, status, error, datetime.now()])
        con.execute("COMMIT")
    except Exception:
        con.execute("ROLLBACK")
        raise


def read_filing(sec: Sec, cik: int, accn: str, bs_date: date) -> tuple[str, str | None, list[dict]]:
    """(status, reason or error, rows). Four requests."""
    try:
        name = _instance_name(sec.get(_doc_url(cik, accn, "index.json")))
        report = balance_sheet_report(sec.get(_doc_url(cik, accn, "FilingSummary.xml")))
        page = read_page(sec.get(_doc_url(cik, accn, report)))
        facts = instance_facts(sec.get(_doc_url(cik, accn, name)), cik)
    except Exception as e:                          # noqa: BLE001 - see docstring
        return "error", f"{type(e).__name__}: {e}"[:500], []
    proved, reason, rows = prove(page, facts, bs_date)
    if proved:
        return "ok", None, rows
    cands = [f"{u['element']} ({u['role']})" for u in rows if u["role"] in ("debt_like", "unlisted", "aggregate")]
    return "not_found", (reason + (f". Candidates: {', '.join(cands)}" if cands else ""))[:2000], rows


def fetch_debt_zero(con: duckdb.DuckDBPyConnection, sec: Sec, targets: list[tuple[int, str, date, date]]) -> Counter:
    """Read each target filing (cik, accn, filed, bs_date) not already complete at this PARSER."""
    got: Counter = Counter()
    for cik, accn, filed, bs_date in targets:
        done = con.execute("SELECT 1 FROM quarantine_checks WHERE cik = ? AND accn = ? AND family = ? "
                           "AND parser >= ? AND list_contains(?, status)",
                           [cik, accn, FAMILY, PARSER, list(FINAL)]).fetchall()
        if done:
            continue
        status, error, rows = read_filing(sec, cik, accn, bs_date)
        store(con, cik, accn, filed, status, error, bs_date, rows)
        got[status] += 1
    return got


def targets(con: duckdb.DuckDBPyConnection, rows: list[dict], as_of: date) -> list[tuple[int, str, date, date]]:
    """Eligibility (C6): screen rows with status quarantine and a debt issue whose Phase 1 reason is
    `none_found` or `tag_candidates`, with their bs_date. The filing is the latest 10-K or 10-Q
    filed by as_of (the one the screen will accept a proof from). A failed name is never fetched."""
    from src.db.queries import latest_periodic_sql
    want = {}
    for r in rows:
        if r["status"] != "quarantine" or r.get("bs_date") is None:
            continue
        if any(c["issue"] in DEBT_ISSUES and c["reason"] in REASONS for c in r.get("issue_checks") or []):
            want[r["cik"]] = r["bs_date"]
    if not want:
        return []
    latest = con.execute(f"SELECT cik, accn, filed FROM ({latest_periodic_sql('SELECT unnest($ciks) AS cik')})",
                         {"as_of": as_of, "ciks": sorted(want)}).fetchall()
    return sorted((cik, accn, filed, want[cik]) for cik, accn, filed in latest)
