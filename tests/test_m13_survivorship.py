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
    con.execute("INSERT INTO issuer_lineage (predecessor_cik, successor_cik, effective) VALUES (?, 1, DATE '2020-09-01')",
                [CIK])
    assert exit_type(con) == "none"


# ---- part 3: shadow candidates -----------------------------------------------------------------

from tests.test_m4_screen import AS_OF, DEI, GAAP, add_buy, add_company, cheap_company, doc_for, flow, inst  # noqa: E402

SHADOW = CIK + 7


def float_fact(v: float, end: str = "2023-06-30", filed: str = "2024-02-15", accn_: str = "k-float"):
    return {(DEI, "EntityPublicFloat", "USD"): [{"end": end, "val": v, "filed": filed, "accn": accn_, "form": "10-K",
                                                  "fy": 2023, "fp": "FY"}]}


def shadow_company(con, cik: int = SHADOW, float_usd: float = 80_000_000, financial: bool = False, **float_kw):
    """No prices. Cash 6M, debt 1M, EBIT 20M, FCF 16M: on an 80M float, EV/EBIT 3.75."""
    from src.ingestion.companyfacts import load_docs
    tags = {
        (DEI, "EntityCommonStockSharesOutstanding", "shares"): [inst("2024-07-25", 1_000_000)],
        (GAAP, "CashAndCashEquivalentsAtCarryingValue", "USD"): [inst("2024-06-30", 6_000_000)],
        (GAAP, "LongTermDebt", "USD"): [inst("2024-06-30", 1_000_000)],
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
    con.execute("INSERT INTO issuer_lineage (predecessor_cik, successor_cik, effective) VALUES (?, 1, DATE '2024-08-01')",
                [SHADOW])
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
    assert sv.gap_by_year(con, [ME]) == {2024: {"population": 2, "unpriced": 1, "gap": 0.5}}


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
