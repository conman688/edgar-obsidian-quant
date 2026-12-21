"""ROADMAP item 16: the M13 picks' sector mix per month, a dated diagnostic.

A pick's sector is the SIC division of the SIC its filings carried as of the rebalance
(sic_as_of_sql, as_filed), never today's companies.sic. Unproved is "Unknown". Picks, order and
returns never read it.
"""
import copy
from datetime import date

import pytest

from src import m13, sectors
from src.backtest import VARIANTS
from src.db.schema import connect
from src.screen import metrics_sql, rank_sql
from tests.test_failure_modes import CIK
from tests.test_m4_screen import AS_OF, add_buy, add_company, cheap_company
from tests.test_m13_sic_as_filed import edition
from tests.test_m13_sic_as_of import load, sub

JAN, FEB, MAR = date(2025, 1, 31), date(2025, 2, 28), date(2025, 3, 31)


@pytest.fixture
def con():
    return connect(":memory:")


def month(as_of, *ciks):
    return {"as_of": as_of.isoformat(), "mature": True, "benchmark": 0.0,
            "picks": [{"cik": c, "return_net": None, "signals": {}} for c in ciks]}


def by_month(res):
    return {m["as_of"]: m["sectors"] for m in res["months"]}


def test_a_sic_change_after_the_rebalance_leaves_the_old_sector(con, tmp_path):
    add_company(con, CIK, "ACME", cheap_company())
    con.execute("UPDATE companies SET sic = 1311 WHERE cik = ?", [CIK])          # today's: mining
    load(con, tmp_path, "2025q1_notes", [sub("a", CIK, "7372", "2025-01-15"),
                                         sub("b", CIK, "1311", "2025-03-10")], "2026-04-07")
    res = sectors.sector_counts(con, [month(JAN, CIK), month(FEB, CIK), month(MAR, CIK)])
    assert by_month(res) == {"2025-01-31": {"Services": 1}, "2025-02-28": {"Services": 1},
                             "2025-03-31": {"Mining": 1}}


def test_a_filing_on_the_rebalance_day_is_not_read(con, tmp_path):
    """EDGAR can disseminate it after the close, so it counts from the next day (as_filed)."""
    load(con, tmp_path, "2025q1_notes", [sub("a", CIK, "7372", "2025-01-15"),
                                         sub("b", CIK, "1311", "2025-01-31")], "2026-04-07")
    assert by_month(sectors.sector_counts(con, [month(JAN, CIK)])) == {"2025-01-31": {"Services": 1}}


def test_no_reading_is_unknown_never_todays_sic(con):
    add_company(con, CIK, "ACME", cheap_company())
    con.execute("UPDATE companies SET sic = 1311 WHERE cik = ?", [CIK])
    assert by_month(sectors.sector_counts(con, [month(JAN, CIK)])) == {"2025-01-31": {"Unknown": 1}}


def test_two_filings_of_one_day_that_disagree_are_unknown(con, tmp_path):
    """The accession order proves nothing about which SIC is right."""
    load(con, tmp_path, "2025q1_notes", [sub("a", CIK, "7372", "2025-01-15"),
                                         sub("b", CIK, "1311", "2025-02-10"),
                                         sub("c", CIK, "2834", "2025-02-10")], "2026-04-07")
    assert by_month(sectors.sector_counts(con, [month(JAN, CIK), month(FEB, CIK)])) == {
        "2025-01-31": {"Services": 1}, "2025-02-28": {"Unknown": 1}}


def test_two_filings_of_one_day_that_agree_are_known(con, tmp_path):
    load(con, tmp_path, "2025q1_notes", [sub("b", CIK, "1311", "2025-02-10"),
                                         sub("c", CIK, "1311", "2025-02-10")], "2026-04-07")
    assert by_month(sectors.sector_counts(con, [month(FEB, CIK)])) == {"2025-02-28": {"Mining": 1}}


def test_counts_reconcile_to_the_picks_and_keep_empty_months(con, tmp_path):
    load(con, tmp_path, "2025q1_notes", [sub("a", 1, "7372", "2025-01-15"), sub("b", 2, "2834", "2025-01-15"),
                                         sub("c", 3, "2911", "2025-01-15")], "2026-04-07")
    res = sectors.sector_counts(con, [month(JAN, 1, 2, 3, 4), month(FEB), month(MAR, 2)])
    assert [(m["as_of"], m["picks"], sum(m["sectors"].values())) for m in res["months"]] == [
        ("2025-01-31", 4, 4), ("2025-02-28", 0, 0), ("2025-03-31", 1, 1)]
    assert res["picks"] == 5 and res["unknown"] == 1
    assert res["totals"] == {"Manufacturing": 3, "Services": 1, "Unknown": 1}
    assert res["major_groups"] == {"28": 2, "29": 1, "73": 1}


@pytest.mark.parametrize("sic,name", [
    (None, "Unknown"), (100, "Agriculture, forestry and fishing"), (999, "Agriculture, forestry and fishing"),
    (1000, "Mining"), (1499, "Mining"), (1500, "Construction"), (1799, "Construction"),
    (2000, "Manufacturing"), (3999, "Manufacturing"), (4000, "Transportation, communications and utilities"),
    (4991, "Transportation, communications and utilities"), (5000, "Wholesale trade"), (5199, "Wholesale trade"),
    (5200, "Retail trade"), (5990, "Retail trade"), (6021, "Finance, insurance and real estate"),
    (6799, "Finance, insurance and real estate"), (7000, "Services"), (8999, "Services"),
    (9100, "Public administration"), (9721, "Public administration"),
    (0, "Nonclassifiable"), (1800, "Nonclassifiable"), (9995, "Nonclassifiable")])
def test_every_sic_has_one_division(sic, name):
    assert sectors.division(sic) == name


# ---- in the M13 run and report ------------------------------------------------------------------

@pytest.fixture(scope="module")
def ran(tmp_path_factory):
    """One M13 run (it takes over a minute): ACME is a pick, and its filings carry SIC 7372."""
    tmp_path = tmp_path_factory.mktemp("sectors")
    path = tmp_path / "copy.duckdb"
    c = connect(str(path))
    add_company(c, CIK, "ACME", cheap_company())
    add_buy(c, CIK, "b1")
    c.execute("UPDATE companies SET sic = 3571 WHERE cik = ?", [CIK])
    load(c, tmp_path, "2024_08_notes", [sub("s", CIK, "7372", "2024-08-01")], "2024-09-05")
    c.close()
    con = m13.open_read_only(str(path))
    r = m13.run(con, date(2023, 9, 30), date(2024, 8, 31), tmp_path / "cache", draws=50,
                mature_through=date(2024, 8, 31))
    picks = con.execute("SELECT as_of, cik FROM m13_rk_default WHERE status = 'shortlist' ORDER BY ALL").fetchall()
    con.close()
    return r, picks


def test_the_run_reports_the_sectors_of_its_own_picks(ran):
    r, picks = ran
    assert picks == [(date(2024, 8, 31), CIK)]
    assert r["sectors"]["totals"] == {"Services": 1}
    assert [(m["as_of"], m["picks"]) for m in r["sectors"]["months"] if m["picks"]] == [("2024-08-31", 1)]
    assert len(r["sectors"]["months"]) == 12


def test_the_report_shows_the_mix_by_sector_and_month(ran):
    md = m13.render(ran[0], {"run_date": "d", "commit": "c", "db": "x", "db_sha256": "s"})
    assert "## Picks by sector" in md
    assert "| Services | 1 | 100.0% | 1 |" in md
    assert "| 2024-08-31 | 1 | Services 1 |" in md


def test_a_dated_sic_changes_no_pick_and_no_month(con, tmp_path):
    """The default screen before and after the readings load, and the month list before and after counting."""
    add_company(con, CIK, "ACME", cheap_company())
    add_company(con, CIK + 1, "ZETA", cheap_company())
    for c in (CIK, CIK + 1):
        add_buy(con, c, f"b{c}")
    ranked = lambda: con.execute(f"""SELECT cik, status, rank FROM ({rank_sql(VARIANTS['default'],
        f"({metrics_sql(90, 'as_first_reported')})")}) ORDER BY rank, cik""", {"as_of": AS_OF}).fetchall()   # noqa: E731
    before = ranked()
    load(con, tmp_path, "2024_08_notes", [sub("s", CIK, "1311", "2024-08-01"), sub("t", CIK + 1, "6021", "2024-08-01")],
         "2024-08-05")
    months = [month(AS_OF, *[c for c, status, _ in before if status == "shortlist"])]
    asked = copy.deepcopy(months)
    assert sectors.sector_counts(con, months)["totals"] == {"Finance, insurance and real estate": 1, "Mining": 1}
    assert ranked() == before and months == asked


# --- review round 1 (Codex, C1): ties are read on resolved submissions, not raw editions ------

def test_c1_a_corrected_edition_moves_the_sector(con, tmp_path):
    """The republished edition resolves the accession; the superseded SIC is no tie."""
    edition(con, tmp_path, "2025q1_notes", [sub("j", CIK, "7372", "2025-01-15")], "2025-02-06T13:31:41", "a")
    edition(con, tmp_path, "2025q1_notes", [sub("j", CIK, "1311", "2025-01-15")], "2025-03-05T13:31:41", "b")
    assert by_month(sectors.sector_counts(con, [month(FEB, CIK), month(MAR, CIK)])) == {
        "2025-02-28": {"Services": 1}, "2025-03-31": {"Mining": 1}}


@pytest.mark.parametrize("clean", ["a", "z"])
def test_c1_a_tie_with_an_ambiguous_submission_is_unknown_whatever_the_accession_order(con, tmp_path, clean):
    edition(con, tmp_path, "2025q1_notes", [sub("x", 1000, "7372", "2025-03-10")], "2025-03-12T13:31:41", "a")
    edition(con, tmp_path, "2025q1_notes", [sub("x", 2000, "6321", "2025-03-11")], "2025-03-12T13:31:41", "b")
    load(con, tmp_path, "2025_03_notes", [sub(clean, 1000, "1311", "2025-03-11")], "2025-03-12")
    assert by_month(sectors.sector_counts(con, [month(MAR, 1000, 2000)])) == {"2025-03-31": {"Unknown": 2}}


# --- shadow picks (item 16 with the survivorship correction, item 9) ---------------------------

def test_the_corrected_mix_splits_out_the_shadow_picks(con, tmp_path):
    load(con, tmp_path, "2025q1_notes", [sub("a", 1, "7372", "2025-01-15"), sub("b", 2, "1311", "2025-01-15"),
                                         sub("c", 3, "2834", "2025-01-15")], "2026-04-07")
    plain = [month(JAN, 1, 3), month(FEB, 3)]
    corrected = [month(JAN, 1, 2), month(FEB, 2, 3)]               # shadow 2 displaced 3 in January
    s = sectors.corrected_mix(con, plain, corrected, {("2025-01-31", 2), ("2025-02-28", 2)})
    assert s["uncorrected"]["totals"] == {"Manufacturing": 2, "Services": 1}
    assert s["corrected"]["totals"] == {"Mining": 2, "Manufacturing": 1, "Services": 1}
    assert s["shadow"]["totals"] == {"Mining": 2} and s["shadow"]["picks"] == 2
    assert [m["picks"] for m in s["shadow"]["months"]] == [1, 1]


def test_the_corrected_mix_report_has_a_column_for_each_list(con, tmp_path):
    load(con, tmp_path, "2025q1_notes", [sub("a", 1, "7372", "2025-01-15"), sub("b", 2, "1311", "2025-01-15")],
         "2026-04-07")
    s = sectors.corrected_mix(con, [month(JAN, 1)], [month(JAN, 1, 2)], {("2025-01-31", 2)})
    md = "\n".join(sectors.render_corrected(s))
    assert "## Picks by sector, with the shadow picks (diagnostic)" in md
    assert "| Sector | Uncorrected | Corrected | of which shadow |" in md
    assert "| Mining | 0 | 1 | 1 |" in md and "| Services | 1 | 1 | 0 |" in md
    assert "1 shadow picks in 1 months; 0 unknown." in md
    assert "| 2025-01-31 | 1 | Mining 1 |" in md


def test_survivorship_tags_its_shadow_picks_by_the_shadow_rows(con, tmp_path):
    from tests.test_m13_survivorship import ME, SHADOW, built
    sv = built(con, tmp_path, still_filing=True)
    load(con, tmp_path, "2024q2_notes", [sub("a", CIK, "7372", "2024-05-01"), sub("b", SHADOW, "1311", "2024-05-01")],
         "2024-06-07")
    s = sv.sector_mix(con, sv.months(con, None, [ME], ME), sv.months(con, "central", [ME], ME))
    assert s["uncorrected"]["totals"] == {"Services": 1}
    assert s["corrected"]["totals"] == {"Mining": 1, "Services": 1}
    assert s["shadow"]["totals"] == {"Mining": 1}


def test_the_survivorship_note_carries_the_corrected_mix(con, tmp_path):
    from src import survivorship as sv
    load(con, tmp_path, "2025q1_notes", [sub("a", 1, "7372", "2025-01-15")], "2026-04-07")
    base = {"E": 0.1, "E_ci95": [0.0, 0.2], "H": 0.5, "H_ci95": [0.4, 0.6],
            "states": {"measured": 1, "empty": 0, "unmeasured": 0, "immature": 0}}
    res = {"windows": {w: {s: base for s in ("uncorrected",) + tuple(sv.SCENARIOS)} for w in ("full", "recent")},
           "reading": "survives", "counts": {"population_avg": 1.0, "population_min": 1, "population_max": 1,
                                             "shadow_picks": 0, "months_with_shadow_picks": 0,
                                             "insider_price_check_skipped": 0, "pick_exit_types_12m": {},
                                             "population_exit_types_12m": {}, "shadow_status": {}},
           "gap_by_year": {}, "recent_from": "2020-12-31",
           "sectors": sectors.corrected_mix(con, [month(JAN, 1)], [month(JAN, 1)], set())}
    md = sv.render(res, {"run_date": "2026-12-20", "db": "x.duckdb", "db_sha256": "abc", "commit": "c"})
    assert "## Picks by sector, with the shadow picks (diagnostic)" in md and "| Services | 1 | 1 | 0 |" in md
    # Codex C1 (#137): the default keeps every shortlist row; a shadow row changes rank, never drops a pick.
    assert "no cutoff" in md and "displace" not in md


def test_a_cheaper_shadow_row_ranks_first_and_no_priced_pick_is_dropped(con, tmp_path):
    """Codex C1 (#137): the default shortlist has no size limit, so in every scenario both stay picks."""
    from tests.test_m13_survivorship import CIK as PRICED, ME, SHADOW, built
    sv = built(con, tmp_path, still_filing=True)
    load(con, tmp_path, "2024q2_notes", [sub("a", PRICED, "7372", "2024-05-01"), sub("b", SHADOW, "1311", "2024-05-01")],
         "2024-06-07")
    con.execute("UPDATE sv_shadow SET ev_ebit = 0.01")
    for scen in sv.SCENARIOS:
        m = sv.months(con, scen, [ME], ME)                       # picks listed by CIK
        assert sorted(p["cik"] for p in m[0]["picks"]) == [PRICED, SHADOW], scen
        by_rank = [c for (c,) in con.execute("SELECT cik FROM sv_ranked WHERE status = 'shortlist' ORDER BY rank").fetchall()]
        assert by_rank == [SHADOW, PRICED], scen
    s = sv.sector_mix(con, sv.months(con, None, [ME], ME), sv.months(con, "central", [ME], ME))
    assert s["uncorrected"]["totals"] == {"Services": 1}
    assert s["corrected"]["totals"] == {"Mining": 1, "Services": 1} and s["shadow"]["totals"] == {"Mining": 1}
