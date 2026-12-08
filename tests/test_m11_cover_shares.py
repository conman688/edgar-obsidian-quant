"""M11 Phase 2b (P2-1): cover shares per class, from the latest 10-K or 10-Q instance.

Market cap comes only from the two proved cases in the ROADMAP (C2): one counted class and one
tagged symbol that is the priced ticker; or every counted class with its own symbol and a close
on the same price date. Anything else gives the blocking issue `multi_class_unverified`, with the
counts shown. The fetch runs in `fetch-text`, only for quarantined `no_cover_count` names, through
the `quarantine_checks` ledger (C5/C6).
"""
from collections import Counter
from datetime import date
from pathlib import Path

import pytest

from src.ingestion import cover_shares as cs
from src.screen import screen
from tests.test_failure_modes import CIK
from tests.test_m4_screen import AS_OF, DEI, GAAP, add_buy, inst, add_company, cheap_company, con, flow, screen_rows  # noqa: F401

FIX = Path(__file__).parent / "fixtures" / "m11"
COVER = (DEI, "EntityCommonStockSharesOutstanding", "shares")
A, B = "us-gaap:CommonClassAMember", "us-gaap:CommonClassBMember"


def instance(cik: int, counts: list[tuple[str | None, float, str]], symbols: list[tuple[str | None, str]],
             extra_dims: bool = False) -> bytes:
    """A minimal XBRL instance: counts are (member, shares, date); symbols are (member, symbol).
    A member of None is a context with no dimension."""
    ctx, facts = [], []

    def context(i, member, when, other=False):           # when None: a duration, no instant
        seg = ""
        if member or other:
            mems = ([f'<xbrldi:explicitMember dimension="us-gaap:StatementClassOfStockAxis">{member}</xbrldi:explicitMember>']
                    if member else [])
            if other:
                mems.append('<xbrldi:explicitMember dimension="us-gaap:StatementBusinessSegmentsAxis">x:SegMember'
                            '</xbrldi:explicitMember>')
            seg = f"<xbrli:segment>{''.join(mems)}</xbrli:segment>"
        ctx.append(f'<xbrli:context id="c{i}"><xbrli:entity><xbrli:identifier scheme="http://www.sec.gov/CIK">'
                   f'{cik:010d}</xbrli:identifier>{seg}</xbrli:entity><xbrli:period>'
                   + (f'<xbrli:instant>{when}</xbrli:instant>' if when else
                      '<xbrli:startDate>2024-01-01</xbrli:startDate><xbrli:endDate>2024-06-30</xbrli:endDate>')
                   + '</xbrli:period></xbrli:context>')
        return f"c{i}"

    n = 0
    for member, shares, when in counts:
        n += 1
        facts.append(f'<dei:EntityCommonStockSharesOutstanding contextRef="{context(n, member, when, extra_dims)}" '
                     f'unitRef="shares" decimals="INF">{shares:.0f}</dei:EntityCommonStockSharesOutstanding>')
    for member, sym, *other in symbols:                  # (member, symbol[, True: plus another dimension])
        n += 1
        facts.append(f'<dei:TradingSymbol contextRef="{context(n, member, "2024-06-30", bool(other))}">{sym}'
                     '</dei:TradingSymbol>')
    return ('<?xml version="1.0" encoding="utf-8"?><xbrli:xbrl xmlns:xbrli="http://www.xbrl.org/2003/instance" '
            'xmlns:xbrldi="http://xbrl.org/2006/xbrldi" xmlns:dei="http://xbrl.sec.gov/dei/2024" '
            'xmlns:us-gaap="http://fasb.org/us-gaap/2024">'
            + "".join(ctx) + "".join(facts) + "</xbrli:xbrl>").encode()


# --- parser, on the fetched SEC instances (trimmed to their dei facts) ------------------------

def test_tsn_10k_gives_one_count_per_class_matching_the_cover():
    status, rows = cs.parse_cover((FIX / "tsn_cover.xml").read_bytes(), 100493)
    assert status == "ok"
    counts = {r["member"]: r["shares"] for r in rows if r["fact"] == "shares"}
    assert counts == {A: 274_521_161, B: 70_009_005}
    assert {r["dei_date"] for r in rows if r["fact"] == "shares"} == {date(2026, 10, 31)}
    assert [(r["member"], r["symbol"]) for r in rows if r["fact"] == "symbol"] == [(None, "TSN")]


@pytest.mark.parametrize("name, cik, other", [("mir_cover.xml", 1809987, B),
                                               ("rsi_cover.xml", 1793659, "rsi:CommonClassVMember")])
def test_up_c_filers_report_a_voting_class_without_a_symbol(name, cik, other):
    status, rows = cs.parse_cover((FIX / name).read_bytes(), cik)
    assert status == "ok"
    assert {r["member"] for r in rows if r["fact"] == "shares"} == {A, other}
    assert all(r["member"] is None for r in rows if r["fact"] == "symbol")


def test_counts_of_another_entity_are_not_read_and_a_class_count_with_other_dimensions_is_invalid():
    assert cs.parse_cover(instance(CIK, [(A, 1e6, "2024-07-25")], []), CIK + 1)[0] == "not_found"
    with pytest.raises(cs.InvalidCover):        # round 2: a class count that cannot be used voids the read
        cs.parse_cover(instance(CIK, [(A, 1e6, "2024-07-25")], [], extra_dims=True), CIK)


def test_a_count_without_a_class_member_is_not_a_class_count():
    assert cs.parse_cover(instance(CIK, [(None, 1e6, "2024-07-25")], [(None, "ACME")]), CIK)[0] == "not_found"


def test_not_an_instance_or_a_dtd_raises():
    with pytest.raises(ValueError):
        cs.parse_cover(b"<html><body>Not found</body></html>", CIK)
    with pytest.raises(ValueError):
        cs.parse_cover(b'<?xml version="1.0"?><!DOCTYPE x [<!ENTITY a "b">]><x/>', CIK)


# --- screen: market cap only from the proved cases ------------------------------------------

def no_cover_company():
    tags = cheap_company()
    del tags[COVER]
    return tags


def read(con, counts, symbols, accn="q2", filed=date(2024, 8, 1), cik=CIK, status="ok"):
    rows = [{"fact": "shares", "member": m, "shares": s, "symbol": None, "dei_date": date.fromisoformat(d),
             "decimals": "INF"} for m, s, d in counts]
    rows += [{"fact": "symbol", "member": m, "shares": None, "symbol": sym, "dei_date": None, "decimals": None}
             for m, sym in symbols]
    cs.store(con, cik, accn, filed, status, None, rows)


def setup_no_cover(con, ticker="ACME"):
    add_company(con, CIK, ticker, no_cover_company())
    add_buy(con, CIK, "f4-acme")


def test_without_a_read_a_no_cover_name_stays_missing_shares(con):
    setup_no_cover(con)
    r = screen_rows(con)["ACME"]
    assert r["mcap"] is None and "missing_shares" in r["issues"]
    assert "multi_class_unverified" not in r["issues"]


def test_one_class_and_one_symbol_that_is_the_priced_ticker_gives_market_cap(con):
    setup_no_cover(con)
    read(con, [(A, 1_000_000, "2024-07-25")], [(None, "ACME")])
    r = screen_rows(con)["ACME"]
    assert r["mcap"] == pytest.approx(12_000_000)
    assert not {"missing_shares", "one_class_shares", "multi_class_unverified"} & set(r["issues"])
    assert r["status"] == "shortlist"
    assert "multi_class_risk" in r["flags"]                         # stays as a flag on top
    src = next(s for s in r["sources"] if s["item"] == "shares")
    assert src["accns"] == ["q2"] and src["tag"] == "cover_shares:one_class"


def test_one_class_whose_symbol_is_not_the_priced_ticker_is_unverified(con):
    setup_no_cover(con)
    read(con, [(A, 1_000_000, "2024-07-25")], [(None, "OTHR")])
    r = screen_rows(con)["ACME"]
    assert r["mcap"] is None and "multi_class_unverified" in r["issues"] and r["status"] == "quarantine"


def test_unpriced_second_class_is_unverified_never_a_market_cap(con):
    """1M class A at $12 and 1M class B with no stored close: count x primary close would give $24M."""
    setup_no_cover(con)
    read(con, [(A, 1_000_000, "2024-07-25"), (B, 1_000_000, "2024-07-25")], [(A, "ACME"), (B, "ACMEB")])
    r = screen_rows(con)["ACME"]
    assert r["mcap"] is None and "multi_class_unverified" in r["issues"]
    assert sorted((c["member"], c["shares"]) for c in r["cover_classes"]) == [(A, 1e6), (B, 1e6)]


def test_voting_only_paired_class_without_a_symbol_is_unverified(con):
    setup_no_cover(con)
    read(con, [(A, 1_000_000, "2024-07-25"), (B, 5_000_000, "2024-07-25")], [(None, "ACME")])
    r = screen_rows(con)["ACME"]
    assert r["mcap"] is None and "multi_class_unverified" in r["issues"]


def test_two_disagreeing_contexts_for_one_class_are_unverified(con):
    setup_no_cover(con)
    read(con, [(A, 1_000_000, "2024-07-25"), (A, 1_100_000, "2024-07-26")], [(None, "ACME")])
    r = screen_rows(con)["ACME"]
    assert r["mcap"] is None and "multi_class_unverified" in r["issues"]


def test_a_same_day_quote_of_another_issuer_never_prices_a_class(con):          # Codex C1
    """prices keeps one ticker per CIK and session, so a second class's quote under another CIK is not
    proved to be that class: the case stays quarantined until secondary tickers are priced."""
    setup_no_cover(con)
    add_company(con, 9999, "ACMEB", cheap_company(), price_now=13.0)              # an independent issuer
    read(con, [(A, 1_000_000, "2024-07-25"), (B, 1_000_000, "2024-07-25")], [(A, "ACME"), (B, "ACMEB")])
    r = screen_rows(con)["ACME"]
    assert r["mcap"] is None and "multi_class_unverified" in r["issues"]


def test_a_read_filed_after_as_of_is_not_seen(con):
    setup_no_cover(con)
    read(con, [(A, 1_000_000, "2024-07-25")], [(None, "ACME")], filed=date(2024, 9, 4))
    assert screen_rows(con)["ACME"]["mcap"] is None


def test_the_newest_read_decides_even_when_it_found_nothing(con):
    setup_no_cover(con)
    read(con, [(A, 1_000_000, "2024-07-25")], [(None, "ACME")], accn="q1", filed=date(2024, 5, 1))
    read(con, [], [], accn="q2", filed=date(2024, 8, 1), status="not_found")
    r = screen_rows(con)["ACME"]
    assert r["mcap"] is None and "multi_class_unverified" not in r["issues"]


def test_an_error_on_the_latest_filing_never_falls_back_to_an_older_read(con):    # Codex C3
    setup_no_cover(con)
    read(con, [(A, 1_000_000, "2024-07-25")], [(None, "ACME")], accn="q1", filed=date(2024, 5, 1))
    cs.store(con, CIK, "q2", date(2024, 8, 1), "error", "HTTPError: 500", [])
    rows = screen(con, AS_OF).to_arrow_table().to_pylist()
    r = next(x for x in rows if x["ticker"] == "ACME")
    assert r["mcap"] is None and "missing_shares" in r["issues"]
    assert [t[:2] for t in cs.targets(rows)] == [(CIK, "q2")]                     # retried


def test_a_newer_dei_count_wins_over_an_older_cover_read(con):
    add_company(con, CIK, "ACME", cheap_company())               # DEI count 1M dated 2024-07-25
    add_buy(con, CIK, "f4-acme")
    read(con, [(A, 2_000_000, "2024-04-25")], [(None, "ACME")], accn="q1", filed=date(2024, 5, 1))
    r = screen_rows(con)["ACME"]
    assert r["mcap"] == pytest.approx(12_000_000)
    assert next(s for s in r["sources"] if s["item"] == "shares")["tag"] == "EntityCommonStockSharesOutstanding"


# --- fetch and ledger ---------------------------------------------------------------------

class FakeSec:
    def __init__(self, docs: dict[str, bytes]):
        self.docs, self.calls = docs, []

    def get(self, url: str) -> bytes:
        self.calls.append(url)
        if url not in self.docs:
            raise OSError(f"404 {url}")
        return self.docs[url]


def folder(cik, accn):
    return f"https://www.sec.gov/Archives/edgar/data/{cik}/{accn.replace('-', '')}/"


def index(*names):
    import json
    return json.dumps({"directory": {"item": [{"name": n} for n in names]}}).encode()


ACCN = "0000000001-24-000002"


def docs_for(xml: bytes, names=("acme-20240630_htm.xml",)):
    d = {folder(CIK, ACCN) + "index.json": index("acme-20240630.htm", *names)}
    for n in names:
        d[folder(CIK, ACCN) + n] = xml
    return d


def ledger(con):
    return con.execute("SELECT status, parser, error FROM quarantine_checks WHERE cik = ? AND accn = ? "
                       "AND family = 'm11_cover'", [CIK, ACCN]).fetchall()


def test_fetch_uses_two_requests_and_a_complete_filing_is_not_fetched_again(con):
    sec = FakeSec(docs_for(instance(CIK, [(A, 1e6, "2024-07-25")], [(None, "ACME")])))
    assert cs.fetch_cover(con, sec, [(CIK, ACCN, date(2024, 8, 1))]) == Counter(ok=1)
    assert len(sec.calls) == 2 and ledger(con) == [("ok", cs.PARSER, None)]
    assert con.execute("SELECT count(*) FROM cover_shares WHERE accn = ?", [ACCN]).fetchone()[0] == 2
    assert cs.fetch_cover(con, sec, [(CIK, ACCN, date(2024, 8, 1))]) == Counter()
    assert len(sec.calls) == 2


def test_not_found_is_final(con):
    sec = FakeSec(docs_for(instance(CIK, [], [(None, "ACME")])))
    cs.fetch_cover(con, sec, [(CIK, ACCN, date(2024, 8, 1))])
    cs.fetch_cover(con, sec, [(CIK, ACCN, date(2024, 8, 1))])
    assert ledger(con)[0][0] == "not_found" and len(sec.calls) == 2


@pytest.mark.parametrize("docs", [
    {},                                                                           # request fails
    docs_for(b"<x/>", names=("a_htm.xml", "b_htm.xml")),                          # two instances
    docs_for(b"<html>not an instance</html>"),                                    # not XBRL
    docs_for(b"<xbrli:xbrl"),                                                     # malformed
])
def test_errors_are_stored_retried_and_never_read_as_absent(con, docs):
    sec = FakeSec(docs)
    assert cs.fetch_cover(con, sec, [(CIK, ACCN, date(2024, 8, 1))]) == Counter(error=1)
    assert ledger(con)[0][0] == "error" and ledger(con)[0][2]
    n = len(sec.calls)
    cs.fetch_cover(con, sec, [(CIK, ACCN, date(2024, 8, 1))])
    assert len(sec.calls) > n                                                     # retried


def test_an_older_parser_row_is_fetched_again_and_its_rows_replaced(con):
    xml = instance(CIK, [(A, 1e6, "2024-07-25")], [(None, "ACME")])
    cs.fetch_cover(con, FakeSec(docs_for(xml)), [(CIK, ACCN, date(2024, 8, 1))])
    con.execute("UPDATE quarantine_checks SET parser = 0")
    sec = FakeSec(docs_for(instance(CIK, [(A, 2e6, "2024-07-25")], [(None, "ACME")])))
    cs.fetch_cover(con, sec, [(CIK, ACCN, date(2024, 8, 1))])
    assert len(sec.calls) == 2
    assert con.execute("SELECT list(shares) FROM cover_shares WHERE fact = 'shares'").fetchone()[0] == [2e6]


def test_a_document_is_fetched_once_per_run(con):
    from src.ingestion.filing_text import RunCache
    sec = FakeSec(docs_for(instance(CIK, [(A, 1e6, "2024-07-25")], [(None, "ACME")])))
    cache = RunCache(sec)
    url = folder(CIK, ACCN) + "acme-20240630_htm.xml"
    cache.get(url)
    cs.fetch_cover(con, cache, [(CIK, ACCN, date(2024, 8, 1))])
    assert sec.calls.count(url) == 1


# --- eligibility --------------------------------------------------------------------------

def test_only_quarantined_no_cover_count_names_are_targets(con):
    setup_no_cover(con)                                                      # quarantine, no_cover_count
    tags = no_cover_company()
    tags[(GAAP, "NetCashProvidedByUsedInOperatingActivities", "USD")] = flow(100_000)   # FCF < 0: a clean fail
    add_company(con, 2000, "FAILS", tags)
    add_buy(con, 2000, "f4-fails")
    add_company(con, 3000, "GOOD", cheap_company())
    add_buy(con, 3000, "f4-good")
    rows = screen(con, AS_OF).to_arrow_table().to_pylist()
    by = {r["ticker"]: r for r in rows}
    assert by["FAILS"]["status"] == "fail" and by["ACME"]["status"] == "quarantine"
    targets = cs.targets(rows)
    assert [t[0] for t in targets] == [CIK]
    assert targets[0][1] is not None and targets[0][2] <= AS_OF


# --- fetch-text and health ----------------------------------------------------------------

def test_fetch_text_reads_eligible_covers_and_the_next_screen_uses_them(con, monkeypatch, capsys):
    from argparse import Namespace

    from src import cli
    setup_no_cover(con)
    accn = cs.targets(screen(con, AS_OF).to_arrow_table().to_pylist())[0][1]
    xml = instance(CIK, [(A, 1e6, "2024-07-25")], [(None, "ACME")])
    sec = FakeSec({folder(CIK, accn) + "index.json": index("acme_htm.xml"), folder(CIK, accn) + "acme_htm.xml": xml})
    monkeypatch.setattr(cli, "_client", lambda: sec)
    monkeypatch.setattr(cli, "fetch_sections", lambda *a, **k: Counter())
    monkeypatch.setattr(cli, "fetch_related_party", lambda *a, **k: Counter())
    cli.cmd_fetch_text(Namespace(vault=None, cik=[CIK], as_of=AS_OF), con)
    assert "cover shares" in capsys.readouterr().out
    assert screen_rows(con)["ACME"]["mcap"] == pytest.approx(12_000_000)
    assert cli.RUN_STEPS["weekly"] == [["ingest", "all"], ["screen"], ["fetch-text"], ["sync-vault"]]


def test_a_cover_read_error_this_run_is_a_health_warning(con):
    from src import ops
    sec = FakeSec({})
    r = ops.run_steps(con, "weekly", [("fetch-text", lambda: cs.fetch_cover(con, sec, [(CIK, ACCN, date(2024, 8, 1))]))],
                      date(2024, 8, 2))
    assert r["status"] == "ok"
    assert any("cover" in w and "retried next run" in w and ACCN in w for w in r["warnings"]), r["warnings"]


def test_a_cover_read_moves_the_backtest_fingerprint_from_its_filing_date_only(con):
    from src import backtest
    setup_no_cover(con)
    days = (date(2024, 7, 31), date(2024, 8, 1), AS_OF)
    base = backtest._input_hashes(con, "as_first_reported")
    before = {d: base(d) for d in days}
    read(con, [(A, 1_000_000, "2024-07-25")], [(None, "ACME")])                # filed 2024-08-01
    added = backtest._input_hashes(con, "as_first_reported")
    assert added(days[0]) == before[days[0]]
    assert added(days[1]) != before[days[1]] and added(days[2]) != before[days[2]]


# --- measured on the 12-02 backup: HRL and MSGM tag a second class with 0 shares outstanding ----

def test_a_class_with_zero_shares_outstanding_is_not_a_counted_class(con):
    """HRL: common 550,350,800 and non-voting 0; MSGM: class A 4,588,802 and class B 0. A zero count
    adds nothing at any price, so one counted class and one symbol is still case 1."""
    setup_no_cover(con)
    read(con, [(A, 1_000_000, "2024-07-25"), (B, 0, "2024-07-25")], [(None, "ACME")])
    r = screen_rows(con)["ACME"]
    assert r["mcap"] == pytest.approx(12_000_000) and "multi_class_unverified" not in r["issues"]
    assert sorted((c["member"], c["shares"]) for c in r["cover_classes"]) == [(A, 1e6), (B, 0)]   # still shown


def test_zero_only_or_disagreeing_with_zero_is_still_unverified(con):
    setup_no_cover(con)
    read(con, [(A, 0, "2024-07-25")], [(None, "ACME")])
    assert "multi_class_unverified" in screen_rows(con)["ACME"]["issues"]
    read(con, [(A, 1_000_000, "2024-07-25"), (B, 0, "2024-07-25"), (B, 5, "2024-07-26")], [(None, "ACME")])
    assert "multi_class_unverified" in screen_rows(con)["ACME"]["issues"]



# --- review round 1 (Codex, b9f6042) ------------------------------------------------------

@pytest.mark.parametrize("dei", ["2024-09-30",            # after as_of (and after filed + 7 days)
                                 "2024-08-20"])           # before as_of, but after filed + 7 days
def test_a_count_dated_after_its_bounds_proves_nothing(con, dei):                  # Codex C2
    setup_no_cover(con)
    read(con, [(A, 1_000_000, dei)], [(None, "ACME")])                              # filed 2024-08-01
    r = screen_rows(con)["ACME"]
    assert r["mcap"] is None and r["status"] != "shortlist"


def test_count_dated_filed_plus_seven_days_is_inside_the_bound(con):
    setup_no_cover(con)
    read(con, [(A, 1_000_000, "2024-08-08")], [(None, "ACME")])
    assert screen_rows(con)["ACME"]["mcap"] == pytest.approx(12_000_000)


def test_one_bad_date_in_a_two_class_read_does_not_leave_a_single_class_proof(con):
    setup_no_cover(con)
    read(con, [(A, 1_000_000, "2024-07-25"), (B, 1_000_000, "2024-09-30")], [(None, "ACME")])
    r = screen_rows(con)["ACME"]
    assert r["mcap"] is None and "multi_class_unverified" in r["issues"]


def newer_10q():
    tags = no_cover_company()
    tags[(GAAP, "OtherAssetsNoncurrent", "USD")] = [inst("2024-07-31", 5, filed="2024-08-26", accn="q3")]
    return tags


def test_a_read_counts_only_for_the_latest_periodic_filing(con):                    # Codex C3
    add_company(con, CIK, "ACME", newer_10q())
    add_buy(con, CIK, "f4-acme")
    read(con, [(A, 1_000_000, "2024-07-25")], [(None, "ACME")])                      # q2, filed 08-01
    assert screen_rows(con, as_of=date(2024, 8, 23))["ACME"]["mcap"] == pytest.approx(12_000_000)
    rows = screen(con, AS_OF).to_arrow_table().to_pylist()                           # q3 filed 08-26
    r = next(x for x in rows if x["ticker"] == "ACME")
    assert r["mcap"] is None and "missing_shares" in r["issues"]
    assert [t[:2] for t in cs.targets(rows)] == [(CIK, "q3")]
    read(con, [(A, 1_000_000, "2024-08-20"), (B, 3_000_000, "2024-08-20")], [(None, "ACME")],
         accn="q3", filed=date(2024, 8, 26))                                         # a new unpriced class
    r = screen_rows(con)["ACME"]
    assert r["mcap"] is None and "multi_class_unverified" in r["issues"]


@pytest.mark.parametrize("sym_member, priced", [(B, False), (A, True), (None, True)])
def test_the_one_symbol_must_not_belong_to_another_class(con, sym_member, priced):  # Codex C4
    setup_no_cover(con)
    read(con, [(A, 1_000_000, "2024-07-25"), (B, 0, "2024-07-25")], [(sym_member, "ACME")])
    r = screen_rows(con)["ACME"]
    if priced:
        assert r["mcap"] == pytest.approx(12_000_000)
    else:
        assert r["mcap"] is None and "multi_class_unverified" in r["issues"]


# --- review round 2 (Codex, 91b297f): parser to ledger to screen, from XML -----------------

def read_xml(con, xml: bytes, accn: str = "q2") -> Counter:
    """The fetch path for the screen's latest filing (q2, filed 2024-08-01)."""
    sec = FakeSec({folder(CIK, accn) + "index.json": index("acme_htm.xml"), folder(CIK, accn) + "acme_htm.xml": xml})
    return cs.fetch_cover(con, sec, [(CIK, accn, date(2024, 8, 1))])


def test_xml_one_class_and_the_undimensioned_symbol_is_priced(con):                 # control
    setup_no_cover(con)
    assert read_xml(con, instance(CIK, [(A, 1e6, "2024-07-25"), (B, 0, "2024-07-25")], [(None, "ACME")])) == Counter(ok=1)
    assert screen_rows(con)["ACME"]["mcap"] == pytest.approx(12_000_000)


@pytest.mark.parametrize("counts", [
    [(A, 1e6, "2024-07-25"), (B, 1e6, None)],          # C2: class B has no instant
    [(A, 2e6, "2024-07-25"), (B, -1e6, "2024-07-25")],  # C6: a negative class count
])
def test_an_unusable_class_count_invalidates_the_whole_read(con, counts):          # Codex C2, C6
    setup_no_cover(con)
    assert read_xml(con, instance(CIK, counts, [(None, "ACME")])) == Counter(invalid=1)
    (status, _, error), = con.execute("SELECT status, parser, error FROM quarantine_checks WHERE accn = 'q2'").fetchall()
    assert status == "invalid" and error
    assert con.execute("SELECT count(*) FROM cover_shares WHERE accn = 'q2'").fetchall() == [(0,)]
    r = screen_rows(con)["ACME"]
    assert r["mcap"] is None and r["status"] != "shortlist"
    assert read_xml(con, instance(CIK, counts, [(None, "ACME")])) == Counter()    # final: not fetched again


def test_a_symbol_on_another_class_keeps_that_class_with_an_extra_dimension(con):  # Codex C4
    xml = instance(CIK, [(A, 1e6, "2024-07-25")], [(B, "ACME", True)])
    assert [(r["member"], r["symbol"]) for r in cs.parse_cover(xml, CIK)[1] if r["fact"] == "symbol"] == [(B, "ACME")]
    setup_no_cover(con)
    read_xml(con, xml)
    r = screen_rows(con)["ACME"]
    assert r["mcap"] is None and "multi_class_unverified" in r["issues"]


def test_fetch_text_with_cik_reads_only_those_issuers(con, monkeypatch):            # Codex C5
    from argparse import Namespace

    from src import cli
    setup_no_cover(con)
    add_company(con, 9999, "OTHR", no_cover_company())
    add_buy(con, 9999, "f4-othr")
    rows = screen(con, AS_OF).to_arrow_table().to_pylist()
    assert {t[0] for t in cs.targets(rows)} == {CIK, 9999}
    sec = FakeSec({})
    monkeypatch.setattr(cli, "_client", lambda: sec)
    monkeypatch.setattr(cli, "fetch_sections", lambda *a, **k: Counter())
    monkeypatch.setattr(cli, "fetch_related_party", lambda *a, **k: Counter())
    cli.cmd_fetch_text(Namespace(vault=None, cik=[CIK], as_of=AS_OF), con)
    assert sec.calls and all(f"/data/{CIK}/" in u for u in sec.calls)
    assert con.execute("SELECT list(DISTINCT cik) FROM quarantine_checks").fetchone()[0] == [CIK]


# --- ROADMAP item 12: an unverified cover never falls back to an older or one-class count ------

@pytest.mark.parametrize("tag, shares, end", [
    (COVER, 1, "2023-03-18"),                                         # FOXA: a 2019 cover count of 1 share
    ((GAAP, "CommonStockSharesOutstanding", "shares"), 600_000, "2024-06-30"),   # one class's balance sheet
])
def test_unverified_classes_give_no_market_cap_even_with_another_count(con, tag, shares, end):
    tags = no_cover_company()
    tags[tag] = [inst(end, shares)]
    add_company(con, CIK, "ACME", tags)
    add_buy(con, CIK, "f4-acme")
    read(con, [(A, 1_000_000, "2024-07-25"), (B, 1_000_000, "2024-07-25")], [(A, "ACME"), (B, "ACMEB")])
    r = screen_rows(con)["ACME"]
    assert r["mcap"] is None and r["ev"] is None and r["net_cash_to_mcap"] is None
    assert "multi_class_unverified" in r["issues"] and r["status"] == "quarantine"
    assert "shares" not in [x["item"] for x in r["sources"]]          # the unused count is not a source
