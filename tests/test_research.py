"""Numbers for the shortlist questions (SHORTLIST-QUESTIONS.md): normal profit, value per share,
interest cover, lease and pension debt, and what the buyers already held.

The fixture company: market cap $12M (1,000,000 shares at $12), cash $6M, debt $1M, so EV is $7M;
EBIT is $3M for fiscal 2023 and for the 12 months to June 2024.
"""
from datetime import date, timedelta

import pytest

from src.db.queries.insiders import buyer_stakes_sql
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
    got = {b["owner_cik"]: (b["usd"], b["shares"], b["held"], b["bought_to_held"]) for b in r["buyers"]}
    assert got == {501: (24_000, 2_000, 100_000, pytest.approx(0.02)), 502: (60_000, 5_000, 5_000, pytest.approx(1.0))}
    assert [b["owner_cik"] for b in r["buyers"]] == [502, 501]            # largest first


def test_a_split_after_the_purchase_does_not_change_its_share_of_the_holding(con):
    add_company(con, CIK, "ACME", company())
    buy(con, "b1", 501, 1_000, 10_000, "2024-05-10")
    before = research(con, [screen_rows(con)["ACME"]], AS_OF)[CIK]["buyers"][0]
    con.execute("INSERT INTO splits VALUES (?, DATE '2024-06-01', 2.0, 't')", [CIK])
    after = research(con, [screen_rows(con)["ACME"]], AS_OF)[CIK]["buyers"][0]
    assert before["bought_to_held"] == after["bought_to_held"] == pytest.approx(0.1)
    assert (after["shares"], after["held"]) == (2_000, 20_000)


def test_shares_bought_and_sold_again_are_a_ratio_of_gross_purchases(con, tmp_path):
    """Codex C2: 100 bought, 75 sold, 25 held is 400%, which is no share of the holding."""
    add_company(con, CIK, "ACME", company())
    buy(con, "b1", 501, 100, 100, "2024-08-15")
    store(con, parse_form4(form4_xml(501, "OWNER 501", "Director", [("2024-08-20", "S", 75, 12.0, "D", 25, "D", "", False)],
                                     doc_flag=0), "s1", date(2024, 8, 21)))
    add_buy(con, CIK, "0001234-24-000001")                            # another buyer, large enough for a shortlist note
    b = next(b for b in research(con, [screen_rows(con)["ACME"]], AS_OF)[CIK]["buyers"] if b["owner_cik"] == 501)
    assert (b["shares"], b["held"], b["held_on"], b["bought_to_held"]) == (100, 25, date(2024, 8, 20), 4.0)
    text = note(con, tmp_path)
    assert ("reported purchases of 100 shares ($1k) in 12 months, sales not taken off: 400.0% of the 25 shares in the newest "
            "report, as of 2024-08-20.") in text
    assert "of the shares now held" not in text


def titled(con, accn, title, code, shares, after, day):
    xml = form4_xml(501, "OWNER 501", "Director", [(day, code, shares, 12.0, "A" if code == "P" else "D", after, "D", "", False)], doc_flag=0)
    store(con, parse_form4(xml.replace(b">Common Stock<", f">{title}<".encode()), accn, date.fromisoformat(day)))


@pytest.mark.parametrize("bought, reported, ratio", [("Class A Common Stock", "Class A Common Stock", 0.1),
                                                     ("Class A Common Stock", "Class B Common Stock", None)])
def test_the_ratio_needs_one_class(con, bought, reported, ratio):
    add_company(con, CIK, "ACME", company())
    titled(con, "b1", bought, "P", 1_000, 11_000, "2024-08-15")
    titled(con, "s1", reported, "S", 1_000, 10_000, "2024-08-20")
    [b] = research(con, [screen_rows(con)["ACME"]], AS_OF)[CIK]["buyers"]
    assert b["shares"] == 1_000 and b["bought_to_held"] == ratio


def stake(con):
    """The one buyer's shares bought and shares held, as the query gives them."""
    [row] = con.execute(buyer_stakes_sql(365), {"as_of": AS_OF, "ciks": [CIK]}).fetchall()
    return row[3], row[4]


@pytest.mark.parametrize("bought, reported, same", [("Class A Common Stock", "Class A Common Stock", True),
                                                    ("Class A Common Stock", "Class B Common Stock", False),
                                                    ("Class AA Common Stock", "Class AB Common Stock", False),
                                                    ("Class AA Common Stock", "CLASS AA  COMMON STOCK, $0.01 par value per share", True),
                                                    ("Class A-1 Common Stock", "Class A-2 Common Stock", False),
                                                    ("Class A Common Stock", "Class A-1 Common Stock", False),
                                                    ("Institutional Class Shares", "Investor Class Shares", False),
                                                    ("Series A Common Stock", "Series C Common Stock", False),
                                                    ("Voting Common Stock", "Non-Voting Common Stock", False),
                                                    ("Ordinary Shares", "American Depositary Shares", False),
                                                    ("Class A Non-Voting Common Stock", "Class A Non Voting Common Stock", True),
                                                    ("Class AA Common Stock", "Common Stock", False),
                                                    ("Common Stock", "Common Shares, par value $.01", True),
                                                    ("Common", "Shares of Common Stock, no par value", True),
                                                    ("Common Stock", "Subordinate Common Stock", False),
                                                    ("Subordinate Common Stock", "Common Stock", False),
                                                    ("Subordinate Common Stock", "SUBORDINATE COMMON STOCK, $0.01 par value", True),
                                                    ("Common Stock", "Acme Common Stock", False),
                                                    ("Common Stock", "Ordinary Shares", False),
                                                    ("Exchangeable Shares", "Capital Stock", False),
                                                    ("Acme Value Fund", "Acme Fund", False),
                                                    ("$2 Shares", "$3 Shares", False),
                                                    ("Common Stock, par value $1.00, 2023", "Common Stock, par value $1.00, 2024", False),
                                                    ("Tier + Shares", "Tier Shares", False),
                                                    ("Acme Common Shares", "Acme Common Stock", False),
                                                    ("Common Shares Trust", "Common Stock Trust", False)])
def test_a_holding_of_another_class_is_not_set_against_the_purchase(con, bought, reported, same):
    titled(con, "b1", bought, "P", 1_000, 11_000, "2024-08-15")
    titled(con, "s1", reported, "S", 1_000, 10_000, "2024-08-20")
    assert stake(con) == (1_000, 10_000 if same else None)


@pytest.mark.parametrize("first, second", [("Common Stock", "Restricted Stock"), ("Restricted Stock", "Common Stock"),
                                           ("Common Stock Direct", "Common Stock Indirect"),
                                           ("Common Stock Indirect", "Common Stock Direct")])
def test_two_equities_added_up_are_not_one_holding(con, first, second):
    titled(con, "b1", first, "P", 1_000, 11_000, "2024-08-15")
    titled(con, "b2", second, "P", 1_000, 11_000, "2024-08-15")
    assert stake(con) == (2_000, None)


def balances(con, *lines):
    """1,000 Common Stock bought, 11,000 held after it; then one filing with a sale per line (title, shares, held after,
    D or I, nature); None for D or I leaves the element out."""
    titled(con, "b1", lines[0][0], "P", 1_000, 11_000, "2024-08-15")
    xml = form4_xml(501, "OWNER 501", "Director", [("2024-08-20", "S", sh, 12.0, "D", after, form or "", nature, False)
                                                   for _, sh, after, form, nature in lines], doc_flag=0)
    xml = xml.replace(b"<directOrIndirectOwnership><value></value></directOrIndirectOwnership>", b"")
    for title, *_ in lines:
        xml = xml.replace(b">Common Stock<", f">@{title}<".encode(), 1)
    store(con, parse_form4(xml.replace(b">@", b">"), "s1", date(2024, 8, 20)))
    assert con.execute("SELECT list(security_title ORDER BY line_no) FROM form4_transactions WHERE accn = 's1'").fetchall() == [([x[0] for x in lines],)]


@pytest.mark.parametrize("first, second", [("Common Stock", "Common Stock"), ("Common Stock", "Common Shares, par value $0.01"),
                                           ("Common Shares, par value $0.01", "Common Stock"), ("Common", "Shares of Common Stock"),
                                           ("Class A Common Stock", "CLASS A COMMON STOCK, $0.01 par value")])
def test_an_account_counts_once_however_its_title_is_written(con, first, second):
    """Codex C5: 10,500 and then 10,000 in one direct account came out as 20,500."""
    balances(con, (first, 500, 10_500, "D", ""), (second, 500, 10_000, "D", ""))
    assert stake(con) == (1_000, 10_000)


def test_separate_accounts_are_still_added(con):
    balances(con, ("Common Stock", 500, 10_500, "D", ""), ("Common Shares", 500, 10_000, "D", ""),
             ("Common Stock", 100, 5_100, "I", "By Trust"), ("Common Shares", 100, 5_000, "I", "By:  Trust"),
             ("Common Stock", 100, 700, "I", "By Spouse"), ("Common Stock", 100, 40, "I", ""))
    assert stake(con) == (1_000, 15_740)


def test_two_direct_holdings_that_may_be_one_account_give_no_ratio(con):
    """Direct is one account, yet some filers describe it, or put a trust's shares there: one balance or two cannot be told."""
    balances(con, ("Common Stock", 500, 10_500, "D", "ITF"), ("Common Stock", 500, 10_000, "D", ""))
    assert stake(con) == (1_000, None)


@pytest.mark.parametrize("first, second", [(("D", ""), (None, "")), ((None, ""), ("D", "")), ((None, ""), (None, "")),
                                           (("I", "By Trust"), (None, "By Trust")), (("D", ""), (None, "By Trust")),
                                           (("D", ""), ("X", ""))])
def test_a_balance_not_said_to_be_direct_or_indirect_gives_no_ratio(con, first, second):
    """Codex C6: 10,500 (D) and then 10,000 (no code) came out as 20,500. No code proves neither one account nor two."""
    balances(con, ("Common Stock", 500, 10_500, *first), ("Common Stock", 500, 10_000, *second))
    assert stake(con) == (1_000, None)


def test_a_holding_listed_without_direct_or_indirect_gives_no_ratio(con):
    balances(con, ("Common Stock", 500, 10_000, "D", ""))
    listed(con, 0, 10_000, None)
    assert stake(con) == (1_000, None)


def listed(con, line, balance, form="D", nature=""):
    """A holding row (no trade) in the filing `balances` wrote; the parser numbers these from 0 again."""
    con.execute("""INSERT INTO form4_transactions SELECT * REPLACE (? AS line_no, true AS is_holding, NULL AS txn_date, NULL AS txn_code,
                   ? AS shares_owned_following, ? AS ownership_form, ? AS nature_of_ownership)
                   FROM form4_transactions WHERE accn = 's1' AND line_no = 0 AND NOT is_holding""", [line, balance, form, nature])


def test_a_holding_listed_beside_the_trades_is_added(con):
    balances(con, ("Common Stock", 500, 10_000, "D", ""))
    listed(con, 0, 5_000, "I", "By Trust")
    assert stake(con) == (1_000, 15_000)


@pytest.mark.parametrize("form, nature, line", [("D", "", 0), ("D", "", 1), ("I", "See note", 0)])
def test_a_holding_listed_under_the_same_description_as_a_trade_gives_no_ratio(con, form, nature, line):
    """One filing, one description, two balances (issuers 898171 and 1086222): not the same account, and the last row was a toss-up."""
    balances(con, ("Common Stock", 500, 10_000, form, nature))
    listed(con, line, 9_516, form, nature)
    assert stake(con) == (1_000, None)


@pytest.mark.parametrize("kind", ["is_holding", "is_derivative"])
def test_a_purchase_is_not_doubled_by_another_table_row_with_its_number(con, kind):
    """Trades, holdings and derivatives are each numbered from 0."""
    titled(con, "b1", "Common Stock", "P", 1_000, 11_000, "2024-08-15")
    con.execute(f"INSERT INTO form4_transactions SELECT * REPLACE (true AS {kind}, 'Stock Option' AS security_title) FROM form4_transactions")
    assert stake(con) == (1_000, 11_000)


def test_the_sums_do_not_depend_on_the_order_of_the_rows():
    """A DOUBLE sum differs in its last digit by the order of its rows, and that order is not fixed."""
    def once(order):
        con = connect(":memory:")
        for i in order:
            titled(con, f"b{i}", "Common Stock", "P", 1_000, 5_000, "2024-08-15")
        con.execute("UPDATE form4_transactions SET shares = 1000 + 0.1 * right(accn, 1)::INT, ownership_form = 'I', "
                    "nature_of_ownership = accn, shares_owned_following = 0.1 * right(accn, 1)::INT")
        [row] = con.execute(buyer_stakes_sql(365), {"as_of": AS_OF, "ciks": [CIK]}).fetchall()
        return row[2:5]
    assert once((1, 2, 3, 6, 7)) == once((7, 6, 3, 2, 1)) == once((3, 7, 1, 6, 2))


@pytest.mark.parametrize("title", [None, "", " ", "-"])
def test_two_reports_without_a_title_prove_nothing(con, title):
    titled(con, "b1", "Common Stock", "P", 1_000, 11_000, "2024-08-15")
    titled(con, "s1", "Common Stock", "S", 1_000, 10_000, "2024-08-20")
    con.execute("UPDATE form4_transactions SET security_title = ?", [title])
    assert stake(con) == (1_000, None)


def test_a_holding_from_before_the_purchase_is_not_set_against_it(con):
    """The newest filing gives no holding, so the newest known one is older than the purchase."""
    add_company(con, CIK, "ACME", company())
    buy(con, "b1", 501, 1_000, 10_000, "2024-05-10")
    buy(con, "b2", 501, 50_000, 60_000, "2024-08-15")
    con.execute("UPDATE form4_transactions SET shares_owned_following = NULL WHERE accn = 'b2'")
    [b] = research(con, [screen_rows(con)["ACME"]], AS_OF)[CIK]["buyers"]
    assert b["shares"] == 51_000 and b["held"] is None and b["bought_to_held"] is None


# --- profit the screen does not trust, or that is old ------------------------

LOAN = dict(InterestExpense=flow(300_000))


def changed(con, tags, **row):
    add_company(con, CIK, "ACME", tags)
    add_buy(con, CIK, "0001234-24-000001")
    return research(con, [screen_rows(con)["ACME"] | row], AS_OF)[CIK]


@pytest.mark.parametrize("row", [{"ebit_period_end": date(2023, 12, 31), "issues": ["stale_financials"]},
                                 {"issues": ["mixed_ebit_tags"]}, {"ebit_period_end": None}], ids=["stale", "mixed", "undated"])
def test_a_doubtful_12_month_profit_is_shown_and_not_used(con, row):
    """Codex C1: no current multiple, comparison or interest cover on it. The fiscal years are not in doubt."""
    r = changed(con, company(NINE_MORE, **LOAN), **row)
    last = basis(r, "Last 12 months")
    assert last["ebit"] == 3_000_000 and last["ev_ebit"] is None
    assert r["ebit_doubt"] and r["half_cover"] is None and r["vs_five"] is None and r["above"] is None
    assert r["interest"] == 300_000 and basis(r, "5-year average")["ev_ebit"] == pytest.approx(5.0)


@pytest.mark.parametrize("days, used", [(200, True), (201, False)])
def test_a_profit_is_old_when_the_screen_says_so(con, days, used):
    r = changed(con, company(**LOAN), ebit_period_end=AS_OF - timedelta(days=days))
    assert (basis(r, "Last 12 months")["ev_ebit"] is not None) is used and (r["half_cover"] is not None) is used


def test_an_old_cash_flow_does_not_discredit_a_fresh_profit(con):
    r = changed(con, company(NINE_MORE, **LOAN), cfo_period_end=date(2023, 6, 30), issues=["stale_financials"])
    assert r["ebit_doubt"] == [] and basis(r, "Last 12 months")["ev_ebit"] == pytest.approx(7 / 3)
    assert r["half_cover"] == pytest.approx(5.0) and r["vs_five"] is not None


def test_averages_that_end_too_long_ago_are_shown_and_not_priced(con):
    tags = company()
    tags[EBIT] = [year(y, 1_000_000) for y in range(2018, 2023)]
    r = changed(con, tags, ebit_ttm=3e6, ebit_period_end=date(2024, 6, 30), issues=[])
    five = basis(r, "5-year average")
    assert five["ebit"] == 1_000_000 and (five["first"], five["last"]) == (date(2018, 12, 31), date(2022, 12, 31))
    assert r["years_old"] and all(b["ev_ebit"] is None and b["value"] is None for b in r["bases"][1:]) and r["vs_five"] is None
    assert basis(r, "Last 12 months")["ev_ebit"] == pytest.approx(7 / 3)


def test_the_note_dates_every_profit_and_names_the_doubt(con, tmp_path):
    tags = company(NINE_MORE, **LOAN)
    add_company(con, CIK, "ACME", tags)
    add_buy(con, CIK, "0001234-24-000001")
    text = note(con, tmp_path)
    assert "| Last 12 months (to 2024-06-30) | $3.0M | 2.3 |" in text
    assert "| 5-year average (years ending 2019-12-31 to 2023-12-31) | $1.4M | 5.0 | 16.20 | +35.0% |" in text
    assert "Half of the EBIT of the 12 months to 2024-06-30 is 5.0 times that." in text
    later = tmp_path / "later"
    sync_vault(con, later, date(2025, 2, 1))                              # EBIT ended 216 days ago, fiscal 2023 398 days ago
    old = (later / "Companies" / "ACME.md").read_text()
    assert "No multiple, comparison or interest cover on the last 12 months" in old and "times that" not in old
    assert "| Last 12 months (to 2024-06-30) | $3.0M | - |" in old


# --- in the vault ------------------------------------------------------------

def note(con, vault):
    sync_vault(con, vault, AS_OF)
    return (vault / "Companies" / "ACME.md").read_text()


def test_the_company_note_carries_the_numbers_and_a_second_sync_writes_nothing(con, tmp_path):
    add_company(con, CIK, "ACME", company(NINE_MORE, InterestExpense=flow(300_000)))
    add_buy(con, CIK, "0001234-24-000001")
    text = note(con, tmp_path)
    section = text.split("## Numbers for the shortlist questions")[1].split("\n## ")[0]
    assert "| 5-year average (years ending 2019-12-31 to 2023-12-31) | $1.4M | 5.0 | 16.20 | +35.0% |" in section
    assert "| 10-year average (years ending 2014-12-31 to 2023-12-31) | $1.0M | 7.0 | 13.00 | +8.3% |" in section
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
