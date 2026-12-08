"""M11 Phase 1: a reason for each issue of each quarantined name, from stored facts only.

Informational: `issue_checks` is joined after ranking, so no filter, status, rank or shortlist can
read it. Form and filing date come from `xbrl_facts` grouped by accession, under the point-in-time
predicates of `src/db/pit.py`. `loaded_filings` is never a source of form or date (C4): an accession
there with no usable facts makes the answers that depend on the latest or a missing filing
`unknown`.
"""
from argparse import Namespace

import pytest

from src.screen import Filters, metrics_sql, rank_sql
from tests.test_failure_modes import CIK, fact
from tests.test_m4_screen import (AS_OF, DEI, GAAP, add_buy, add_company, cheap_company, con, inst,  # noqa: F401
                                  screen_rows)

COVER = (DEI, "EntityCommonStockSharesOutstanding", "shares")


def load(con, tags, ticker="ACME", cik=CIK):
    add_company(con, cik, ticker, tags)
    add_buy(con, cik, f"f4-{ticker.lower()}")
    return screen_rows(con)[ticker]


def checks(row) -> dict:
    return {c["issue"]: c for c in row["issue_checks"]}


def flow_from(form_k, form_q, v, k_accn="k", k_filed="2024-02-15"):
    """flow() from test_m4_screen with the annual's form and accession chosen."""
    return [fact("2023-01-01", "2023-12-31", v, k_filed, k_accn, form=form_k),
            fact("2024-01-01", "2024-06-30", v / 2, "2024-08-01", "q2", form_q, fp="Q2"),
            fact("2023-01-01", "2023-06-30", v / 2, "2024-08-01", "q2", form_q, fp="Q2")]


# --- shape and isolation ---------------------------------------------------------------

def test_one_check_per_issue_in_issue_order_and_none_outside_quarantine(con):
    add_company(con, 2000, "GOOD", cheap_company())
    add_buy(con, 2000, "f4-good")
    r = load(con, cheap_company(debt=False))
    assert r["status"] == "quarantine"
    assert [c["issue"] for c in r["issue_checks"]] == list(r["issues"])
    assert screen_rows(con)["GOOD"]["status"] == "shortlist"
    assert screen_rows(con)["GOOD"]["issue_checks"] is None


def test_status_rank_issues_and_order_match_ranking_without_phase_1(con):
    """Phase 1 changes no status, rank, issue list or order: the ranked rows alone give the same."""
    add_company(con, 2000, "GOOD", cheap_company())
    add_buy(con, 2000, "f4-good")
    add_company(con, 3000, "NODEBT", cheap_company(debt=False))
    add_buy(con, 3000, "f4-nodebt")
    tags = cheap_company()
    del tags[COVER]
    add_company(con, 4000, "NOCOVER", tags)
    add_buy(con, 4000, "f4-nocover")
    add_company(con, 5000, "NOBUY", cheap_company())
    keys = ("ticker", "status", "rank", "issues", "failed_filters", "suspect_failed_filters", "flags")
    ranked = con.sql(rank_sql(Filters(), f"({metrics_sql()})"), params={"as_of": AS_OF})
    before = [tuple(d[k] for k in keys) for d in (dict(zip(ranked.columns, t)) for t in ranked.fetchall())]
    rows = screen_rows(con)
    after = [tuple(r[k] for k in keys) for r in rows.values()]
    assert after == before
    assert {r["status"] for r in rows.values()} == {"shortlist", "quarantine", "fail"}


# --- foreign_filer: the latest annual-form accession filed by as_of ----------------------

def grab_like(k_filed="2024-04-01"):
    """No cover count and no cash fact; the annual figures come from a 20-F (GRAB, FMX)."""
    tags = cheap_company()
    del tags[COVER]
    tags[(GAAP, "OperatingIncomeLoss", "USD")] = flow_from("20-F", "6-K", 3_000_000, "f20", k_filed)
    return tags


def test_latest_annual_20f_explains_missing_shares_without_touching_issues(con):
    r = load(con, grab_like())
    assert "missing_shares" in r["issues"] and "foreign_filer" not in r["issues"]   # ranked as it was
    c = checks(r)["missing_shares"]
    assert c["reason"] == "foreign_filer"
    assert (c["accn"], c["form"], c["filed"].isoformat()) == ("f20", "20-F", "2024-04-01")


def test_a_20f_filed_after_as_of_does_not_change_the_diagnosis(con):
    r = load(con, grab_like(k_filed="2024-09-10"))
    c = checks(r)["missing_shares"]
    assert c["reason"] != "foreign_filer"
    assert c["accn"] != "f20"


def test_a_flagged_foreign_filer_is_explained_as_such(con):
    tags = cheap_company()
    tags[COVER] = [fact(None, "2024-06-30", 1_000_000, "2024-08-01", "f", form="20-F")]
    r = load(con, tags)
    assert checks(r)["foreign_filer"]["reason"] == "foreign_filer"


# --- no_cover_count ----------------------------------------------------------------------

def test_no_cover_count_in_the_latest_10q(con):
    tags = cheap_company()
    del tags[COVER]
    c = checks(load(con, tags))["missing_shares"]
    assert c["reason"] == "no_cover_count"
    assert (c["accn"], c["form"]) == ("q2", "10-Q")
    assert "possible" in c["detail"] and "per class" in c["detail"]


def test_a_stale_cover_count_with_none_in_the_latest_10q_is_no_cover_count(con):
    tags = cheap_company()
    tags[COVER] = [inst("2023-12-31", 1_000_000, "2024-02-15", "k")]
    r = load(con, tags)
    assert "stale_shares" in r["issues"]
    c = checks(r)["stale_shares"]
    assert (c["reason"], c["accn"]) == ("no_cover_count", "q2")


def test_a_cover_count_in_the_latest_10q_is_none_found(con):
    """implausible_shares with a cover count in the latest 10-Q: the facts explain nothing."""
    tags = cheap_company()
    tags[COVER] = [inst("2024-07-25", 10)]
    r = load(con, tags)
    assert "implausible_shares" in r["issues"]
    assert checks(r)["implausible_shares"]["reason"] == "none_found"


# --- coverage first (C4) -----------------------------------------------------------------

def test_a_ledger_accession_without_facts_makes_filing_dependent_reasons_unknown(con):
    tags = cheap_company()
    del tags[COVER]
    add_company(con, CIK, "ACME", tags)
    add_buy(con, CIK, "f4-acme")
    con.execute("INSERT INTO loaded_filings (cik, accn, n_facts) VALUES (?, 'ghost', 0)", [CIK])
    c = checks(screen_rows(con)["ACME"])["missing_shares"]
    assert c["reason"] == "unknown" and "ghost" in c["detail"]


def ten_q_only():
    """Every figure from 10-Qs: no annual-form accession, so no TTM base."""
    tags = cheap_company()
    for t in ("OperatingIncomeLoss", "NetCashProvidedByUsedInOperatingActivities",
              "PaymentsToAcquirePropertyPlantAndEquipment"):
        tags[(GAAP, t, "USD")] = [fact("2024-01-01", "2024-06-30", 1_000_000, "2024-08-01", "q2", "10-Q", fp="Q2")]
    return tags


def test_10q_facts_and_no_annual_give_no_annual_in_stored_facts(con):
    r = load(con, ten_q_only())
    c = checks(r)["missing_ebit"]
    assert c["reason"] == "no_annual_in_stored_facts"
    assert checks(r)["missing_fcf"]["reason"] == "no_annual_in_stored_facts"
    text = c["detail"].lower()
    assert "stored facts" in text
    for claim in ("no annual report was filed", "listed", "ipo", "recent"):
        assert claim not in text


def test_unknown_takes_precedence_over_no_annual(con):
    """A ledger-only accession might be the annual report: its form is unknown."""
    add_company(con, CIK, "ACME", ten_q_only())
    add_buy(con, CIK, "f4-acme")
    con.execute("INSERT INTO loaded_filings (cik, accn, n_facts) VALUES (?, 'ghost', 0)", [CIK])
    assert checks(screen_rows(con)["ACME"])["missing_ebit"]["reason"] == "unknown"


def test_an_accession_whose_facts_are_all_filed_after_as_of_is_no_gap(con):
    add_company(con, CIK, "ACME", ten_q_only())
    add_buy(con, CIK, "f4-acme")
    from src.ingestion.companyfacts import load_docs
    from tests.test_m4_screen import doc_for
    load_docs(con, [doc_for(CIK, {(GAAP, "Revenues", "USD"): [
        fact("2024-01-01", "2024-09-30", 5, "2024-11-01", "q3", "10-Q", fp="Q3")]})])
    assert checks(screen_rows(con)["ACME"])["missing_ebit"]["reason"] == "no_annual_in_stored_facts"


# --- tag_candidates (debt) ---------------------------------------------------------------

def test_debt_candidates_come_from_the_newest_balance_sheet_accession_and_period(con):
    tags = cheap_company(debt=False)
    tags[(GAAP, "ConvertibleNotesPayable", "USD")] = [inst("2024-06-30", 1_000_000),
                                                     inst("2023-12-31", 7_000_000, "2024-02-15", "k")]
    tags[(GAAP, "SeniorNotes", "USD")] = [inst("2024-06-30", 9_000_000)]
    tags[(GAAP, "DebtInstrumentCarryingAmount", "USD")] = [inst("2024-06-30", 10_000_000)]
    tags[(GAAP, "LineOfCredit", "USD")] = [inst("2024-06-30", 2_000_000, "2024-07-01", "8k")]   # other accession
    tags[(GAAP, "OperatingLeaseLiability", "USD")] = [inst("2024-06-30", 4_000_000)]          # Lease
    tags[(GAAP, "NotesReceivableNet", "USD")] = [inst("2024-06-30", 5_000_000)]                # Receivable
    tags[(GAAP, "DeferredFinanceCostsNoncurrentNetAsset", "USD")] = [inst("2024-06-30", 6)]    # Asset
    r = load(con, tags)
    c = checks(r)["missing_debt"]
    assert c["reason"] == "tag_candidates" and c["accn"] == "q2"
    got = [(x["tag"], x["value"], x["accn"], x["period_end"].isoformat(), x["kind"]) for x in c["candidates"]]
    assert got == [("ConvertibleNotesPayable", 1_000_000, "q2", "2024-06-30", "component"),
                   ("DebtInstrumentCarryingAmount", 10_000_000, "q2", "2024-06-30", "total"),
                   ("SeniorNotes", 9_000_000, "q2", "2024-06-30", "component")]
    assert r["status"] == "quarantine" and r["debt"] is None        # never summed or used


def test_debt_securities_held_capacity_and_disclosures_are_never_candidates(con):
    """Backup 2026-11-28: CAVA and HUBS hold available-for-sale debt securities (assets) and OFLX
    tags unused credit-line capacity. None of them is debt owed; nor is a fair value, a maturity
    schedule or an unamortized cost."""
    tags = cheap_company(debt=False)
    for t in ("AvailableForSaleSecuritiesDebtSecurities", "AvailableForSaleSecuritiesDebtMaturitiesWithinOneYearFairValue",
              "DebtSecuritiesAvailableForSaleExcludingAccruedInterest", "HeldToMaturitySecuritiesDebtMaturities",
              "LineOfCreditFacilityCurrentBorrowingCapacity", "LineOfCreditFacilityRemainingBorrowingCapacity",
              "LongTermDebtFairValue", "DebtInstrumentUnamortizedDiscount", "UnamortizedDebtIssuanceExpense",
              "DebtSecuritiesAvailableForSaleAllowanceForCreditLoss", "InvestmentsInDebtInstruments"):
        tags[(GAAP, t, "USD")] = [inst("2024-06-30", 1_000_000)]
    tags[(GAAP, "ConvertibleNotesPayable", "USD")] = [inst("2024-06-30", 2_000_000)]
    c = checks(load(con, tags))["missing_debt"]
    assert [x["tag"] for x in c["candidates"]] == ["ConvertibleNotesPayable"]


def test_a_mapped_tag_is_never_a_candidate(con):
    """A dropped LongTermDebt line (stale_debt) is in concept_map, so it is no candidate."""
    tags = cheap_company(debt=False)
    tags[(GAAP, "CommercialPaper", "USD")] = [inst("2024-06-30", 1_000_000)]
    tags[(GAAP, "LongTermDebtNoncurrent", "USD")] = [inst("2023-09-30", 9_000_000, "2023-11-01", "q3")]
    r = load(con, tags)
    assert "stale_debt" in r["issues"]
    assert checks(r)["stale_debt"]["reason"] == "none_found"


def test_missing_debt_with_nothing_found(con):
    c = checks(load(con, cheap_company(debt=False)))["missing_debt"]
    assert c["reason"] == "none_found" and c["candidates"] is None


# --- issues no stored-facts check covers -------------------------------------------------

def test_price_issues_are_not_checked(con):
    add_company(con, 2000, "GOOD", cheap_company())                  # the feed has the as_of close
    add_company(con, CIK, "ACME", cheap_company(), close_on_as_of=False)
    add_buy(con, CIK, "f4-acme")
    r = screen_rows(con)["ACME"]
    assert r["status"] == "quarantine" and "stale_price" in r["issues"]
    assert checks(r)["stale_price"]["reason"] == "not_checked"


# --- where the reasons appear -------------------------------------------------------------

def test_screen_cli_prints_each_reason_under_the_quarantined_name(con, tmp_path, capsys):
    from src.cli import cmd_screen
    load(con, cheap_company(debt=False))
    args = Namespace(min_drawdown=None, max_ev_ebit=6.0, max_net_debt=0.25, insider_days=90, as_of=AS_OF,
                     policy="as_last_known", out=str(tmp_path), trace=False, limit=30)
    cmd_screen(args, con)
    out = capsys.readouterr().out
    assert "missing_debt: none_found" in out


def test_vault_note_and_dashboard_show_the_checks(con, tmp_path):
    from src.obsidian.sync import sync_vault
    from src.obsidian.writer import split_note
    load(con, cheap_company(debt=False))
    sync_vault(con, tmp_path, AS_OF)
    front, body = split_note((tmp_path / "Companies" / "ACME.md").read_text())
    assert dict(front)["issue_checks"] == ["missing_debt: none_found"]
    assert "## Quarantine check" in body and "missing_debt" in body
    dash = (tmp_path / "Dashboard.md").read_text()
    assert "issue_checks" in dash.split("## Quarantined")[1].split("```", 2)[1]
    assert sum(sync_vault(con, tmp_path, AS_OF).written.values()) == 0


# --- review round 1 (Codex) ---------------------------------------------------------------

def test_c1_a_fact_filed_after_as_of_in_a_known_accession_is_no_candidate(con):
    tags = cheap_company(debt=False)
    tags[(GAAP, "ConvertibleNotesPayable", "USD")] = [inst("2024-06-30", 2_000_000, "2024-09-04", "q2")]
    assert checks(load(con, tags))["missing_debt"]["reason"] == "none_found"


def test_c1_a_cover_count_filed_after_as_of_is_not_seen(con):
    tags = cheap_company()
    tags[COVER] = [inst("2024-03-01", 10, "2024-03-05", "q1"), inst("2024-07-25", 1_000_000, "2024-09-04", "q2")]
    r = load(con, tags)
    assert "implausible_shares" in r["issues"]
    assert checks(r)["implausible_shares"]["reason"] == "no_cover_count"


def test_c2_an_unrelated_later_instant_does_not_move_the_balance_sheet_accession(con):
    tags = cheap_company(debt=False)
    tags[(GAAP, "ConvertibleNotesPayable", "USD")] = [inst("2024-06-30", 2_000_000)]
    tags[(GAAP, "EmployeeStockOptionOutstandingNumber", "shares")] = [
        fact(None, "2024-06-30", 50_000, "2024-08-30", "q2a", form="10-Q/A", fp="Q2")]
    c = checks(load(con, tags))["missing_debt"]
    assert c["reason"] == "tag_candidates" and c["accn"] == "q2"
    assert [x["tag"] for x in c["candidates"]] == ["ConvertibleNotesPayable"]


def test_c3_a_flagged_foreign_filer_cites_the_foreign_filing_behind_its_input(con):
    tags = cheap_company()
    tags[COVER] = [fact(None, "2024-06-30", 1_000_000, "2024-08-01", "f", form="20-F")]
    tags[(GAAP, "Revenues", "USD")] = [fact("2023-01-01", "2023-12-31", 5, "2024-08-26", "domestic")]
    c = checks(load(con, tags))["foreign_filer"]
    assert (c["reason"], c["accn"], c["form"], c["filed"].isoformat()) == ("foreign_filer", "f", "20-F", "2024-08-01")
