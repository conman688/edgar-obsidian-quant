"""M13 item 9: the survivorship correction (plan reports/m13-survivorship-plan-2026-12-08.md).

Part 1: Forms 25 and 15 from EDGAR's form.idx, read as the NT and 8-K evidence is (the same body
proofs, the same daily-index rebuild), into their own tables.
"""
from datetime import date, datetime

import pytest

from src.ingestion import nt8k_index as nx
from tests.test_failure_modes import CIK
from tests.test_m12_13dg import form_idx, idx_line
from tests.test_m13_nt8k_index import FETCHED, accn, gz, headers
from tests.test_header_only_index import HEADER_ONLY
from tests.test_m4_screen import con  # noqa: F401


def exit_line(form: str, filed: date, n: int, cik: int = CIK) -> str:
    return idx_line(form, "ACME CORP", cik, filed, accn(n))


# ---- part 1: Forms 25 and 15 -------------------------------------------------------------------

def test_an_exit_quarter_keeps_only_forms_25_and_15(con):
    lines = [exit_line("25", date(2024, 7, 1), 1), exit_line("25-NSE", date(2024, 7, 2), 2),
             exit_line("15-12B", date(2024, 7, 3), 3), exit_line("15-12G", date(2024, 7, 5), 4),
             exit_line("15-15D", date(2024, 7, 8), 5), exit_line("25-NSE/A", date(2024, 7, 9), 6),
             exit_line("15F-12B", date(2024, 7, 10), 7), exit_line("8-K", date(2024, 7, 11), 8)]
    raw = gz(form_idx(lines, date(2024, 9, 30)))
    assert nx.load_quarter(con, "2024q3", raw, headers(raw), FETCHED, nx.EXITS) == 5
    assert con.execute("SELECT form_type FROM exit_index ORDER BY accn").fetchall() == [
        ("25",), ("25-NSE",), ("15-12B",), ("15-12G",), ("15-15D",)]
    q, n, _, nbytes, _, at, source = con.execute("SELECT * FROM exit_quarters").fetchall()[0]
    assert (q, n, nbytes, at, source) == ("2024q3", 5, len(raw), datetime(2024, 10, 1), "full-index")
    # the NT and 8-K evidence is not touched
    assert con.execute("SELECT count(*) FROM nt8k_index").fetchall() == [(0,)]
    assert con.execute("SELECT count(*) FROM nt8k_quarters").fetchall() == [(0,)]


def test_an_nt8k_read_does_not_touch_the_exit_tables(con):
    raw = gz(form_idx([exit_line("25", date(2024, 7, 1), 1), exit_line("8-K", date(2024, 7, 2), 2)],
                      date(2024, 9, 30)))
    assert nx.load_quarter(con, "2024q3", raw, headers(raw), FETCHED) == 1
    assert con.execute("SELECT count(*) FROM exit_index").fetchall() == [(0,)]
    assert con.execute("SELECT count(*) FROM exit_quarters").fetchall() == [(0,)]


def test_an_incomplete_exit_body_changes_nothing(con):
    good = gz(form_idx([exit_line("25", date(2024, 7, 1), 1)], date(2024, 9, 30)))
    nx.load_quarter(con, "2024q3", good, headers(good), FETCHED, nx.EXITS)
    cut = good[:-4]
    with pytest.raises(nx.BadIndex):
        nx.load_quarter(con, "2024q3", cut, headers(cut), FETCHED, nx.EXITS)
    assert con.execute("SELECT count(*) FROM exit_index").fetchall() == [(1,)]


def test_read_through_is_per_table(con):
    raw = gz(form_idx([], date(2024, 9, 30)))
    nx.load_quarter(con, "2024q3", raw, headers(raw), FETCHED, nx.EXITS)
    assert nx.read_through(con, nx.EXITS) == {"2024q3"}
    assert nx.read_through(con) == set()


def test_ingest_exit_index_reads_each_quarter_and_rebuilds_a_header_only_one(con, monkeypatch):
    from argparse import Namespace

    from src import cli
    from src.ingestion import daily_index
    good = gz(form_idx([exit_line("15-12G", date(2024, 7, 1), 1)], date(2024, 9, 30)))
    empty = gz(HEADER_ONLY)                                        # header only, quarter ended

    class Client:
        def get_exact(self, url):
            return (empty, headers(empty)) if "QTR2" in url else (good, headers(good))

    rebuilt_text = form_idx([exit_line("25-NSE", date(2024, 5, 1), 2)], date(2024, 6, 28))

    class Rebuilt:
        text, sha256, nbytes, last_modified, files = rebuilt_text, "0" * 64, 10, None, 63
    monkeypatch.setattr(cli, "_client", lambda: Client())
    monkeypatch.setattr(daily_index, "rebuild", lambda client, q, now: Rebuilt())
    cli.ingest_exit_index(con, Namespace(since="2024q2", until="2024q3"))
    assert con.execute("SELECT quarter, form_type FROM exit_index ORDER BY 1").fetchall() == [
        ("2024q2", "25-NSE"), ("2024q3", "15-12G")]
    assert con.execute("SELECT quarter, source FROM exit_quarters ORDER BY 1").fetchall() == [
        ("2024q2", "daily-index"), ("2024q3", "full-index")]


# ---- part 2: exits from filings ----------------------------------------------------------------

AS_OF_X = date(2020, 6, 30)
TARGET = date(2021, 6, 30)                                          # the 12-month horizon's end
_n = iter(range(100, 10_000))


def eight_k(con, filed: date, items: str, cik: int = CIK, form: str = "8-K"):
    con.execute("INSERT INTO filings_8k VALUES (?, ?, ?, ?, NULL, NULL, ?, NULL)",
                [accn(next(_n), 20), cik, form, filed, items])


def exit_form(con, form: str, filed: date, cik: int = CIK):
    con.execute("INSERT INTO exit_index VALUES ('x', ?, ?, ?, ?)", [accn(next(_n), 20), cik, form, filed])


def periodic(con, filed: date, cik: int = CIK, form: str = "10-Q"):
    con.execute("""INSERT INTO xbrl_facts (cik, taxonomy, tag, unit, period_start, period_end, period_days, period_kind, value,
                                         accn, fy, fp, form, filed, frame)
                   VALUES (?, 'us-gaap', 'Assets', 'USD', ?, ?, 0, 'instant', 1, ?, 2020, 'Q1', ?, ?, NULL)""",
                [cik, filed, filed, accn(next(_n), 20), form, filed])


def exit_type(con, cik: int = CIK, as_of: date = AS_OF_X, target: date = TARGET) -> str:
    from src import survivorship as sv
    sv.prepare(con)
    con.execute("CREATE OR REPLACE TEMP TABLE w AS SELECT ?::INTEGER AS cik, ?::DATE AS as_of, ?::DATE AS target",
                [cik, as_of, target])
    return con.execute(f"SELECT exit_type FROM ({sv.exit_type_sql('w')})").fetchall()[0][0]


def test_bankruptcy_is_an_8k_item_1_03_in_the_window(con):
    eight_k(con, date(2020, 9, 1), "1.03,9.01")
    assert exit_type(con) == "bankruptcy"


def test_a_merger_is_items_2_01_and_5_01_in_one_8k(con):
    eight_k(con, date(2020, 9, 1), "2.01,5.01,9.01")
    assert exit_type(con) == "merger"


def test_2_01_alone_is_not_a_merger(con):
    eight_k(con, date(2020, 9, 1), "2.01,9.01")
    assert exit_type(con) == "unknown"


def test_a_form_25_soon_after_a_merger_belongs_to_the_merger(con):
    eight_k(con, date(2020, 8, 1), "3.01")
    eight_k(con, date(2020, 9, 1), "2.01,5.01")
    exit_form(con, "25-NSE", date(2020, 10, 15))
    assert exit_type(con) == "merger"
    con.execute("DELETE FROM filings_8k WHERE items = '2.01,5.01'")
    assert exit_type(con) == "delisting"


def test_a_delisting_is_a_3_01_then_a_form_25_within_a_year_dated_by_the_form_25(con):
    eight_k(con, date(2020, 1, 15), "3.01")                       # before as_of
    exit_form(con, "25", date(2020, 12, 1))                       # inside the window
    assert exit_type(con) == "delisting"
    con.execute("DELETE FROM exit_index")
    exit_form(con, "25", date(2021, 1, 20))                       # more than 365 days after the 3.01
    assert exit_type(con) == "unknown"


def test_a_3_01_with_no_form_25_is_not_an_exit(con):
    eight_k(con, date(2020, 9, 1), "3.01")
    periodic(con, date(2021, 5, 14))
    assert exit_type(con) == "none"


def test_a_form_15_is_a_deregistration_unless_a_merger_or_bankruptcy_came_first(con):
    exit_form(con, "15-12G", date(2020, 11, 2))
    assert exit_type(con) == "deregistration"
    eight_k(con, date(2020, 3, 2), "1.03")                        # before as_of, within a year
    assert exit_type(con) == "unknown"                            # the Form 15 is the bankruptcy's


def test_the_first_exit_in_the_window_decides(con):
    exit_form(con, "15-15D", date(2020, 8, 3))
    eight_k(con, date(2020, 12, 1), "1.03")
    assert exit_type(con) == "deregistration"


def test_one_day_with_two_exits_takes_the_worse(con):
    eight_k(con, date(2020, 8, 3), "2.01,5.01,1.03")
    assert exit_type(con) == "bankruptcy"


def test_still_filing_is_none_and_stopping_is_unknown(con):
    periodic(con, date(2021, 2, 1))                               # 149 days before the target
    assert exit_type(con) == "none"
    con.execute("DELETE FROM xbrl_facts")
    periodic(con, date(2021, 1, 30))                              # 151 days before: stopped
    assert exit_type(con) == "unknown"


@pytest.mark.parametrize("form", ["10-K/A", "10-Q/A", "10-KT", "10-KT/A", "20-F", "20-F/A",
                                  "40-F", "40-F/A"])
def test_every_periodic_form_counts_as_still_filing(con, form):
    """Self-review R1: 20-F and 40-F filers (and a filer whose last filing is an amendment or a
    transition report) are still filing; only 10-K and 10-Q counted, so they read unknown (-50%)."""
    periodic(con, date(2021, 2, 1), form=form)
    assert exit_type(con) == "none"


def test_an_exit_after_the_horizon_counts_as_none(con):
    eight_k(con, date(2021, 7, 1), "1.03")
    assert exit_type(con) == "none"


def test_an_exit_on_the_rebalance_date_is_before_the_window(con):
    eight_k(con, AS_OF_X, "1.03")
    assert exit_type(con) == "unknown"


def test_a_lineage_continuation_in_the_window_is_not_an_exit(con):
    exit_form(con, "25", date(2020, 9, 1))
    eight_k(con, date(2020, 8, 1), "3.01")
    # Review C1: an edge in force by the panel's rule (both filings public, a quoted class pair)
    lineage_edge(con, CIK, SUCC, effective=date(2020, 9, 1), filed=date(2020, 9, 1))
    succ_quote(con, date(2020, 9, 2))
    assert exit_type(con) == "none"


# ---- part 3: shadow candidates -----------------------------------------------------------------

from tests.test_m4_screen import AS_OF, DEI, GAAP, add_buy, add_company, cheap_company, doc_for, flow, inst  # noqa: E402

SHADOW = CIK + 7


def float_fact(v: float, end: str = "2023-06-30", filed: str = "2024-02-15", accn_: str = "k-float"):
    return {(DEI, "EntityPublicFloat", "USD"): [{"end": end, "val": v, "filed": filed, "accn": accn_, "form": "10-K",
                                                  "fy": 2023, "fp": "FY"}]}


def shadow_company(con, cik: int = SHADOW, float_usd: float = 80_000_000, financial: bool = False,
                   listed: bool = True, debt: float = 1_000_000, **float_kw):
    """No prices. Cash 6M, debt 1M, EBIT 20M, FCF 16M: on an 80M float, EV/EBIT 3.75. `listed`: an
    exchange registration (Form 8-A12B) filed 2019-06-03, before every rebalance here (review C6, C8:
    the population is issuers with dated evidence of a listing)."""
    from src.ingestion.companyfacts import load_docs
    tags = {
        (DEI, "EntityCommonStockSharesOutstanding", "shares"): [inst("2024-07-25", 1_000_000)],
        (GAAP, "CashAndCashEquivalentsAtCarryingValue", "USD"): [inst("2024-06-30", 6_000_000)],
        (GAAP, "LongTermDebt", "USD"): [inst("2024-06-30", debt)],
        (GAAP, "OperatingIncomeLoss", "USD"): flow(20_000_000),
        (GAAP, "NetCashProvidedByUsedInOperatingActivities", "USD"): flow(18_000_000),
        (GAAP, "PaymentsToAcquirePropertyPlantAndEquipment", "USD"): flow(2_000_000),
        **float_fact(float_usd, **float_kw),
    }
    load_docs(con, [doc_for(cik, tags)])
    con.execute("INSERT INTO companies (cik, name, is_financial, is_shell) VALUES (?, 'SHADOW Corp', ?, FALSE)",
                [cik, financial])
    con.execute("""INSERT OR IGNORE INTO form4_quarters SELECT '2024q' || q, 'dataset', TIMESTAMP '2099-01-01'
                   FROM range(1, 5) t(q)""")
    if listed:
        listing_entry(con, date(2019, 6, 3), cik)


def listing_entry(con, filed: date, cik: int = SHADOW, form: str = "8-A12B"):
    con.execute("INSERT INTO listing_index VALUES ('x', ?, ?, ?, ?)", [accn(next(_n), 20), cik, form, filed])


def population(con, as_of: date = AS_OF) -> list[int]:
    from src import survivorship as sv
    sv.prepare(con)
    return [c for (c,) in con.execute(f"SELECT cik FROM ({sv.shadow_px_sql()}) ORDER BY 1", {"as_of": as_of}).fetchall()]


def test_an_unpriced_filer_with_a_float_of_75m_or_more_is_in_the_population(con):
    shadow_company(con)
    add_company(con, CIK, "ACME", {**cheap_company(), **float_fact(500_000_000)})      # priced: out
    shadow_company(con, SHADOW + 1, float_usd=74_000_000)                                  # too small
    shadow_company(con, SHADOW + 2, financial=True)                                        # financial
    shadow_company(con, SHADOW + 3, end="2022-06-30", filed="2023-05-31")                  # filed too long ago
    shadow_company(con, SHADOW + 4, filed="2024-09-04")                                    # filed after as_of
    assert population(con) == [SHADOW]


def test_the_float_is_aged_by_its_filing_not_its_date(con):
    """Dry check 2026-12-09: a 10-K states the float at the end of the second quarter before it, so
    at a December month-end a calendar-year filer's latest float is about 18 months old. Aged by its
    date, most of the population fell out (534 filers on 2012-12-31 against about 2,500)."""
    shadow_company(con, end="2022-06-30", filed="2023-06-05")          # dated 26 months back, filed 456 days back
    assert population(con) == [SHADOW]
    assert population(con, date(2024, 9, 4)) == []                       # 457 days after the filing


def test_a_filer_that_already_exited_is_not_in_the_population(con):
    shadow_company(con)
    exit_form(con, "15-12G", date(2024, 5, 1), cik=SHADOW)      # after its float's 10-K, before as_of
    assert population(con) == []


def test_an_exit_before_the_floats_filing_does_not_remove_it(con):
    shadow_company(con)
    exit_form(con, "15-12G", date(2023, 5, 1), cik=SHADOW)
    assert population(con) == [SHADOW]


def test_a_predecessor_whose_successor_carries_on_is_not_in_the_population(con):
    shadow_company(con)
    lineage_edge(con, SHADOW, SUCC, effective=date(2024, 8, 1), filed=date(2024, 8, 1))   # review C1: with evidence
    succ_quote(con, date(2024, 8, 2))
    assert population(con) == []


def shadow_rows(con, as_of: date = AS_OF) -> dict:
    from src import survivorship as sv
    from src.screen import Filters, rank_sql
    sv.prepare(con)
    rel = con.sql(rank_sql(Filters(), f"({sv.shadow_metrics_sql()})"), params={"as_of": as_of})
    return {r["cik"]: r for r in (dict(zip(rel.columns, t)) for t in rel.fetchall())}


def test_a_shadow_company_screens_on_its_float(con):
    shadow_company(con)
    add_buy(con, SHADOW, "sb1")
    r = shadow_rows(con)[SHADOW]
    assert r["mcap"] == 80_000_000 and r["ev"] == 75_000_000 and r["ev_ebit"] == 3.75
    assert r["close_raw"] is None and r["ticker"] is None and r["shadow"] is True
    assert (r["status"], r["issues"], r["failed_filters"]) == ("shortlist", [], [])


def test_a_shadow_company_without_an_insider_buy_fails_as_a_priced_one_would(con):
    shadow_company(con)
    r = shadow_rows(con)[SHADOW]
    assert (r["status"], r["failed_filters"]) == ("fail", ["insider"])


def test_a_shadow_companys_data_issues_still_quarantine_it(con):
    shadow_company(con)
    add_buy(con, SHADOW, "sb1")
    con.execute("DELETE FROM xbrl_facts WHERE cik = ? AND tag = 'LongTermDebt'", [SHADOW])
    r = shadow_rows(con)[SHADOW]
    assert r["status"] == "quarantine" and r["issues"] == ["missing_debt"]


def test_a_shadow_ev_at_or_below_zero_is_an_issue(con):
    shadow_company(con, float_usd=80_000_000)
    add_buy(con, SHADOW, "sb1")
    con.execute("UPDATE xbrl_facts SET value = 90000000 WHERE cik = ? AND tag = 'CashAndCashEquivalentsAtCarryingValue'",
                [SHADOW])
    assert "nonpositive_ev" in shadow_rows(con)[SHADOW]["issues"]


def test_the_priced_screen_is_unchanged(con):
    """The live screen and the priced backtest read the same SQL text as before this build."""
    from src.db.queries import valuation_sql
    from src.screen import metrics_sql
    assert "float_usd" not in valuation_sql() and "float_usd" not in metrics_sql(90, "as_first_reported")


# ---- part 4: assumed returns and the corrected E and H -----------------------------------------

ME = date(2024, 8, 31)                      # a month-end: the snapshot's as_of (prices to 08-30)


def priced_and_shadow(con, shadow_still_filing: bool):
    """ACME priced (12 to 15 over the 12 months: +25%) and SHADOW unpriced; both shortlisted."""
    add_company(con, CIK, "ACME", cheap_company())
    # 15 at the exit (2025-08-29) and a later close, so the 12-month window has ended in the data
    con.execute("""INSERT INTO prices (cik, ticker, price_date, close_raw, source)
                   VALUES (?, 'ACME', DATE '2025-08-29', 15, 't'), (?, 'ACME', DATE '2025-09-30', 15, 't')""",
                [CIK, CIK])
    add_buy(con, CIK, "b1")
    shadow_company(con)
    add_buy(con, SHADOW, "sb1")
    if shadow_still_filing:
        periodic(con, date(2025, 8, 1), cik=SHADOW)


def built(con, tmp_path, still_filing: bool):
    from src import survivorship as sv
    priced_and_shadow(con, still_filing)
    sv.build(con, [ME], tmp_path)
    return sv


@pytest.mark.parametrize("still_filing, kind", [(True, "none"), (False, "unknown")])
def test_a_shadow_row_returns_the_priced_universe_plus_its_scenario_excess(con, tmp_path, still_filing, kind):
    sv = built(con, tmp_path, still_filing)
    assert con.execute("SELECT u FROM sv_u WHERE m = 12").fetchall() == [(pytest.approx(0.25),)]
    assert con.execute("SELECT exit_type FROM sv_exit WHERE m = 12").fetchall() == [(kind,)]
    for scen, excess in sv.SCENARIOS.items():
        r = con.execute(f"SELECT ret_12m FROM ({sv.shadow_panel_sql(scen)})").fetchall()
        assert r == [(pytest.approx(0.25 + excess[kind]),)]


def test_the_corrected_month_has_both_picks_and_both_in_the_benchmark(con, tmp_path):
    sv = built(con, tmp_path, still_filing=False)                 # unknown: central -50%
    months = sv.months(con, "central", [ME], mature_through=ME, cost_bps=0)
    assert [p["cik"] for p in months[0]["picks"]] == [CIK, SHADOW]
    assert [p["return_net"] for p in months[0]["picks"]] == [pytest.approx(0.25), pytest.approx(-0.25)]
    assert months[0]["benchmark"] == pytest.approx(0.0)
    plain = sv.months(con, None, [ME], mature_through=ME, cost_bps=0)
    assert [p["cik"] for p in plain[0]["picks"]] == [CIK] and plain[0]["benchmark"] == pytest.approx(0.25)


def test_a_shadow_row_has_no_return_where_the_universe_has_none(con, tmp_path):
    sv = built(con, tmp_path, still_filing=True)
    con.execute("DELETE FROM prices WHERE price_date >= DATE '2025-08-29'")
    sv.build(con, [ME], tmp_path)
    assert con.execute(f"SELECT ret_12m FROM ({sv.shadow_panel_sql('central')})").fetchall() == [(None,)]


def test_counts_for_the_report(con, tmp_path):
    sv = built(con, tmp_path, still_filing=True)
    c = sv.counts(con)
    assert c["population_avg"] == 1 and c["shadow_picks"] == 1 and c["months_with_shadow_picks"] == 1
    assert c["insider_price_check_skipped"] == 1
    assert c["pick_exit_types_12m"] == {"none": 1}


def test_shadow_snapshots_are_cached_by_their_inputs(con, tmp_path):
    from src import survivorship as sv
    priced_and_shadow(con, True)
    sv.prepare(con)
    assert sv.shadow_snapshots(con, [ME], tmp_path) == 1
    assert sv.shadow_snapshots(con, [ME], tmp_path) == 0
    exit_form(con, "15-12G", date(2024, 8, 1), cik=SHADOW)          # a new exit before ME: recompute
    sv.prepare(con)
    assert sv.shadow_snapshots(con, [ME], tmp_path) == 1


def test_the_reading_rule_is_the_plans():
    from src import survivorship as sv
    assert sv.reading({"low": 0.01, "central": 0.05}) == "survives"
    assert sv.reading({"low": -0.01, "central": 0.05}) == "fragile"
    assert sv.reading({"low": -0.05, "central": 0.0}) == "gone"
    assert sv.reading({"low": None, "central": None}) == "unknown"


def test_the_scenarios_are_the_plans_table():
    from src import survivorship as sv
    assert sv.SCENARIOS["central"] == {"bankruptcy": -0.95, "delisting": -0.50, "deregistration": -0.25,
                                       "merger": 0.15, "none": 0.0, "unknown": -0.50}
    assert {k: v["unknown"] for k, v in sv.SCENARIOS.items()} == {"low": -1.0, "central": -0.5, "high": 0.0}


def test_the_gap_per_year_counts_the_population_priced_and_not(con, tmp_path):
    from src import survivorship as sv
    priced_and_shadow(con, True)
    con.execute("DELETE FROM xbrl_facts WHERE cik = ? AND tag = 'EntityPublicFloat'", [CIK])
    from src.ingestion.companyfacts import load_docs
    load_docs(con, [doc_for(CIK, float_fact(500_000_000, accn_="k-acme"))])
    sv.prepare(con)
    assert sv.gap_by_year(con, [ME]) == {2024: {"population": 2, "unpriced": 1, "gap": 0.5, "unknown_listing": 0}}


def test_the_report_states_the_reading_and_both_windows():
    from src import survivorship as sv
    base = {"E": 0.1, "E_ci95": [-0.01, 0.2], "H": 0.5, "H_ci95": [0.4, 0.6],
            "states": {"measured": 10, "empty": 2, "unmeasured": 0, "immature": 1}}
    res = {"windows": {w: {s: base for s in ("uncorrected",) + tuple(sv.SCENARIOS)} for w in ("full", "recent")},
           "reading": "fragile", "counts": {"population_avg": 900.0, "population_min": 10, "population_max": 1500,
                                            "shadow_picks": 7, "months_with_shadow_picks": 5,
                                            "insider_price_check_skipped": 7, "pick_exit_types_12m": {"none": 7},
                                            "population_exit_types_12m": {"none": 9}, "shadow_status": {"fail": 9}},
           "gap_by_year": {2012: {"population": 2000, "unpriced": 1100, "gap": 0.55}}, "recent_from": "2020-12-31"}
    md = sv.render(res, {"run_date": "2026-12-10", "db": "x.duckdb", "db_sha256": "abc", "commit": "c"})
    assert "Reading: **fragile**" in md and "| central |" in md and "2020-12-31" in md and "| 2012 |" in md


# ---- Codex post-merge review, round 1 (reviews/M13-survivorship-build.md) ----------------------

SUCC = SHADOW + 50


def lineage_edge(con, pred: int, succ: int, effective: date, filed: date, symbol: str = "SUCC"):
    """A reviewed 1:1 edge with full evidence: both filings dated `filed`, one class pair `symbol`."""
    con.execute("""INSERT INTO issuer_lineage VALUES (?, ?, ?, 'acc-s', '8-K12B', ?, 'Item 2.01', 'q',
                                                      'acc-c', ?, 'cover', 'q', 1.0)""",
                [pred, succ, effective, filed, filed])
    con.execute("INSERT INTO issuer_lineage_classes VALUES (?, ?, 'Old Common', 'New Common', ?)",
                [pred, succ, symbol])


def succ_quote(con, d: date, succ: int = SUCC, ticker: str = "SUCC"):
    con.execute("INSERT INTO prices (cik, ticker, price_date, close_raw, source) VALUES (?, ?, ?, 10, 't')",
                [succ, ticker, d])


def test_c1_an_edge_is_not_in_force_before_its_filings_are_public(con):
    shadow_company(con)
    lineage_edge(con, SHADOW, SUCC, effective=date(2024, 8, 1), filed=date(2024, 10, 1))
    succ_quote(con, date(2024, 10, 2))
    assert population(con, date(2024, 9, 3)) == [SHADOW]            # evidence not yet filed
    assert population(con, date(2024, 10, 31)) == []                # filed, and the successor is quoted


def test_c1_an_edge_whose_evidence_comes_after_the_horizon_does_not_hide_an_exit(con):
    exit_form(con, "15-12G", date(2020, 9, 1))
    lineage_edge(con, CIK, SUCC, effective=date(2020, 8, 1), filed=date(2021, 8, 1))   # after TARGET
    succ_quote(con, date(2021, 8, 2))
    assert exit_type(con) == "deregistration"


def test_c1_an_edge_in_force_by_the_target_is_a_continuation(con):
    exit_form(con, "15-12G", date(2020, 9, 1))
    lineage_edge(con, CIK, SUCC, effective=date(2020, 8, 1), filed=date(2020, 9, 1))
    succ_quote(con, date(2020, 9, 2))
    assert exit_type(con) == "none"


def test_c2_a_predecessor_priced_through_its_successors_quotes_is_not_shadow(con):
    """XOM on the run copy: today's ticker map files the whole quote history under the successor's
    CIK, years before the edge takes effect. The predecessor is the same security, already in the
    priced panel: one benchmark observation, not a priced one plus a shadow one."""
    shadow_company(con)
    lineage_edge(con, SHADOW, SUCC, effective=date(2026, 7, 1), filed=date(2026, 7, 1))
    succ_quote(con, date(2024, 8, 30))                               # before AS_OF, under the successor
    assert population(con) == []


def test_c2_a_successor_quote_with_another_ticker_does_not_price_the_predecessor(con):
    shadow_company(con)
    lineage_edge(con, SHADOW, SUCC, effective=date(2026, 7, 1), filed=date(2026, 7, 1))
    succ_quote(con, date(2024, 8, 30), ticker="OTHER")
    assert population(con) == [SHADOW]


def test_c3_a_change_to_the_exit_rules_rebuilds_the_shadow_snapshot(con, tmp_path, monkeypatch):
    from src import survivorship as sv
    priced_and_shadow(con, True)
    exit_form(con, "15-12G", date(2024, 8, 1), cik=SHADOW)           # excludes SHADOW on ME
    sv.prepare(con)
    assert sv.shadow_snapshots(con, [ME], tmp_path) == 1
    monkeypatch.setattr(sv, "DEREGISTRATION_FORMS", ("15-12B", "15-15D"))   # the rule changes, rows do not
    sv.prepare(con)
    assert sv.shadow_snapshots(con, [ME], tmp_path) == 1
    cached = con.execute(f"SELECT cik FROM read_parquet('{sv.shadow_dir(tmp_path)}/*.parquet')").fetchall()
    assert (SHADOW,) in cached


def test_c4_an_exit_index_short_of_the_horizon_is_a_coverage_gap(con):
    from src import survivorship as sv
    for q, at in (("2024q3", datetime(2024, 10, 1)), ("2024q4", datetime(2024, 11, 15))):
        con.execute("INSERT INTO exit_quarters VALUES (?, 0, '0', 0, NULL, ?, 'full-index')", [q, at])
    assert sv.exit_index_gaps(con, date(2024, 7, 31), date(2024, 10, 31)) == []
    assert sv.exit_index_gaps(con, date(2024, 7, 31), date(2024, 12, 31)) == ["2024q4"]   # read to 11-15
    assert sv.exit_index_gaps(con, date(2024, 4, 30), date(2024, 9, 30)) == ["2024q2"]    # never read
    with pytest.raises(ValueError, match="2024q4"):
        sv.require_exit_index(con, date(2024, 7, 31), date(2024, 12, 31))


def test_c4_8ks_without_items_in_a_shadow_window_are_counted(con, tmp_path):
    sv = built(con, tmp_path, still_filing=True)
    con.execute("INSERT INTO filings_8k VALUES ('acc-noitems', ?, '8-K', DATE '2025-01-15', NULL, NULL, NULL, NULL)",
                [SHADOW])
    sv.build(con, [ME], tmp_path)
    assert sv.counts(con)["shadow_windows_with_8k_missing_items"] == 1


def test_c5_a_bankruptcy_first_reported_in_an_8k_amendment_counts(con):
    eight_k(con, date(2020, 8, 1), "8.01")
    eight_k(con, date(2020, 9, 1), "1.03", form="8-K/A")
    exit_form(con, "15-12G", date(2020, 11, 2))
    assert exit_type(con) == "bankruptcy"


def test_c6_a_never_listed_filer_is_not_in_the_population(con):
    """Publix (82 of 200 shadow picks in the 2026-12-09 run) has a large float and was never on an
    exchange. User, 2026-12-10: exclude never-listed issuers."""
    shadow_company(con, listed=False)
    assert population(con) == []


@pytest.mark.parametrize("form", ["25", "25-NSE", "15-12B"])
def test_c8_an_eventual_delisting_alone_is_not_listing_evidence(con, form):
    """Codex re-check C8: a later Form 25 or 15-12B proves a listing before the exit, not when it began.
    Before the fix this filer entered the population on evidence dated after the rebalance."""
    shadow_company(con, listed=False)
    exit_form(con, form, date(2025, 3, 1), cik=SHADOW)
    assert population(con) == []


def test_c7_an_exit_on_the_floats_filing_day_removes_the_filer(con):
    shadow_company(con)                                              # float filed 2024-02-15
    exit_form(con, "15-12G", date(2024, 2, 15), cik=SHADOW)
    assert population(con, date(2024, 2, 29)) == []
    assert population(con) == []


def test_note_c4_the_report_states_both_directions_of_the_float_bias():
    """A smaller market cap eases the EV/EBIT gate and tightens the debt gate (Codex note C4)."""
    from src import survivorship as sv
    base = {"E": 0.1, "E_ci95": [-0.01, 0.2], "H": 0.5, "H_ci95": [0.4, 0.6],
            "states": {"measured": 10, "empty": 2, "unmeasured": 0, "immature": 1}}
    res = {"windows": {w: {s: base for s in ("uncorrected",) + tuple(sv.SCENARIOS)} for w in ("full", "recent")},
           "reading": "fragile", "counts": {"population_avg": 900.0, "population_min": 10, "population_max": 1500,
                                            "shadow_picks": 7, "months_with_shadow_picks": 5,
                                            "insider_price_check_skipped": 7, "pick_exit_types_12m": {"none": 7},
                                            "population_exit_types_12m": {"none": 9}, "shadow_status": {"fail": 9},
                                            "shadow_windows_with_8k_missing_items": 3},
           "gap_by_year": {}, "recent_from": "2020-12-31"}
    md = sv.render(res, {"run_date": "2026-12-10", "db": "x.duckdb", "db_sha256": "abc", "commit": "c"})
    assert "debt gate more easily" in md and "only admits" not in md
    assert "items were never read: 3" in md


@pytest.mark.parametrize("float_usd, ev_ebit, passes_debt", [(80_000_000, 5.05, False), (90_000_000, 5.55, True)])
def test_note_c4_a_low_float_also_tightens_the_debt_gate(con, float_usd, ev_ebit, passes_debt):
    """Codex note C4: $21M net debt (27M debt, 6M cash), EBIT 20M. On an 80M float EV/EBIT is 5.05
    but net debt is 26.25% of it (over the 25% gate); on 90M, 5.55 and 23.33%."""
    shadow_company(con, float_usd=float_usd, debt=27_000_000)
    add_buy(con, SHADOW, "sb1")
    r = shadow_rows(con)[SHADOW]
    assert r["ev_ebit"] == pytest.approx(ev_ebit) and r["pass_ev_ebit"] is True
    assert r["pass_debt"] is passes_debt


def test_c4_a_whole_quarter_whose_bound_is_a_weekend_is_read(con):
    """Rerun 2026-12-10: 2024q2's bound is Saturday 06-29 (no EDGAR business day after it), so the
    quarter is whole. exit_index_gaps flagged it, and 22 such quarters, from the bound alone."""
    from src import survivorship as sv
    con.execute("INSERT INTO exit_quarters VALUES ('2024q2', 0, '0', 0, TIMESTAMP '2026-12-05 08:29:47', "
                "TIMESTAMP '2024-06-29', 'full-index')")
    assert sv.exit_index_gaps(con, date(2024, 4, 30), date(2024, 6, 30)) == []


# ---- Codex re-check, round 1 (reviews/M13-survivorship-build.md C2, C4, C8; note C4) ------------

def test_c8_an_exchange_registration_filed_after_the_rebalance_is_not_listed_yet(con):
    shadow_company(con, listed=False)
    listing_entry(con, date(2025, 1, 10))                            # lists after AS_OF
    assert population(con) == []


def test_c8_an_exchange_registration_by_the_rebalance_is_listed(con):
    shadow_company(con, listed=False)
    listing_entry(con, date(2016, 4, 1))
    assert population(con) == [SHADOW]


def test_c8_a_delisting_after_the_last_registration_ends_the_listing(con):
    """Listed 2015, delisted 2018 (before the float's filing, so C7 does not see it), registered again
    2024-08-01: out between the delisting and the new registration, in after it."""
    shadow_company(con, listed=False)
    listing_entry(con, date(2015, 3, 2))
    exit_form(con, "25-NSE", date(2018, 5, 1), cik=SHADOW)
    assert population(con) == []
    listing_entry(con, date(2024, 8, 1))
    assert population(con) == []          # review C9 (user 2026-12-15, option 1): no reopening by index


def test_c8_a_common_cover_counts_from_its_filing_date(con):
    shadow_company(con, listed=False)
    con.execute("INSERT INTO security_covers VALUES (?, 'cov-1', 'SHDW', 'Common Stock', 'common')", [SHADOW])
    con.execute("INSERT INTO security_reads VALUES (?, 'cov-1', DATE '2025-02-20', 'ok', NULL, now(), 1)", [SHADOW])
    assert population(con) == []                                     # cover filed after AS_OF
    con.execute("UPDATE security_reads SET filed = DATE '2024-02-20' WHERE cik = ?", [SHADOW])
    assert population(con) == [SHADOW]


def test_c8_the_gap_per_year_counts_filers_with_no_dated_listing(con, tmp_path):
    from src import survivorship as sv
    priced_and_shadow(con, True)
    shadow_company(con, SHADOW + 9, listed=False)
    sv.prepare(con)
    assert sv.gap_by_year(con, [ME])[2024]["unknown_listing"] == 1


def test_c8_a_listing_quarter_keeps_only_exchange_registrations(con):
    lines = [exit_line("8-A12B", date(2024, 7, 1), 1), exit_line("8-A12B/A", date(2024, 7, 2), 2),
             exit_line("8-A12G", date(2024, 7, 3), 3), exit_line("25", date(2024, 7, 5), 4)]
    raw = gz(form_idx(lines, date(2024, 9, 30)))
    assert nx.load_quarter(con, "2024q3", raw, headers(raw), FETCHED, nx.LISTINGS) == 2
    assert con.execute("SELECT form_type FROM listing_index ORDER BY accn").fetchall() == [("8-A12B",), ("8-A12B/A",)]
    assert con.execute("SELECT count(*) FROM exit_index").fetchall() == [(0,)]


def test_c8_a_run_needs_the_listing_index_read_from_1993(con):
    from src import survivorship as sv
    with pytest.raises(ValueError, match="listing index not read through"):
        sv.require_listing_index(con, date(2024, 8, 31))
    for y in range(1993, 2025):
        for q in range(1, 5):
            con.execute("INSERT INTO listing_quarters VALUES (?, 0, '0', 0, NULL, ?, 'full-index')",
                        [f"{y}q{q}", datetime(y + (q == 4), 1 if q == 4 else 3 * q + 1, 1)])
    sv.require_listing_index(con, date(2024, 8, 31))


def test_c2_a_successor_now_quoted_under_another_class_does_not_price_the_predecessor(con):
    """Codex re-check C2: the matching symbol must be the successor's latest quote by the rebalance,
    not any old one."""
    shadow_company(con)
    lineage_edge(con, SHADOW, SUCC, effective=date(2026, 7, 1), filed=date(2026, 7, 1))
    succ_quote(con, date(2023, 5, 1))                                # the matching class, years ago
    succ_quote(con, date(2024, 8, 30), ticker="SUCC.B")              # the latest quote: another class
    assert population(con) == [SHADOW]


def test_c4_an_8k_only_in_the_index_counts_as_missing_items(con, tmp_path):
    """Codex re-check C4: the 8-K is indexed but its submissions row is missing altogether."""
    sv = built(con, tmp_path, still_filing=True)
    con.execute("INSERT INTO nt8k_index VALUES ('2025q1', 'acc-index-only', ?, '8-K', DATE '2025-01-15')", [SHADOW])
    sv.build(con, [ME], tmp_path)
    assert sv.counts(con)["shadow_windows_with_8k_missing_items"] == 1


def test_note_c4_the_report_says_the_float_changes_the_rank_but_cannot_cut_a_pick():
    from src import survivorship as sv
    base = {"E": 0.1, "E_ci95": [-0.01, 0.2], "H": 0.5, "H_ci95": [0.4, 0.6],
            "states": {"measured": 10, "empty": 2, "unmeasured": 0, "immature": 1}}
    res = {"windows": {w: {s: base for s in ("uncorrected",) + tuple(sv.SCENARIOS)} for w in ("full", "recent")},
           "reading": "fragile", "counts": {"population_avg": 900.0, "population_min": 10, "population_max": 1500,
                                            "shadow_picks": 7, "months_with_shadow_picks": 5,
                                            "insider_price_check_skipped": 7, "pick_exit_types_12m": {"none": 7},
                                            "population_exit_types_12m": {"none": 9}, "shadow_status": {"fail": 9},
                                            "shadow_windows_with_8k_missing_items": 3},
           "gap_by_year": {}, "recent_from": "2020-12-31"}
    md = sv.render(res, {"run_date": "2026-12-10", "db": "x.duckdb", "db_sha256": "abc", "commit": "c"})
    assert "changes their EV/EBIT rank" in md and "not their order" not in md


def test_a_quarter_whose_index_sec_rebuilt_after_it_ended_is_whole(con):
    """1993q1 on the 2026-12-10b copy: EDGAR's pilot index ends 1993-02-26, so its newest line
    cannot prove coverage; SEC last modified the file on 2026-12-05, after the quarter ended."""
    from src import survivorship as sv
    con.execute("INSERT INTO listing_quarters VALUES ('1993q1', 0, '0', 445, TIMESTAMP '2026-12-05 06:00:08', "
                "TIMESTAMP '1993-02-27', 'full-index')")
    con.execute("INSERT INTO listing_quarters VALUES ('1993q2', 0, '0', 406, TIMESTAMP '1993-06-29 06:00:00', "
                "TIMESTAMP '1993-05-15', 'full-index')")       # modified before the quarter ended
    assert sv.exit_index_gaps(con, date(1993, 1, 1), date(1993, 6, 30), "listing_quarters") == ["1993q2"]


# --- Codex re-check round 2: C10 ------------------------------------------------------------------

def test_c10_a_late_modified_partial_quarter_is_still_a_gap(con):
    """Codex's case: a daily-index exit quarter read through 2024-05-01, its file modified 2025-02-01.
    Republished early bytes do not cover May and June."""
    from src import survivorship as sv
    con.execute("INSERT INTO exit_quarters VALUES ('2024q2', 10, '0', 100, TIMESTAMP '2025-02-01 06:00:00', "
                "TIMESTAMP '2024-05-01', 'daily-index')")
    assert sv.exit_index_gaps(con, date(2024, 4, 1), date(2024, 6, 30)) == ["2024q2"]


@pytest.mark.parametrize("quarter, source", [("1994q1", "full-index"), ("1993q2", "daily-index")])
def test_c10_the_late_modified_exception_is_only_the_1993_pilot_full_index(con, quarter, source):
    from src import survivorship as sv
    y = int(quarter[:4])
    con.execute("INSERT INTO listing_quarters VALUES (?, 0, '0', 400, TIMESTAMP '2026-12-05 06:00:08', ?, ?)",
                [quarter, datetime(y, 2 if quarter.endswith("q1") else 5, 15), source])
    first = date(y, 1, 1) if quarter.endswith("q1") else date(y, 4, 1)
    assert sv.exit_index_gaps(con, first, date(first.year, first.month + 2, 28), "listing_quarters") == [quarter]


def test_c10_the_three_pilot_quarters_on_the_12_10b_copy_stay_whole(con):
    """The only quarters on copy 12-10b that need the exception: listing 1993q1-q3, full index."""
    from src import survivorship as sv
    for q, read in (("1993q1", "1993-02-27"), ("1993q2", "1993-05-15"), ("1993q3", "1993-09-29")):
        con.execute(f"INSERT INTO listing_quarters VALUES ('{q}', 0, '0', 400, TIMESTAMP '2026-12-05 06:00:08', "
                    f"TIMESTAMP '{read}', 'full-index')")
    assert sv.exit_index_gaps(con, date(1993, 1, 1), date(1993, 9, 30), "listing_quarters") == []


# --- Codex re-check round 2: C9 (user 2026-12-15: option 1, tighten and label) ----------------------

def test_c9_an_amendment_never_starts_a_listing(con):
    """An 8-A12B/A amends a registration: it proves neither a new listing nor its class."""
    shadow_company(con, listed=False)
    listing_entry(con, date(2016, 4, 1), form="8-A12B/A")
    assert population(con) == []


def test_c9_an_amendment_after_a_delisting_does_not_readmit(con):
    """Codex's fixture: out after a Form 25-NSE, then back in on an unclassified 8-A12B/A."""
    shadow_company(con)                                              # 8-A12B 2019-06-03
    exit_form(con, "25-NSE", date(2021, 5, 3), cik=SHADOW)
    listing_entry(con, date(2022, 2, 1), form="8-A12B/A")
    assert population(con) == []


def test_c9_a_registration_after_a_delisting_does_not_readmit(con):
    """It may list another class (a preferred or a note): the index names none."""
    shadow_company(con)
    exit_form(con, "25", date(2021, 5, 3), cik=SHADOW)
    listing_entry(con, date(2022, 2, 1))
    assert population(con) == []


def test_c9_a_common_cover_after_a_delisting_still_lists(con):
    """A cover naming a common class is class evidence, dated by its filing."""
    shadow_company(con)
    exit_form(con, "25", date(2021, 5, 3), cik=SHADOW)
    con.execute("INSERT INTO security_covers VALUES (?, 'cov-1', 'SHDW', 'Common Stock', 'common')", [SHADOW])
    con.execute("INSERT INTO security_reads VALUES (?, 'cov-1', DATE '2024-02-20', 'ok', NULL, now(), 1)", [SHADOW])
    assert population(con) == [SHADOW]


@pytest.mark.parametrize("cik", ["r.cik", "c.cik"])
def test_c11_the_cover_query_refuses_an_outer_alias_it_would_shadow(cik):
    """Its own tables are c and r: an outer row under either name would bind to them, not to the caller."""
    from src import survivorship as sv
    with pytest.raises(ValueError, match="alias"):
        sv.common_cover_sql(cik)


def test_c9_the_report_counts_shadow_picks_with_no_class_proof(con, tmp_path):
    """Codex: all 71 shadow picks on 12-10b rest on the index alone (no common cover by the rebalance).
    The count is reported, and the result is named an issuer-level registration sensitivity."""
    sv = built(con, tmp_path, True)
    assert sv.counts(con)["shadow_picks_without_class_proof"] == 1
    # Review C11: another issuer's timely cover proves nothing about the pick, nor does its own later one.
    for cik, accn, filed in ((SHADOW + 1, "cov-other", "2024-02-20"), (SHADOW, "cov-late", "2099-01-04")):
        con.execute("INSERT INTO security_covers VALUES (?, ?, 'SHDW', 'Common Stock', 'common')", [cik, accn])
        con.execute("INSERT INTO security_reads VALUES (?, ?, ?::DATE, 'ok', NULL, now(), 1)", [cik, accn, filed])
        assert sv.counts(con)["shadow_picks_without_class_proof"] == 1, accn
    con.execute("INSERT INTO security_covers VALUES (?, 'cov-1', 'SHDW', 'Common Stock', 'common')", [SHADOW])
    con.execute("INSERT INTO security_reads VALUES (?, 'cov-1', DATE '2024-02-20', 'ok', NULL, now(), 1)", [SHADOW])
    assert sv.counts(con)["shadow_picks_without_class_proof"] == 0
    base = {"E": 0.1, "E_ci95": [-0.01, 0.2], "H": 0.5, "H_ci95": [0.4, 0.6],
            "states": {"measured": 10, "empty": 2, "unmeasured": 0, "immature": 1}}
    res = {"windows": {w: {s: base for s in ("uncorrected",) + tuple(sv.SCENARIOS)} for w in ("full", "recent")},
           "reading": "survives", "counts": {**sv.counts(con), "shadow_picks_without_class_proof": 71, "shadow_picks": 71},
           "gap_by_year": {}, "recent_from": "2020-12-31"}
    md = sv.render(res, {"run_date": "2026-12-15", "db": "x.duckdb", "db_sha256": "abc", "commit": "c"})
    assert "issuer-level registration sensitivity" in md
    assert "71 of 71 shadow picks have no cover naming a common class" in md
