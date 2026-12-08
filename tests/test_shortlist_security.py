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
    status, rows = sec_mod.cover_securities(instance(CHS), CIK)
    assert status == "ok"
    assert {(s, k) for s, _, k in rows} == {("CHSCP", "preferred"), ("CHSCO", "preferred")}


def test_att_cover_pairs_each_symbol_with_its_own_title():
    status, rows = sec_mod.cover_securities(instance(ATT), CIK)
    assert status == "ok"
    assert {(s, k) for s, _, k in rows} == {("T", "common"), ("T PRA", "preferred"), ("T 26D", "other")}


def test_a_single_class_cover_uses_the_undimensioned_context():
    status, rows = sec_mod.cover_securities(instance([(None, "Common Stock, $0.01 par value", "ACME")]), CIK)
    assert status == "ok" and rows == [("ACME", "Common Stock, $0.01 par value", "common")]


def test_a_context_with_only_a_title_or_only_a_symbol_is_incomplete_not_guessed():
    status, rows = sec_mod.cover_securities(instance(CHS + [("x:OrphanMember", None, "CHSCX")]), CIK)
    assert status == "incomplete" and {s for s, _, _ in rows} == {"CHSCP", "CHSCO"}


def test_no_cover_securities_is_not_found():
    assert sec_mod.cover_securities(instance([]), CIK) == ("not_found", [])


def test_a_dtd_is_refused():
    with pytest.raises(ValueError):
        sec_mod.cover_securities(b'<?xml version="1.0"?><!DOCTYPE x [<!ENTITY a "b">]><x/>', CIK)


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
        ("x:RightsMember", "Preferred Stock Purchase Rights", "RGS")]), CIK)
    assert status == "ok" and [(s, k) for s, _, k in rows] == [("RGS", "common")]


def test_one_symbol_with_conflicting_kinds_is_unknown():
    status, rows = sec_mod.cover_securities(instance([
        ("x:AMember", "Common Stock", "ABC"), ("x:BMember", "Series A Preferred Stock", "ABC")]), CIK)
    assert [(s, k) for s, _, k in rows] == [("ABC", "conflict")]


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


# --- Codex round 1 -----------------------------------------------------------------------------

def all_rows(rel):
    return [dict(zip(rel.columns, t)) for t in rel.fetchall()]


def test_c1_symbols_that_collide_after_normalizing_give_one_row(con):
    """AC-ME (common) and A-CME (preferred) both normalize to ACME: one row per issuer, unknown."""
    from src.db.queries import valuation
    from src.screen import Filters, screen
    from tests.test_m4_screen import AS_OF
    add_company(con, CIK, "ACME", cheap_company())
    add_buy(con, CIK, "f4")
    stored(con, [("AC-ME", "Common Stock", "common"), ("A-CME", "Series A Preferred Stock", "preferred")])
    assert sum(1 for r in all_rows(valuation(con, AS_OF)) if r["cik"] == CIK) == 1
    rows = [r for r in all_rows(screen(con, AS_OF, Filters())) if r["ticker"] == "ACME"]
    assert len(rows) == 1 and rows[0]["priced_security_kind"] == "conflict"


def test_c1_an_exact_symbol_wins_over_a_punctuation_alias(con):
    add_company(con, CIK, "ACME", cheap_company())
    stored(con, [("ACME", "Common Stock", "common"), ("AC-ME", "Series A Preferred Stock", "preferred")])
    assert val_row(con)["priced_security_kind"] == "common"


def test_c1_aliases_that_agree_are_kept(con):
    add_company(con, CIK, "BRK-B", cheap_company())
    stored(con, [("BRK.B", "Class B Common Stock", "common"), ("BRK/B", "Class B Common Stock", "common")])
    assert val_row(con)["priced_security_kind"] == "common"


def test_c2_a_new_cover_refreshes_the_backtest_snapshot(con, tmp_path):
    import pyarrow.parquet as pq
    from src.backtest import snapshots
    from tests.test_m4_screen import AS_OF
    add_company(con, CIK, "ACME", cheap_company())
    add_buy(con, CIK, "f4")
    read = lambda: pq.read_table(next((tmp_path / "as_first_reported").glob("metrics-*.parquet"))).column("priced_security_kind").to_pylist()
    assert snapshots(con, [AS_OF], "as_first_reported", tmp_path) == 1 and read() == [None]
    stored(con, [("ACME", "Preferred Stock", "preferred")])
    assert snapshots(con, [AS_OF], "as_first_reported", tmp_path) == 1 and read() == ["preferred"]


def test_c2_a_ticker_change_with_the_same_close_refreshes_the_snapshot(con, tmp_path):
    from src.backtest import snapshots
    from tests.test_m4_screen import AS_OF
    add_company(con, CIK, "ACME", cheap_company())
    stored(con, [("ACME", "Common Stock", "common"), ("ACMEP", "Preferred Stock", "preferred")])
    assert snapshots(con, [AS_OF], "as_first_reported", tmp_path) == 1
    con.execute("UPDATE prices SET ticker = 'ACMEP' WHERE cik = ?", [CIK])
    assert snapshots(con, [AS_OF], "as_first_reported", tmp_path) == 1


def test_c2_a_cover_filed_after_the_snapshot_date_does_not_refresh_it(con, tmp_path):
    from src.backtest import snapshots
    from tests.test_m4_screen import AS_OF
    add_company(con, CIK, "ACME", cheap_company())
    assert snapshots(con, [AS_OF], "as_first_reported", tmp_path) == 1
    stored(con, [("ACME", "Preferred Stock", "preferred")], filed=date(2024, 10, 1))
    assert snapshots(con, [AS_OF], "as_first_reported", tmp_path) == 0


def test_c2_a_later_failed_read_keeps_the_earlier_cover_and_a_later_empty_cover_is_unknown(con):
    """An error read is no answer: the earlier cover stands. A not_found read is the newest cover,
    and it lists no symbol: unknown, as documented for a symbol the cover does not list."""
    add_company(con, CIK, "ACME", cheap_company())
    stored(con, [("ACME", "Preferred Stock", "preferred")], filed=date(2024, 3, 1), accn="old")
    sec_mod.store(con, CIK, "err", date(2024, 8, 1), "error", [], error="HTTPError: 503")
    assert val_row(con)["priced_security_kind"] == "preferred"
    sec_mod.store(con, CIK, "none", date(2024, 8, 2), "not_found", [], error=None)
    assert val_row(con)["priced_security_kind"] is None


def test_c3_common_and_unrelated_notes_under_one_symbol_are_unknown():
    status, rows = sec_mod.cover_securities(instance([
        ("us-gaap:CommonStockMember", "Common Stock", "ACME"),
        ("x:NotesMember", "Senior Notes Due 2044", "ACME")]), CIK)
    assert [(s, k) for s, _, k in rows] == [("ACME", "conflict")]


def test_c3_common_and_warrants_under_one_symbol_are_unknown():
    status, rows = sec_mod.cover_securities(instance([
        ("us-gaap:CommonStockMember", "Common Stock", "ACME"),
        ("x:WarrantMember", "Warrants to purchase Common Stock", "ACME")]), CIK)
    assert [(s, k) for s, _, k in rows] == [("ACME", "conflict")]


def test_c4_facts_without_a_context_are_not_evidence():
    raw = instance([], extra=f'<dei:Security12bTitle>Preferred Stock</dei:Security12bTitle>'
                             f'<dei:TradingSymbol>ACME</dei:TradingSymbol>')
    assert sec_mod.cover_securities(raw, CIK) == ("incomplete", [])


def test_c4_facts_naming_a_missing_context_are_not_evidence():
    raw = instance([], extra=f'<dei:Security12bTitle contextRef="nope">Preferred Stock</dei:Security12bTitle>'
                             f'<dei:TradingSymbol contextRef="nope">ACME</dei:TradingSymbol>')
    assert sec_mod.cover_securities(raw, CIK) == ("incomplete", [])


def test_c4_a_context_of_another_entity_is_not_evidence():
    status, rows = sec_mod.cover_securities(instance(CHS, cik=99999), CIK)
    assert (status, rows) == ("incomplete", [])


def test_c4_conflicting_facts_in_one_context_are_not_paired():
    raw = instance([("x:AMember", "Common Stock", "ACME")],
                   extra='<dei:Security12bTitle contextRef="c0">Series A Preferred Stock</dei:Security12bTitle>')
    assert sec_mod.cover_securities(raw, CIK) == ("incomplete", [])


def test_c3_common_with_a_rights_plan_preferred_is_common():
    """Real re-read 2026-11-30: AVO (0001802974-26-000043) lists its rights plan as "Series A Junior
    Participating Preferred Stock" under the common's symbol. That is attached rights, not a class."""
    status, rows = sec_mod.cover_securities(instance([
        ("us-gaap:CommonStockMember", "Common Stock, par value $0.001 per share", "AVO"),
        ("x:RightsMember", "Series A Junior Participating Preferred Stock, par value $0.001 per share", "AVO")]), CIK)
    assert [(s, k) for s, _, k in rows] == [("AVO", "common")]


# --- Codex round 2, C5: a proven conflict about the priced security blocks ----------------------

def test_c5_conflicting_aliases_cannot_shortlist(con):
    add_company(con, CIK, "ACME", cheap_company())
    add_buy(con, CIK, "f4")
    stored(con, [("AC-ME", "Common Stock", "common"), ("A-CME", "Series A Preferred Stock", "preferred")])
    r = screen_rows(con)["ACME"]
    assert "priced_security_conflict" in r["issues"] and r["status"] == "quarantine"


def test_c5_common_and_notes_under_the_priced_symbol_cannot_shortlist(con):
    add_company(con, CIK, "ACME", cheap_company())
    add_buy(con, CIK, "f4")
    status, rows = sec_mod.cover_securities(instance([
        ("us-gaap:CommonStockMember", "Common Stock", "ACME"),
        ("x:NotesMember", "Senior Notes Due 2044", "ACME")]), CIK)
    stored(con, rows, status=status)
    r = screen_rows(con)["ACME"]
    assert "priced_security_conflict" in r["issues"] and r["status"] == "quarantine"


def test_c5_an_unclassified_title_alone_is_unknown_not_a_conflict(con):
    add_company(con, CIK, "ACME", cheap_company())
    add_buy(con, CIK, "f4")
    status, rows = sec_mod.cover_securities(instance([
        ("x:AMember", "Common Stock", "ACME"), ("x:BMember", "Something unusual", "ACME")]), CIK)
    assert [(s, k) for s, _, k in rows] == [("ACME", "unknown")]
    stored(con, rows, status=status)
    r = screen_rows(con)["ACME"]
    assert r["issues"] == [] and r["status"] == "shortlist"


def test_c5_controls_no_cover_rights_and_agreeing_aliases_still_shortlist(con):
    add_company(con, CIK, "ACME", cheap_company())
    add_buy(con, CIK, "f4")
    assert screen_rows(con)["ACME"]["status"] == "shortlist"                       # no cover
    status, rows = sec_mod.cover_securities(instance([
        ("us-gaap:CommonStockMember", "Common Stock", "ACME"),
        ("x:RightsMember", "Preferred Stock Purchase Rights", "ACME")]), CIK)
    stored(con, rows, status=status, accn="rights")
    assert screen_rows(con)["ACME"]["status"] == "shortlist"
    stored(con, [("AC-ME", "Common Stock", "common"), ("A-CME", "Class A Common Stock", "common")],
           filed=date(2024, 8, 2), accn="agree")
    assert screen_rows(con)["ACME"]["status"] == "shortlist"


def test_c5_a_definitive_failure_elsewhere_stays_a_fail(con):
    add_company(con, CIK, "ACME", cheap_company())                                  # no buy
    stored(con, [("AC-ME", "Common Stock", "common"), ("A-CME", "Series A Preferred Stock", "preferred")])
    r = screen_rows(con)["ACME"]
    assert r["status"] == "fail" and r["failed_filters"] == ["insider"]


# --- Codex round 3, C6: the drawdown gate does not trust a quote of the wrong security ----------

def drawdown_row(con, cover):
    from src.screen import Filters
    add_company(con, CIK, "ACME", cheap_company())
    add_buy(con, CIK, "f4")
    if cover:
        stored(con, cover)
    return screen_rows(con, filters=Filters(min_drawdown=0.7))["ACME"]        # drawdown is 0.60


def test_c6_a_conflicting_quote_makes_a_drawdown_failure_suspect(con):
    r = drawdown_row(con, [("AC-ME", "Common Stock", "common"), ("A-CME", "Series A Preferred Stock", "preferred")])
    assert r["status"] == "quarantine" and r["suspect_failed_filters"] == ["drawdown"]


def test_c6_a_preferred_quote_makes_a_drawdown_failure_suspect(con):
    r = drawdown_row(con, [("ACME", "Preferred Stock", "preferred")])
    assert r["status"] == "quarantine" and r["suspect_failed_filters"] == ["drawdown"]


def test_c6_a_trusted_common_quote_fails_drawdown(con):
    r = drawdown_row(con, [("ACME", "Common Stock", "common")])
    assert r["status"] == "fail" and r["failed_filters"] == ["drawdown"] and r["suspect_failed_filters"] == []


def test_c6_a_verified_insider_failure_on_a_conflicting_quote_stays_a_fail(con):
    add_company(con, CIK, "ACME", cheap_company())                                  # no buy
    stored(con, [("AC-ME", "Common Stock", "common"), ("A-CME", "Series A Preferred Stock", "preferred")])
    r = screen_rows(con)["ACME"]
    assert r["status"] == "fail" and r["failed_filters"] == ["insider"]
