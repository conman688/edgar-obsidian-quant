"""M12-B8: Form 144 notices of proposed sales, informational only (XML era; user, 2026-11-28).

Live facts (SEC, 2026-11-28, project User-Agent; ROADMAP item 8):
- form.idx types `144` and `144/A`; each filing is listed under the issuer and the seller.
- Electronic filing in full from 2023-05-01: weekly notices went from about 250 to 645. Before,
  EDGAR holds 40-100 a quarter (HTML before 2022Q4). No SEC bulk data set.
- primary_doc.xml (namespace http://www.sec.gov/edgar/ownership): issuerCik (one file drops the
  leading zeros), relationshipToIssuer, one securitiesInformation block per class (noOfUnitsSold,
  aggregateMarketValue, noOfUnitsOutstanding, approxSaleDate MM/DD/YYYY), securitiesToBeSold
  (natureOfAcquisitionTransaction), planAdoptionDate (10b5-1), previousAccessionNumber on 144/A.
- The header's REPORTING-OWNER is the seller; the XML filer CIK differs in 23 of 280 (agents).
- Form 4 shows the same sale a median 1 day later in 176 of 217 sampled notices.
"""
from datetime import date, datetime

import pytest

from src.db import queries
from src.db.schema import connect
from src.ingestion import form144 as f144
from src.obsidian.sync import sync_vault
from src.obsidian.writer import split_note
from tests.test_failure_modes import CIK
from tests.test_m4_screen import (AS_OF, add_buy, add_company, cheap_company, screen_rows, add_tied,
                                  assert_screen_unchanged, screen_list)
from src.ingestion import sched13
from tests.test_m12_13dg import FakeGet, form_idx, idx_line, quarter_end, quarter_of
from tests.test_m12_insider_sells import add_txn

SELLER, SELLER2 = 501, 502
N1, N2, N3, N4, N5 = (f"0001950047-24-00{i:04d}" for i in range(1, 6))


def header(accn, form, filed: date, issuer=CIK, seller=SELLER, accepted="161530") -> str:
    return (f"<SEC-DOCUMENT>{accn}.txt : {filed:%Y%m%d}\n<SEC-HEADER>{accn}.hdr.sgml : {filed:%Y%m%d}\n"
            f"<ACCEPTANCE-DATETIME>{filed:%Y%m%d}{accepted}\nACCESSION NUMBER:\t\t{accn}\n"
            f"CONFORMED SUBMISSION TYPE:\t{form}\nPUBLIC DOCUMENT COUNT:\t\t1\nFILED AS OF DATE:\t\t{filed:%Y%m%d}\n\n"
            f"SUBJECT COMPANY:\t\n\n\tCOMPANY DATA:\t\n\t\tCOMPANY CONFORMED NAME:\t\t\tACME Corp\n"
            f"\t\tCENTRAL INDEX KEY:\t\t\t{issuer:010d}\n\n\tFILING VALUES:\n\t\tFORM TYPE:\t\t{form}\n\n"
            f"REPORTING-OWNER:\t\n\n\tCOMPANY DATA:\t\n\t\tCOMPANY CONFORMED NAME:\t\t\tSeller {seller}\n"
            f"\t\tCENTRAL INDEX KEY:\t\t\t{seller:010d}\n\n\tFILING VALUES:\n\t\tFORM TYPE:\t\t{form}\n"
            "</SEC-HEADER>\n")


def xml144(issuer=f"{CIK:010d}", name="Jane Q Seller", rels=("Officer",), blocks=((10_000, "120000", "08/20/2024"),),
           outstanding=1_000_000, plans=(), acquired=("RESTRICTED STOCK VESTING",), prev=None, form="144",
           filer_cik=1_234_567) -> str:
    sec = "".join(
        f"<securitiesInformation><securitiesClassTitle>Common</securitiesClassTitle>"
        f"<brokerOrMarketmakerDetails><name>Broker LLC</name></brokerOrMarketmakerDetails>"
        f"<noOfUnitsSold>{u}</noOfUnitsSold><aggregateMarketValue>{v}</aggregateMarketValue>"
        f"<noOfUnitsOutstanding>{outstanding}</noOfUnitsOutstanding><approxSaleDate>{d}</approxSaleDate>"
        f"<securitiesExchangeName>NASDAQ</securitiesExchangeName></securitiesInformation>" for u, v, d in blocks)
    acq = "".join(f"<securitiesToBeSold><securitiesClassTitle>Common</securitiesClassTitle>"
                  f"<acquiredDate>01/02/2024</acquiredDate><natureOfAcquisitionTransaction>{a}"
                  f"</natureOfAcquisitionTransaction></securitiesToBeSold>" for a in acquired)
    plan = ("<planAdoptionDates>" + "".join(f"<planAdoptionDate>{p}</planAdoptionDate>" for p in plans)
            + "</planAdoptionDates>") if plans else ""
    prev_tag = f"<previousAccessionNumber>{prev}</previousAccessionNumber>" if prev else ""
    return ('<?xml version="1.0" encoding="UTF-8"?><edgarSubmission xmlns="http://www.sec.gov/edgar/ownership" '
            'xmlns:com="http://www.sec.gov/edgar/common"><headerData>'
            f"<submissionType>{form}</submissionType>{prev_tag}<filerInfo><filer><filerCredentials>"
            f"<cik>{filer_cik:010d}</cik><ccc>XXXXXXXX</ccc></filerCredentials></filer></filerInfo></headerData>"
            f"<formData><issuerInfo><issuerCik>{issuer}</issuerCik><issuerName>ACME Corp</issuerName>"
            f"<nameOfPersonForWhoseAccountTheSecuritiesAreToBeSold>{name}</nameOfPersonForWhoseAccountTheSecuritiesAreToBeSold>"
            "<relationshipsToIssuer>" + "".join(f"<relationshipToIssuer>{r}</relationshipToIssuer>" for r in rels)
            + f"</relationshipsToIssuer></issuerInfo>{sec}{acq}"
            "<nothingToReportFlagOnSecuritiesSoldInPast3Months>Y</nothingToReportFlagOnSecuritiesSoldInPast3Months>"
            f"<noticeSignature><noticeDate>08/20/2024</noticeDate>{plan}<signature>/s/ Jane</signature>"
            "</noticeSignature></formData></edgarSubmission>")


def submission(accn, filed, body, form="144", seller=SELLER, issuer=CIK, accepted="161530") -> bytes:
    return (header(accn, form, filed, issuer, seller, accepted)
            + f"<DOCUMENT>\n<TYPE>{form}\n<SEQUENCE>1\n<FILENAME>primary_doc.xml\n<TEXT>\n<XML>\n{body}\n</XML>\n"
              "</TEXT>\n</DOCUMENT>\n</SEC-DOCUMENT>\n").encode()


def notice(accn, filed, value="120000", sale=None, seller=SELLER, plans=(), form="144", prev=None, units=10_000):
    sale = sale or filed
    body = xml144(blocks=((units, value, f"{sale:%m/%d/%Y}"),), plans=plans, form=form, prev=prev)
    return accn, (form, filed, submission(accn, filed, body, form, seller), seller)


def load(con, docs: dict, fail=frozenset(), quarters=("2024q2", "2024q3")):
    """docs: accn -> (form, filed, raw, seller). Each is indexed under the issuer and the seller,
    in the quarter of its filing date; `quarters` are indexed too (as empty if nothing was filed)."""
    lines: dict[str, list[str]] = {q: [] for q in quarters}
    for accn, (form, filed, _, seller) in docs.items():
        lines.setdefault(quarter_of(filed), []).extend(
            [idx_line(form, "ACME Corp", CIK, filed, accn), idx_line(form, f"Seller {seller}", seller, filed, accn)])
    for q, ls in lines.items():
        f144.load_index(con, q, form_idx(ls, through=quarter_end(q)))
    get = FakeGet({a: d[2] for a, d in docs.items()}, fail)
    return f144.fetch_filings(con, get), get


@pytest.fixture
def con():
    c = connect(":memory:")
    add_company(c, CIK, "ACME", cheap_company())             # 1,000,000 shares, close 12
    # Closes inside the 30 days before the June and July fixture notices (review C4 compares
    # each notice's value with units x close); add_company has 2024-01-02, 08-15 and 08-30.
    c.executemany("INSERT INTO prices (cik, ticker, price_date, close_raw, source) VALUES (?, 'ACME', ?, 12.0, 't')",
                  [(CIK, date(2024, 6, 3)), (CIK, date(2024, 7, 8))])
    return c


def stored(con, accn):
    cols = ("form_type", "amendment", "previous_accn", "issuer_cik", "seller_cik", "seller_name", "relationships",
            "filed", "accepted", "units", "market_value", "units_outstanding", "approx_sale_date", "plan_adopted",
            "acquired_how")
    r = con.execute(f"SELECT {', '.join(cols)} FROM form144_notices WHERE accn = ?", [accn]).fetchall()
    return dict(zip(cols, r[0])) if r else None


# --- index, fetch and parse ---------------------------------------------------------

def test_the_index_keeps_144_and_144a_only():
    text = form_idx([idx_line("144", "10x Genomics, Inc.", 1770787, date(2026, 8, 11), "0001957799-26-000152"),
                     idx_line("144/A", "Deily Richard H", 1358787, date(2026, 8, 12), "0001415889-26-000001"),
                     idx_line("4", "Deily Richard H", 1358787, date(2026, 8, 12), "0001415889-26-000002"),
                     idx_line("S-8", "FORM 144 HOLDINGS", 1, date(2026, 8, 12), "0001415889-26-000003")])
    assert [(r[0], r[1], r[2]) for r in f144.parse_form_index(text)] == [
        ("0001957799-26-000152", 1770787, "144"), ("0001415889-26-000001", 1358787, "144/A")]


def test_an_xml_notice_gives_issuer_seller_value_sale_date_plan_and_acquisition(con):
    body = xml144(rels=("Director", "Officer"), plans=("03/01/2024",),
                  acquired=("RESTRICTED STOCK VESTING", "STOCK OPTION EXERCISE"),
                  blocks=((10_000, "120000", "08/21/2024"), (500, "6,000.50", "08/20/2024")))
    s, _ = load(con, {N1: ("144", date(2024, 8, 20), submission(N1, date(2024, 8, 20), body), SELLER)})
    assert (s.done, s.skipped, s.failed) == (1, 0, 0)
    r = stored(con, N1)
    assert (r["form_type"], r["amendment"], r["previous_accn"], r["issuer_cik"], r["seller_cik"]) == (
        "144", False, None, CIK, SELLER)
    assert (r["seller_name"], r["relationships"]) == ("Jane Q Seller", "Director, Officer")
    assert r["filed"] == date(2024, 8, 20) and str(r["accepted"]) == "2024-08-20 16:15:30"
    assert (r["units"], float(r["market_value"]), r["units_outstanding"]) == (10_500, 126_000.50, 1_000_000)
    assert r["approx_sale_date"] == date(2024, 8, 20)                  # the earliest block
    assert r["plan_adopted"] == date(2024, 3, 1)
    assert r["acquired_how"] == "RESTRICTED STOCK VESTING; STOCK OPTION EXERCISE"


def test_the_seller_is_the_header_reporting_owner_not_the_xml_filer(con):
    """Live: the XML filer CIK is a filing agent's in 23 of 280 sampled notices."""
    load(con, dict([notice(N1, date(2024, 8, 20))]))
    assert stored(con, N1)["seller_cik"] == SELLER


def test_an_issuer_cik_without_leading_zeros_parses(con):
    body = xml144(issuer=str(CIK))                                    # live: 0001977454-26-000106
    load(con, {N1: ("144", date(2024, 8, 20), submission(N1, date(2024, 8, 20), body), SELLER)})
    assert stored(con, N1)["issuer_cik"] == CIK


def test_an_amendment_names_the_notice_it_replaces(con):
    load(con, dict([notice(N2, date(2024, 8, 21), form="144/A", prev=N1)]))
    r = stored(con, N2)
    assert (r["form_type"], r["amendment"], r["previous_accn"]) == ("144/A", True, N1)


def test_a_notice_without_xml_is_skipped_not_retried(con):
    html = (header(N1, "144", date(2024, 8, 20)) + "<DOCUMENT>\n<TYPE>144\n<SEQUENCE>1\n<FILENAME>f144.htm\n"
            "<TEXT>\n<HTML><BODY>FORM 144 NOTICE OF PROPOSED SALE</BODY></HTML>\n</TEXT>\n</DOCUMENT>\n</SEC-DOCUMENT>\n").encode()
    s, _ = load(con, {N1: ("144", date(2024, 8, 20), html, SELLER)})
    assert (s.done, s.skipped) == (0, 1)
    assert con.execute("SELECT status, error FROM form144_filings").fetchall() == [("skipped", "no Form 144 XML")]


def test_an_xml_with_a_dtd_is_refused_and_retried(con):
    body = xml144().replace('<?xml version="1.0" encoding="UTF-8"?>',
                            '<?xml version="1.0"?><!DOCTYPE x [<!ENTITY a "aaaa">]>')
    s, _ = load(con, {N1: ("144", date(2024, 8, 20), submission(N1, date(2024, 8, 20), body), SELLER)})
    assert s.failed == 1 and stored(con, N1) is None
    assert "DTD" in con.execute("SELECT error FROM form144_filings").fetchone()[0]


def test_only_notices_naming_a_priced_company_are_fetched(con):
    other = 999_999
    docs = dict([notice(N1, date(2024, 8, 20))])
    s, get = load(con, docs)
    f144.load_index(con, "2024q3", form_idx([idx_line("144", "OTHER CO", other, date(2024, 8, 20), N2),
                                             idx_line("144", "Seller 7", 7, date(2024, 8, 20), N2)],
                                            through=quarter_end("2024q3")))
    assert f144.pending_filings(con) == []
    assert len(get.urls) == 1


# --- screen ------------------------------------------------------------------------

def notices():
    return dict([notice(N1, date(2024, 8, 20), "120000"),                                # in window
                 notice(N2, date(2024, 7, 10), "50000", seller=SELLER2, plans=("01/15/2024",)),
                 notice(N3, date(2024, 6, 5), "999", units=100),                         # 90 days before: out
                 notice(N4, date(2024, 9, 4), "777", units=100)])                        # after as_of


def test_notices_filed_in_the_90_days_to_as_of_are_summed(con):
    load(con, notices())
    r = screen_rows(con)["ACME"]                                     # AS_OF 2024-09-03
    assert (r["form144_90d_usd"], r["form144_sellers_90d"], r["form144_planned_90d_usd"]) == (170_000, 2, 50_000)
    assert r["form144_last_filed"] == date(2024, 8, 20)


def test_a_notice_filed_after_as_of_is_never_read(con):
    load(con, notices())
    assert screen_rows(con, date(2024, 8, 19))["ACME"]["form144_90d_usd"] == 50_000 + 999   # N3 back in the window
    assert screen_rows(con, date(2024, 9, 4))["ACME"]["form144_90d_usd"] == 120_000 + 50_000 + 777


def test_an_amendment_replaces_its_notice_from_its_own_filing_date(con):
    docs = dict([notice(N1, date(2024, 8, 20), "120000"),
                 notice(N2, date(2024, 8, 26), "60000", form="144/A", prev=N1)])
    load(con, docs)
    assert screen_rows(con, date(2024, 8, 23))["ACME"]["form144_90d_usd"] == 120_000
    r = screen_rows(con)["ACME"]
    assert (r["form144_90d_usd"], r["form144_sellers_90d"]) == (60_000, 1)


def test_a_recent_unplanned_notice_not_yet_on_form4_is_pending(con):
    load(con, dict([notice(N1, date(2024, 8, 30), "120000", sale=date(2024, 8, 30)),
                    notice(N2, date(2024, 8, 30), "40000", seller=SELLER2, plans=("01/15/2024",))]))
    r = screen_rows(con)["ACME"]
    assert r["form144_pending_usd"] == 120_000                       # the planned notice is not pending
    assert "form144_pending" in r["signals"]


def test_a_form4_sale_known_by_as_of_ends_pending(con):
    load(con, dict([notice(N1, date(2024, 8, 30), "120000", sale=date(2024, 8, 30))]))
    add_txn(con, "s-late", SELLER, "2024-08-30", filed=date(2024, 9, 4))        # filed after as_of
    assert screen_rows(con)["ACME"]["form144_pending_usd"] == 120_000
    add_txn(con, "s1", SELLER, "2024-08-30", filed=date(2024, 9, 3))
    r = screen_rows(con)["ACME"]
    assert r["form144_pending_usd"] == 0 and "form144_pending" not in r["signals"]


def test_a_notice_over_ten_days_old_is_not_pending(con):
    load(con, dict([notice(N1, date(2024, 8, 23), "120000")]))
    assert screen_rows(con)["ACME"]["form144_pending_usd"] == 0      # 11 days before as_of
    assert screen_rows(con, date(2024, 9, 1))["ACME"]["form144_pending_usd"] == 120_000


def test_no_form144_data_loaded_is_unknown_not_zero(con):
    r = screen_rows(con)["ACME"]
    assert (r["form144_90d_usd"], r["form144_sellers_90d"], r["form144_pending_usd"]) == (None, None, None)
    assert "form144_pending" not in r["signals"]


def test_an_indexed_window_without_notices_is_zero(con):
    load(con, {})
    r = screen_rows(con)["ACME"]
    assert (r["form144_90d_usd"], r["form144_sellers_90d"], r["form144_pending_usd"]) == (0, 0, 0)
    assert r["form144_planned_90d_usd"] is None and r["form144_last_filed"] is None


def test_a_window_reaching_before_the_first_indexed_quarter_is_unknown(con):
    load(con, {}, quarters=("2024q3",))                              # 2024-06-05 is in 2024q2
    assert screen_rows(con)["ACME"]["form144_90d_usd"] is None
    assert screen_rows(con, date(2024, 9, 30))["ACME"]["form144_90d_usd"] == 0


def test_a_window_reaching_before_electronic_filing_is_unknown(con):
    assert queries.FORM144_FROM == date(2023, 5, 1)
    load(con, {}, quarters=("2023q2", "2023q3"))
    def known(d):
        return con.execute(queries.form144_coverage_sql(), {"as_of": d}).fetchone()[0]
    assert (known(date(2023, 7, 29)), known(date(2023, 7, 30))) == (False, True)   # window from 2023-05-01


def test_a_notice_not_fetched_yet_or_after_the_index_read_leaves_it_unknown(con):
    load(con, dict([notice(N1, date(2024, 8, 20))]), fail={N1})
    assert screen_rows(con)["ACME"]["form144_90d_usd"] is None
    assert screen_rows(con, date(2024, 8, 19))["ACME"]["form144_90d_usd"] == 0
    c2 = connect(":memory:")
    add_company(c2, CIK, "ACME", cheap_company())
    from datetime import datetime
    f144.load_index(c2, "2024q2", form_idx([], through=date(2024, 6, 28)), now=datetime(2024, 7, 2))
    # Read the morning of 09-03: the bytes reach Fri 08-30 (09-02 was Labor Day).
    f144.load_index(c2, "2024q3", form_idx([], through=date(2024, 8, 30)), now=datetime(2024, 9, 3, 6))
    assert screen_rows(c2)["ACME"]["form144_90d_usd"] is None        # read the morning of as_of
    assert screen_rows(c2, date(2024, 9, 2))["ACME"]["form144_90d_usd"] == 0


def test_form144_data_never_changes_status_rank_or_shortlist():
    def build(with_144):
        c = connect(":memory:")
        add_company(c, CIK, "ACME", cheap_company())
        add_buy(c, CIK, "b1")
        add_tied(c)
        if with_144:
            load(c, dict([notice(N1, date(2024, 8, 30), "120000")]))
        return screen_list(c, lambda r: (r["status"], r["failed_filters"], r["issues"], r["flags"],
                    [x for x in r["signals"] if x != "form144_pending"]))
    assert_screen_unchanged(build)


# --- vault and CLI ----------------------------------------------------------------------

def test_the_note_says_when_form144_is_not_loaded(con, tmp_path):
    add_buy(con, CIK, "b1")
    sync_vault(con, tmp_path / "vault", AS_OF)
    note = (tmp_path / "vault" / "Companies" / "ACME.md").read_text()
    assert "No Form 144 notices are loaded for 2024-09-03." in note
    assert dict(split_note(note)[0])["form144_90d_usd"] is None


def test_company_note_dashboard_and_source_note_show_form144(con, tmp_path):
    add_buy(con, CIK, "b1")
    load(con, dict([notice(N1, date(2024, 8, 30), "120000"),
                    notice(N2, date(2024, 7, 10), "50000", seller=SELLER2, plans=("01/15/2024",))]))
    vault = tmp_path / "vault"
    sync_vault(con, vault, AS_OF)
    note = (vault / "Companies" / "ACME.md").read_text()
    assert dict(split_note(note)[0])["form144_90d_usd"] == 170_000
    assert ("Form 144 notices of proposed sales filed in the 90 days to 2024-09-03: 2 sellers, $170k "
            "($50k under 10b5-1 plans). Not on Form 4 yet and outside a plan: 1 notice, $120k.") in note
    assert dict(split_note(note)[0])["form144_unchecked_90d"] == 0
    assert "Left out of the amounts" not in note
    assert "Form 144 filed 2024-08-30" in (vault / "Dashboard.md").read_text()
    source = (vault / "Sources" / "SEC Form 144 notices.md").read_text()
    assert "2023-05-01" in source and "ingest 144" in source
    assert sum(sync_vault(con, vault, AS_OF).written.values()) == 0


def test_an_indexed_window_without_notices_says_none(con, tmp_path):
    add_buy(con, CIK, "b1")
    load(con, {})
    sync_vault(con, tmp_path / "vault", AS_OF)
    note = (tmp_path / "vault" / "Companies" / "ACME.md").read_text()
    assert "No Form 144 notices were filed in the 90 days to 2024-09-03." in note


def test_ingest_144_is_a_manual_job_from_2023q2(con, monkeypatch, capsys):
    from types import SimpleNamespace
    from src import cli
    from tests.test_m13_nt8k_index import gz, headers
    accn, (form, filed, raw, seller) = notice(N1, date(2023, 8, 20))
    idx = {"QTR2": form_idx([idx_line("4", "OTHER Corp", 1, date(2023, 5, 1), "0000000001-23-000001")]),
           "QTR3": form_idx([idx_line("144", "ACME Corp", CIK, filed, accn)])}
    urls = []

    class Client:
        def get(self, url):
            return FakeGet({accn: raw})(url)

        def get_exact(self, url):
            urls.append(url)
            body = gz(idx[url.split("/")[-2]])
            return body, headers(body)
    monkeypatch.setattr(cli, "_client", Client)
    cli.ingest_144(con, SimpleNamespace(since=None, until="2023q3", limit=None))
    assert urls == ["https://www.sec.gov/Archives/edgar/full-index/2023/QTR2/form.gz",
                    "https://www.sec.gov/Archives/edgar/full-index/2023/QTR3/form.gz"]
    out = capsys.readouterr().out
    assert "144 2023q3: index, 1 lines" in out and "144: 1 filings loaded, 0 skipped, 0 failed" in out
    assert cli.INGEST_JOBS["144"] == [cli.ingest_144]
    assert cli.ingest_144 not in cli.INGEST_JOBS["all"]
    assert all("144" not in step for steps in cli.RUN_STEPS.values() for step in steps)


# --- review fixtures (Codex, LINE 2026-11-28) -------------------------------------------

@pytest.mark.parametrize("mod, table", [(f144, "form144"), (sched13, "sched13")])
def test_an_invalid_index_response_keeps_the_old_index_and_its_read_date(con, mod, table):
    """A successful HTTP body that is not a form.idx (an HTML page) read as 0 lines: it deleted
    the quarter's rows and advanced indexed_at, turning unknown counts into false zeros."""
    form = "144" if mod is f144 else "SCHEDULE 13G"
    mod.load_index(con, "2026q4", form_idx([idx_line(form, "ACME Corp", CIK, date(2026, 11, 20), N1)],
                                           through=date(2026, 11, 25)), now=datetime(2026, 11, 26))
    with pytest.raises(ValueError, match="form.idx"):
        mod.load_index(con, "2026q4", "<html><body>Request Rate Threshold Exceeded</body></html>",
                       now=datetime(2026, 11, 28))
    assert con.execute(f"SELECT accn FROM {table}_index").fetchall() == [(N1,)]
    assert con.execute(f"SELECT indexed_at FROM {table}_quarters").fetchall() == [(datetime(2026, 11, 26),)]


def test_a_valid_index_without_target_forms_is_an_empty_quarter(con):
    assert f144.load_index(con, "2024q3", form_idx([idx_line("4", "ACME Corp", CIK, date(2024, 8, 1), N1)])) == 0
    assert con.execute("SELECT quarter, lines FROM form144_quarters").fetchall() == [("2024q3", 0)]


def test_every_quarter_in_the_window_must_be_indexed(con):
    load(con, {}, quarters=("2025q1", "2025q3"))                     # 2025q2 never indexed
    def known(d):
        return con.execute(queries.form144_coverage_sql(), {"as_of": d}).fetchone()[0]
    assert known(date(2025, 7, 15)) is False                         # window from 2025-04-16
    assert known(date(2025, 9, 30)) is True                          # window from 2025-07-02: q3 only
    load(con, {}, quarters=("2025q2",))
    assert known(date(2025, 7, 15)) is True


def test_an_earlier_quarter_read_before_it_ended_is_incomplete(con):
    f144.load_index(con, "2024q2", form_idx([], through=date(2024, 6, 19)), now=datetime(2024, 6, 20))    # missing June 20-30
    f144.load_index(con, "2024q3", form_idx([], through=quarter_end("2024q3")))
    def known(d):
        return con.execute(queries.form144_coverage_sql(), {"as_of": d}).fetchone()[0]
    assert known(AS_OF) is False                                     # window from 2024-06-05
    assert known(date(2024, 9, 30)) is True                          # window from 2024-07-02


def test_pairing_reads_form4_as_amended_by_as_of(con):
    """A same-seller sale (Aug 21) hides the notice; its 4/A (Aug 25) replaces it with a gift,
    so from Aug 25 the notice is pending again (form4_effective, not raw rows)."""
    load(con, dict([notice(N1, date(2024, 8, 20), "120000", sale=date(2024, 8, 20))]))
    add_txn(con, "s1", SELLER, "2024-08-20", filed=date(2024, 8, 21))
    add_txn(con, "s1a", SELLER, "2024-08-20", code="G", shares=10_000, price=0, filed=date(2024, 8, 25))
    con.execute("UPDATE form4_transactions SET period_of_report = DATE '2024-08-20', "
                "form_type = CASE accn WHEN 's1a' THEN '4/A' ELSE '4' END WHERE accn IN ('s1', 's1a')")
    assert screen_rows(con, date(2024, 8, 20))["ACME"]["form144_pending_usd"] == 120_000
    assert screen_rows(con, date(2024, 8, 22))["ACME"]["form144_pending_usd"] == 0
    assert screen_rows(con, date(2024, 8, 26))["ACME"]["form144_pending_usd"] == 120_000


@pytest.mark.parametrize("src", ["form144", "sched13"])
def test_a_body_that_is_not_the_indexed_submission_fails_and_is_retried(con, src):
    """A 200 HTML body for one filing (b'<html>Temporary upstream error</html>') was ledgered as
    skipped for good and the window read 0 as known. It must fail, stay retryable and keep the
    count unknown until SEC serves the real submission."""
    html = b"<html>Temporary upstream error</html>"
    if src == "form144":
        accn, (form, filed, raw, seller) = notice(N1, date(2024, 8, 20))
        s, _ = load(con, {N1: (form, filed, html, seller)})
        assert (s.done, s.skipped, s.failed) == (0, 0, 1)
        assert screen_rows(con)["ACME"]["form144_90d_usd"] is None
        get = FakeGet({N1: raw})
        assert f144.fetch_filings(con, get).done == 1
        assert screen_rows(con)["ACME"]["form144_90d_usd"] == 120_000
    else:
        sched13.load_index(con, "2024q3", form_idx([idx_line("SCHEDULE 13G", "ACME Corp", CIK, date(2024, 8, 20), N1)],
                                                   through=quarter_end("2024q3")))
        s = sched13.fetch_filings(con, FakeGet({N1: html}))
        assert (s.done, s.skipped, s.failed) == (0, 0, 1)
    status, error = con.execute(f"SELECT status, error FROM {src}_filings WHERE accn = ?", [N1]).fetchone()
    assert status == ("done" if src == "form144" else "failed")
    if src == "sched13":
        assert "not the SEC submission" in error


def test_a_form4_sale_dated_after_its_filing_never_hides_a_notice(con):
    """A trade date after the filing date is a typo (2033 in a 2026 filing); the insider signals
    already drop it, and pairing must too."""
    load(con, dict([notice(N1, date(2024, 8, 30), "120000", sale=date(2024, 8, 30))]))
    add_txn(con, "s-typo", SELLER, "2033-08-30", filed=date(2024, 9, 3))
    assert screen_rows(con)["ACME"]["form144_pending_usd"] == 120_000


def test_a_submission_in_a_privacy_enhanced_envelope_is_accepted(con):
    """Filings to about 2010 (legacy 13D from 2001) open with a PEM envelope before <SEC-DOCUMENT>."""
    from src.ingestion.form_index import is_submission
    accn, (_, _, raw, _) = notice(N1, date(2024, 8, 20))
    pem = (b"-----BEGIN PRIVACY-ENHANCED MESSAGE-----\nProc-Type: 2001,MIC-CLEAR\n"
           b"Originator-Name: webmaster@www.sec.gov\nMIC-Info: RSA-MD5,RSA,\n QeqX84wOOySvjCnBg92B4Q==\n\n")
    assert is_submission(pem + raw, N1)
    assert not is_submission(pem + raw, N2)                          # another filing's body
    assert not is_submission(b"<html>Temporary upstream error</html>", N1)


@pytest.mark.parametrize("bad", ["NaN", "Infinity", "10000000000000000",
                                 "9999999999999999.995", "-9999999999999999.995",     # round to 1e16
                                 "1e40"])
def test_an_unrepresentable_value_fails_that_notice_only(con, bad):
    """Review C3: one notice with aggregateMarketValue NaN, Infinity or past DECIMAL(18, 2) raised
    at the batch insert, rolled back the valid notice too, and stopped every later run."""
    body = xml144(blocks=((10_000, bad, "08/21/2024"),))
    docs = dict([notice(N1, date(2024, 8, 20), "120000"),
                 (N2, ("144", date(2024, 8, 21), submission(N2, date(2024, 8, 21), body), SELLER2))])
    s, _ = load(con, docs)
    assert (s.done, s.skipped, s.failed) == (1, 0, 1)
    assert stored(con, N1)["market_value"] == 120_000 and stored(con, N2) is None
    (status, error), = con.execute("SELECT status, error FROM form144_filings WHERE accn = ?", [N2]).fetchall()
    assert status == "failed" and "market value" in error
    assert screen_rows(con, date(2024, 8, 20))["ACME"]["form144_90d_usd"] == 120_000   # before N2: known
    assert screen_rows(con)["ACME"]["form144_90d_usd"] is None                       # from N2: unknown


def test_a_truncated_submission_fails_and_is_retried(con):
    """Review C1 follow-through: a body cut before </XML> has the right header, so it passed the
    submission check and was skipped for good as "no Form 144 XML"."""
    accn, (form, filed, raw, seller) = notice(N1, date(2024, 8, 20))
    cut = raw[:raw.index(b"</XML>")]
    s, _ = load(con, {N1: (form, filed, cut, seller)})
    assert (s.done, s.skipped, s.failed) == (0, 0, 1)
    assert screen_rows(con)["ACME"]["form144_90d_usd"] is None
    assert f144.fetch_filings(con, FakeGet({N1: raw})).done == 1


def test_the_largest_storable_value_rounds_to_cents_and_loads(con):
    """Review C3 re-check: 9999999999999999.994 rounds half away from zero to ...99.99, which fits."""
    body = xml144(blocks=((10_000, "9999999999999999.994", "08/21/2024"),))
    docs = dict([notice(N1, date(2024, 8, 20), "120000"),
                 (N2, ("144", date(2024, 8, 21), submission(N2, date(2024, 8, 21), body), SELLER2))])
    s, _ = load(con, docs)
    assert (s.done, s.failed) == (2, 0)
    assert str(stored(con, N2)["market_value"]) == "9999999999999999.99"


# --- review C4 (Codex, round 3): a value far from units x close --------------------------
# Real data: TENB 0001974078-26-000416 states $4.1B for 12,000 units (close $40.76). Of 100,760
# notices with units and a prior close, 89 state more than 10x units x close and hold 17.5% of
# all notice dollars. The stored SEC amount is kept; the screen leaves it out of every sum and
# counts it, and the notice still counts as activity (sellers, pending).

BIG = "4100000000"                               # 12,000 units at $341,667 against a $12 close


def test_a_value_far_from_units_times_close_is_left_out_of_every_sum(con):
    load(con, dict([notice(N1, date(2024, 8, 30), "120000"),                            # normal peer
                    notice(N2, date(2024, 8, 30), BIG, seller=SELLER2, units=12_000),   # pending
                    notice(N3, date(2024, 8, 21), BIG, seller=503, units=12_000, plans=("01/15/2024",)),
                    notice(N4, date(2024, 8, 29), "1", seller=504)]))                  # 0.00001x
    assert str(stored(con, N2)["market_value"]) == "4100000000.00"                     # SEC amount kept
    r = screen_rows(con)["ACME"]
    assert r["form144_90d_usd"] == 120_000
    assert r["form144_planned_90d_usd"] is None
    assert r["form144_pending_usd"] == 120_000
    assert (r["form144_unchecked_90d"], r["form144_unchecked_usd"]) == (3, 2 * 4_100_000_000 + 1)
    assert r["form144_sellers_90d"] == 4 and r["form144_pending_notices"] == 3   # N1, N2, N4
    assert "form144_pending" in r["signals"]


def test_a_suspect_pending_notice_alone_still_signals_without_an_amount(con):
    load(con, dict([notice(N2, date(2024, 8, 30), BIG, seller=SELLER2, units=12_000)]))
    r = screen_rows(con)["ACME"]
    assert (r["form144_90d_usd"], r["form144_pending_usd"], r["form144_pending_notices"]) == (0, 0, 1)
    assert r["form144_unchecked_90d"] == 1
    assert "form144_pending" in r["signals"]


def test_a_value_without_a_close_in_the_30_days_to_filing_is_unchecked(con):
    """No comparable price: the newest close before 2024-08-14 is 2024-07-08, 37 days earlier;
    the 2024-08-15 close comes after the filing, so it is never used."""
    load(con, dict([notice(N1, date(2024, 8, 14), "120000", plans=("01/15/2024",))]))
    r = screen_rows(con)["ACME"]
    assert (r["form144_90d_usd"], r["form144_planned_90d_usd"], r["form144_unchecked_90d"]) == (0, None, 1)


def test_a_value_within_ten_times_units_at_close_counts(con):
    load(con, dict([notice(N1, date(2024, 8, 30), "1199999", seller=SELLER),            # 9.99999x
                    notice(N2, date(2024, 8, 30), "12001", seller=SELLER2)]))           # 0.100008x
    r = screen_rows(con)["ACME"]
    assert (r["form144_90d_usd"], r["form144_unchecked_90d"]) == (1_199_999 + 12_001, 0)


def test_no_form144_data_leaves_the_check_columns_unknown(con):
    r = screen_rows(con)["ACME"]
    assert (r["form144_unchecked_90d"], r["form144_unchecked_usd"], r["form144_pending_notices"]) == (None, None, None)


def test_the_note_names_left_out_notices_and_frontmatter_has_no_total(con, tmp_path):
    add_buy(con, CIK, "b1")
    load(con, dict([notice(N1, date(2024, 8, 30), "120000"),
                    notice(N2, date(2024, 8, 30), BIG, seller=SELLER2, units=12_000)]))
    sync_vault(con, tmp_path / "vault", AS_OF)
    note = (tmp_path / "vault" / "Companies" / "ACME.md").read_text()
    fm = dict(split_note(note)[0])
    assert (fm["form144_90d_usd"], fm["form144_unchecked_90d"]) == (None, 1)
    assert ("Form 144 notices of proposed sales filed in the 90 days to 2024-09-03: 2 sellers, $120k. "
            "Not on Form 4 yet and outside a plan: 2 notices, $120k.") in note
    assert ("Left out of the amounts, so they are incomplete: 1 notice stating $4.10B in all, more than "
            "10 times (or under a tenth of) its units at the last close in the 30 days to its filing, "
            "or with no such close.") in note


def test_an_old_index_snapshot_read_later_does_not_cover_later_dates(con):
    """Codex #61 C1, same flaw here (see test_m12_13dg)."""
    f144.load_index(con, "2024q2", form_idx([], through=date(2024, 6, 28)))
    f144.load_index(con, "2024q3", form_idx([idx_line("8-K", "OTHER CO", 999, date(2024, 7, 2), "x-1")]),
                    now=datetime(2024, 9, 4, 6))
    assert screen_rows(con)["ACME"]["form144_90d_usd"] is None
