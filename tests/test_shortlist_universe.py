"""Shortlist fix 6: universe and issuer identity (shortlist review 2026-11-28, Codex S8, Claude S7).

Business development companies carry no SIC code, so the SIC 6000-6799 financial rule missed them
(PSEC, SLRC, TPVG, RWAY, NCDL, OXSQ, SAR and 45 more in the 11-28 backup). An issuer with no SIC
that reports an investment-company figure (ASC 946 financial highlights or NAV per share) by
as_of is a financial and is not screened.
"""
from datetime import date

from tests.test_failure_modes import CIK
from tests.test_m4_screen import AS_OF, GAAP, add_buy, add_company, cheap_company, con, inst, screen_rows  # noqa: F401

NAV = (GAAP, "NetAssetValuePerShare", "USD/shares")


def no_sic(con, cik=CIK):
    con.execute("UPDATE companies SET sic = NULL WHERE cik = ?", [cik])


def test_a_no_sic_filer_reporting_nav_per_share_is_not_screened(con):
    tags = cheap_company()
    tags[NAV] = [inst("2024-06-30", 15.2)]
    add_company(con, CIK, "PSEC", tags)
    no_sic(con)
    add_buy(con, CIK, "f4")
    assert "PSEC" not in screen_rows(con)


def test_a_no_sic_filer_reporting_investment_company_total_return_is_not_screened(con):
    tags = cheap_company()
    tags[(GAAP, "InvestmentCompanyTotalReturn", "pure")] = [inst("2024-06-30", 0.08)]
    add_company(con, CIK, "ARCC", tags)
    no_sic(con)
    assert "ARCC" not in screen_rows(con)


def test_a_filer_with_a_sic_code_using_the_tag_is_still_screened(con):
    """DAIO (SIC 3825) and others tag InvestmentCompanyTotalReturn; their SIC decides."""
    tags = cheap_company()
    tags[(GAAP, "InvestmentCompanyTotalReturn", "pure")] = [inst("2024-06-30", 0.08)]
    add_company(con, CIK, "DAIO", tags)
    con.execute("UPDATE companies SET sic = 3825 WHERE cik = ?", [CIK])
    add_buy(con, CIK, "f4")
    assert screen_rows(con)["DAIO"]["status"] == "shortlist"


def test_a_no_sic_operating_company_is_still_screened(con):
    add_company(con, CIK, "ACME", cheap_company())
    no_sic(con)
    add_buy(con, CIK, "f4")
    assert screen_rows(con)["ACME"]["status"] == "shortlist"


def test_the_investment_company_evidence_is_point_in_time(con):
    """NAV per share first filed after as_of cannot exclude the company at as_of."""
    from tests.test_failure_modes import fact
    tags = cheap_company()
    tags[NAV] = [fact(None, "2024-09-30", 15.2, "2024-11-05", "q3", form="10-Q", fp="Q3")]
    add_company(con, CIK, "NEWB", tags)
    no_sic(con)
    add_buy(con, CIK, "f4")
    assert "NEWB" in screen_rows(con)
    assert "NEWB" not in screen_rows(con, date(2024, 11, 6))


# --- Codex preflight ---------------------------------------------------------------------------

def test_p1_a_nav_fact_failing_the_pit_guards_is_not_evidence(con):
    """NAV per share with period_end 2024-09-30 filed 2024-08-15: after as_of and more than 7 days
    after filing. The project's PIT guards reject it as evidence at 2024-09-03."""
    from tests.test_failure_modes import fact
    tags = cheap_company()
    tags[NAV] = [fact(None, "2024-09-30", 15.2, "2024-08-15", "bad", form="10-Q", fp="Q2")]
    add_company(con, CIK, "ACME", tags)
    no_sic(con)
    add_buy(con, CIK, "f4")
    assert "ACME" in screen_rows(con)


def test_p1_a_sic_change_reaches_the_backtest_cache(con, tmp_path):
    from src.backtest import snapshots
    tags = cheap_company()
    tags[NAV] = [inst("2024-06-30", 15.2)]
    add_company(con, CIK, "ACME", tags)
    con.execute("UPDATE companies SET sic = 3825 WHERE cik = ?", [CIK])
    assert snapshots(con, [AS_OF], "as_first_reported", tmp_path) == 1
    no_sic(con)
    assert snapshots(con, [AS_OF], "as_first_reported", tmp_path) == 1        # recomputed, not kept
