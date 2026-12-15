"""M11 Phase 2d (P2-3): a company-specific capex total, admitted only for reviewed filing/period pairs.

ROADMAP M11 2d and reports/m11-phase2-plan-2026-12-02.md (P2-3). LPG tags its whole capex outflow
with one extension element, lpg:PaymentsForVesselsUnderConstruction ("Payments for vessels under
construction and other capital expenditures for vessels"); companyfacts carries no extension facts,
so LPG has no FCF. Each admitted value is a reviewed (issuer, accession, expanded name, period) pair
whose statement shows it as the only capex outflow of the complete investing section (Codex,
LINE 2026-12-03). The tests below re-derive every seed row from the saved SEC files.
"""
import datetime as dt
import io
import re
import xml.etree.ElementTree as ET
from datetime import date
from pathlib import Path

import pytest

from src.db import schema
from src.db.queries import valuation
from src.ingestion.companyfacts import load_docs
from tests.test_failure_modes import fact
from tests.test_m4_screen import con, doc_for  # noqa: F401

FIX = Path(__file__).parent / "fixtures" / "m11" / "extension" / "lpg"
LPG = 1596993
TAG = "PaymentsForVesselsUnderConstruction"
X = "{http://www.xbrl.org/2003/instance}"
LB, XL = "{http://www.xbrl.org/2003/linkbase}", "{http://www.w3.org/1999/xlink}"
ISO = "http://www.xbrl.org/2003/iso4217"
# Investing lines that are not capex: securities bought, and proceeds (inflows).
NOT_CAPEX = {"us-gaap_PaymentsToAcquireAvailableForSaleSecuritiesDebt", "us-gaap_ProceedsFromSaleOfEquitySecuritiesFvNi",
             "us-gaap_ProceedsFromMaturitiesPrepaymentsAndCallsOfAvailableForSaleSecurities",
             "us-gaap_ProceedsFromSaleOfPropertyPlantAndEquipment"}
SEED = [r for r in schema.EXTENSION_FACT_SEED if r[0] == LPG]


def test_the_seed_is_the_four_reviewed_pairs():
    assert sorted((r[10], r[5], r[6], r[12]) for r in SEED) == [
        ("0001596993-25-000049", date(2025, 4, 1), date(2025, 9, 30), 16_312_969),
        ("0001596993-26-000025", date(2025, 4, 1), date(2026, 3, 31), 93_843_962),
        ("0001596993-26-000052", date(2025, 4, 1), date(2025, 9, 30), 16_312_969),
        ("0001596993-26-000052", date(2026, 4, 1), date(2026, 9, 30), 57_256_911)]
    assert {(r[1], r[3], r[4]) for r in SEED} == {("lpg", TAG, "USD")}


@pytest.mark.parametrize("row", SEED, ids=lambda r: f"{r[10]}:{r[6]}")
def test_each_seed_row_is_the_filers_own_undimensioned_usd_fact(row):
    """The expanded name (the filing's own lpg namespace URI), the period, the value, a USD unit and
    decimals, in an undimensioned context of LPG's CIK."""
    cik, _, ns, tag, _, start, end, *_, accn, _, value = row
    raw = (FIX / accn / "instance.xml").read_bytes()
    prefixes = {}
    for _, (p, uri) in ET.iterparse(io.BytesIO(raw), events=("start-ns",)):
        prefixes.setdefault(p, set()).add(uri)
    assert prefixes["lpg"] == {ns}
    root = ET.fromstring(raw)
    ctx = {c.get("id"): c for c in root.iter(f"{X}context")}
    units = {u.get("id"): [m.text for m in u.iter(f"{X}measure")] for u in root.iter(f"{X}unit")}
    hits = []
    for el in root.findall(f"{{{ns}}}{tag}"):
        c = ctx[el.get("contextRef")]
        if c.find(f"{X}entity/{X}segment") is not None or c.find(f"{X}scenario") is not None:
            continue
        assert int(c.findtext(f"{X}entity/{X}identifier")) == cik
        if (c.findtext(f"{X}period/{X}startDate"), c.findtext(f"{X}period/{X}endDate")) == (str(start), str(end)):
            hits.append(el)
    assert len(hits) == 1
    el = hits[0]
    assert float(el.text) == value and el.get("decimals") is not None
    measure, = units[el.get("unitRef")]
    p, _, code = measure.rpartition(":")
    assert prefixes[p] == {ISO} and code == "USD"


def cash_flow(accn):
    """(column end dates, [(element, label, cells)]) of the saved R7 cash-flow statement."""
    t = (FIX / accn / "R7.htm").read_text(encoding="utf-8", errors="replace")
    ends = [dt.datetime.strptime(d.strip().replace(".", ""), "%b %d, %Y").date() for d in re.findall(r'<th class="th"[^>]*>\s*<div>([^<]+)</div>', t)]
    rows = []
    for tr in re.findall(r"<tr\b[^>]*>(.*?)</tr>", t, re.S):
        if not (m := re.search(r"defref_([\w\-]+)", tr)):
            continue
        cells = [re.sub(r"<[^>]+>|&#160;|\$", "", c).strip()
                 for c in re.findall(r'<td class="(?:nump|num|text)[^"]*"[^>]*>(.*?)</td>', tr, re.S)]
        rows.append((m.group(1), cells))
    return ends, rows


def amount(cell):
    v = float(cell.strip("()").replace(",", ""))
    return -v if cell.startswith("(") else v


@pytest.mark.parametrize("row", SEED, ids=lambda r: f"{r[10]}:{r[6]}")
def test_the_statement_shows_it_as_the_only_capex_outflow_of_a_complete_investing_section(row):
    """In the seed period's column: every investing row with a value is this line or a listed
    non-capex line, and the rows add up to the investing total (nothing displayed is left out)."""
    *_, end, _, _, _, accn, _, value = row
    ends, rows = cash_flow(accn)
    col = ends.index(end)
    names = [e for e, _ in rows]
    a = names.index("us-gaap_NetCashProvidedByUsedInInvestingActivitiesAbstract")
    b = names.index("us-gaap_NetCashProvidedByUsedInInvestingActivities")
    shown = {e: amount(c[col]) for e, c in rows[a + 1:b] if c[col]}
    assert shown["lpg_" + TAG] == -value
    assert set(shown) - {"lpg_" + TAG} <= NOT_CAPEX
    assert sum(shown.values()) == amount(rows[b][1][col])


@pytest.mark.parametrize("accn", sorted({r[10] for r in SEED}))
def test_the_calculation_makes_it_a_negative_child_of_the_investing_total(accn):
    root = ET.parse(FIX / accn / "cal.xml").getroot()
    arcs = set()
    for link in root.iter(f"{LB}calculationLink"):
        loc = {x.get(f"{XL}label"): x.get(f"{XL}href").split("#")[1] for x in link.iter(f"{LB}loc")}
        arcs |= {(loc[a.get(f"{XL}from")], loc[a.get(f"{XL}to")], float(a.get("weight")))
                 for a in link.iter(f"{LB}calculationArc")}
    kids = {(t, w) for f, t, w in arcs if f == "us-gaap_NetCashProvidedByUsedInInvestingActivities"}
    assert ("lpg_" + TAG, -1.0) in kids
    assert {t for t, w in kids if w < 0} - {"lpg_" + TAG} <= NOT_CAPEX


# --- the screen ------------------------------------------------------------------------------

CFO = "NetCashProvidedByUsedInOperatingActivities"


def lpg(con, cfo=True):  # noqa: F811
    """LPG's us-gaap CFO legs as companyfacts has them, and a price on each screen date."""
    rows = [fact("2025-04-01", "2026-03-31", 210_143_612, "2026-05-27", "0001596993-26-000025", fy=2026),
            fact("2025-04-01", "2025-09-30", 47_220_965, "2025-11-06", "0001596993-25-000049", "10-Q", 2026, "Q2"),
            fact("2026-04-01", "2026-09-30", 235_357_675, "2026-11-05", "0001596993-26-000052", "10-Q", 2027, "Q2"),
            fact("2025-04-01", "2025-09-30", 47_220_965, "2026-11-05", "0001596993-26-000052", "10-Q", 2027, "Q2")]
    load_docs(con, [doc_for(LPG, {("us-gaap", CFO, "USD"): rows if cfo else []})])
    con.executemany("INSERT INTO prices (cik, ticker, price_date, close_raw, source) VALUES (?, 'LPG', ?, 40.0, 't')",
                    [(LPG, d) for d in (date(2026, 5, 26), date(2026, 11, 4), date(2026, 11, 27))])


def val(con, as_of, policy="as_last_known"):  # noqa: F811
    return next(r for r in valuation(con, as_of, policy).to_arrow_table().to_pylist() if r["cik"] == LPG)


def test_connect_loads_the_seed_and_maps_the_tag_to_capex(con):  # noqa: F811
    assert con.execute("SELECT count(*) FROM extension_facts").fetchone() == (len(SEED),)
    assert con.execute("SELECT concept FROM concept_map WHERE taxonomy = 'lpg' AND tag = ?", [TAG]).fetchall() == [("capex",)]


@pytest.mark.parametrize("policy, prior", [("as_last_known", "0001596993-26-000052"),
                                           ("as_first_reported", "0001596993-25-000049")])
def test_lpg_gets_ttm_capex_and_fcf_from_the_reviewed_legs(con, policy, prior):  # noqa: F811
    """FY 93,843,962 + YTD 57,256,911 - prior YTD 16,312,969 = 134,787,904; CFO 398,280,322;
    FCF 263,492,418. The prior leg comes from the filing the policy picks."""
    lpg(con)
    r = val(con, date(2026, 11, 27), policy)
    assert r["capex_ttm"] == 134_787_904 and r["cfo_ttm"] == 398_280_322 and r["fcf_ttm"] == 263_492_418
    assert "missing_fcf" not in (r["issues"] or [])
    src = next(s for s in r["sources"] if s["item"] == "capex")
    assert src["tag"] == TAG and src["period_end"] == date(2026, 9, 30)
    assert set(src["accns"]) == {"0001596993-26-000025", "0001596993-26-000052", prior}


def test_a_leg_is_not_seen_before_its_filing(con):  # noqa: F811
    """On 2026-11-04 the current YTD (filed 2026-11-05) is unknown: CFO falls back to FY too, and
    capex is the FY leg alone."""
    lpg(con)
    r = val(con, date(2026, 11, 4))
    assert r["capex_ttm"] == 93_843_962 and r["fcf_ttm"] == 210_143_612 - 93_843_962
    assert val(con, date(2026, 5, 26))["capex_ttm"] is None


def test_without_the_seed_lpg_has_no_capex(con):  # noqa: F811
    lpg(con)
    con.execute("DELETE FROM extension_facts")
    r = val(con, date(2026, 11, 27))
    assert r["capex_ttm"] is None and "missing_fcf" in r["issues"]


def test_a_reviewed_value_moves_the_backtest_fingerprint_from_its_filing_date_only(con):  # noqa: F811
    from src import backtest
    assert "extension_facts" in backtest._DATED_INPUTS
    days = (date(2026, 5, 26), date(2026, 5, 27))
    base = backtest._input_hashes(con, "as_first_reported")
    before = {d: base(d) for d in days}
    con.execute("UPDATE extension_facts SET value = value + 1 WHERE accn = '0001596993-26-000025'")
    moved = backtest._input_hashes(con, "as_first_reported")
    assert moved(days[0]) == before[days[0]] and moved(days[1]) != before[days[1]]


def test_the_reviewed_rows_reach_only_their_issuer(con):  # noqa: F811
    """Another priced company with the same CFO facts gets no capex from LPG's rows."""
    lpg(con)
    other = 999_001
    con.execute("INSERT INTO xbrl_facts SELECT * REPLACE (? AS cik) FROM xbrl_facts WHERE cik = ?", [other, LPG])
    con.execute("INSERT INTO prices (cik, ticker, price_date, close_raw, source) VALUES (?, 'OTH', ?, 40.0, 't')",
                [other, date(2026, 11, 27)])
    r = next(r for r in valuation(con, date(2026, 11, 27)).to_arrow_table().to_pylist() if r["cik"] == other)
    assert r["cfo_ttm"] == 398_280_322 and r["capex_ttm"] is None and "missing_fcf" in r["issues"]


# --- Codex C1: an issuer lineage edge carries the reviewed rows ----------------------------------

SUCC = 2222


def lineage_setup(con):  # noqa: F811
    """LPG (the real seed and its CFO legs) as the predecessor of a covered successor; a 1:1 edge
    effective 2026-11-15, filed 2026-11-20. Both are priced on each screen date."""
    from tests.test_m13_lineage import edge
    from tests.test_m4_screen import add_company
    con.execute("DELETE FROM issuer_lineage_classes"); con.execute("DELETE FROM issuer_lineage")
    lpg(con)
    add_company(con, LPG, "LPG", {})
    add_company(con, SUCC, "SUCC", {})
    con.executemany("INSERT INTO prices (cik, ticker, price_date, close_raw, source) VALUES (?, 'SUCC', ?, 40.0, 't')",
                    [(SUCC, d) for d in (date(2026, 11, 10), date(2026, 11, 27))])
    con.execute("INSERT INTO prices (cik, ticker, price_date, close_raw, source) VALUES (?, 'LPG', ?, 40.0, 't')",
                [LPG, date(2026, 11, 10)])
    edge(con, effective="2026-11-15", filed="2026-11-20", pred=LPG, succ=SUCC)


def metrics(con, d, policy):  # noqa: F811
    from src.db.lineage import lineage_scope
    from src.screen import metrics_sql
    with lineage_scope(con, True):
        rel = con.sql(metrics_sql(90, policy, lineage=True), params={"as_of": d})
        return {r["cik"]: r for r in (dict(zip(rel.columns, t)) for t in rel.fetchall())}


@pytest.mark.parametrize("policy, prior", [("as_last_known", "0001596993-26-000052"),
                                           ("as_first_reported", "0001596993-25-000049")])
def test_an_active_lineage_edge_carries_the_reviewed_capex_to_the_successor(con, policy, prior):  # noqa: F811
    lineage_setup(con)
    before = metrics(con, date(2026, 11, 10), policy)
    assert before[LPG]["capex_ttm"] == 134_787_904 and before[SUCC]["capex_ttm"] is None
    after = metrics(con, date(2026, 11, 27), policy)
    assert LPG not in after
    s = after[SUCC]
    assert s["capex_ttm"] == 134_787_904 and s["cfo_ttm"] == 398_280_322 and s["fcf_ttm"] == 263_492_418
    src = next(x for x in s["sources"] if x["item"] == "capex")
    assert src["tag"] == TAG and set(src["accns"]) == {"0001596993-26-000025", "0001596993-26-000052", prior}


# --- Codex C2: the facts command shows what valuation reads ----------------------------------

def test_the_facts_command_shows_the_reviewed_capex_with_its_filings(con, capsys):  # noqa: F811
    from argparse import Namespace
    from src.cli import cmd_facts

    def shown(d, policy="as_last_known"):
        cmd_facts(Namespace(ident=str(LPG), concept="capex", as_of=d, policy=policy, limit=12), con)
        return capsys.readouterr().out

    assert shown(date(2025, 11, 5)).strip() == "no facts"
    early = shown(date(2026, 5, 26)).splitlines()      # before the 10-K: only the first YTD row
    assert len(early) == 1 and "2025-09-30" in early[0] and "0001596993-25-000049" in early[0]
    out = shown(date(2026, 11, 27))
    assert "2026-03-31" in out and "93,843,962" in out and "0001596993-26-000025" in out and "filed 2026-05-27" in out
    assert "2026-09-30" in out and "57,256,911" in out and "filed 2026-11-05" in out
    prior = [ln for ln in out.splitlines() if "2025-09-30" in ln]
    assert len(prior) == 1 and "0001596993-26-000052" in prior[0]
    prior = [ln for ln in shown(date(2026, 11, 27), "as_first_reported").splitlines() if "2025-09-30" in ln]
    assert len(prior) == 1 and "0001596993-25-000049" in prior[0] and "filed 2025-11-06" in prior[0]


# --- Codex C3: the shared facts source is never materialized whole ---------------------------

def test_the_lineage_metrics_plan_materializes_no_shared_facts_cte(con):  # noqa: F811
    """The lineage view reads FACTS three times (the facts, the predecessor's, the dedupe). Each
    must keep its own filters on the scan: a materialized `x` would hold every fact row once per
    consumer (Codex measured 202 MB against 109 MB). The plan has no CTE named x; the results of
    the edge test above are unchanged."""
    import json
    from src.screen import metrics_sql
    lineage_setup(con)
    sql = metrics_sql(90, "as_first_reported", lineage=True).replace("$as_of", "DATE '2026-11-27'")
    names = []

    def walk(n):
        if n.get("name") == "CTE":
            names.append(n.get("extra_info", {}).get("CTE Name"))
        for c in n.get("children", []):
            walk(c)
    from src.db.lineage import lineage_scope
    with lineage_scope(con, True):
        plan = json.loads(con.execute("EXPLAIN (FORMAT JSON) " + sql).fetchall()[0][1])
    for n in plan:
        walk(n)
    assert "pit" in names and "x" not in names
