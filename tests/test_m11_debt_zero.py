"""M11 Phase 2c (P2-2): debt confirmed zero from the filing's own balance sheet.

ROADMAP M11 2c and reports/m11-phase2-plan-2026-12-02.md (P2-2, Codex C2). Debt is 0 only when the
latest 10-K or 10-Q filed by as_of has a balance-sheet column dated the screen's bs_date whose
liability rows are all on a fixed non-debt list, each counted once, and reconcile to `Liabilities`
within the rounding budget from the instance's own `decimals`. Anything else keeps the quarantine.
"""
import json
from datetime import date
from pathlib import Path

import pytest

from src.ingestion import debt_zero as dz
from src.screen import screen
from tests.test_failure_modes import CIK
from tests.test_m4_screen import GAAP, add_company, cheap_company, con, inst  # noqa: F401
from tests.test_m11_cover_shares import FakeSec, folder, index

FIX = Path(__file__).parent / "fixtures" / "m11" / "debt"
BS = date(2024, 6, 30)
G = "us-gaap_"


def fixture(name):
    d = FIX / name
    return {f: (d / f).read_bytes() for f in ("FilingSummary.xml", "R2.htm", "instance.xml", "index.json")}


def summary(*reports):
    """FilingSummary.xml with (long name, category, html file) reports."""
    body = "".join(f"<Report><LongName>{n}</LongName><ShortName>{n.split(' - ')[-1]}</ShortName>"
                   f"<MenuCategory>{c}</MenuCategory><HtmlFileName>{f}</HtmlFileName></Report>"
                   for n, c, f in reports)
    return f"<FilingSummary><MyReports>{body}</MyReports></FilingSummary>".encode()


SUMMARY = summary(("0000001 - Document - Cover", "Cover", "R1.htm"),
                  ("0000002 - Statement - CONSOLIDATED BALANCE SHEETS", "Statements", "R2.htm"),
                  ("0000003 - Statement - CONSOLIDATED BALANCE SHEETS (Parenthetical)", "Statements", "R3.htm"))


def page(rows, dates=("Jun. 30, 2024", "Dec. 31, 2023"), currency="USD", blank=(), ncells=()):
    """A balance-sheet R page: Assets, then the given elements, in order. A row is an element or
    (element, label). Each row shows a number in every column, except a column index listed in
    `blank` for the elements in it as {element: (index, ...)}. `ncells` {element: n} gives a row
    only n cells."""
    blank, ncells = dict(blank), dict(ncells)
    head = "".join(f'<th class="th"><div>{d}</div></th>' for d in dates)
    title = f"CONSOLIDATED BALANCE SHEETS - {currency} ($)" if currency else "CONSOLIDATED BALANCE SHEETS"
    trs = ""
    for r in [G + "Assets", *rows]:
        e, label = r if isinstance(r, tuple) else (r, r)
        cells = "".join('<td class="text">&#160;<span></span></td>' if i in blank.get(e, ()) else
                        '<td class="nump">1<span></span></td>' for i in range(ncells.get(e, len(dates))))
        trs += (f'<tr class="re"><td class="pl"><a onclick="top.Show.showAR( this, \'defref_{e}\', window );">'
                f'{label}</a></td>{cells}</tr>')
    return (f'<table class="report"><tr><th class="tl"><div><strong>{title}<br> $ in Thousands</strong></div></th>'
            f'{head}</tr>{trs}</table>').encode()


def instance(facts, cik=CIK):
    """facts: (element local name, value, decimals or None, context kind[, unit id]). Context kinds:
    'bs' (bs date, no dimension), 'old' (a year earlier), 'seg' (bs date with a segment member).
    Units: usd (iso4217:USD), U_USD (the same, another id), eur (iso4217:EUR), shr (xbrli:shares)."""
    ctx = {"bs": ("2024-06-30", ""), "old": ("2023-06-30", ""),
           "seg": ("2024-06-30", '<segment><xbrldi:explicitMember dimension="srt:ConsolidatedEntitiesAxis">'
                                 'srt:VariableInterestEntityMember</xbrldi:explicitMember></segment>')}
    cs = "".join(f'<context id="{k}"><entity><identifier scheme="http://www.sec.gov/CIK">{cik:010d}</identifier>{seg}'
                 f'</entity><period><instant>{d}</instant></period></context>' for k, (d, seg) in ctx.items())
    fs = "".join(f'<us-gaap:{e} contextRef="{k}" unitRef="{(u or ["usd"])[0]}"' + (f' decimals="{dec}"' if dec is not None else "")
                 + f'>{v}</us-gaap:{e}>' for e, v, dec, k, *u in facts)
    units = ('<unit id="usd"><measure>iso4217:USD</measure></unit><unit id="U_USD"><measure>cur:USD</measure></unit>'
             '<unit id="eur"><measure>iso4217:EUR</measure></unit><unit id="shr"><measure>shares</measure></unit>')
    return (f'<?xml version="1.0"?><xbrl xmlns="http://www.xbrl.org/2003/instance" '
            f'xmlns:us-gaap="http://fasb.org/us-gaap/2024" xmlns:xbrldi="http://xbrl.org/2006/xbrldi" '
            f'xmlns:iso4217="http://www.xbrl.org/2003/iso4217" xmlns:cur="http://www.xbrl.org/2003/iso4217" '
            f'xmlns:srt="http://fasb.org/srt/2024">{cs}{units}{fs}</xbrl>').encode()


def prove(rows, facts, dates=("Jun. 30, 2024", "Dec. 31, 2023"), cik=CIK, bs_date=BS, currency="USD", blank=(),
          ncells=()):
    return dz.prove(dz.read_page(page(rows, dates, currency, blank, ncells)),
                    dz.instance_facts(instance(facts, cik), cik), bs_date)


# Thousands (decimals -3): 6 rows and the total, budget 7 x $500 = $3,500.
SIX = [("AccountsPayableCurrent", 10_000_000), ("AccruedLiabilitiesCurrent", 20_000_000),
       ("EmployeeRelatedLiabilitiesCurrent", 5_000_000), ("ContractWithCustomerLiabilityCurrent", 30_000_000),
       ("OperatingLeaseLiabilityCurrent", 4_000_000), ("OperatingLeaseLiabilityNoncurrent", 31_000_000)]


def six(total=100_000_000, dec=-3, extra=()):
    rows = [G + e for e, _ in SIX] + [G + e for e, *_ in extra] + [G + "Liabilities"]
    facts = [(e, v, dec, "bs") for e, v in SIX] + [(e, v, dec, "bs") for e, v in extra] + [("Liabilities", total, dec, "bs")]
    return rows, facts


# --- the proof, on synthetic statements -----------------------------------------------------

def test_a_thousands_statement_that_reconciles_within_seven_half_units_is_zero():
    rows, facts = six(total=100_003_000)                 # $3,000 residual < $3,500
    proved, detail, used = prove(rows, facts)
    assert proved, detail
    assert [u["element"] for u in used] == [G + e for e, _ in SIX] + [G + "Liabilities"]
    assert used[0] == {"element": G + "AccountsPayableCurrent", "value": 10_000_000, "decimals": -3, "role": "row"}


def test_a_residual_beyond_the_budget_keeps_the_quarantine():
    """C3: Liabilities $100M against $99.1M of listed rows; and $4,000 against a $3,500 budget."""
    rows, facts = six(total=100_000_000)
    facts[-2] = ("OperatingLeaseLiabilityNoncurrent", 30_100_000, -3, "bs")
    assert not prove(rows, facts)[0]
    rows, facts = six(total=100_004_000)
    proved, detail, _ = prove(rows, facts)
    assert not proved and "residual" in detail


def test_inf_decimals_give_no_tolerance():
    rows, facts = six(total=100_000_001, dec="INF")
    assert not prove(rows, facts)[0]
    rows, facts = six(total=100_000_000, dec="INF")
    assert prove(rows, facts)[0]


def test_a_fact_with_no_decimals_keeps_the_quarantine():
    rows, facts = six()
    facts[0] = ("AccountsPayableCurrent", 10_000_000, None, "bs")
    proved, detail, _ = prove(rows, facts)
    assert not proved and "decimals" in detail


def test_other_liabilities_keeps_the_quarantine_and_is_a_candidate():
    rows, facts = six(total=101_000_000, extra=[("OtherLiabilitiesCurrent", 1_000_000)])
    proved, detail, used = prove(rows, facts)
    assert not proved and "OtherLiabilitiesCurrent" in detail
    assert {u["element"]: u["role"] for u in used}[G + "OtherLiabilitiesCurrent"] == "unlisted"


def test_a_debt_like_row_is_a_debt_candidate():
    rows, facts = six(total=101_000_000, extra=[("ConvertibleNotesPayableCurrent", 1_000_000)])
    proved, _, used = prove(rows, facts)
    assert not proved
    assert {u["element"]: u["role"] for u in used}[G + "ConvertibleNotesPayableCurrent"] == "debt_like"


def test_an_extension_element_keeps_the_quarantine():
    rows, facts = six()
    proved, detail, _ = prove(rows[:-1] + ["abc_CustomerDepositsCurrent", rows[-1]], facts)
    assert not proved and "abc_CustomerDepositsCurrent" in detail


def test_a_subtotal_is_never_counted_with_its_children():
    """Current rows 10 + 20, LiabilitiesCurrent 30, noncurrent 70, Liabilities 100: reconciles. With
    Liabilities 130 (the subtotal added again) or a subtotal its children miss, it does not."""
    rows = [G + "AccountsPayableCurrent", G + "AccruedLiabilitiesCurrent", G + "LiabilitiesCurrent",
            G + "OperatingLeaseLiabilityNoncurrent", G + "Liabilities"]
    base = [("AccountsPayableCurrent", 10_000_000, -3, "bs"), ("AccruedLiabilitiesCurrent", 20_000_000, -3, "bs"),
            ("LiabilitiesCurrent", 30_000_000, -3, "bs"), ("OperatingLeaseLiabilityNoncurrent", 70_000_000, -3, "bs")]
    assert prove(rows, base + [("Liabilities", 100_000_000, -3, "bs")])[0]
    assert not prove(rows, base + [("Liabilities", 130_000_000, -3, "bs")])[0]
    wrong = base[:2] + [("LiabilitiesCurrent", 31_000_000, -3, "bs")] + base[3:]
    proved, detail, _ = prove(rows, wrong + [("Liabilities", 101_000_000, -3, "bs")])
    assert not proved and "LiabilitiesCurrent" in detail


def test_a_subtotal_without_its_children_proves_nothing():
    rows = [G + "LiabilitiesCurrent", G + "Liabilities"]
    assert not prove(rows, [("LiabilitiesCurrent", 30_000_000, -3, "bs"), ("Liabilities", 30_000_000, -3, "bs")])[0]


def test_no_liabilities_total_keeps_the_quarantine():
    rows, facts = six()
    proved, detail, _ = prove(rows[:-1], facts[:-1])
    assert not proved and "Liabilities" in detail


def test_a_column_dated_before_bs_date_keeps_the_quarantine():
    rows, facts = six()
    proved, detail, _ = prove(rows, facts, dates=("Mar. 31, 2024", "Dec. 31, 2023"))
    assert not proved and "2024-06-30" in detail


def test_a_fact_only_in_a_segment_context_keeps_the_quarantine():
    rows, facts = six()
    facts[0] = ("AccountsPayableCurrent", 10_000_000, -3, "seg")
    proved, detail, _ = prove(rows, facts)
    assert not proved and "AccountsPayableCurrent" in detail


def test_a_row_blank_at_the_column_is_not_part_of_it():
    """A line reported only a year earlier, blank in the bs_date column, is not in that column."""
    rows, facts = six(extra=[])
    rows = rows[:-1] + [G + "OtherLiabilitiesCurrent", rows[-1]]
    assert prove(rows, facts + [("OtherLiabilitiesCurrent", 5_000_000, -3, "old")],
                 blank={G + "OtherLiabilitiesCurrent": (0,)})[0]


def test_a_row_shown_at_the_column_with_no_fact_there_keeps_the_quarantine():
    """Codex C2: R2 shows ShortTermBorrowings in the bs_date column; the instance has only its old
    fact. A $1,000 residual inside the $3,500 budget cannot excuse a row the page shows."""
    rows, facts = six(total=100_001_000)
    rows = rows[:-1] + [G + "ShortTermBorrowings", rows[-1]]
    proved, detail, _ = prove(rows, facts + [("ShortTermBorrowings", 1_000, -3, "old")])
    assert not proved and "ShortTermBorrowings" in detail


# --- Codex C5: the cell and the fact must agree -----------------------------------------------

def blank_taxes():
    """Six listed rows ($100M) and TaxesPayableCurrent blank at June 30, but with a June 30 $1M fact;
    Liabilities $101M. Without the tax fact the $1M gap is far beyond the $4,000 budget."""
    rows, facts = six(total=101_000_000)
    rows = rows[:-1] + [G + "TaxesPayableCurrent", rows[-1]]
    return rows, facts + [("TaxesPayableCurrent", 1_000_000, -3, "bs")], {G + "TaxesPayableCurrent": (0,)}


def test_a_fact_for_a_blank_cell_keeps_the_quarantine():
    rows, facts, blank = blank_taxes()
    proved, detail, _ = prove(rows, facts, blank=blank)
    assert not proved and "TaxesPayableCurrent" in detail


def test_a_row_whose_cells_do_not_match_the_columns_keeps_the_quarantine_even_with_a_fact():
    rows, facts = six()
    proved, detail, _ = prove(rows, facts, ncells={G + "AccountsPayableCurrent": 1})
    assert not proved and "AccountsPayableCurrent" in detail


def test_a_blank_cell_fact_writes_no_proof_and_the_screen_keeps_missing_debt(con):  # noqa: F811
    debtless(con)
    rows, facts, blank = blank_taxes()
    sec = FakeSec(docs(rows, facts, accn="q2", blank=blank))
    assert dz.fetch_debt_zero(con, sec, [(CIK, "q2", date(2024, 8, 1), BS)]) == {"not_found": 1}
    assert con.execute("SELECT count(*) FROM debt_zero").fetchall() == [(0,)]
    r = row(con)
    assert r["debt"] is None and "missing_debt" in r["issues"]


# --- Codex C1: the line's label, not only its element ---------------------------------------

def test_an_accrued_and_other_label_keeps_the_quarantine_on_a_listed_element():
    rows, facts = six()
    labelled = [(G + "AccruedLiabilitiesCurrent", "Accrued expenses and other") if r == G + "AccruedLiabilitiesCurrent"
                else r for r in rows]
    proved, detail, used = prove(labelled, facts)
    assert not proved and "Accrued expenses and other" in detail
    assert {u["element"]: u["role"] for u in used}[G + "AccruedLiabilitiesCurrent"] == "aggregate"
    pure = [(G + "AccruedLiabilitiesCurrent", "Accrued liabilities") if r == G + "AccruedLiabilitiesCurrent"
            else r for r in rows]
    assert prove(pure, facts)[0]


# --- Codex C4: one currency, the page's ------------------------------------------------------

def test_a_fact_in_another_currency_keeps_the_quarantine():
    rows, facts = six()
    facts[0] = ("AccountsPayableCurrent", 10_000_000, -3, "bs", "eur")
    proved, detail, _ = prove(rows, facts)
    assert not proved and "AccountsPayableCurrent" in detail and "EUR" in detail


def test_a_unit_id_that_resolves_to_usd_is_usd():
    rows, facts = six()
    assert prove(rows, [(*f, "U_USD") for f in facts])[0]


def test_a_page_in_another_currency_or_none_keeps_the_quarantine():
    rows, facts = six()
    assert not prove(rows, facts, currency="EUR")[0]
    proved, detail, _ = prove(rows, facts, currency=None)
    assert not proved and "currency" in detail


def test_a_non_monetary_unit_keeps_the_quarantine():
    rows, facts = six()
    facts[0] = ("AccountsPayableCurrent", 10_000_000, -3, "bs", "shr")
    assert not prove(rows, facts)[0]


def test_duplicate_facts_must_agree():
    rows, facts = six()
    proved, _, _ = prove(rows, facts + [("AccountsPayableCurrent", 11_000_000, -3, "bs")])
    assert not proved


def test_weaker_evidence_never_proves_zero():
    """Zero interest expense (and any 'no borrowings' text) beside a statement that fails."""
    rows, facts = six(total=101_000_000, extra=[("OtherLiabilitiesCurrent", 1_000_000)])
    assert not prove(rows, facts + [("InterestExpense", 0, 0, "bs")])[0]


def test_the_balance_sheet_report_is_the_one_consolidated_statement():
    assert dz.balance_sheet_report(SUMMARY) == "R2.htm"
    parent = summary(("0000002 - Statement - CONSOLIDATED BALANCE SHEETS", "Statements", "R2.htm"),
                     ("0000090 - Statement - CONDENSED BALANCE SHEETS (Parent Company Only)", "Statements", "R90.htm"))
    assert dz.balance_sheet_report(parent) == "R2.htm"
    with pytest.raises(ValueError, match="balance sheet"):
        dz.balance_sheet_report(summary(("0000001 - Document - Cover", "Cover", "R1.htm")))
    with pytest.raises(ValueError, match="balance sheet"):
        dz.balance_sheet_report(summary(("1 - Statement - BALANCE SHEETS", "Statements", "R2.htm"),
                                        ("2 - Statement - STATEMENTS OF FINANCIAL POSITION", "Statements", "R5.htm")))


# --- SEC filings (tests/fixtures/m11/debt, trimmed from edgar-obsidian-quant-checks/m11-phase2/raw) ---

def real(name, cik, bs_date):
    f = fixture(name)
    assert dz.balance_sheet_report(f["FilingSummary.xml"]) == "R2.htm"
    return dz.prove(dz.read_page(f["R2.htm"]), dz.instance_facts(f["instance.xml"], cik), bs_date)


def test_cava_accrued_expenses_and_other_keeps_the_quarantine():
    """CAVA 10-Q 0001628280-26-070344, column 2026-10-04: payables 29,612 + accrued 107,462 + lease
    57,362 = current 194,436; + lease 479,541 = Liabilities 673,977 (thousands). The rows reconcile,
    but 107,462 is labelled "Accrued expenses and other" (tagged AccruedLiabilitiesCurrent): the
    reconciliation does not show what that line holds (Codex C1), so CAVA stays quarantined."""
    proved, detail, used = real("cava", 1639438, date(2026, 10, 4))
    assert not proved
    assert "Accrued expenses and other" in detail
    assert {u["element"]: u["role"] for u in used}[G + "AccruedLiabilitiesCurrent"] == "aggregate"
    assert [(u["element"], u["value"]) for u in used if u["role"] == "row"] == [
        (G + "AccountsPayableCurrent", 29_612_000),
        (G + "OperatingLeaseLiabilityCurrent", 57_362_000), (G + "OperatingLeaseLiabilityNoncurrent", 479_541_000)]


def test_oflx_has_other_liabilities_lines_so_it_stays():
    """The ROADMAP expected OFLX to prove zero; SEC shows two "Other Liabilities" lines. The fixture
    changes, not the rule."""
    proved, detail, used = real("oflx", 1317945, date(2026, 9, 30))
    assert not proved
    assert {u["element"] for u in used if u["role"] == "unlisted"} == {G + "OtherLiabilitiesCurrent",
                                                                        G + "OtherLiabilitiesNoncurrent"}


def test_hubs_has_an_accrued_and_other_line_so_it_stays():
    """HUBS 2026-09-30 shows no convertible line now; "Accrued expenses and other current
    liabilities" and "Other long-term liabilities" are aggregates."""
    proved, _, used = real("hubs", 1404655, date(2026, 9, 30))
    assert not proved
    assert {u["element"] for u in used if u["role"] == "unlisted"} == {G + "AccruedLiabilitiesAndOtherLiabilities",
                                                                        G + "OtherLiabilitiesNoncurrent"}


# --- fetch and ledger ------------------------------------------------------------------------

ACCN = "0000000001-24-000002"


def docs(rows, facts, cik=CIK, accn=ACCN, blank=()):
    f = folder(cik, accn)
    return {f + "index.json": index("abc-20240630_htm.xml", "R2.htm"), f + "FilingSummary.xml": SUMMARY,
            f + "R2.htm": page(rows, blank=blank), f + "abc-20240630_htm.xml": instance(facts, cik)}


def test_a_proof_is_stored_with_its_accession_and_column_and_read_once(con):  # noqa: F811
    sec = FakeSec(docs(*six()))
    got = dz.fetch_debt_zero(con, sec, [(CIK, ACCN, date(2024, 8, 1), BS)])
    assert got == {"ok": 1} and len(sec.calls) == 4
    row = con.execute("SELECT cik, accn, filed, bs_date, method, rows_json FROM debt_zero").fetchall()
    assert row[0][:5] == (CIK, ACCN, date(2024, 8, 1), BS, "balance_sheet_no_debt")
    assert len(json.loads(row[0][5])) == 7
    assert con.execute("SELECT family, status FROM quarantine_checks").fetchall() == [("m11_balance_sheet", "ok")]
    assert dz.fetch_debt_zero(con, sec, [(CIK, ACCN, date(2024, 8, 1), BS)]) == {} and len(sec.calls) == 4


def test_no_proof_is_final_and_keeps_its_reason(con):  # noqa: F811
    rows, facts = six(total=101_000_000, extra=[("OtherLiabilitiesCurrent", 1_000_000)])
    sec = FakeSec(docs(rows, facts))
    assert dz.fetch_debt_zero(con, sec, [(CIK, ACCN, date(2024, 8, 1), BS)]) == {"not_found": 1}
    (status, error), = con.execute("SELECT status, error FROM quarantine_checks").fetchall()
    assert status == "not_found" and "OtherLiabilitiesCurrent" in error
    assert con.execute("SELECT count(*) FROM debt_zero").fetchall() == [(0,)]
    assert dz.fetch_debt_zero(con, sec, [(CIK, ACCN, date(2024, 8, 1), BS)]) == {}


def test_a_failed_read_is_an_error_and_retried(con):  # noqa: F811
    d = docs(*six())
    del d[folder(CIK, ACCN) + "R2.htm"]
    sec = FakeSec(d)
    assert dz.fetch_debt_zero(con, sec, [(CIK, ACCN, date(2024, 8, 1), BS)]) == {"error": 1}
    sec.docs.update(docs(*six()))
    assert dz.fetch_debt_zero(con, sec, [(CIK, ACCN, date(2024, 8, 1), BS)]) == {"ok": 1}


# --- the screen ------------------------------------------------------------------------------

def debtless(con, cik=CIK, ticker="ACME"):  # noqa: F811
    """cheap_company without debt: missing_debt, bs_date 2024-06-30 from the Q2 10-Q (accn q2)."""
    add_company(con, cik, ticker, cheap_company(debt=False))


def store_proof(con, accn="q2", bs_date=BS, filed=date(2024, 8, 1), cik=CIK):  # noqa: F811
    dz.store(con, cik, accn, filed, "ok", None, bs_date, [{"element": G + "Liabilities", "value": 1, "decimals": 0,
                                                         "role": "total"}])


def row(con, as_of=date(2024, 9, 3), cik=CIK):  # noqa: F811
    return next(r for r in screen(con, as_of).to_arrow_table().to_pylist() if r["cik"] == cik)


def test_the_screen_reads_zero_from_a_proof_of_the_latest_filing(con):  # noqa: F811
    debtless(con)
    before = row(con)
    assert before["debt"] is None and "missing_debt" in before["issues"]
    store_proof(con)
    after = row(con)
    assert after["debt"] == 0 and "missing_debt" not in (after["issues"] or [])
    src = next(s for s in after["sources"] if s["item"] == "debt")
    assert src == {"item": "debt", "tag": "debt_zero:balance_sheet_no_debt", "period_end": BS, "accns": ["q2"]}


def test_a_proof_of_another_column_or_an_unread_filing_is_not_used(con):  # noqa: F811
    debtless(con)
    store_proof(con, bs_date=date(2024, 3, 31))
    assert row(con)["debt"] is None
    con.execute("DELETE FROM debt_zero")
    store_proof(con, accn="q1")                     # not the latest 10-Q filed by as_of
    assert row(con)["debt"] is None


def test_a_newer_filing_ends_the_proof_even_for_the_same_period(con):  # noqa: F811
    """C2: the Q2 proof applies before the next eligible filing is visible, never after it."""
    debtless(con)
    store_proof(con)
    con.execute("INSERT INTO xbrl_facts SELECT * REPLACE ('q2a' AS accn, DATE '2024-08-20' AS filed) "
                "FROM xbrl_facts WHERE cik = ? AND accn = 'q2' AND tag = 'CashAndCashEquivalentsAtCarryingValue'", [CIK])
    assert row(con, date(2024, 8, 19))["debt"] == 0
    r = row(con)
    assert r["debt"] is None and "missing_debt" in r["issues"]


def test_a_reported_debt_at_bs_date_is_never_replaced(con):  # noqa: F811
    add_company(con, CIK, "ACME", cheap_company())             # LongTermDebt 1M at 2024-06-30
    store_proof(con)
    assert row(con)["debt"] == 1_000_000


def test_a_stale_debt_is_replaced_by_the_proof_of_the_newer_balance_sheet(con):  # noqa: F811
    tags = cheap_company(debt=False)
    tags[(GAAP, "LongTermDebt", "USD")] = [inst("2023-12-31", 1_000_000, filed="2024-02-15", accn="k")]
    add_company(con, CIK, "ACME", tags)
    assert "stale_debt" in row(con)["issues"]
    store_proof(con)
    r = row(con)
    assert r["debt"] == 0 and "stale_debt" not in (r["issues"] or [])


def test_a_reported_debt_at_bs_date_with_a_dropped_line_is_never_replaced(con):  # noqa: F811
    """Codex C3: $1M LongTermDebt at bs_date and a $2M ShortTermBorrowings line from the 10-K that
    dropped out. The zero proof of the same column contradicts the reported $1M: the screen keeps
    the $1M and the `stale_debt` issue, so the row's status does not change."""
    tags = cheap_company()
    tags[(GAAP, "ShortTermBorrowings", "USD")] = [inst("2023-12-31", 2_000_000, filed="2024-02-15", accn="k")]
    add_company(con, CIK, "ACME", tags)
    before = row(con)
    assert before["debt"] == 1_000_000 and "stale_debt" in before["issues"]
    store_proof(con)
    after = row(con)
    assert after["debt"] == 1_000_000 and after["issues"] == before["issues"]
    assert after["status"] == before["status"]


def test_targets_are_quarantined_debt_issues_with_their_latest_filing(con):  # noqa: F811
    debtless(con)
    chk = lambda reason: [{"issue": "missing_debt", "reason": reason}]
    q = {"cik": CIK, "status": "quarantine", "bs_date": BS, "issue_checks": chk("none_found")}
    assert dz.targets(con, [q], date(2024, 9, 3)) == [(CIK, "q2", date(2024, 8, 1), BS)]
    assert dz.targets(con, [dict(q, issue_checks=chk("tag_candidates"))], date(2024, 9, 3)) != []
    assert dz.targets(con, [dict(q, issue_checks=chk("foreign_filer"))], date(2024, 9, 3)) == []
    assert dz.targets(con, [dict(q, issue_checks=chk("unknown"))], date(2024, 9, 3)) == []
    assert dz.targets(con, [dict(q, status="fail")], date(2024, 9, 3)) == []


# --- fetch-text, health and the backtest ------------------------------------------------------

def test_fetch_text_proves_zero_and_the_next_screen_passes(con, monkeypatch, capsys):  # noqa: F811
    from argparse import Namespace
    from collections import Counter

    from src import cli
    from tests.test_m4_screen import add_buy
    debtless(con)
    add_buy(con, CIK, "b1")
    before = row(con)
    assert before["status"] == "quarantine" and before["issues"] == ["missing_debt"]
    rows, facts = six()
    d = docs(rows, facts, accn="q2")
    sec = FakeSec(d)
    monkeypatch.setattr(cli, "_client", lambda: sec)
    monkeypatch.setattr(cli, "fetch_sections", lambda *a, **k: Counter())
    monkeypatch.setattr(cli, "fetch_related_party", lambda *a, **k: Counter())
    cli.cmd_fetch_text(Namespace(vault=None, cik=[CIK], as_of=date(2024, 9, 3)), con)
    assert "debt confirmed zero" in capsys.readouterr().out
    assert len(sec.calls) == 4
    after = row(con)
    assert after["debt"] == 0 and after["status"] != "quarantine"


def test_a_balance_sheet_read_error_this_run_is_a_health_warning(con):  # noqa: F811
    from src import ops
    sec = FakeSec({})
    r = ops.run_steps(con, "weekly", [("fetch-text", lambda: dz.fetch_debt_zero(con, sec, [(CIK, ACCN, date(2024, 8, 1), BS)]))],
                      date(2024, 8, 2))
    assert any("balance-sheet" in w and "retried next run" in w and ACCN in w for w in r["warnings"]), r["warnings"]


def test_a_proof_moves_the_backtest_fingerprint_from_its_filing_date_only(con):  # noqa: F811
    from src import backtest
    debtless(con)
    days = (date(2024, 7, 31), date(2024, 8, 1), date(2024, 9, 3))
    base = backtest._input_hashes(con, "as_first_reported")
    before = {d: base(d) for d in days}
    store_proof(con)                                                            # filed 2024-08-01
    added = backtest._input_hashes(con, "as_first_reported")
    assert added(days[0]) == before[days[0]]
    assert added(days[1]) != before[days[1]] and added(days[2]) != before[days[2]]
