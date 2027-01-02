"""M14 Stage 0a: the lab's arithmetic, worked by hand (reports/m14-signal-lab-plan-2026-12-27.md).

Twelve made-up companies, formed at the ends of June, July, August and September 2019. Every signal,
rank, quintile, weight and long-short return below was worked out on paper, not copied from the code.

Momentum for June: every close is 100 from June 2018, and one move in January 2019 is the whole of a
company's momentum (JUMP). The moves of company i: -50%, -40%, ... +60% for i = 1 to 12. Company 4
also splits 2 for 1 in March 2019, and company 6 pays a $10 dividend as its price falls by $10: both
must leave its momentum unchanged.

Asset growth for June: GROWTH, from two annual reports filed in February 2018 and February 2019.
"""
import hashlib
from datetime import date, timedelta

import pytest

from src import lab
from src.db.schema import connect

JUMP = {i: -0.6 + i / 10 for i in range(1, 13)}
GROWTH = {1: 0.30, 2: 0.10, 3: -0.20, 4: 0.50, 5: 0.00, 6: 0.20, 7: -0.10, 8: 0.40, 9: 0.60, 10: 0.05,
          11: 1.00, 12: -0.30}
JUN, JUL, AUG, SEP, OCT = (date(2019, 6, 30), date(2019, 7, 31), date(2019, 8, 31), date(2019, 9, 30),
                           date(2019, 10, 31))
# Returns after June's formation. Company 12 stops trading in July: it has no August close.
LATER = {JUL: {i: i / 100 for i in range(1, 13)},
         AUG: {1: 0.10, 11: -0.05},
         SEP: {2: 0.20},
         OCT: {3: -0.06, 9: 0.03}}


@pytest.fixture
def con():
    return connect(":memory:")


def close(con, cik, day, value, ticker=None):
    con.execute("INSERT INTO prices (cik, ticker, price_date, close_raw, source) VALUES (?, ?, ?, ?, 't')",
                [cik, ticker or f"T{cik}", day, value])


def fact(con, cik, tag, start, end, value, filed, accn, form="10-K"):
    from src.ingestion.companyfacts import period_kind
    days = 0 if start is None else (end - start).days + 1
    con.execute("INSERT INTO xbrl_facts VALUES (?, 'us-gaap', ?, 'USD', ?, ?, ?, ?, ?, 'FY', ?, ?, ?, NULL, ?)",
                [cik, tag, start or end, end, days, period_kind(days), end.year, form, accn, filed, value])


def assets(con, cik, year_end, value, filed, accn=None, form="10-K"):
    """A balance sheet's total assets, and net income for the year that ends on its date."""
    accn = accn or f"{cik}-{year_end}-{form}"
    fact(con, cik, "Assets", None, year_end, value, filed, accn, form)
    fact(con, cik, "NetIncomeLoss", year_end - timedelta(days=364), year_end, 5.0, filed, accn, form)


def growth(con, month):
    lab.annual_reports(con)
    return lab.asset_growth(con, month)


def path(con, cik, start, moves, first, last):
    """Month-end closes from `first` to `last`: `start`, then each month's return in `moves`."""
    value = start
    for m in lab.month_range(first, last):
        value *= 1 + moves.get(m, 0.0)
        close(con, cik, lab.last_session(m), value)


def market(con, through):
    """A company that only keeps the price feed open past the last month compared."""
    close(con, 999, through, 50.0)


@pytest.fixture
def twelve(con):
    for i in range(1, 13):
        value, factor = 100.0, 1.0
        for m in lab.month_range(date(2018, 6, 30), date(2019, 10, 31)):
            if i == 12 and m >= AUG:
                break
            if m == date(2019, 1, 31):
                value *= 1 + JUMP[i] - (0.10 if i == 6 else 0.0)        # 6: the dividend makes up the 10%
            value *= 1 + LATER.get(m, {}).get(i, 0.0)
            if i == 4 and m == date(2019, 3, 31):
                factor = 2.0
            close(con, i, lab.last_session(m), value / factor)
        assets(con, i, date(2017, 12, 31), 100.0, date(2018, 2, 20))
        assets(con, i, date(2018, 12, 31), 100.0 * (1 + GROWTH[i]), date(2019, 2, 20))
    con.execute("INSERT INTO splits VALUES (4, DATE '2019-03-15', 2.0, 't')")
    con.execute("INSERT INTO dividends VALUES (6, DATE '2019-01-10', 10.0, 't')")
    market(con, date(2019, 11, 1))
    lab.prepare(con, date(2018, 6, 30), OCT)
    return con


# ---- dates ----------------------------------------------------------------------------------

def test_the_input_cutoff_is_the_session_before_the_last_session():
    assert lab.last_session(JUN) == date(2019, 6, 28)          # Friday; the 30th is a Sunday
    assert lab.cutoff(JUN) == date(2019, 6, 27)
    assert lab.cutoff(date(2020, 11, 30)) == date(2020, 11, 27)
    assert lab.cutoff(date(2012, 10, 31)) == date(2012, 10, 26)  # the 29th and 30th: closed for the storm


def test_months_shift_by_month_ends():
    assert lab.shift(date(2020, 12, 31), 1) == date(2021, 1, 31)
    assert lab.shift(date(2020, 12, 31), -11) == date(2020, 1, 31)
    assert lab.shift(date(2020, 3, 31), -1) == date(2020, 2, 29)
    assert lab.month_range(date(2019, 12, 31), date(2020, 2, 29)) == [date(2019, 12, 31), date(2020, 1, 31),
                                                                      date(2020, 2, 29)]


# ---- the twelve companies -------------------------------------------------------------------

def test_momentum_signal_is_exact(twelve):
    got = lab.momentum(lab.returns(twelve), JUN)
    assert got == pytest.approx(JUMP, abs=1e-12)               # split and dividend make no difference


def test_asset_growth_signal_is_exact(twelve):
    assert growth(twelve, JUN) == pytest.approx(GROWTH, abs=1e-12)


def test_quintiles_and_ranks_are_exact():
    """Momentum, 12 values, cut points at positions 2.2, 4.4, 6.6 and 8.8 counted from 0:
    -0.28, -0.06, 0.16 and 0.38."""
    assert lab.cut_points(list(JUMP.values())) == pytest.approx([-0.28, -0.06, 0.16, 0.38])
    assert lab.quintiles(JUMP) == {1: 1, 2: 1, 3: 1, 4: 2, 5: 2, 6: 3, 7: 3, 8: 4, 9: 4, 10: 5, 11: 5, 12: 5}


def test_asset_growth_is_signed_before_the_sort():
    """Signed growth, low to high: 11, 9, 4 | 8, 1 | 6, 2 | 10, 5 | 7, 3, 12. The cut points are
    -0.48, -0.26, -0.07 and 0.08."""
    signed = lab.signed("AssetGrowth", GROWTH)
    assert lab.cut_points(list(signed.values())) == pytest.approx([-0.48, -0.26, -0.07, 0.08])
    assert lab.quintiles(signed) == {11: 1, 9: 1, 4: 1, 8: 2, 1: 2, 6: 3, 2: 3, 10: 4, 5: 4, 7: 5, 3: 5, 12: 5}


def test_a_value_on_a_cut_point_goes_where_the_reference_code_puts_it():
    """11 values: the cut points are values 3, 5, 7 and 9 themselves. The lowest quintile takes its
    cut point (<=), the middle ones do not (<), and the highest takes its own (>=)."""
    assert lab.quintiles({i: float(i) for i in range(1, 12)}) == {
        1: 1, 2: 1, 3: 1, 4: 2, 5: 3, 6: 3, 7: 4, 8: 4, 9: 5, 10: 5, 11: 5}


def test_a_signal_with_no_spread_makes_no_portfolio():
    assert lab.quintiles({1: 0.1, 2: 0.1, 3: 0.1, 4: 0.1, 5: 0.1}) == {}
    assert lab.quintiles({}) == {}


def rows(con, name, first, last):
    rets, series = lab.returns(con), lab.price_series(con)
    formed = lab.form(con, name, rets, series, first, last)
    return {r.month: r for r in lab.portfolios(formed.assignments, rets, series, first, last)}


def test_momentum_portfolios_are_exact(twelve):
    r = rows(twelve, "Mom12m", JUL, OCT)
    third = pytest.approx(1 / 3)
    assert r[JUL].weights[5] == {10: third, 11: third, 12: third}
    assert r[JUL].weights[1] == {1: third, 2: third, 3: third}
    assert r[JUL].long_short == pytest.approx(0.11 - 0.02)
    # August: 12 has no close, so 10 and 11 carry half each. (0 - 5%)/2 less (10% + 0 + 0)/3.
    assert r[AUG].weights[5] == {10: 0.5, 11: 0.5}
    assert r[AUG].long_short == pytest.approx(-0.025 - 0.10 / 3)
    assert r[SEP].weights[5] == {10: 0.5, 11: 0.5}            # still June's: September's own ranks add 9
    assert r[SEP].long_short == pytest.approx(0 - 0.20 / 3)
    # October uses September's new ranks: 11 companies, 12 is gone. 9, 10, 11 against 1, 2, 3.
    assert set(r[OCT].weights[5]) == {9, 10, 11} and set(r[OCT].weights[1]) == {1, 2, 3}
    assert r[OCT].long_short == pytest.approx(0.01 - (-0.02))


def test_september_momentum_is_exact(twelve):
    """Formation September 2019 compounds October 2018 to August 2019; September itself (2 is up 20%)
    is skipped."""
    got = lab.momentum(lab.returns(twelve), SEP)
    assert 12 not in got
    assert got[1] == pytest.approx(0.5 * 1.01 * 1.10 - 1)
    assert got[2] == pytest.approx(0.6 * 1.02 - 1)
    assert got[11] == pytest.approx(1.5 * 1.11 * 0.95 - 1)


def test_asset_growth_portfolios_are_exact(twelve):
    r = rows(twelve, "AssetGrowth", JUL, OCT)
    # July: 7, 3, 12 earn 7%, 3%, 12%; 11, 9, 4 earn 11%, 9%, 4%.
    assert r[JUL].long_short == pytest.approx(0.22 / 3 - 0.08)
    assert r[AUG].long_short == pytest.approx(0 - (-0.05 / 3))
    assert r[SEP].long_short == pytest.approx(0.0)
    # October, still June's quintiles: 7 and 3 earn 0 and -6%; 11, 9, 4 earn 0, 3%, 0.
    assert r[OCT].weights[5] == {3: 0.5, 7: 0.5}
    assert r[OCT].long_short == pytest.approx(-0.03 - 0.01)


def test_same_inputs_same_outputs_in_the_same_order(twelve):
    def run():
        return [(r.month, {q: list(w.items()) for q, w in r.weights.items()}, r.long_short)
                for r in rows(twelve, "Mom12m", JUL, OCT).values()]
    first = run()
    twelve.execute("CREATE TEMP TABLE p2 AS SELECT * FROM prices ORDER BY hash(cik, price_date)")
    twelve.execute("DELETE FROM prices")
    twelve.execute("INSERT INTO prices SELECT * FROM p2")
    lab.prepare(twelve, date(2018, 6, 30), OCT)
    assert run() == first
    assert [list(w) for w in first[0][1].values()] == [sorted(w) for w in first[0][1].values()]


# ---- named timing fixtures ------------------------------------------------------------------

def test_momentum_offsets(con):
    """+100% in December 2019, -50% in November 2020, else flat: December 2020's momentum is -50%."""
    path(con, 1, 10.0, {date(2019, 12, 31): 1.0, date(2020, 11, 30): -0.5}, date(2019, 11, 30), date(2021, 1, 31))
    market(con, date(2021, 2, 1))
    lab.prepare(con, date(2019, 11, 30), date(2021, 1, 31))
    assert lab.momentum(lab.returns(con), date(2020, 12, 31)) == pytest.approx({1: -0.5})
    assert lab.momentum(lab.returns(con), date(2020, 11, 30)) == pytest.approx({1: 1.0})


def test_momentum_needs_all_eleven_months(con):
    path(con, 1, 10.0, {}, date(2019, 12, 31), date(2020, 12, 31))
    path(con, 2, 10.0, {}, date(2019, 12, 31), date(2020, 12, 31))
    con.execute("DELETE FROM prices WHERE cik = 2 AND price_date = DATE '2020-05-29'")
    market(con, date(2021, 2, 1))
    lab.prepare(con, date(2019, 12, 31), date(2020, 12, 31))
    assert lab.momentum(lab.returns(con), date(2020, 12, 31)) == {1: 0.0}


def test_a_broken_price_series_has_no_return_that_month(con):
    """A change of ticker or a tenfold jump may be another security (backtest.returns_sql's rule)."""
    for cik, ticker, value in ((1, "T1", 11.0), (2, "NEW", 11.0), (3, "T3", 150.0)):
        close(con, cik, date(2020, 1, 31), 10.0)
        close(con, cik, date(2020, 2, 28), value, ticker)
    market(con, date(2020, 3, 2))
    lab.prepare(con, date(2020, 1, 31), date(2020, 2, 29))
    assert lab.returns(con)[date(2020, 2, 29)] == pytest.approx({1: 0.10})


def held(con, assigned, last):
    """Quintile 5's weights and the long-short for each month after June, from hand-set quintiles."""
    lab.prepare(con, JUN, last)
    return {r.month: (r.weights[5], r.long_short)
            for r in lab.portfolios({JUN: assigned}, lab.returns(con), lab.price_series(con), JUL, last)}


def test_a_position_never_earns_another_securitys_return(con):
    """Codex C7. Company 1 is formed in June as ALPHA at 100. July's only quote is ALPHA-PA at 20, and ALPHA-PA
    closes at 25 in August. Company 2 is a flat control beside it, company 3 the flat short."""
    for m, ticker, value in ((JUN, "ALPHA", 100.0), (JUL, "ALPHA-PA", 20.0), (AUG, "ALPHA-PA", 25.0)):
        close(con, 1, lab.last_session(m), value, ticker)
    for cik in (2, 3):
        path(con, cik, 10.0, {}, JUN, AUG)
    assert held(con, {1: 5, 2: 5, 3: 1}, AUG) == {JUL: ({2: 1.0}, 0.0), AUG: ({2: 1.0}, 0.0)}
    # Formed anew in July, it is the preferred that is held, and its August return counts.
    again = lab.portfolios({JUL: {1: 5, 2: 5, 3: 1}}, lab.returns(con), lab.price_series(con), AUG, AUG)[0]
    assert again.weights[5] == {1: 0.5, 2: 0.5} and again.long_short == pytest.approx(0.125)


def test_every_unproved_break_ends_the_position_until_the_next_update(con):
    """After June: 1 jumps tenfold in July, 2 has a held source action in July, 3 has no July quote and
    returns under another ticker in August, 4 changes ticker and back within July. 5 is the control."""
    for cik in range(1, 7):
        path(con, cik, 10.0, {SEP: 0.10}, JUN, SEP)
    con.execute("UPDATE prices SET close_raw = close_raw * 20 WHERE cik = 1 AND price_date > DATE '2019-07-01'")
    con.execute("INSERT INTO price_actions_held VALUES (2, 'split', DATE '2019-07-15', 2.0, 'T2', 't', TIMESTAMP '2019-07-16')")
    con.execute("DELETE FROM prices WHERE cik = 3 AND price_date = DATE '2019-07-31'")
    con.execute("UPDATE prices SET ticker = 'NEW' WHERE cik = 3 AND price_date > DATE '2019-07-31'")
    close(con, 4, date(2019, 7, 15), 10.0, "OTHER")
    got = held(con, {1: 5, 2: 5, 3: 5, 4: 5, 5: 5, 6: 1}, SEP)
    assert {m: set(w) for m, (w, _) in got.items()} == {JUL: {5}, AUG: {5}, SEP: {5}}


def test_a_missing_quote_of_the_same_security_keeps_the_position(con):
    """No July quote: no July and no August return. The ticker never changed, so September's counts."""
    for cik in (1, 2, 3):
        path(con, cik, 10.0, {SEP: 0.20} if cik == 1 else {}, JUN, SEP)
    con.execute("DELETE FROM prices WHERE cik = 1 AND price_date = DATE '2019-07-31'")
    got = held(con, {1: 5, 2: 5, 3: 1}, SEP)
    assert {m: set(w) for m, (w, _) in got.items()} == {JUL: {2}, AUG: {2}, SEP: {1, 2}}
    assert got[SEP][1] == pytest.approx(0.10)


def test_momentum_ranks_only_the_security_it_was_measured_on(twelve):
    """Month F is skipped by the signal, so a change of security in June itself leaves June's momentum
    measured on another one than the close the portfolio is formed at: no signal. May's change breaks the window."""
    for cik, since in ((10, "2019-06-01"), (9, "2019-05-15"), (8, "2019-07-01")):
        twelve.execute(f"UPDATE prices SET ticker = 'X-PA' WHERE cik = ? AND price_date >= DATE '{since}'", [cik])
    lab.prepare(twelve, date(2018, 6, 30), OCT)
    formed = lab.form(twelve, "Mom12m", lab.returns(twelve), lab.price_series(twelve), JUL, JUL)
    assert sorted(formed.assignments[JUN]) == [1, 2, 3, 4, 5, 6, 7, 8, 11, 12]
    assert formed.counts[JUN]["ranked"] == 10 and formed.counts[JUN]["no_signal"] == 2


def test_a_report_filed_on_the_last_session_first_counts_next_month(con):
    assets(con, 1, date(2017, 12, 31), 100.0, date(2018, 2, 20))
    assets(con, 1, date(2018, 12, 31), 110.0, date(2019, 2, 20))
    assets(con, 1, date(2019, 4, 30), 999.0, date(2019, 5, 10), form="10-Q")      # not an annual report
    before = growth(con, JUN)
    assets(con, 2, date(2018, 3, 31), 100.0, date(2018, 6, 15))
    assets(con, 2, date(2019, 3, 31), 130.0, date(2019, 6, 28))                   # June's last session
    assert growth(con, JUN) == before == pytest.approx({1: 0.10})
    assert growth(con, JUL) == pytest.approx({1: 0.10, 2: 0.30})


def test_a_filing_after_the_cutoff_is_never_seen(con):
    assets(con, 1, date(2017, 12, 31), 100.0, date(2018, 2, 20))
    assets(con, 1, date(2018, 12, 31), 110.0, date(2019, 2, 20))
    assets(con, 1, date(2018, 12, 31), 500.0, date(2019, 8, 1), form="10-K/A")
    assert growth(con, JUN) == pytest.approx({1: 0.10})
    assert growth(con, AUG) == pytest.approx({1: 0.10})       # as first reported, always


def test_sign_before_sort(con):
    """C10: the lowest-growth quintile earns +2% and the highest-growth one -1%: the long-short is +3%."""
    growth = {1: -0.2, 2: 0.0, 3: 0.1, 4: 0.3, 5: 0.9}
    assigned = {JUN: lab.quintiles(lab.signed("AssetGrowth", growth))}
    same = dict.fromkeys(growth, 0)
    got = lab.portfolios(assigned, {JUL: {1: 0.02, 2: 0.0, 3: 0.0, 4: 0.0, 5: -0.01}}, {JUN: same, JUL: same}, JUL, JUL)
    assert got[0].long_short == pytest.approx(0.03)


def test_a_july_report_leaves_junes_asset_growth_quintile_in_place(twelve):
    """Company 11 (highest growth) files a new annual report in July showing a 90% fall in assets."""
    before = rows(twelve, "AssetGrowth", JUL, OCT)
    assets(twelve, 11, date(2019, 6, 30), 1.0, date(2019, 7, 10))
    assets(twelve, 11, date(2018, 6, 30), 10.0, date(2018, 7, 10))
    assert growth(twelve, JUL)[11] == pytest.approx(-0.9)
    assert rows(twelve, "AssetGrowth", JUL, OCT) == before


def test_a_momentum_change_between_updates_leaves_the_last_quintile_in_place(twelve):
    """In August, company 1's momentum is no longer June's, but only September re-ranks."""
    later = lab.momentum(lab.returns(twelve), AUG)
    assert later[1] != pytest.approx(JUMP[1])
    formed = lab.form(twelve, "Mom12m", lab.returns(twelve), lab.price_series(twelve), JUL, OCT)
    assert list(formed.assignments) == [JUN, SEP]
    r = rows(twelve, "Mom12m", JUL, OCT)
    assert set(r[SEP].weights[1]) == set(r[JUL].weights[1]) == {1, 2, 3}


# ---- which annual reports count -------------------------------------------------------------

def test_the_prior_year_comes_from_its_own_report_not_from_a_comparative(con):
    """Company 1's only report also carries last year's column: no matched prior report, no signal.
    Company 2's prior year was restated in the later report: the original figure counts."""
    assets(con, 1, date(2018, 12, 31), 110.0, date(2019, 2, 20), accn="a")
    assets(con, 1, date(2017, 12, 31), 100.0, date(2019, 2, 20), accn="a")
    assets(con, 2, date(2017, 12, 31), 100.0, date(2018, 2, 20), accn="b")
    assets(con, 2, date(2018, 12, 31), 110.0, date(2019, 2, 20), accn="c")
    assets(con, 2, date(2017, 12, 31), 55.0, date(2019, 2, 20), accn="c")
    assert growth(con, JUN) == pytest.approx({2: 0.10})


def test_a_report_with_only_last_years_assets_is_not_last_years_report(con):
    """Codex C1. Company 1's second FY2019 filing carries only the FY2018 balance, next to FY2019 income, and
    no FY2018 report exists. Company 2's newer annual report has no balance of its own date: the older year
    does not take its place."""
    day = date(2020, 2, 20)
    assets(con, 1, date(2019, 12, 31), 110.0, day, accn="own")
    fact(con, 1, "Assets", None, date(2018, 12, 31), 100.0, date(2020, 3, 20), "late")
    fact(con, 1, "NetIncomeLoss", date(2019, 1, 1), date(2019, 12, 31), 5.0, date(2020, 3, 20), "late")
    assets(con, 2, date(2017, 12, 31), 100.0, date(2018, 2, 20))
    assets(con, 2, date(2018, 12, 31), 110.0, date(2019, 2, 20))
    fact(con, 2, "Assets", None, date(2018, 12, 31), 110.0, day, "new")
    fact(con, 2, "NetIncomeLoss", date(2019, 1, 1), date(2019, 12, 31), 5.0, day, "new")
    assert growth(con, date(2019, 6, 30)) == pytest.approx({2: 0.10})
    assert growth(con, date(2020, 6, 30)) == {}


def test_a_report_with_only_last_years_figures_is_not_last_years_report(con):
    """Codex C6. A filing whose every figure is for 2018, filed after 2019 ended, may be the 2019 report with
    only its comparative column: it is not the 2018 report (company 1), and a good 2018 report before it does
    not stay the latest (2). Filed while 2019 still ran, it can only be 2018's own, however late (3)."""
    y18, y19, mar = date(2018, 12, 31), date(2019, 12, 31), date(2020, 3, 20)
    assets(con, 1, y18, 100.0, mar, accn="comparatives")
    assets(con, 1, y19, 110.0, date(2020, 2, 20), accn="own")
    assets(con, 2, date(2017, 12, 31), 100.0, date(2018, 2, 20))
    assets(con, 2, y18, 110.0, date(2019, 2, 20))
    assets(con, 2, y18, 110.0, mar, accn="comparatives")
    assets(con, 3, y18, 100.0, y18 + timedelta(days=339))
    assets(con, 3, y19, 110.0, date(2020, 2, 20))
    assets(con, 4, y18, 100.0, y18 + timedelta(days=340))       # a 340-day year may have ended that day
    assets(con, 4, y19, 110.0, date(2020, 2, 20))
    assert growth(con, date(2019, 6, 30)) == pytest.approx({2: 0.10})
    assert growth(con, date(2020, 6, 30)) == pytest.approx({3: 0.10})


def test_a_transition_report_with_only_a_full_year_is_not_that_years_report(con):
    """Codex C6: a 10-KT covers a shorter period, so a full year in it is the year before."""
    for cik in (1, 2):
        assets(con, cik, date(2017, 12, 31), 100.0, date(2018, 2, 20))
    assets(con, 1, date(2018, 12, 31), 110.0, date(2019, 2, 20))
    assets(con, 1, date(2018, 12, 31), 110.0, date(2019, 5, 20), form="10-KT")
    assets(con, 2, date(2018, 12, 31), 110.0, date(2019, 5, 20), form="10-KT")
    assert growth(con, JUN) == {}


def test_a_report_whose_year_cannot_be_shown_leaves_the_signal_unknown(con):
    """Each company has good reports for 2017 and 2018. Then, before June 2019's cutoff:"""
    for cik in range(1, 9):
        assets(con, cik, date(2017, 12, 31), 100.0, date(2018, 2, 20))
        assets(con, cik, date(2018, 12, 31), 110.0, date(2019, 2, 20))
    # 1: a transition report of three months, with the full year before it beside it.
    day = date(2019, 5, 20)
    fact(con, 1, "Assets", None, date(2019, 3, 31), 120.0, day, "t1", "10-KT")
    fact(con, 1, "NetIncomeLoss", date(2019, 1, 1), date(2019, 3, 31), 1.0, day, "t1", "10-KT")
    fact(con, 1, "NetIncomeLoss", date(2018, 1, 1), date(2018, 12, 31), 5.0, day, "t1", "10-KT")
    # 2: an annual report with a balance and no period of any statement.
    fact(con, 2, "Assets", None, date(2019, 3, 31), 120.0, day, "t2")
    # 3: the same, as an amendment: it corrects a known report and replaces none.
    fact(con, 3, "Assets", None, date(2018, 12, 31), 120.0, day, "t3", "10-K/A")
    # 4: figures for an older period only: a late report, or a newer one without its own figures.
    fact(con, 4, "NetIncomeLoss", date(2016, 7, 1), date(2016, 12, 31), 5.0, day, "t4")
    # 5: an event after the year end, outside the statements, in the 2018 report itself.
    fact(con, 5, "StockRepurchased", date(2019, 1, 1), date(2019, 2, 15), 5.0, date(2019, 2, 20), "5-2018-12-31-10-K")
    # 6: a transition report filed after the cutoff: not seen yet.
    fact(con, 6, "NetIncomeLoss", date(2019, 1, 1), date(2019, 3, 31), 1.0, date(2019, 6, 28), "t6", "10-KT")
    # 7: a report whose period cannot be told, filed before the two good ones.
    fact(con, 7, "Assets", None, date(2016, 12, 31), 90.0, date(2017, 2, 20), "t7")
    # 8: a loss of the first 20 days of 2019, named in the 2018 report.
    fact(con, 8, "NetIncomeLoss", date(2019, 1, 1), date(2019, 1, 20), -1.0, date(2019, 2, 20), "8-2018-12-31-10-K")
    assert growth(con, JUN) == pytest.approx({c: 0.10 for c in (3, 5, 6, 7, 8)})


def test_a_transition_period_gives_no_signal_until_two_full_years(con):
    """Year ends move from December to June: six months to June 2018, then full years to June 2019 and 2020."""
    assets(con, 1, date(2016, 12, 31), 90.0, date(2017, 2, 20))
    assets(con, 1, date(2017, 12, 31), 100.0, date(2018, 2, 20))
    fact(con, 1, "Assets", None, date(2018, 6, 30), 105.0, date(2018, 9, 1), "t", "10-KT")
    fact(con, 1, "NetIncomeLoss", date(2018, 1, 1), date(2018, 6, 30), 5.0, date(2018, 9, 1), "t", "10-KT")
    assets(con, 1, date(2019, 6, 30), 110.0, date(2019, 9, 1))
    assets(con, 1, date(2020, 6, 30), 121.0, date(2020, 9, 1))
    got = {m: growth(con, m) for m in (date(2018, 6, 30), date(2018, 12, 31), date(2019, 12, 31), date(2020, 12, 31))}
    assert got == {date(2018, 6, 30): pytest.approx({1: 100 / 90 - 1}), date(2018, 12, 31): {}, date(2019, 12, 31): {},
                   date(2020, 12, 31): pytest.approx({1: 0.10})}


def test_a_later_quarter_named_in_an_annual_report_does_not_hide_its_year(con):
    """Codex C8. A 2018 10-K filed on May 15, 2019 also names the March quarter's net income."""
    day, q1 = date(2019, 5, 15), (date(2019, 1, 1), date(2019, 3, 31))
    for cik in range(1, 7):
        assets(con, cik, date(2017, 12, 31), 100.0, date(2018, 2, 20))
    for cik in (1, 2, 3, 4):
        assets(con, cik, date(2018, 12, 31), 110.0, day, accn=f"late{cik}")
        fact(con, cik, "NetIncomeLoss", *q1, 1.0, day, f"late{cik}")
    # 2 also gives a March balance: that is its own period, a transition report filed as a 10-K.
    fact(con, 2, "StockholdersEquity", None, q1[1], 60.0, day, "late2")
    # 3 has a 2018 report already, so this one is a newer report, whatever it leaves out.
    assets(con, 3, date(2018, 12, 31), 110.0, date(2019, 2, 20))
    # 4: a balance dated between the two periods decides nothing.
    fact(con, 4, "Assets", None, date(2019, 1, 31), 111.0, day, "late4")
    # 5: the year named beside the quarter is two years back: not this report's own (C6).
    fact(con, 5, "NetIncomeLoss", date(2016, 1, 1), date(2016, 12, 31), 5.0, day, "late5")
    fact(con, 5, "NetIncomeLoss", *q1, 1.0, day, "late5")
    # 6: a 10-KT is never a full year's report.
    assets(con, 6, date(2018, 12, 31), 110.0, day, accn="late6", form="10-KT")
    fact(con, 6, "NetIncomeLoss", *q1, 1.0, day, "late6", "10-KT")
    assert growth(con, JUN) == pytest.approx({1: 0.10, 4: 0.10})


def test_reports_that_give_no_signal(con):
    def pair(cik, last, prior, before=100.0):
        assets(con, cik, prior, before, prior + timedelta(days=60))
        assets(con, cik, last, 110.0, last + timedelta(days=60))
    pair(1, date(2017, 12, 31), date(2016, 12, 31))             # newest year end 18 months before June 2019
    pair(2, date(2018, 12, 31), date(2016, 12, 31))             # the year between is missing
    pair(3, date(2018, 12, 31), date(2017, 12, 31), before=0.0)
    pair(4, date(2018, 12, 31), date(2017, 12, 31))
    assets(con, 4, date(2018, 12, 31), 111.0, date(2019, 3, 1), accn=f"4-{date(2018, 12, 31)}-10-K")   # two values
    pair(5, date(2018, 12, 29), date(2017, 12, 30))             # a 52-week year
    pair(6, date(2018, 1, 31), date(2017, 1, 31))               # 17 months old: still in use
    assert growth(con, JUN) == pytest.approx({5: 0.10, 6: 0.10})


def test_no_10k_filed_from_2021_is_ever_read(con):
    for year, value in ((2018, 100.0), (2019, 110.0), (2020, 990.0)):
        assets(con, 1, date(year, 12, 31), value, date(year + 1, 1, 4))
    assert growth(con, date(2020, 6, 30)) == pytest.approx({1: 0.10})
    assert growth(con, date(2021, 3, 31)) == pytest.approx({1: 0.10})      # not 990 over 110


def test_the_plans_update_calendar():
    ag = lab.updates("AssetGrowth", *lab.RETURN_MONTHS["AssetGrowth"])
    assert ag == [date(y, 6, 30) for y in range(2012, 2021)]
    assert len(lab.month_range(*lab.RETURN_MONTHS["AssetGrowth"])) == 108
    first = lab.RETURN_MONTHS["Mom12m"][0]
    mom = lab.updates("Mom12m", first, date(2025, 12, 31))
    assert mom[0] == date(2012, 3, 31) and mom[-1] == date(2025, 9, 30) and len(mom) == 55
    assert first == date(2012, 4, 30)


# ---- the panel ------------------------------------------------------------------------------

def test_only_the_quote_rule_decides_eligibility(con):
    """June 2019's last session is the 28th; five sessions before it is the 21st."""
    close(con, 1, date(2019, 6, 21), 10.0)
    close(con, 2, date(2019, 6, 20), 10.0)                      # stale
    close(con, 3, date(2019, 6, 28), 0.99)                      # under $1
    close(con, 4, date(2019, 6, 28), 1.00)
    close(con, 5, date(2019, 6, 28), 10.0)
    close(con, 6, date(2019, 6, 28), 10.0)
    close(con, 7, date(2019, 7, 1), 10.0)                       # not priced yet
    # 5: a Form 15 for its preferred shares. 6: a Form 25 filed before its effective date. Both still quote.
    con.execute("INSERT INTO exit_index VALUES ('2019q2', 'x1', 5, '15-12B', DATE '2019-06-03')")
    con.execute("INSERT INTO exit_index VALUES ('2019q2', 'x2', 6, '25-NSE', DATE '2019-06-27')")
    con.execute("INSERT INTO exit_index VALUES ('2019q2', 'x3', 1, '25', DATE '2019-06-28')")    # after the cutoff
    lab.prepare(con, JUN, JUN)
    assert lab.eligible(con, JUN) == {1, 4, 5, 6}
    assert lab.panel_counts(con, JUN, {1: 0.1, 2: 0.1, 4: 0.2, 5: 0.3}) == {
        "priced": 6, "stale": 1, "under_min": 1, "eligible": 4, "no_signal": 1, "ranked": 3,
        "form_25": 1, "form_15": 1}


def test_a_price_after_the_last_session_changes_nothing(con):
    """Codex C2. June 2019's last session is Friday the 28th. A row dated Saturday the 29th decides neither
    who is eligible nor June's or July's return."""
    may, sat = date(2019, 5, 31), date(2019, 6, 29)
    for cik, jun in ((1, 0.90), (2, 1.00), (3, 11.0)):
        close(con, cik, may, 1.00 if cik < 3 else 10.0)
        close(con, cik, date(2019, 6, 28), jun)
        close(con, cik, date(2019, 7, 31), 2 * jun)
    close(con, 1, sat, 1.00)
    close(con, 2, sat, 0.50)
    close(con, 3, sat, 5.0)
    close(con, 4, sat, 10.0)                                    # no close by the last session: not priced yet
    lab.prepare(con, may, JUL)
    assert lab.eligible(con, JUN) == {2, 3}                     # the last session's own close, $1.00 included
    assert lab.panel_counts(con, JUN, {})["priced"] == 3
    got = lab.returns(con)
    assert got[JUN] == pytest.approx({1: -0.10, 2: 0.0, 3: 0.10})
    assert got[JUL] == pytest.approx({1: 1.0, 2: 1.0, 3: 1.0})


def test_a_month_is_complete_with_its_last_session(con):
    """Codex C3. The feed ends on Friday June 28, 2019: June's return is known, and another company's later
    price does not change it. A feed that ends the day before leaves June unknown."""
    close(con, 1, date(2019, 5, 31), 10.0)
    close(con, 1, date(2019, 6, 27), 10.5)
    lab.prepare(con, date(2019, 5, 31), JUN)
    assert lab.returns(con) == {}
    close(con, 1, date(2019, 6, 28), 11.0)
    for _ in range(2):
        lab.prepare(con, date(2019, 5, 31), JUN)
        assert lab.returns(con) == {JUN: pytest.approx({1: 0.10})}
        close(con, 2, date(2019, 7, 1), 50.0)


def test_a_company_outside_the_panel_is_not_ranked(twelve):
    """Company 12 has June's highest momentum, but its close is under $1: 11 companies are ranked, and it
    joins no portfolio even though it has a return the next month."""
    twelve.execute("UPDATE prices SET close_raw = close_raw / 200 WHERE cik = 12")
    lab.prepare(twelve, date(2018, 6, 30), OCT)
    formed = lab.form(twelve, "Mom12m", lab.returns(twelve), lab.price_series(twelve), JUL, JUL)
    assert lab.momentum(lab.returns(twelve), JUN)[12] == pytest.approx(0.6)
    assert sorted(formed.assignments[JUN]) == list(range(1, 12))
    assert formed.counts[JUN]["under_min"] == 1 and formed.counts[JUN]["ranked"] == 11


AUG24 = date(2024, 8, 31)                                       # last session the 30th, cutoff the 29th


@pytest.fixture
def checked(con):
    """Five companies, each with one fault: 1 none, 2 a stale last close, 3 no debt reported so its EV
    is unknown, 4 an 8-K the index lists and the loads lack, 5 no SIC reading."""
    from tests import test_m13_nt8k_index as n
    from tests.test_m4_screen import add_company, cheap_company
    for cik in range(1, 6):
        add_company(con, cik, f"T{cik}", cheap_company(debt=cik != 3))
        if cik != 5:
            con.execute("INSERT INTO filing_sic (adsh, cik, sic, form, filed, sha256, published_at, fsn_file, known_at) "
                        "VALUES (?, ?, 3570, '10-K', DATE '2024-02-15', 's', DATE '2024-03-01', 'f', DATE '2024-03-01')",
                        [f"s{cik}", cik])
    con.execute("DELETE FROM prices WHERE cik = 2 AND price_date > DATE '2024-08-15'")
    q3 = n.priced_8ks(con, "2024q3", date(2024, 7, 1), 200, 200)
    q3.append(n.idx_line("8-K", "T4 CORP", 4, date(2024, 8, 5), "0000000004-24-000001"))
    for q in n.WINDOW_8K:
        n.read(con, q, q3 if q == "2024q3" else [])
    lab.prepare(con, AUG24, AUG24)
    return con


def test_each_fault_fails_only_its_own_check(checked):
    """And the counts keep proved zeros apart from unknowns."""
    panel = lab.research_panel(checked, AUG24, unsealed=True)
    rows = {r["cik"]: r for r in panel}
    good = {"quote": "ok", "sic_known": True, "mcap_ok": True, "ev_ebit_ok": True, "price_history_ok": True,
            "late_filing": False, "8k_red_flag": False}
    got = {c: {k: rows[c][k] for k in good} for c in range(1, 6)}
    assert got == {1: good, 2: good | {"quote": "stale"}, 3: good | {"ev_ebit_ok": False},
                   4: good | {"8k_red_flag": None}, 5: good | {"sic_known": False}}
    counts = lab.research_counts([rows[c] for c in range(1, 6)])
    assert counts["quote"] == {"ok": 4, "stale": 1, "under_min": 0}
    assert counts["dropped"] == {"sic_known": 1, "mcap_ok": 0, "ev_ebit_ok": 1, "price_history_ok": 0}
    assert counts["sources"]["8k_red_flag"] == {"yes": 0, "no": 4, "unknown": 1}
    assert counts["sources"]["late_filing"] == {"yes": 0, "no": 5, "unknown": 0}
    assert counts["sources"]["going_concern"] == {"yes": 0, "no": 0, "unknown": 5}     # no zip loaded


def test_the_research_panel_refuses_months_that_read_sealed_10ks(checked):
    with pytest.raises(lab.LabError, match="sealed"):
        lab.research_panel(checked, AUG24)


# ---- the reference file ---------------------------------------------------------------------

def ref_file(tmp_path, rows):
    """rows: (signalname, port, date, ret in percent)."""
    import pyarrow as pa
    import pyarrow.parquet as pq
    p = tmp_path / "ref.parquet"
    pq.write_table(pa.table({k: list(v) for k, v in zip(("signalname", "port", "date", "ret"), zip(*rows))}), p)
    raw = p.read_bytes()
    return p, {"bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}


def month_rows(signal, day, low, high, ls):
    return [(signal, "01", day, low), (signal, "02", day, 0.0), (signal, "05", day, high), (signal, "LS", day, ls)]


def both(ls=3.0, last="LS"):
    d = date(2019, 7, 31)
    return month_rows("AssetGrowth", d, -1.0, 2.0, ls) + month_rows("Mom12m", d, 1.0, 0.5, -0.5) \
        + [("Size", "LS", d, 9.0)]


def test_the_reference_long_short_is_read_in_fractions(tmp_path):
    p, pin = ref_file(tmp_path, both())
    assert lab.read_reference(p, pin) == {"AssetGrowth": {JUL: 0.03}, "Mom12m": {JUL: -0.005}}


def test_the_reference_is_keyed_by_month_not_by_its_last_trading_day(tmp_path):
    p, pin = ref_file(tmp_path, [(s, q, date(2019, 6, 28), r) for s, q, _, r in both()])
    assert list(lab.read_reference(p, pin)["Mom12m"]) == [JUN]


@pytest.mark.parametrize("ls, ok", [(3.009, True), (3.02, False), (-3.0, False)])
def test_the_references_long_short_must_be_its_own_05_less_01(tmp_path, ls, ok):
    p, pin = ref_file(tmp_path, both(ls))
    if ok:
        assert lab.read_reference(p, pin)["AssetGrowth"][JUL] == pytest.approx(ls / 100)
    else:
        with pytest.raises(lab.LabError, match="AssetGrowth 2019-07"):
            lab.read_reference(p, pin)


def test_a_damaged_or_incomplete_reference_stops_the_check(tmp_path):
    p, pin = ref_file(tmp_path, both())
    with pytest.raises(lab.LabError, match="sha256"):
        lab.read_reference(p, pin | {"sha256": "0" * 64})
    with pytest.raises(lab.LabError, match="bytes"):
        lab.read_reference(p, pin | {"bytes": 1})
    for rows, why in ((both()[1:], "01"), (both() + [both()[3]], "twice"), (both()[:4], "Mom12m")):
        q, qpin = ref_file(tmp_path, rows)
        with pytest.raises(lab.LabError, match=why):
            lab.read_reference(q, qpin)


def test_the_reference_is_pinned_to_the_plans_file():
    assert lab.REFERENCE["path"] == "Portfolios/Full Sets Alt/PredictorAltPorts_QuintilesEW.parquet"
    assert lab.REFERENCE["release"] == "Data-Release-2026.10" and lab.REFERENCE["bytes"] == 13_717_986
    assert lab.REFERENCE["sha256"] == "23c6ef46efc8458491f250ae5c437426cee3ac5f6cc4645601c25b8ae6c263d8"


# ---- the comparison -------------------------------------------------------------------------

def series(values):
    return dict(zip(lab.month_range(date(2012, 7, 31), date(2030, 12, 31)), values))


def wave(n, mean=0.005):
    return [mean + (0.02 if i % 2 else -0.02) for i in range(n)]


def test_the_comparison_statistics_are_exact():
    got = lab.compare("AssetGrowth", series([0.01, 0.03, 0.02]), series([0.01, 0.02, 0.03]))
    assert got["months"] == 3
    assert got["correlation"] == pytest.approx(0.5) and got["slope"] == pytest.approx(0.5)
    assert got["lab_mean"] == pytest.approx(0.02) and got["reference_mean"] == pytest.approx(0.02)
    assert got["checks"] == {"months": False, "correlation": False, "mean": True, "sign": True, "slope": True}
    assert got["pass"] is False


def test_an_equal_series_passes_and_twice_plus_a_point_fails():
    """Review C1: 2 x reference + 1 point correlates perfectly and is still wrong."""
    ref = series(wave(108))
    assert lab.compare("AssetGrowth", dict(ref), ref)["pass"] is True
    wrong = lab.compare("AssetGrowth", {m: 2 * v + 0.01 for m, v in ref.items()}, ref)
    assert wrong["correlation"] == pytest.approx(1.0)
    assert wrong["checks"] == {"months": True, "correlation": True, "mean": False, "sign": True, "slope": False}
    assert wrong["pass"] is False


@pytest.mark.parametrize("name, need", [("AssetGrowth", 100), ("Mom12m", 120)])
def test_too_few_months_fail(name, need):
    for n, ok in ((need, True), (need - 1, False)):
        ref = series(wave(n))
        assert lab.compare(name, dict(ref), ref)["pass"] is ok


def test_the_mean_tolerance_and_sign():
    ref = series(wave(108, mean=0.001))
    assert lab.compare("AssetGrowth", {m: v + 0.0024 for m, v in ref.items()}, ref)["pass"] is True
    assert lab.compare("AssetGrowth", {m: v + 0.0026 for m, v in ref.items()}, ref)["checks"]["mean"] is False
    flipped = lab.compare("AssetGrowth", {m: v - 0.0015 for m, v in ref.items()}, ref)
    assert flipped["checks"]["mean"] is True and flipped["checks"]["sign"] is False and flipped["pass"] is False


def test_a_month_without_a_lab_return_is_left_out_and_named():
    ref = series(wave(108))
    mine = dict(ref) | {JUL: None}
    got = lab.compare("AssetGrowth", mine, ref)
    assert got["months"] == 107 and got["missing_months"] == [JUL]


def test_a_flat_series_has_no_correlation_and_fails():
    ref = series(wave(108))
    got = lab.compare("AssetGrowth", {m: 0.005 for m in ref}, ref)
    assert got["correlation"] is None and got["pass"] is False


# ---- the run --------------------------------------------------------------------------------

def test_calibrate_reports_both_predictors(twelve, monkeypatch):
    monkeypatch.setattr(lab, "RETURN_MONTHS", {"AssetGrowth": (JUL, OCT), "Mom12m": (JUL, None)})
    ref = {"AssetGrowth": {JUL: 0.01, AUG: 0.02, SEP: 0.0, OCT: -0.04},
           "Mom12m": {JUL: 0.09, AUG: -0.06, SEP: -0.07}}
    got = lab.calibrate(twelve, ref)
    assert got["AssetGrowth"]["months"] == 4 and got["Mom12m"]["months"] == 3     # to the reference's last month
    assert got["Mom12m"]["lab_mean"] == pytest.approx((0.09 - 0.025 - 0.10 / 3 - 0.20 / 3) / 3)
    assert got["Mom12m"]["formations"][JUN]["ranked"] == 12
    assert got["AssetGrowth"]["formations"] == {JUN: {
        "priced": 12, "stale": 0, "under_min": 0, "eligible": 12, "no_signal": 0, "ranked": 12,
        "form_25": 0, "form_15": 0}}
    assert got["pass"] is False
    text = lab.render(got, {"run_date": "2027-01-01", "db": "copy.duckdb", "db_sha256": "d" * 64, "commit": "c" * 40,
                            "reference": "ref.parquet", "rerun": None})
    for part in ("FAIL", "| 2019-06 | 12 | 0 | 0 | 12 | 0 | 12 | 0 | 0 |", lab.REFERENCE["sha256"], "13,717,986",
                 lab.REFERENCE["path"], "d" * 64, "c" * 40, "not a survivorship measure"):
        assert part in text


@pytest.fixture
def cli_run(tmp_path, twelve, monkeypatch):
    """`lab calibrate` on a read-only copy of the twelve companies, with a small reference file."""
    from src import cli
    copy, live = tmp_path / "copy.duckdb", tmp_path / "live" / "edgar.duckdb"
    live.parent.mkdir()
    live.write_bytes(b"live")
    c = connect(str(copy))
    c.close()
    twelve.execute(f"ATTACH '{copy}' AS d")
    for t in ("prices", "splits", "dividends", "xbrl_facts"):
        twelve.execute(f"INSERT INTO d.{t} SELECT * FROM {t}")
    twelve.execute("DETACH d")
    p, pin = ref_file(tmp_path, both())
    monkeypatch.setattr(lab, "REFERENCE", lab.REFERENCE | pin)
    monkeypatch.setattr(lab, "RETURN_MONTHS", {"AssetGrowth": (JUL, JUL), "Mom12m": (JUL, None)})
    reports = tmp_path / "reports"

    def run(*extra):
        cli.main(["lab", "calibrate", "--db", str(copy), "--live", str(live), "--reference", str(p),
                  "--reports", str(reports), *extra])
    return run, reports, live


def test_the_command_writes_one_report_and_refuses_a_second(cli_run):
    run, reports, _ = cli_run
    run()
    out = list(reports.glob("m14-calibration-*.md"))
    assert len(out) == 1 and "FAIL" in out[0].read_text()
    with pytest.raises(SystemExit, match="one corrected rerun"):
        run()
    run("--rerun", "tests/test_m14_lab.py::test_x, review C1")
    assert len(list(reports.glob("m14-calibration-*.md"))) == 2
    assert any("review C1" in p.read_text() for p in reports.glob("m14-calibration-*.md"))
    with pytest.raises(SystemExit, match="ends Stage 0"):
        run("--rerun", "again")
    assert len(list(reports.glob("m14-calibration-*.md"))) == 2


def test_a_rerun_needs_a_first_run(cli_run):
    run, reports, _ = cli_run
    with pytest.raises(SystemExit, match="no earlier"):
        run("--rerun", "why")
    assert not reports.exists() or not list(reports.iterdir())


def test_the_command_refuses_the_live_file_and_a_held_lock(cli_run):
    from src import ops
    run, reports, live = cli_run
    with pytest.raises(SystemExit, match="live database"):
        run("--db", str(live))
    with ops.run_lock(live.parent / ".run.lock"):
        with pytest.raises(SystemExit, match="holds"):
            run()
    assert not reports.exists() or not list(reports.iterdir())  # a refused start spends nothing
    run()
    with ops.run_lock(live.parent / ".run.lock"):               # and a finished one leaves the lock free
        pass


def test_no_scheduled_run_can_start_during_the_calibration(cli_run, monkeypatch):
    """Codex C4: the lock is held, not only looked at."""
    from src import ops
    run, _, live = cli_run
    real, tried = lab.calibrate, []

    def calibrate(*a):
        with pytest.raises(ops.RunLocked):
            with ops.run_lock(live.parent / ".run.lock"):
                pass
        tried.append(1)
        return real(*a)
    monkeypatch.setattr(lab, "calibrate", calibrate)
    run()
    assert tried == [1]


@pytest.mark.parametrize("same_live", [True, False])
def test_a_second_start_during_the_first_never_reaches_the_comparison(cli_run, monkeypatch, tmp_path, same_live):
    """Codex C5, also with another live file named, whose lock is a different one."""
    run, reports, live = cli_run
    other = tmp_path / "other" / "edgar.duckdb"
    other.parent.mkdir()
    other.write_bytes(b"live")
    real, entered = lab.calibrate, []

    def calibrate(*a):
        entered.append(1)
        if len(entered) == 1:
            with pytest.raises(SystemExit, match="not run"):
                run("--live", str(live if same_live else other))
        return real(*a)
    monkeypatch.setattr(lab, "calibrate", calibrate)
    run()
    assert entered == [1]
    out = list(reports.iterdir())
    assert len(out) == 1 and "NOT FINISHED" not in out[0].read_text() and "FAIL" in out[0].read_text()


def test_a_run_that_breaks_off_counts_as_the_attempt(cli_run, monkeypatch):
    run, reports, _ = cli_run
    with monkeypatch.context() as m:
        m.setattr(lab, "calibrate", lambda *a: 1 / 0)
        with pytest.raises(ZeroDivisionError):
            run()
    left = list(reports.iterdir())
    assert len(left) == 1 and "NOT FINISHED" in left[0].read_text()
    with pytest.raises(SystemExit, match="one corrected rerun"):
        run()
    run("--rerun", "tests/test_m14_lab.py::test_x, review C9")
    assert len(list(reports.iterdir())) == 2


def test_a_damaged_reference_spends_nothing(cli_run, monkeypatch):
    run, reports, _ = cli_run
    monkeypatch.setattr(lab, "REFERENCE", lab.REFERENCE | {"bytes": 1})
    with pytest.raises(SystemExit, match="not run"):
        run()
    assert not reports.exists() or not list(reports.iterdir())


def test_a_start_that_loses_the_race_for_the_report_file_stops(cli_run, monkeypatch):
    """Two starts under different locks can both count no earlier report: creating the file decides."""
    from src import cli
    run, reports, _ = cli_run
    reports.mkdir()
    taken = reports / "m14-calibration-2027-01-01.md"
    taken.write_text("the other start")
    monkeypatch.setattr(cli, "_calibration_attempt", lambda *a: taken)
    monkeypatch.setattr(lab, "calibrate", lambda *a: pytest.fail("compared"))
    with pytest.raises(SystemExit, match="another start"):
        run()
    assert taken.read_text() == "the other start"
