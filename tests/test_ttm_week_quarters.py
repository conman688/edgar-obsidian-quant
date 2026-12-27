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
