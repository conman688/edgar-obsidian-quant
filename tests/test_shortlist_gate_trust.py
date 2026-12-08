"""Shortlist fix 3: per-gate trust (shortlist review 2026-11-28, Codex S4 precedence, Claude S6).

A filter that fails only because its own input is suspect is not a verified failure: the row
goes to quarantine with the filter named in `suspect_failed_filters`. A failure on an input
with no issue stays a fail. FOXA, PLNT and FNKO "failed debt" at 30,268,928x mcap from a
2015-2019 share count.
"""
from tests.test_failure_modes import CIK, fact
from tests.test_m4_screen import (DEI, GAAP, add_buy, add_company, cheap_company, con, flow, inst,  # noqa: F401
                                  screen_rows, val_row)

COVER = (DEI, "EntityCommonStockSharesOutstanding", "shares")
OLD_COUNT = [fact(None, "2016-07-25", 10_000, "2016-08-01", "q16", form="10-Q", fp="Q2")]   # mcap $120k
DEBT = (GAAP, "LongTermDebt", "USD")


def levered():
    """Debt 8M against cash 6M: net debt 2M is 17% of the real 12M mcap (passes) but 1,667% of
    the 120k mcap from the 2016 count (fails)."""
    tags = cheap_company()
    tags[DEBT] = [inst("2024-06-30", 8_000_000)]
    return tags


def row(con, buy=True):
    if buy:
        add_buy(con, CIK, "f4")
    return screen_rows(con)["ACME"]


def test_a_failure_resting_on_a_stale_share_count_is_quarantined(con):
    tags = levered()
    tags[COVER] = OLD_COUNT
    add_company(con, CIK, "ACME", tags)
    r = row(con)
    assert "stale_shares" in r["issues"]
    assert r["status"] == "quarantine" and r["failed_filters"] == []
    assert "debt" in r["suspect_failed_filters"]


def test_an_independent_fcf_failure_stays_a_fail(con):
    tags = levered()
    tags[COVER] = OLD_COUNT
    tags[(GAAP, "PaymentsToAcquirePropertyPlantAndEquipment", "USD")] = flow(9_000_000)   # FCF -6.5M
    add_company(con, CIK, "ACME", tags)
    r = row(con)
    assert r["status"] == "fail" and r["failed_filters"] == ["fcf"]
    assert "debt" in r["suspect_failed_filters"]


def test_an_insider_failure_stays_a_fail(con):
    tags = levered()
    tags[COVER] = OLD_COUNT
    add_company(con, CIK, "ACME", tags)
    r = row(con, buy=False)
    assert r["status"] == "fail" and r["failed_filters"] == ["insider"]
    assert r["suspect_failed_filters"] == ["debt"]


def test_a_mixed_capex_bridge_cannot_hard_fail_fcf(con):
    """Codex #56 C2, generalised: an FCF built from mixed ladder tags is untrusted."""
    tags = cheap_company()
    key = (GAAP, "PaymentsToAcquirePropertyPlantAndEquipment", "USD")
    fy, current, prior = tags[key]
    tags[key] = [dict(fy, val=9_000_000), prior]
    tags[(GAAP, "PaymentsToAcquireProductiveAssets", "USD")] = [dict(current, val=4_500_000)]
    add_company(con, CIK, "ACME", tags)
    r = row(con)
    assert "mixed_fcf_tags" in r["issues"]
    assert r["status"] == "quarantine" and r["suspect_failed_filters"] == ["fcf"]


def test_a_clean_ev_ebit_failure_stays_a_fail(con):
    add_company(con, CIK, "ACME", cheap_company(), price_now=100.0)       # EV/EBIT about 32
    r = row(con)
    assert r["issues"] == [] and r["status"] == "fail" and "ev_ebit" in r["failed_filters"]
    assert r["suspect_failed_filters"] == []


def test_a_clean_row_still_shortlists(con):
    add_company(con, CIK, "ACME", cheap_company())
    r = row(con)
    assert r["status"] == "shortlist" and r["suspect_failed_filters"] == []


def test_a_negative_ebit_fails_ev_ebit_whatever_the_market_cap(con):
    """EBIT <= 0 fails EV/EBIT for any EV, so a stale share count cannot make that failure
    suspect; only EBIT's own issues can."""
    tags = levered()
    tags[COVER] = OLD_COUNT
    tags[(GAAP, "OperatingIncomeLoss", "USD")] = flow(-1_000_000)
    add_company(con, CIK, "ACME", tags)
    r = row(con)
    assert "stale_shares" in r["issues"]
    assert r["status"] == "fail" and "ev_ebit" in r["failed_filters"]
    assert "ev_ebit" not in r["suspect_failed_filters"]


# --- review round 1 (Codex) ---------------------------------------------------------------

def fy_only(v):
    from tests.test_m4_screen import annual
    return [annual(v)]                    # FY 2023 only: older than 200 days at 2024-09-03


def test_c1_stale_cfo_does_not_discredit_a_fresh_ebit_failure(con):
    tags = cheap_company()
    tags[(GAAP, "NetCashProvidedByUsedInOperatingActivities", "USD")] = fy_only(2_500_000)
    tags[(GAAP, "PaymentsToAcquirePropertyPlantAndEquipment", "USD")] = fy_only(500_000)
    tags[(GAAP, "OperatingIncomeLoss", "USD")] = flow(-1_000_000)
    add_company(con, CIK, "ACME", tags)
    r = row(con)
    assert "stale_financials" in r["issues"]
    assert r["status"] == "fail" and "ev_ebit" in r["failed_filters"]


def test_c1_stale_ebit_does_not_discredit_a_fresh_fcf_failure(con):
    tags = cheap_company()
    tags[(GAAP, "OperatingIncomeLoss", "USD")] = fy_only(3_000_000)
    tags[(GAAP, "PaymentsToAcquirePropertyPlantAndEquipment", "USD")] = flow(9_000_000)   # FCF -6.5M
    add_company(con, CIK, "ACME", tags)
    r = row(con)
    assert "stale_financials" in r["issues"]
    assert r["status"] == "fail" and "fcf" in r["failed_filters"]


def test_c1_a_stale_cfo_still_suspects_its_own_fcf_failure(con):
    tags = cheap_company()
    tags[(GAAP, "NetCashProvidedByUsedInOperatingActivities", "USD")] = fy_only(500_000)
    tags[(GAAP, "PaymentsToAcquirePropertyPlantAndEquipment", "USD")] = fy_only(2_500_000)   # FCF -2M, stale
    add_company(con, CIK, "ACME", tags)
    r = row(con)
    assert r["status"] == "quarantine" and "fcf" in r["suspect_failed_filters"]
