"""Numbers for the shortlist questions (SHORTLIST-QUESTIONS.md): normal profit, value per share,
interest cover, lease and pension debt, and what the buyers already held.

The fixture company: market cap $12M (1,000,000 shares at $12), cash $6M, debt $1M, so EV is $7M;
EBIT is $3M for fiscal 2023 and for the 12 months to June 2024.
"""
from datetime import date

import pytest

from src.db.schema import connect
from src.ingestion.form4_insider import parse_form4, store
from src.obsidian.sync import sync_vault
from src.research import research
from tests.test_failure_modes import CIK, fact, form4_xml
from tests.test_m4_screen import (AS_OF, GAAP, add_buy, add_company, cheap_company, flow, inst, screen_list,
                                  screen_rows)

EBIT = (GAAP, "OperatingIncomeLoss", "USD")


def year(y, v, filed=None, accn=None, end=None):
    return fact(f"{y}-01-01", end or f"{y}-12-31", v, filed or f"{y + 1}-02-15", accn or f"k{y}")


def company(earlier=(), **tags):
    """cheap_company with more fiscal years of EBIT; other lines as TAG=(rows)."""
    t = cheap_company()
    t[EBIT] = t[EBIT] + list(earlier)
    for tag, rows in tags.items():
        t[(GAAP, tag, "USD")] = rows
    return t


@pytest.fixture
def con():
    return connect(":memory:")


def numbers(con, tags, buy=True, as_of=AS_OF):
    add_company(con, CIK, "ACME", tags)
    if buy:
        add_buy(con, CIK, "0001234-24-000001")
    return research(con, [screen_rows(con, as_of)["ACME"]], as_of)[CIK]


def basis(r, name):
    return next(b for b in r["bases"] if b["name"] == name)


NINE_MORE = [year(y, 1_000_000) for y in range(2019, 2023)] + [year(y, 600_000) for y in range(2014, 2019)]


def test_normal_profit_reprices_the_company(con):
    r = numbers(con, company(NINE_MORE))
    five, ten = basis(r, "5-year average"), basis(r, "10-year average")
    assert five["ebit"] == pytest.approx(1_400_000) and five["years"] == 5
    assert ten["ebit"] == pytest.approx(1_000_000) and ten["years"] == 10
    assert five["ev_ebit"] == pytest.approx(5.0) and ten["ev_ebit"] == pytest.approx(7.0)
    # 8 x EBIT, less debt of 1M, plus cash of 6M, over 1M shares
    assert five["value"] == pytest.approx(16.2) and five["vs_price"] == pytest.approx(16.2 / 12 - 1)
    assert ten["value"] == pytest.approx(13.0)
    assert r["vs_five"] == pytest.approx(3 / 1.4)


def test_the_last_12_months_are_priced_but_not_valued(con):
    ttm = basis(numbers(con, company(NINE_MORE)), "Last 12 months")
    assert ttm["ev_ebit"] == pytest.approx(7 / 3) and ttm["value"] is None and ttm["vs_price"] is None


def test_the_best_earlier_year_is_not_the_year_the_last_12_months_cover(con):
    # As of March 2024 the last 12 months are fiscal 2023 itself (3M): the best year before it is 2M.
    r = numbers(con, company([year(2022, 2_000_000), year(2021, 1_000_000)]), buy=False, as_of=date(2024, 3, 1))
    best = basis(r, "Best earlier year")
    assert (best["ebit"], best["year_end"]) == (2_000_000, date(2022, 12, 31))


def test_a_53_week_year_dated_twice_counts_once_and_the_later_filing_wins(con):
    r = numbers(con, company([year(2022, 1_000_000, end="2022-12-31", accn="old"),
                              year(2022, 1_200_000, end="2022-12-30", filed="2024-02-20", accn="new")]))
    assert [(str(y["end"]), y["value"]) for y in r["years"]] == [("2023-12-31", 3_000_000), ("2022-12-30", 1_200_000)]


def test_a_short_history_says_how_many_years_it_has(con):
    r = numbers(con, company([year(2022, 1_000_000), year(2021, 2_000_000)]))
    assert basis(r, "5-year average")["years"] == 3 and basis(r, "10-year average")["years"] == 3
    assert basis(r, "5-year average")["ebit"] == pytest.approx(2_000_000)


def test_a_missing_year_is_not_filled_with_an_older_one(con):
    r = numbers(con, company([year(y, 1_000_000) for y in (2022, 2021, 2019, 2018)]))      # no 2020
    five = basis(r, "5-year average")
    assert five["years"] == 4 and five["ebit"] == pytest.approx((3 + 1 + 1 + 1) * 1e6 / 4)


def test_an_average_loss_gives_no_multiple_and_no_value(con):
    r = numbers(con, company([year(2022, -9_000_000)]))
    five = basis(r, "5-year average")
    assert five["ebit"] == pytest.approx(-3_000_000)
    assert five["ev_ebit"] is None and five["value"] is None and r["vs_five"] is None


@pytest.mark.parametrize("debt, issue", [(None, "missing_debt"), ([inst("2023-12-31", 1_000_000, "2024-02-15", "k")], "stale_debt")])
def test_an_untrusted_input_shows_the_profits_but_no_price(con, debt, issue):
    tags = company(NINE_MORE)
    tags[(GAAP, "LongTermDebt", "USD")] = debt or []           # a stale debt still gives an EV, a wrong one
    r = numbers(con, tags)
    assert r["untrusted"] == [issue]
    assert basis(r, "5-year average")["ebit"] == pytest.approx(1_400_000)
    assert all(b["ev_ebit"] is None and b["value"] is None for b in r["bases"])


def test_a_year_filed_after_the_date_is_not_read(con):
    late = year(2022, 50_000_000, filed="2024-10-01", accn="late")
    assert [y["end"].year for y in numbers(con, company([late]))["years"]] == [2023]


def test_years_read_from_another_profit_line_are_named(con):
    pretax = (GAAP, "IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest", "USD")
    tags = company()
    tags[pretax] = [year(2022, 1_000_000)]
    assert numbers(con, tags)["pretax_years"] == [2022]


def test_half_the_profit_against_interest(con):
    r = numbers(con, company(InterestExpense=flow(300_000)))
    assert r["interest"] == pytest.approx(300_000) and r["interest_end"] == date(2024, 6, 30)
    assert r["half_cover"] == pytest.approx(5.0)


@pytest.mark.parametrize("tag", ["InterestExpenseNonoperating", "InterestExpenseDebt", "InterestAndDebtExpense"])
def test_interest_is_read_from_the_line_the_company_uses(con, tag):
    assert numbers(con, company(**{tag: flow(300_000)}))["half_cover"] == pytest.approx(5.0)


def test_a_line_only_the_annual_report_uses_does_not_hide_the_one_in_every_report(con):
    # LPG: InterestExpenseDebt in the 10-K only, InterestAndDebtExpense in the 10-K and each 10-Q.
    r = numbers(con, company(InterestExpenseDebt=[year(2023, 280_000, accn="k")], InterestAndDebtExpense=flow(300_000)))
    assert (r["interest"], r["interest_end"]) == (pytest.approx(300_000), date(2024, 6, 30))


def test_interest_paid_stands_in_only_when_no_expense_line_is_known(con):
    # GIII tags only the cash it paid. An expense line wins even when the cash line is newer.
    r = numbers(con, company(InterestPaidNet=flow(200_000)))
    assert (r["interest"], r["interest_paid"]) == (pytest.approx(200_000), True)
    other = connect(":memory:")
    r = numbers(other, company(InterestPaidNet=flow(200_000), InterestExpense=[year(2023, 300_000, accn="k")]))
    assert (r["interest"], r["interest_end"], r["interest_paid"]) == (300_000, date(2023, 12, 31), False)


def test_no_interest_line_is_unknown_and_never_zero(con):
    r = numbers(con, company())
    assert r["interest"] is None and r["half_cover"] is None


def test_old_interest_is_not_set_against_this_years_profit(con):
    r = numbers(con, company(InterestExpense=[year(2021, 300_000)]))
    assert r["interest"] is None and r["half_cover"] is None


def test_leases_and_pensions_the_debt_figure_leaves_out(con):
    r = numbers(con, company(
        OperatingLeaseLiabilityCurrent=[inst("2024-06-30", 100_000)],
        OperatingLeaseLiabilityNoncurrent=[inst("2024-06-30", 400_000)],
        OperatingLeaseLiability=[inst("2023-12-31", 900_000, "2024-02-15", "k")],       # older total
        PensionAndOtherPostretirementDefinedBenefitPlansLiabilitiesNoncurrent=[inst("2024-06-30", 50_000)]))
    assert (r["leases"], r["leases_end"]) == (500_000, date(2024, 6, 30))
    assert (r["pension"], r["pension_end"]) == (50_000, date(2024, 6, 30))


def test_a_newer_part_alone_leaves_the_last_whole_lease_figure(con):
    # AN: the total only in the 10-K, the noncurrent part alone in each 10-Q.
    r = numbers(con, company(
        OperatingLeaseLiability=[inst("2023-12-31", 900_000, "2024-02-15", "k")],
        OperatingLeaseLiabilityNoncurrent=[inst("2024-06-30", 400_000)]))
    assert (r["leases"], r["leases_end"]) == (900_000, date(2023, 12, 31))


def test_lease_parts_from_different_dates_are_not_added(con):
    r = numbers(con, company(
        OperatingLeaseLiabilityCurrent=[inst("2024-06-30", 100_000)],
        OperatingLeaseLiabilityNoncurrent=[inst("2023-12-31", 400_000, "2024-02-15", "k")]))
    assert r["leases"] is None


def buy(con, accn, owner, shares, after, day="2024-08-15"):
    store(con, parse_form4(form4_xml(owner, f"OWNER {owner}", "Director", [(day, "P", shares, 12.0, "A", after, "D", "", False)],
                                     doc_flag=0), accn, date.fromisoformat(day)))


def test_a_purchase_is_set_against_what_the_buyer_holds_now(con):
    add_company(con, CIK, "ACME", company())
    buy(con, "b1", 501, 1_000, 99_000, "2024-05-10")
    buy(con, "b2", 501, 1_000, 100_000)
    buy(con, "b3", 502, 5_000, 5_000)
    r = research(con, [screen_rows(con)["ACME"]], AS_OF)[CIK]
    got = {b["owner_cik"]: (b["usd"], b["shares"], b["held"], b["share_of_held"]) for b in r["buyers"]}
    assert got == {501: (24_000, 2_000, 100_000, pytest.approx(0.02)), 502: (60_000, 5_000, 5_000, pytest.approx(1.0))}
    assert [b["owner_cik"] for b in r["buyers"]] == [502, 501]            # largest first


def test_a_split_after_the_purchase_does_not_change_its_share_of_the_holding(con):
    add_company(con, CIK, "ACME", company())
    buy(con, "b1", 501, 1_000, 10_000, "2024-05-10")
    before = research(con, [screen_rows(con)["ACME"]], AS_OF)[CIK]["buyers"][0]
    con.execute("INSERT INTO splits VALUES (?, DATE '2024-06-01', 2.0, 't')", [CIK])
    after = research(con, [screen_rows(con)["ACME"]], AS_OF)[CIK]["buyers"][0]
    assert before["share_of_held"] == after["share_of_held"] == pytest.approx(0.1)
    assert (after["shares"], after["held"]) == (2_000, 20_000)


# --- in the vault ------------------------------------------------------------

def note(con, vault):
    sync_vault(con, vault, AS_OF)
    return (vault / "Companies" / "ACME.md").read_text()


def test_the_company_note_carries_the_numbers_and_a_second_sync_writes_nothing(con, tmp_path):
    add_company(con, CIK, "ACME", company(NINE_MORE, InterestExpense=flow(300_000)))
    add_buy(con, CIK, "0001234-24-000001")
    text = note(con, tmp_path)
    section = text.split("## Numbers for the shortlist questions")[1].split("\n## ")[0]
    assert "| 5-year average | $1.4M | 5.0 | 16.20 | +35.0% |" in section
    assert "| 10-year average | $1.0M | 7.0 | 13.00 | +8.3% |" in section
    assert "\n\n| Fiscal year ending | EBIT |\n|---|---|\n" in section          # a table needs a blank line above it
    assert "5.0 times" in section and "| 2023-12-31 | $3.0M |" in section
    assert sum(sync_vault(con, tmp_path, AS_OF).written.values()) == 0


def test_a_company_with_no_annual_profit_says_so(con, tmp_path):
    tags = company()
    tags[EBIT] = [r for r in tags[EBIT] if r["form"] == "10-Q"]
    add_company(con, CIK, "ACME", tags)
    add_buy(con, CIK, "0001234-24-000001")
    assert "No annual operating profit is stored" in note(con, tmp_path)


def test_the_new_lines_change_no_status_rank_or_issue(con):
    other = connect(":memory:")
    add_company(con, CIK, "ACME", company(InterestExpense=flow(300_000), OperatingLeaseLiability=[inst("2024-06-30", 9_000_000)]))
    add_company(other, CIK, "ACME", company())
    for c in (con, other):
        add_buy(c, CIK, "0001234-24-000001")
    assert screen_list(con) == screen_list(other)
