"""Shortlist fix 6b: security identity (shortlist review 2026-11-28, Codex S8, Claude S7).

The cover page of a 10-K or 10-Q lists each registered security as dei:Security12bTitle with
dei:TradingSymbol in the same context (one context per class on StatementClassOfStockAxis, or the
undimensioned context for a single class). The instance shapes below follow CHS's 10-K
0000823277-26-000039 (all five symbols preferred; the cooperative has no common stock) and AT&T's
10-Q 0000732717-26-000372 (common T, depositary preferred, global notes), both read 2026-11-30.
"""
from datetime import date

import pytest

from src.ingestion import securities as sec_mod
from tests.test_failure_modes import CIK
from tests.test_m4_screen import add_buy, add_company, cheap_company, con, screen_rows, val_row  # noqa: F401

DEI = "http://xbrl.sec.gov/dei/2024"


def instance(pairs, cik=CIK, extra=""):
    """pairs: (member or None, title or None, symbol or None)."""
    ctx, facts = [], []
    for i, (member, title, symbol) in enumerate(pairs):
        seg = (f'<xbrli:segment><xbrldi:explicitMember dimension="us-gaap:StatementClassOfStockAxis">{member}'
               f'</xbrldi:explicitMember></xbrli:segment>') if member else ""
        ctx.append(f'<xbrli:context id="c{i}"><xbrli:entity><xbrli:identifier scheme="http://www.sec.gov/CIK">'
                   f'{cik:010d}</xbrli:identifier>{seg}</xbrli:entity><xbrli:period>'
                   f'<xbrli:startDate>2025-09-01</xbrli:startDate><xbrli:endDate>2026-08-31</xbrli:endDate>'
                   f'</xbrli:period></xbrli:context>')
        if title is not None:
            facts.append(f'<dei:Security12bTitle contextRef="c{i}">{title}</dei:Security12bTitle>')
        if symbol is not None:
            facts.append(f'<dei:TradingSymbol contextRef="c{i}">{symbol}</dei:TradingSymbol>')
    return (f'<?xml version="1.0"?><xbrli:xbrl xmlns:xbrli="http://www.xbrl.org/2003/instance" '
            f'xmlns:xbrldi="http://xbrl.org/2006/xbrldi" xmlns:dei="{DEI}">'
            + "".join(ctx) + "".join(facts) + extra + "</xbrli:xbrl>").encode()


CHS = [("chscp:A8PreferredStockMember", "8% Cumulative Redeemable Preferred Stock", "CHSCP"),
       ("chscp:ClassBSeries1PreferredStockMember", "Class B Cumulative Redeemable Preferred Stock, Series 1", "CHSCO")]
ATT = [("us-gaap:CommonStockMember", "Common Shares (Par Value $1.00 Per Share)", "T"),
       ("us-gaap:SeriesAPreferredStockMember", "Depositary Shares, each representing a 1/1000th interest in a"
        "share of 5.000% Perpetual Preferred Stock, Series A", "T PRA"),
       ("t:Notes2026Member", "AT&amp;T Inc. 1.800% Global Notes due September 5, 2026", "T 26D")]


@pytest.mark.parametrize("title, kind", [
    ("8% Cumulative Redeemable Preferred Stock", "preferred"),
    ("Depositary Shares, each representing a 1/1000th interest in a share of 5.000% Perpetual Preferred Stock", "preferred"),
    ("Common Shares (Par Value $1.00 Per Share)", "common"),
    ("Class A Common Stock, $0.0001 par value", "common"),
    ("Ordinary shares, nominal value $0.01", "common"),
    ("Common Shares of Beneficial Interest", "common"),
    ("AT&T Inc. 1.800% Global Notes due September 5, 2026", "other"),
    ("Warrants, each exercisable for one share", "other"),
    ("Units, each consisting of one share and one right", "other"),
    ("Something unusual", "unknown"),
])
def test_titles_are_classified(title, kind):
    assert sec_mod.kind_of(title) == kind


def test_chs_cover_lists_only_preferred():
    status, rows = sec_mod.cover_securities(instance(CHS))
    assert status == "ok"
    assert {(s, k) for s, _, k in rows} == {("CHSCP", "preferred"), ("CHSCO", "preferred")}


def test_att_cover_pairs_each_symbol_with_its_own_title():
    status, rows = sec_mod.cover_securities(instance(ATT))
    assert status == "ok"
    assert {(s, k) for s, _, k in rows} == {("T", "common"), ("T PRA", "preferred"), ("T 26D", "other")}


def test_a_single_class_cover_uses_the_undimensioned_context():
    status, rows = sec_mod.cover_securities(instance([(None, "Common Stock, $0.01 par value", "ACME")]))
    assert status == "ok" and rows == [("ACME", "Common Stock, $0.01 par value", "common")]


def test_a_context_with_only_a_title_or_only_a_symbol_is_incomplete_not_guessed():
    status, rows = sec_mod.cover_securities(instance(CHS + [("x:OrphanMember", None, "CHSCX")]))
    assert status == "incomplete" and {s for s, _, _ in rows} == {"CHSCP", "CHSCO"}


def test_no_cover_securities_is_not_found():
    assert sec_mod.cover_securities(instance([])) == ("not_found", [])


def test_a_dtd_is_refused():
    with pytest.raises(ValueError):
        sec_mod.cover_securities(b'<?xml version="1.0"?><!DOCTYPE x [<!ENTITY a "b">]><x/>')


# --- screen -----------------------------------------------------------------------------

def stored(con, rows, status="ok", filed=date(2024, 8, 1), accn="cov1", cik=CIK):
    sec_mod.store(con, cik, accn, filed, status, rows, error=None)


def test_a_priced_preferred_security_is_an_issue(con):
    add_company(con, CIK, "CHSCP", cheap_company())
    add_buy(con, CIK, "f4")
    stored(con, [("CHSCP", "8% Cumulative Redeemable Preferred Stock", "preferred"),
                 ("CHSCO", "Class B Cumulative Redeemable Preferred Stock, Series 1", "preferred")])
    r = val_row(con)
    assert r["priced_security_kind"] == "preferred" and "priced_security_not_common" in r["issues"]
    assert screen_rows(con)["CHSCP"]["status"] == "quarantine"


def test_a_priced_common_security_beside_preferred_and_notes_is_fine(con):
    add_company(con, CIK, "T", cheap_company())
    add_buy(con, CIK, "f4")
    stored(con, [("T", "Common Shares", "common"), ("T PRA", "Depositary Shares ... Preferred Stock", "preferred"),
                 ("T 26D", "Global Notes due 2026", "other")])
    r = val_row(con)
    assert r["priced_security_kind"] == "common" and "priced_security_not_common" not in r["issues"]
    assert screen_rows(con)["T"]["status"] == "shortlist"


def test_no_cover_read_or_an_unlisted_symbol_is_unknown_and_changes_nothing(con):
    add_company(con, CIK, "ACME", cheap_company())
    add_buy(con, CIK, "f4")
    assert val_row(con)["priced_security_kind"] is None
    stored(con, [("ACMEP", "Preferred Stock", "preferred")])
    r = val_row(con)
    assert r["priced_security_kind"] is None and "priced_security_not_common" not in r["issues"]
    assert screen_rows(con)["ACME"]["status"] == "shortlist"


def test_a_cover_read_filed_after_as_of_is_not_used(con):
    add_company(con, CIK, "CHSCP", cheap_company())
    stored(con, [("CHSCP", "8% Cumulative Redeemable Preferred Stock", "preferred")], filed=date(2024, 10, 1))
    assert val_row(con)["priced_security_kind"] is None


def test_the_newest_cover_read_by_as_of_decides(con):
    add_company(con, CIK, "ACME", cheap_company())
    stored(con, [("ACME", "Preferred Stock", "preferred")], filed=date(2024, 3, 1), accn="old")
    stored(con, [("ACME", "Common Stock", "common")], filed=date(2024, 8, 1), accn="new")
    assert val_row(con)["priced_security_kind"] == "common"


def test_symbols_match_without_punctuation_and_case(con):
    add_company(con, CIK, "BRK-B", cheap_company())
    stored(con, [("BRK.B", "Class B Common Stock", "common")])
    assert val_row(con)["priced_security_kind"] == "common"


def test_a_read_with_no_cover_rows_is_stored(con):
    """not_found and error reads have no pairs; storing them must not fail (real run, 2026-11-30)."""
    stored(con, [], status="not_found", accn="none")
    sec_mod.store(con, CIK, "bad", date(2024, 8, 2), "error", [], error="HTTPError: 404")
    assert con.execute("SELECT accn, status FROM security_reads ORDER BY accn").fetchall() == [("bad", "error"), ("none", "not_found")]


def test_one_symbol_with_common_and_attached_rights_is_common():
    """Real run 2026-11-30: RGS (0000716643-26-000041) lists one symbol under two titles in one
    filing; rights that trade with the common do not make the symbol non-common."""
    status, rows = sec_mod.cover_securities(instance([
        ("us-gaap:CommonStockMember", "Common Stock, $0.05 par value", "RGS"),
        ("x:RightsMember", "Preferred Stock Purchase Rights", "RGS")]))
    assert status == "ok" and [(s, k) for s, _, k in rows] == [("RGS", "common")]


def test_one_symbol_with_conflicting_kinds_is_unknown():
    status, rows = sec_mod.cover_securities(instance([
        ("x:AMember", "Common Stock", "ABC"), ("x:BMember", "Series A Preferred Stock", "ABC")]))
    assert [(s, k) for s, _, k in rows] == [("ABC", "unknown")]


# --- titles from the real full read, 2026-11-30 -------------------------------------------------

@pytest.mark.parametrize("title, kind", [
    ("Common Units", "common"),
    ("Common units representing limited partner interests", "common"),
    ("Depositary Units of Icahn Enterprises L.P. Representing Limited Partner Interests", "common"),
    ("Class A ordinary shares, $0.0001 par value, included as part of the units", "common"),
    ("Ordinary Shares included as part of the Units", "common"),
    ("American Depositary Shares (ADS(s)), each ADSrepresenting the right to receive twenty (20) Ordinary Shares", "common"),
    ("Registered Shares, $0.01 par value per share", "common"),
    ("Shares, $0.10 par value", "common"),
    ("Class A Shares", "common"),
    ("Class A shares representing limited partner interests", "common"),
    ("Class A shares representing limited liability company interests", "common"),
    ("Class A Subordinate Voting Shares", "common"),
    ("Shares representing beneficial interests in Compass Diversified Holdings", "common"),
    ("Warrants to purchase Common Stock", "other"),
    ("Mortgage Bonds, 4.875% Series due September 2066", "other"),
    ("Units, each consisting of one Class A ordinary share and one right", "other"),
    ("Series A Junior Participating Preferred Stock, par value $0.001 per share", "other"),
    ("First preferred stock, cumulative, par value $25 per share, 6% nonredeemable", "preferred"),
    ("0.00001", "unknown"),
    ("7.299% Corporate Units", "other"),
    ("6.75% Tangible Equity Units", "other"),
    ("Corporate Units of PPL Corporation", "other"),
])
def test_real_titles_are_classified(title, kind):
    assert sec_mod.kind_of(title) == kind


def test_a_read_under_an_older_parser_is_read_again(con):
    stored(con, [("ACME", "Common Units", "other")])
    con.execute("UPDATE security_reads SET parser = ?", [sec_mod.PARSER - 1])
    assert not sec_mod.is_final(con, CIK, "cov1")
