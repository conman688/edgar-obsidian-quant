"""M13 step 5's sixth signal, `low_insider_stake` (reports/m13-stake-plan-2026-12-06.md).

An exclusion on `default`, like every step-5 signal: positive when the largest officer or director
stake (`top_insider_stake`, #103) is known and below 10% with no note; negative from 10% to 100%;
unknown otherwise, or when Form 4 is not complete for the stake's 730-day window.

The fixture company (tests.test_m4_screen) has 1,000,000 shares, so 10,000 shares are 1%. Its
shortlist needs an insider buy: `add_buy` files one for BUYER (owner CIK * 10, Chief Executive
Officer), holding 50,000 shares (5%) after it. AS_OF is 2024-09-03, so the stake's window starts
2022-09-02 (as_of - 731 days), in 2022q3.
"""
from datetime import date

import pytest

from src import m13
from tests.test_failure_modes import CIK
from tests.test_insider_stake import COMMON, hold
from tests.test_m4_screen import AS_OF, DEI, add_buy, add_company, cheap_company, con, inst, screen_rows  # noqa: F401
from tests.test_m13_runner import ranked

FOUNDER = 501


def cover_form4_from(con, first: str):
    """Form 4 data sets read for every quarter from `first` through 2024q4."""
    con.execute("DELETE FROM form4_quarters")
    for y in range(2020, 2025):
        for q in (1, 2, 3, 4):
            if f"{y}q{q}" >= first:
                con.execute("INSERT INTO form4_quarters VALUES (?, 'dataset', TIMESTAMP '2099-01-01')", [f"{y}q{q}"])


def acme(con, tags=None):
    add_company(con, CIK, "ACME", tags or cheap_company())
    add_buy(con, CIK, "b1")
    cover_form4_from(con, "2022q3")


def label(con):
    return m13.labels(con, ranked(con), AS_OF)[CIK]["low_insider_stake"]


def test_it_is_the_sixth_signal_of_the_family():
    assert m13.SIGNALS[-1] == "low_insider_stake" and len(m13.SIGNALS) == 6


def test_hired_ceo_a_small_stake_is_positive(con):
    """The buyer's 50,000 shares (5%) are the largest holding."""
    acme(con)
    assert label(con) is True


def test_founder_direct_and_trust_shares_are_negative(con):
    acme(con)
    hold(con, "f1", FOUNDER, date(2024, 5, 12), [(140_000, "D", "", COMMON, date(2024, 5, 10)),
                                                  (20_000, "I", "By Trust", COMMON, None)])
    assert label(con) is False


@pytest.mark.parametrize("shares, positive", [(99_999, True), (100_000, False)])
def test_exactly_ten_percent_is_negative(con, shares, positive):
    acme(con)
    hold(con, "f1", FOUNDER, date(2024, 5, 12), [(shares, "D", "", COMMON, date(2024, 5, 10))])
    assert label(con) is positive


def test_a_holding_in_a_share_class_is_unknown(con):
    acme(con)
    hold(con, "f1", FOUNDER, date(2024, 5, 12), [(300_000, "D", "", "Class B Common Stock", date(2024, 5, 10))])
    assert label(con) is None


@pytest.mark.parametrize("stake, note, known, expected", [
    (0.05, None, True, True), (0.10, None, True, False), (1.0, None, True, False),
    (0.05, "share_class", True, None), (0.05, "untrusted_shares", True, None), (1.2, "above_100pct", True, None),
    (None, None, True, None), (0.05, None, False, None)])
def test_the_label_rule(stake, note, known, expected):
    """An untrusted share count also quarantines the company, so it never reaches a pick; the rule
    is checked here directly."""
    assert m13.low_stake_label(stake, note, known) is expected


def test_more_shares_than_outstanding_is_unknown(con):
    acme(con)
    hold(con, "f1", FOUNDER, date(2024, 5, 12), [(1_200_000, "D", "", COMMON, date(2024, 5, 10))])
    assert screen_rows(con)["ACME"]["top_insider_stake_note"] == "above_100pct"
    assert label(con) is None


def test_no_officer_or_director_holding_is_unknown(con):
    """The buyer's filing states no holding after the buy: no holder, so no stake."""
    acme(con)
    con.execute("UPDATE form4_transactions SET shares_owned_following = NULL")
    assert screen_rows(con)["ACME"]["top_insider_name"] is None
    assert label(con) is None


def test_an_old_holder_only_is_unknown(con):
    """The founder's only filing is older than 730 days: not a holder."""
    acme(con)
    con.execute("UPDATE form4_transactions SET shares_owned_following = NULL")
    hold(con, "f0", FOUNDER, date(2022, 3, 1), [(300_000, "D", "", COMMON, date(2022, 2, 28))])
    assert screen_rows(con)["ACME"]["top_insider_stake"] is None
    assert label(con) is None


@pytest.mark.parametrize("first, known", [("2022q3", True), ("2022q4", False)])
def test_form4_must_be_complete_for_the_stakes_window(con, first, known):
    """The window starts 2022-09-02 (2022q3): data sets from 2022q4 leave the label unknown."""
    acme(con)
    cover_form4_from(con, first)
    assert label(con) is (True if known else None)


def test_an_indexed_filing_not_loaded_in_the_window_is_unknown(con):
    """A priced company's Form 4, indexed 2023-11-04 and never loaded: the window is not complete."""
    acme(con)
    con.execute("INSERT INTO form4_index BY NAME SELECT '2023q4' AS quarter, 'gap-1' AS accn, ? AS filer_cik, DATE '2023-11-04' AS filed, "
                "'4' AS form_type, 'edgar/data/x.txt' AS path", [CIK])
    assert label(con) is None


def test_coverage_is_known_from_the_windows_first_quarter(con):
    cover_form4_from(con, "2022q3")
    later = date(2024, 10, 31)          # window from 2022-10-31, in 2022q4
    assert m13.source_coverage(con, [AS_OF])["low_insider_stake"]["all"] is True
    cover_form4_from(con, "2022q4")
    c = m13.source_coverage(con, [AS_OF, later])["low_insider_stake"]
    assert c["all"] is False and c["first"] == "2024-10-31"


@pytest.mark.parametrize("extra, stake", [(None, 0.05), (160_000, 0.16)])
def test_the_label_reads_the_stake_the_screen_shows(con, extra, stake):
    acme(con)
    if extra:
        hold(con, "f1", FOUNDER, date(2024, 5, 12), [(extra, "D", "", COMMON, date(2024, 5, 10))])
    assert screen_rows(con)["ACME"]["top_insider_stake"] == pytest.approx(stake)
    assert label(con) is (stake < m13.LOW_STAKE)
