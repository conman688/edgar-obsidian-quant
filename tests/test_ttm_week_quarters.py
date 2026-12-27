"""Trailing 12 months for a company whose quarters are counted in weeks (ROADMAP item 25 (g)).

PepsiCo reports 12, 24 and 36 weeks: 84, 168 and 252 days. Only the first has a period kind; the other two are
"other", so the bridge stopped at the first quarter. Figures and dates are PepsiCo's own, in $M, from
0000077476-26-000007 (10-K FY2025), -26-000017 (Q1), -26-000035 (Q2) and -26-000048 (Q3, filed 2026-10-08).
"""
from datetime import date

import pytest

from src.db.pit import ttm_flow_sql
from src.db.schema import connect
from src.ingestion.companyfacts import load_docs
from tests.test_failure_modes import CIK, doc, fact

TAGS = {"ebit": "OperatingIncomeLoss", "cfo": "NetCashProvidedByUsedInOperatingActivities", "capex": "PaymentsToAcquireProductiveAssets"}
YEAR = {"ebit": 11_498, "cfo": 12_087, "capex": 4_415}
WEEKS_12 = {"ebit": (3_213, 2_583), "cfo": (41, -973), "capex": (447, 603)}
WEEKS_36 = {"ebit": (11_496, 7_941), "cfo": (7_950, 5_468), "capex": (2_182, 2_499)}
AS_OF = date(2026, 12, 26)


def pepsi(concept, start="2025-12-28", prior=("2024-12-29", "2025-09-06"), first_quarter=False):
    q3, k = "0000077476-26-000048", "0000077476-26-000007"
    rows = [fact("2024-12-29", "2025-12-27", YEAR[concept], "2026-02-03", k),
            fact(start, "2026-09-05", WEEKS_36[concept][0], "2026-10-08", q3, "10-Q", fp="Q3")]
    if prior:
        rows.append(fact(*prior, WEEKS_36[concept][1], "2026-10-08", q3, "10-Q", fp="Q3"))
    if first_quarter:
        q1 = "0000077476-26-000017"
        rows += [fact("2025-12-28", "2026-03-21", WEEKS_12[concept][0], "2026-04-16", q1, "10-Q", fp="Q1"),
                 fact("2024-12-29", "2025-03-22", WEEKS_12[concept][1], "2026-04-16", q1, "10-Q", fp="Q1")]
    return doc({("us-gaap", TAGS[concept], "USD"): rows})


def ttm(concept, *docs):
    con = connect(":memory:")
    load_docs(con, list(docs))
    return con.execute(f"SELECT value, period_end, basis FROM ({ttm_flow_sql('as_last_known')}) WHERE cik = {CIK}",
                       {"as_of": AS_OF, "concept": concept}).fetchall()


@pytest.mark.parametrize("concept, value", [("ebit", 15_053), ("cfo", 14_569), ("capex", 4_098)])
def test_a_36_week_year_to_date_is_bridged(concept, value):
    """FY2025 + 36 weeks of 2026 - 36 weeks of 2025, the same dates for all three figures."""
    assert ttm(concept, pepsi(concept)) == [(value, date(2026, 9, 5), "ttm_ytd_bridge")]
    assert ttm(concept, pepsi(concept, first_quarter=True)) == [(value, date(2026, 9, 5), "ttm_ytd_bridge")]


@pytest.mark.parametrize("kw", [{"prior": None}, {"prior": ("2024-12-29", "2025-06-14")}, {"prior": ("2025-06-15", "2025-09-06")},
                                {"start": "2026-06-14", "prior": ("2025-06-15", "2025-09-06")},
                                {"start": "2026-03-22", "prior": ("2025-03-23", "2025-09-06")}],
                         ids=["no prior year", "prior year 24 weeks", "prior year one quarter", "one quarter", "24 weeks from midyear"])
def test_an_unmatched_or_midyear_period_is_rejected(kw):
    """Then the newest matched pair stands: the first quarter here, and the fiscal year when there is none."""
    assert ttm("ebit", pepsi("ebit", first_quarter=True, **kw)) == [(12_128, date(2026, 3, 21), "ttm_ytd_bridge")]
    assert ttm("ebit", pepsi("ebit", **kw)) == [(11_498, date(2025, 12, 27), "fy")]


def one(year, ytd, prior):
    """Operating profit from one 10-K and one 10-Q: (start, end, value) each."""
    return doc({("us-gaap", TAGS["ebit"], "USD"): [fact(*year, "2026-07-20", "k"), fact(*ytd, "2026-10-20", "q", "10-Q", fp="Q2"),
                                                   fact(*prior, "2026-10-20", "q", "10-Q", fp="Q2")]})


@pytest.mark.parametrize("year, ytd, prior, value", [
    (("2025-02-23", "2026-02-28", 727.6), ("2026-03-01", "2026-06-20", 263.6), ("2025-02-23", "2025-06-14", 449.3), 541.9),
    (("2024-12-29", "2025-12-27", 11_498), ("2025-12-28", "2026-06-13", 7_236), ("2024-12-29", "2025-06-14", 4_372), 14_362),
    (("2025-02-23", "2026-02-28", 727.6), ("2026-03-01", "2026-09-12", 438.1), ("2025-02-23", "2025-09-06", 744.6), 421.1)],
    ids=["16 weeks, Albertsons", "24 weeks, PepsiCo", "28 weeks, Albertsons"])
def test_the_other_week_lengths(year, ytd, prior, value):
    """0001646972-26-000046, 0000077476-26-000035 and 0001646972-26-000065. Albertsons' prior year had 53 weeks."""
    assert ttm("ebit", one(year, ytd, prior)) == [(pytest.approx(value), date.fromisoformat(ytd[1]), "ttm_ytd_bridge")]


@pytest.mark.parametrize("ytd, prior", [
    (("2026-06-01", "2026-09-30", 1611), ("2025-06-01", "2025-09-30", 1129)),          # FedEx: four months of a changed fiscal year
    (("2026-06-01", "2026-09-20", 1500), ("2025-06-01", "2025-09-30", 1129)),          # 16 weeks against four months
    (("2026-06-01", "2026-09-30", 1611), ("2025-06-02", "2025-09-21", 1000))])         # and the other way round
def test_only_whole_weeks_against_as_many_weeks(ytd, prior):
    assert ttm("ebit", one(("2025-06-01", "2026-05-31", 5463), ytd, prior)) == [(5463, date(2026, 5, 31), "fy")]


def test_a_period_of_another_length_never_stands_in():
    """16 weeks beside four months of the same prior year. The first quarter's pair stands until 16 weeks are on file, and then
    those are used, though the four months end later."""
    tag, q1, q2 = ("us-gaap", TAGS["ebit"], "USD"), ("2026-09-25", "q1", "10-Q"), ("2026-10-20", "q2", "10-Q")
    rows = [fact("2025-06-01", "2026-05-31", 5463, "2026-07-20", "k"),
            fact("2026-06-01", "2026-08-30", 1200, *q1), fact("2025-06-01", "2025-08-30", 900, *q1),
            fact("2026-06-01", "2026-09-20", 1500, *q2), fact("2025-06-01", "2025-09-30", 1129, *q2)]
    assert ttm("ebit", doc({tag: rows})) == [(5763, date(2026, 8, 30), "ttm_ytd_bridge")]
    assert ttm("ebit", doc({tag: [*rows, fact("2025-06-01", "2025-09-20", 1000, *q2)]})) == [(5963, date(2026, 9, 20), "ttm_ytd_bridge")]


@pytest.mark.parametrize("rows, value, end, basis", [
    ([("2025-03-11", "2025-06-30", 449.3)], 727.6, "2026-02-28", "fy"),
    ([("2025-03-11", "2025-06-30", 449.3), ("2025-02-23", "2025-06-14", 400.0)], 591.2, "2026-06-20", "ttm_ytd_bridge")],
    ids=["shifted only", "shifted and anchored"])
def test_the_prior_weeks_start_with_the_fiscal_year(rows, value, end, basis):
    """Codex C1: 16 weeks that start 16 days into the prior year are 355 days before at both ends, and another part of the year."""
    q = ("2026-07-28", "q", "10-Q")
    d = doc({("us-gaap", TAGS["ebit"], "USD"): [fact("2025-02-23", "2026-02-28", 727.6, "2026-04-20", "k"),
                                               fact("2026-03-01", "2026-06-20", 263.6, *q), *(fact(*r, *q) for r in rows)]})
    assert ttm("ebit", d) == [(pytest.approx(value), date.fromisoformat(end), basis)]


def test_28_weeks_with_a_shifted_prior_leave_the_first_quarter_standing():
    q1, q2 = ("2026-07-28", "q1", "10-Q"), ("2026-10-20", "q2", "10-Q")
    d = doc({("us-gaap", TAGS["ebit"], "USD"): [
        fact("2025-02-23", "2026-02-28", 727.6, "2026-04-20", "k"),
        fact("2026-03-01", "2026-06-20", 263.6, *q1), fact("2025-02-23", "2025-06-14", 449.3, *q1),
        fact("2026-03-01", "2026-09-12", 438.1, *q2), fact("2025-03-11", "2025-09-22", 744.6, *q2)]})
    assert ttm("ebit", d) == [(pytest.approx(541.9), date(2026, 6, 20), "ttm_ytd_bridge")]


@pytest.mark.parametrize("start, end, basis", [("2025-03-05", "2025-06-24", "ttm_ytd_bridge"), ("2025-03-06", "2025-06-25", "fy")])
def test_the_prior_weeks_start_within_10_days_of_the_fiscal_year(start, end, basis):
    d = one(("2025-02-23", "2026-02-28", 727.6), ("2026-03-01", "2026-06-20", 263.6), (start, end, 449.3))
    assert ttm("ebit", d)[0][2] == basis
