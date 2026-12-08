"""Largest officer or director stake (informational): `insider_stake_sql` and its screen columns.

The fixture company (tests.test_m4_screen) has 1,000,000 shares outstanding at $12, so 10,000
shares are 1%. Live data showed why a stake reads only the owner's newest filing day: a "last row
per account" over all history kept trusts dissolved years ago (G-III: 82% instead of 12%) and split
one account in two when the title's spacing changed (AMZN: 17% instead of 8%).
"""
from datetime import date

import pytest

from src.db.schema import connect
from src.obsidian.sync import sync_vault
from src.obsidian.writer import split_note
from tests.test_failure_modes import CIK
from tests.test_m4_screen import (AS_OF, DEI, GAAP, add_buy, add_company, add_tied, assert_screen_unchanged,
                                  cheap_company, inst, screen_list, screen_rows)

CEO, DIRECTOR, FUND = 501, 502, 503


@pytest.fixture
def con():
    c = connect(":memory:")
    add_company(c, CIK, "ACME", cheap_company())
    return c


def hold(con, accn, owner, filed, rows, name=None, officer=True, director=False, ten_pct=False,
         title="Chief Executive Officer", form_type="4", period=None):
    """One Form 4: rows are (shares_owned_following, 'D' or 'I', nature, security title, txn_date)."""
    for i, (after, form, nature, sec, txn) in enumerate(rows):
        con.execute("""
            INSERT INTO form4_transactions BY NAME SELECT
                ? AS accn, ? AS line_no, FALSE AS is_derivative, txn IS NULL AS is_holding,
                ? AS issuer_cik, ? AS owner_cik, ? AS owner_name, ? AS is_director, ? AS is_officer,
                ? AS is_ten_pct, ? AS officer_title, ? AS filed, txn AS txn_date, ? AS security_title,
                CASE WHEN txn IS NOT NULL THEN 'A' END AS txn_code, ? AS shares_owned_following,
                ? AS ownership_form, ? AS nature_of_ownership, ? AS form_type, ? AS period_of_report
            FROM (SELECT ?::DATE AS txn)""",
            [accn, i, CIK, owner, name or f"OWNER {owner}", director, officer, ten_pct,
             title if officer else None, filed, sec, after, form, nature, form_type, period or filed, txn])


def row(con, as_of=AS_OF):
    return screen_rows(con, as_of)["ACME"]


COMMON = "Common Stock"


def test_the_stake_is_the_top_officers_direct_and_indirect_shares_over_outstanding(con):
    hold(con, "a1", CEO, date(2024, 6, 3), [(120_000, "D", "", COMMON, date(2024, 6, 1)),
                                             (30_000, "I", "By Family Trust", COMMON, None)], name="SMITH JOHN")
    r = row(con)
    assert r["top_insider_stake"] == pytest.approx(0.15)
    assert (r["top_insider_name"], r["top_insider_title"], r["top_insider_filed"], r["top_insider_stake_note"]) == (
        "SMITH JOHN", "Chief Executive Officer", date(2024, 6, 3), None)


def test_accounts_missing_from_the_newest_filing_are_gone(con):
    """A trust closed years ago never files a final zero row; only the newest filing day counts."""
    hold(con, "a1", CEO, date(2024, 1, 10), [(100_000, "D", "", COMMON, date(2024, 1, 8)),
                                              (500_000, "I", "2016 GRAT", COMMON, None)])
    hold(con, "a2", CEO, date(2024, 6, 3), [(150_000, "D", "", COMMON, date(2024, 6, 1))])
    assert row(con)["top_insider_stake"] == pytest.approx(0.15)


def test_a_change_in_the_titles_spacing_never_counts_one_account_twice(con):
    hold(con, "a1", CEO, date(2024, 1, 10), [(900_000, "D", "", "Common Stock, par value $.01 per share",
                                              date(2024, 1, 8))])
    hold(con, "a2", CEO, date(2024, 6, 3), [(100_000, "D", "", "Common Stock, par value $.01  per share",
                                             date(2024, 6, 1))])
    assert row(con)["top_insider_stake"] == pytest.approx(0.10)


def test_two_filings_on_the_newest_day_both_count_and_the_later_trade_wins(con):
    hold(con, "a1", CEO, date(2024, 6, 3), [(100_000, "D", "", COMMON, date(2024, 5, 30)),
                                             (40_000, "I", "By LLC", COMMON, None)])
    hold(con, "a2", CEO, date(2024, 6, 3), [(110_000, "D", "", COMMON, date(2024, 5, 31))])
    assert row(con)["top_insider_stake"] == pytest.approx(0.15)


def test_a_filing_after_as_of_is_never_read(con):
    hold(con, "a1", CEO, date(2024, 6, 3), [(150_000, "D", "", COMMON, date(2024, 6, 1))])
    hold(con, "a2", CEO, date(2024, 9, 4), [(900_000, "D", "", COMMON, date(2024, 9, 4))])
    assert row(con)["top_insider_stake"] == pytest.approx(0.15)


def test_an_amendment_replaces_its_filing_only_from_the_day_it_is_filed(con):
    hold(con, "a1", CEO, date(2024, 6, 3), [(100_000, "D", "", COMMON, date(2024, 6, 1))])
    hold(con, "a1a", CEO, date(2024, 8, 20), [(80_000, "D", "", COMMON, date(2024, 6, 1))],
         form_type="4/A", period=date(2024, 6, 3))
    assert row(con, date(2024, 8, 19))["top_insider_stake"] == pytest.approx(0.10)
    assert row(con)["top_insider_stake"] == pytest.approx(0.08)


def test_a_late_amendment_of_an_old_period_never_replaces_a_newer_filing(con):
    """A 4/A filed in August for a January trade reports January's holding, not today's."""
    hold(con, "a1", CEO, date(2024, 1, 10), [(300_000, "D", "", COMMON, date(2024, 1, 8))], period=date(2024, 1, 8))
    hold(con, "a2", CEO, date(2024, 6, 3), [(150_000, "D", "", COMMON, date(2024, 6, 1))], period=date(2024, 6, 1))
    hold(con, "a1a", CEO, date(2024, 8, 20), [(310_000, "D", "", COMMON, date(2024, 1, 8))],
         form_type="4/A", period=date(2024, 1, 8))
    r = row(con)
    assert r["top_insider_stake"] == pytest.approx(0.15) and r["top_insider_filed"] == date(2024, 6, 3)


@pytest.mark.parametrize("title, counted", [
    ("Restricted Stock Units", False), ("RSUs", False), ("Performance Share Units", False),
    ("Series A Preferred Stock", False), ("Stock Options", False), ("Warrants", False),
    ("Restricted Stock", True), ("Series C Liberty Formula One Common Stock", True), ("Ordinary Shares", True)])
def test_only_shares_count_never_units_preferred_or_options_in_table_one(con, title, counted):
    """Review C1: filers put RSUs, preferred and options in the non-derivative table (live: 1,677
    unit rows at 88 issuers in two years). They are not shares outstanding."""
    hold(con, "a1", CEO, date(2024, 6, 3), [(100_000, "D", "", COMMON, date(2024, 6, 1)),
                                             (500_000, "D", "", title, date(2024, 6, 1))])
    assert row(con)["top_insider_stake"] == pytest.approx(0.60 if counted else 0.10)


def test_a_ten_percent_owner_who_is_not_an_officer_or_director_is_left_out(con):
    hold(con, "f1", FUND, date(2024, 6, 3), [(400_000, "D", "", COMMON, date(2024, 6, 1))],
         officer=False, ten_pct=True, name="BIG FUND LP")
    hold(con, "a1", CEO, date(2024, 6, 3), [(50_000, "D", "", COMMON, date(2024, 6, 1))], name="SMITH JOHN")
    r = row(con)
    assert r["top_insider_name"] == "SMITH JOHN" and r["top_insider_stake"] == pytest.approx(0.05)


def test_a_director_is_titled_director_and_the_larger_holder_wins(con):
    hold(con, "a1", CEO, date(2024, 6, 3), [(50_000, "D", "", COMMON, date(2024, 6, 1))])
    hold(con, "d1", DIRECTOR, date(2024, 6, 3), [(70_000, "D", "", COMMON, date(2024, 6, 1))],
         officer=False, director=True, name="ROE RICHARD")
    r = row(con)
    assert (r["top_insider_name"], r["top_insider_title"]) == ("ROE RICHARD", "Director")
    assert r["top_insider_stake"] == pytest.approx(0.07)


def test_a_holder_with_no_filing_in_two_years_is_presumed_gone(con):
    hold(con, "a1", CEO, date(2022, 8, 1), [(300_000, "D", "", COMMON, date(2022, 7, 29))])
    r = row(con)
    assert r["top_insider_stake"] is None and r["top_insider_name"] is None and r["top_insider_stake_note"] is None


def test_a_holding_from_before_a_split_is_put_on_the_price_dates_basis(con):
    con.execute("INSERT INTO splits VALUES (?, DATE '2024-05-01', 2.0, 't')", [CIK])
    hold(con, "a1", CEO, date(2024, 3, 4), [(100_000, "D", "", COMMON, date(2024, 3, 1))])
    assert row(con)["top_insider_stake"] == pytest.approx(0.20)


def test_no_form_4_holding_is_unknown_never_zero(con):
    r = row(con)
    assert r["top_insider_stake"] is None and r["top_insider_stake_note"] is None


def test_a_stake_is_not_a_share_of_an_untrusted_count():
    c = connect(":memory:")
    tags = cheap_company()
    tags[(DEI, "EntityCommonStockSharesOutstanding", "shares")] = [inst("2023-12-01", 1_000_000)]
    add_company(c, CIK, "ACME", tags)
    hold(c, "a1", CEO, date(2024, 6, 3), [(150_000, "D", "", COMMON, date(2024, 6, 1))], name="SMITH JOHN")
    r = row(c)
    assert "stale_shares" in r["issues"]
    assert (r["top_insider_stake"], r["top_insider_stake_note"], r["top_insider_name"]) == (
        None, "untrusted_shares", "SMITH JOHN")


@pytest.mark.parametrize("shares_tag, shares, issue", [
    ((GAAP, "CommonStockSharesOutstanding"), 1_000_000, "one_class_shares"),   # a balance-sheet count of one class
    ((DEI, "EntityCommonStockSharesOutstanding"), 500, "implausible_shares"),   # FOXA: a 2019 count of 1 share
])
def test_a_stake_is_not_a_share_of_a_count_the_screen_doubts(shares_tag, shares, issue):   # ROADMAP item 12
    c = connect(":memory:")
    tags = cheap_company(shares_tag=shares_tag)
    tags[(*shares_tag, "shares")] = [inst("2024-07-25", shares)]
    add_company(c, CIK, "ACME", tags)
    hold(c, "a1", CEO, date(2024, 6, 3), [(150, "D", "", COMMON, date(2024, 6, 1))], name="SMITH JOHN")
    r = row(c)
    assert issue in r["issues"]
    assert (r["top_insider_stake"], r["top_insider_stake_note"]) == (None, "untrusted_shares")


@pytest.mark.parametrize("title, note", [("Class A Common Stock", "share_class"), ("CL B", "share_class"),
                                         ("Common Stock", None)])
def test_a_holding_in_a_share_class_is_not_a_share_of_all_classes(con, title, note):
    hold(con, "a1", CEO, date(2024, 6, 3), [(150_000, "D", "", title, date(2024, 6, 1))])
    r = row(con)
    assert r["top_insider_stake_note"] == note
    assert (r["top_insider_stake"] is None) == (note is not None)


def test_more_shares_than_outstanding_are_shown_and_flagged(con):
    hold(con, "a1", CEO, date(2024, 6, 3), [(1_200_000, "D", "", COMMON, date(2024, 6, 1))])
    r = row(con)
    assert r["top_insider_stake"] == pytest.approx(1.2) and r["top_insider_stake_note"] == "above_100pct"


def test_holdings_never_change_status_rank_or_order():
    """ACME between two tied companies (tests.test_m4_screen); a second holder must not
    duplicate ACME's row."""
    def build(with_holdings):
        c = connect(":memory:")
        add_company(c, CIK, "ACME", cheap_company())
        add_buy(c, CIK, "b1")
        add_tied(c)
        if with_holdings:
            hold(c, "a1", CEO, date(2024, 6, 3), [(400_000, "D", "", COMMON, date(2024, 6, 1))])
            hold(c, "d1", DIRECTOR, date(2024, 6, 3), [(80_000, "D", "", COMMON, date(2024, 6, 1))],
                 officer=False, director=True)
        return screen_list(c, lambda r: (r["status"], r["failed_filters"], r["issues"], r["flags"], r["signals"]))
    assert_screen_unchanged(build)


def test_company_note_shows_the_stake_and_a_resync_writes_nothing(con, tmp_path):
    add_buy(con, CIK, "b1")
    hold(con, "a1", CEO, date(2024, 6, 3), [(150_000, "D", "", COMMON, date(2024, 6, 1))], name="SMITH JOHN")
    vault = tmp_path / "vault"
    sync_vault(con, vault, AS_OF)
    note = (vault / "Companies" / "ACME.md").read_text()
    meta = dict(split_note(note)[0])
    assert meta["top_insider_stake"] == pytest.approx(0.15) and meta["top_insider_stake_note"] is None
    assert ("Largest officer or director stake (Form 4, newest filing 2024-06-03): SMITH JOHN, "
            "Chief Executive Officer, 15.0% of shares.") in note
    assert sum(sync_vault(con, vault, AS_OF).written.values()) == 0


def test_company_note_says_why_there_is_no_stake(con, tmp_path):
    add_buy(con, CIK, "b1")
    hold(con, "a1", CEO, date(2024, 6, 3), [(150_000, "D", "", "Class B Common Stock", date(2024, 6, 1))],
         name="SMITH JOHN")
    sync_vault(con, tmp_path / "vault", AS_OF)
    note = (tmp_path / "vault" / "Companies" / "ACME.md").read_text()
    assert ("Largest officer or director stake (Form 4, newest filing 2024-06-03): SMITH JOHN, "
            "Chief Executive Officer, no share of shares (the holding is one share class).") in note
