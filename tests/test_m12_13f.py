"""M12-B6: 13F institutional holdings per quarter, informational only.

Live facts (SEC, 2026-11-27, project User-Agent):
- 54 data-set zips on sec.gov/data-research/sec-markets-data/form-13f-data-sets: 2013q2..2023q4
  by filing quarter, 01jan2024-29feb2024, then 3-month filing windows ending Feb/May/Aug/Nov.
  SUBMISSION filing dates span each window exactly (2013q3: 2013-07-01..09-30).
- TSV, tab-separated, no quoting, the same columns 2013-2026. Dates are DD-MON-YYYY.
- Jun-Aug 2026: 9,396 holdings reports, 504 combination reports, 1,952 notices; 262 RESTATEMENT
  and 144 NEW HOLDINGS amendments.
- Fails-to-deliver files (cnsfails, 2009-07..): "SETTLEMENT DATE|CUSIP|SYMBOL|QUANTITY (FAILS)|
  DESCRIPTION|PRICE", the only SEC file that pairs a CUSIP with a ticker.
"""
import io
import zipfile
from datetime import date, datetime
from pathlib import Path

import pytest

from src.db.schema import connect
from src.ingestion import form13f as f13
from src.obsidian.sync import sync_vault
from src.obsidian.writer import split_note
from tests.test_failure_modes import CIK
from tests.test_m4_screen import (AS_OF, add_buy, add_company, cheap_company, screen_rows, add_tied,
                                  assert_screen_unchanged, screen_list)

SUB_HEAD = "ACCESSION_NUMBER\tFILING_DATE\tSUBMISSIONTYPE\tCIK\tPERIODOFREPORT"
COVER_HEAD = ("ACCESSION_NUMBER\tREPORTCALENDARORQUARTER\tISAMENDMENT\tAMENDMENTNO\tAMENDMENTTYPE\tCONFDENIEDEXPIRED\t"
              "DATEDENIEDEXPIRED\tDATEREPORTED\tREASONFORNONCONFIDENTIALITY\tFILINGMANAGER_NAME\tFILINGMANAGER_STREET1\t"
              "FILINGMANAGER_STREET2\tFILINGMANAGER_CITY\tFILINGMANAGER_STATEORCOUNTRY\tFILINGMANAGER_ZIPCODE\tREPORTTYPE\t"
              "FORM13FFILENUMBER\tCRDNUMBER\tSECFILENUMBER\tPROVIDEINFOFORINSTRUCTION5\tADDITIONALINFORMATION")
INFO_HEAD = ("ACCESSION_NUMBER\tINFOTABLE_SK\tNAMEOFISSUER\tTITLEOFCLASS\tCUSIP\tFIGI\tVALUE\tSSHPRNAMT\tSSHPRNAMTTYPE\t"
             "PUTCALL\tINVESTMENTDISCRETION\tOTHERMANAGER\tVOTING_AUTH_SOLE\tVOTING_AUTH_SHARED\tVOTING_AUTH_NONE")
FTD_HEAD = "SETTLEMENT DATE|CUSIP|SYMBOL|QUANTITY (FAILS)|DESCRIPTION|PRICE"
ACME_CUSIP = "037833100"         # a valid check digit (AAPL's CUSIP, used here for ACME)


def dmy(d: date) -> str:
    return d.strftime("%d-%b-%Y").upper()


def zip13f(filings: list[dict]) -> bytes:
    """A data-set zip. Each filing: accn, filed, type, filer, period, amend (type or ""), isamend
    ("Y", or "" as most real originals leave it), amend_no, report ("13F HOLDINGS REPORT" by
    default), rows [(cusip, shares, "SH"/"PRN", putcall[, title of class])]."""
    sub, cov, info = [SUB_HEAD], [COVER_HEAD], [INFO_HEAD]
    sk = 1
    for f in filings:
        sub.append(f"{f['accn']}\t{dmy(f['filed'])}\t{f['type']}\t{f['filer']:010d}\t{dmy(f['period'])}")
        amend = f.get("amend", "")
        isamend = f.get("isamend", "Y" if amend else "")
        cov.append("\t".join([f["accn"], dmy(f["period"]), isamend, str(f.get("amend_no", 1)) if isamend else "", amend,
                              "", "", "",
                              "", f"MANAGER {f['filer']}", "1 MAIN ST", "", "CITY", "NY", "10001",
                              f.get("report", "13F HOLDINGS REPORT"), "028-00001", "", "", "N", ""]))
        for cusip, shares, kind, putcall, *more in f.get("rows", []):
            title, value = (more[0] if more else "COM"), (more[1] if len(more) > 1 else shares * 12)
            info.append("\t".join([f["accn"], str(sk), "ACME CORP", title, cusip, "",
                                   str(value), str(shares),
                                   kind, putcall, "SOLE", "", str(shares), "0", "0"]))
            sk += 1
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for name, lines in (("SUBMISSION.tsv", sub), ("COVERPAGE.tsv", cov), ("INFOTABLE.tsv", info),
                            ("SUMMARYPAGE.tsv", ["ACCESSION_NUMBER\tOTHERINCLUDEDMANAGERSCOUNT\tTABLEENTRYTOTAL\t"
                                                 "TABLEVALUETOTAL\tISCONFIDENTIALOMITTED"])):
            z.writestr(name, "\n".join(lines) + "\n")
    return buf.getvalue()


def zipftd(rows: list[tuple[date, str, str, str]]) -> bytes:
    lines = [FTD_HEAD] + [f"{d:%Y%m%d}|{c}|{s}|100|{desc}|1.00" for d, c, s, desc in rows]
    lines.append("Trailer record count " + str(len(rows)))
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("cnsfails.txt", "\n".join(lines) + "\n")
    return buf.getvalue()


def hr(accn, filer, filed, period, rows, type_="13F-HR", amend="", report="13F HOLDINGS REPORT", **kw):
    return {"accn": accn, "filer": filer, "filed": filed, "period": period, "rows": rows, "type": type_,
            "amend": amend, "report": report, **kw}


class FakeSec:
    """Stands in for Form13fClient: named zips served by URL, written to dest like SecClient.download."""
    BASE = "https://www.sec.gov/files/structureddata/data/form-13f-data-sets/"
    FTD = "https://www.sec.gov/files/data/fails-deliver-data/"

    def __init__(self, windows: dict[str, bytes], ftd: dict[str, bytes] | None = None):
        self.zips = {self.BASE + k: v for k, v in windows.items()} | {self.FTD + k: v for k, v in (ftd or {}).items()}
        self.fetched = []

    def windows(self) -> list[str]:
        return [u for u in self.zips if u.startswith(self.BASE)]

    def ftd_files(self) -> list[str]:
        return [u for u in self.zips if u.startswith(self.FTD)]

    def download(self, url: str, dest: Path) -> dict:
        self.fetched.append(url.rsplit("/", 1)[1])
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(self.zips[url])
        return {"path": str(dest), "sha256": "x" * 64, "bytes": len(self.zips[url]), "changed": True}


Q1, Q2 = date(2024, 3, 31), date(2024, 6, 30)
D1, D2 = date(2024, 5, 15), date(2024, 8, 14)            # their deadlines


def two_quarters() -> dict[str, bytes]:
    """Q1 2024: managers 1-3 hold ACME. Q2 2024: 1 keeps, 2 sells out, 4 buys (filed Q1 too),
    5 is new to 13F (no Q1 report), 3 files late."""
    q1 = zip13f([hr("0000000001-24-000001", 1, date(2024, 5, 1), Q1, [(ACME_CUSIP, 100, "SH", "")]),
                 hr("0000000002-24-000001", 2, date(2024, 5, 2), Q1, [(ACME_CUSIP, 200, "SH", "")]),
                 hr("0000000003-24-000001", 3, date(2024, 5, 3), Q1, [(ACME_CUSIP, 300, "SH", "")]),
                 hr("0000000004-24-000001", 4, date(2024, 5, 4), Q1, [("999999999", 1, "SH", "")])])
    q2 = zip13f([hr("0000000001-24-000002", 1, date(2024, 8, 1), Q2, [(ACME_CUSIP, 110, "SH", "")]),
                 hr("0000000002-24-000002", 2, date(2024, 8, 2), Q2, [("999999999", 5, "SH", "")]),
                 hr("0000000004-24-000002", 4, date(2024, 8, 3), Q2, [(ACME_CUSIP, 400, "SH", "")]),
                 hr("0000000005-24-000001", 5, date(2024, 8, 5), Q2, [(ACME_CUSIP, 500, "SH", "")]),
                 hr("0000000003-24-000002", 3, date(2024, 8, 20), Q2, [(ACME_CUSIP, 300, "SH", "")])])
    return {"01mar2024-31may2024_form13f.zip": q1, "01jun2024-31aug2024_form13f.zip": q2}


def ftd_acme(symbol="ACME") -> dict[str, bytes]:
    return {"cnsfails202407a.zip": zipftd([(date(2024, 7, 1), ACME_CUSIP, symbol, "ACME CORP COM")])}


def quarter(con, period, cusip=ACME_CUSIP):
    r = con.execute("SELECT holders, shares, known_at FROM form13f_quarters "
                    "WHERE period = ? AND cusip = ?", [period, cusip]).fetchall()
    return r[0] if r else None


@pytest.fixture
def con():
    c = connect(":memory:")
    add_company(c, CIK, "ACME", cheap_company())             # 1,000,000 shares, close 12
    return c


def load(con, tmp_path, windows=None, ftd=None):
    return f13.load(con, FakeSec(two_quarters() if windows is None else windows, ftd_acme() if ftd is None else ftd),
                    tmp_path / "13f", now=datetime(2026, 11, 27, 12))


# --- dates ----------------------------------------------------------------------------

@pytest.mark.parametrize("period, due", [
    (date(2026, 6, 30), date(2026, 8, 14)), (date(2024, 3, 31), date(2024, 5, 15)),
    (date(2023, 9, 30), date(2023, 11, 14)),
    (date(2025, 12, 31), date(2026, 2, 17)),       # Sat Feb 14, Mon Feb 16 Presidents Day
    (date(2026, 12, 31), date(2027, 2, 16)),       # Sun Feb 14, Mon Feb 15 Presidents Day
    (date(2024, 12, 31), date(2025, 2, 14)),       # a Friday
    (date(2025, 3, 31), date(2025, 5, 15)), (date(2021, 6, 30), date(2021, 8, 16)),   # Sat Aug 14
])
def test_the_deadline_is_45_days_after_the_quarter_rolled_to_a_business_day(period, due):
    assert f13.deadline(period) == due


@pytest.mark.parametrize("name, start, end, home", [
    ("2013q3_form13f.zip", date(2013, 7, 1), date(2013, 9, 30), date(2013, 6, 30)),
    ("2023q1_form13f.zip", date(2023, 1, 1), date(2023, 3, 31), date(2022, 12, 31)),
    ("01jan2024-29feb2024_form13f.zip", date(2024, 1, 1), date(2024, 2, 29), date(2023, 12, 31)),
    ("01mar2024-31may2024_form13f.zip", date(2024, 3, 1), date(2024, 5, 31), date(2024, 3, 31)),
    ("01dec2025-28feb2026_form13f.zip", date(2025, 12, 1), date(2026, 2, 28), date(2025, 12, 31)),
])
def test_each_window_holds_exactly_one_quarter_up_to_its_deadline(name, start, end, home):
    assert f13.window_dates(name) == (start, end)
    assert f13.home_period(start, end) == home


def test_an_unknown_window_name_is_refused():
    with pytest.raises(f13.Form13fError, match="window"):
        f13.window_dates("form13f_latest.zip")


# --- quarter aggregates ---------------------------------------------------------------

def test_a_quarter_counts_holders_and_shares_filed_by_its_deadline(con, tmp_path):
    s = load(con, tmp_path)
    assert s.windows == 2 and s.failed == 0
    assert quarter(con, Q1) == (3, 600, D1)
    early = screen_rows(con, date(2024, 8, 13))["ACME"]       # Q1: no earlier quarter loaded
    assert (early["inst_holders_new"], early["inst_holders_exited"]) == (None, None)
    # Q2: 1, 4 and 5 hold (3 filed after Aug 14 and is left out).
    assert quarter(con, Q2) == (3, 1010, D2)
    # Among managers with a report in both quarters (1, 2, 4): 4 is new, 2 left. 5 is not "new".
    r = screen_rows(con)["ACME"]
    assert (r["inst_holders_new"], r["inst_holders_exited"]) == (1, 1)
    p = con.execute("SELECT filers, notices, restatements, new_holdings, late, deadline FROM form13f_periods "
                    "WHERE period = ?", [Q2]).fetchall()[0]
    assert p == (4, 0, 0, 0, 1, D2)


def test_a_line_whose_price_is_far_from_the_others_is_dropped_and_counted(con, tmp_path):
    """Live Jun-Aug 2026: one filer reports 6.4B AAPL shares worth $22M ($0.0035 a share against a
    median of $289.36), another 89M MTD shares. Every filer prices at the same quarter end, so a
    line off the CUSIP's median price by more than half a decade (3.2x) is dropped, unless it is
    that close to 1,000x off: value in thousands (before 2023-01-03, or a filer that kept the
    unit)."""
    q = zip13f([hr("0000000001-24-000001", 1, date(2024, 5, 1), Q1, [(ACME_CUSIP, 100, "SH", "", "COM", 1200)]),
                hr("0000000002-24-000001", 2, date(2024, 5, 1), Q1, [(ACME_CUSIP, 200, "SH", "", "COM", 2400)]),
                hr("0000000003-24-000001", 3, date(2024, 5, 1), Q1, [(ACME_CUSIP, 300, "SH", "", "COM", 3)]),     # thousands
                hr("0000000004-24-000001", 4, date(2024, 5, 1), Q1, [(ACME_CUSIP, 9_000_000, "SH", "", "COM", 1300)]),
                hr("0000000005-24-000001", 5, date(2024, 5, 1), Q1, [(ACME_CUSIP, 50, "SH", "", "COM", 0)]),    # no value
                hr("0000000006-24-000001", 6, date(2024, 5, 1), Q1, [(ACME_CUSIP, 10, "SH", "", "COM", 120)]),
                hr("0000000007-24-000001", 7, date(2024, 5, 1), Q1, [(ACME_CUSIP, 10, "SH", "", "COM", 120)]),
                # Live CTVA: 139.8M shares worth $1.65M, 1.4e-4 of the median price: not thousands.
                hr("0000000008-24-000001", 8, date(2024, 5, 1), Q1, [(ACME_CUSIP, 1_000_000, "SH", "", "COM", 1680)])])
    load(con, tmp_path, {"01mar2024-31may2024_form13f.zip": q})
    assert quarter(con, Q1)[:2] == (6, 670)
    assert con.execute("SELECT outlier_rows, outlier_filers FROM form13f_periods").fetchall()[0] == (2, 2)


def test_a_line_kept_as_thousands_from_a_filing_whose_other_lines_are_outliers_is_dropped(con, tmp_path):
    """Review C1. Live Jun-Aug 2026, XXEC, Inc. (CIK 1828822): 19 of its 23 lines are 1e-4..1e-6 of the
    median price and dropped. 187.2M GNTX shares worth $7.7M (1.6e-3 of the median) and 77.3M
    HTFL shares (1.1e-3) fall in the 1,000x band and are kept: GNTX 392.5M 13F shares against
    205.3M outstanding (inst_pct 1.91; 1.00 without that line)."""
    other = "594918104"
    rows = [hr(f"000000000{i}-24-000001", i, date(2024, 5, 1), Q1,
               [(ACME_CUSIP, 100 * i, "SH", "", "COM", 1200 * i), (other, 10 * i, "SH", "", "COM", 4000 * i)])
            for i in range(1, 5)]
    rows.append(hr("0000000009-24-000001", 9, date(2024, 5, 1), Q1,
                   [(ACME_CUSIP, 1_000_000, "SH", "", "COM", 12_000),       # 1e-3 of $12: shares x1000
                    (other, 4_000_000, "SH", "", "COM", 400)]))             # 1e-7 of $400: dropped
    load(con, tmp_path, {"01mar2024-31may2024_form13f.zip": zip13f(rows)})
    assert quarter(con, Q1)[:2] == (4, 1000)
    assert con.execute("SELECT outlier_rows, outlier_filers FROM form13f_periods").fetchall()[0] == (2, 1)


def test_a_cusip_whose_median_is_in_thousands_keeps_its_dollar_and_thousands_holders(con, tmp_path):
    """Review C4. Live UPWK (91688F104) 2023-03-31: many managers still reported value in thousands,
    so the CUSIP's raw median sat in thousands. Dollar filers' lines were +3 off it and thousands
    filers' 0, against their own units: 210 managers fell to 4. Each filing's unit is set first,
    its values rescaled to dollars, then the medians recomputed."""
    x, y, z = ACME_CUSIP, "594918104", "02079K305"
    def f(i, unit):           # unit 1: dollars, 1000: thousands; price 12 for X, 40 for Y, 90 for Z
        return hr(f"00000000{i:02d}-24-000001", i, date(2024, 5, 1), Q1,
                  [(x, 100, "SH", "", "COM", 100 * 12 // unit), (y, 100, "SH", "", "COM", 100 * 40 // unit),
                   (z, 100, "SH", "", "COM", 100 * 90 // unit)])
    rows = [f(i, 1000) for i in (1, 2, 3)] + [f(i, 1) for i in (4, 5)]
    rows += [hr(f"00000000{i:02d}-24-000001", i, date(2024, 5, 1), Q1,
                [(y, 100, "SH", "", "COM", 4000), (z, 100, "SH", "", "COM", 9000)]) for i in range(6, 11)]
    load(con, tmp_path, {"01mar2024-31may2024_form13f.zip": zip13f(rows)})
    assert quarter(con, Q1)[:2] == (5, 500)
    assert con.execute("SELECT outlier_rows, outlier_filers FROM form13f_periods").fetchall()[0] == (0, 0)


def test_a_report_dropped_whole_is_absent_not_a_manager_that_sold_out(con, tmp_path):
    """Review C1 fix: a report dropped whole is unknown, so its manager is neither in the quarter
    nor among the managers that left."""
    other = "594918104"
    good = [hr(f"000000000{i}-24-00000{q}", i, date(2024, 5 + 3 * (q - 1), 1), per,
               [(ACME_CUSIP, 100 * i, "SH", "", "COM", 1200 * i), (other, 10 * i, "SH", "", "COM", 4000 * i)])
            for i in range(1, 4) for q, per in ((1, Q1), (2, Q2))]
    q1 = [f for f in good if f["period"] == Q1] + [hr("0000000009-24-000001", 9, date(2024, 5, 1), Q1,
                                                    [(ACME_CUSIP, 50, "SH", "", "COM", 600)])]
    q2 = [f for f in good if f["period"] == Q2] + [hr("0000000009-24-000002", 9, date(2024, 8, 1), Q2,
                                                    [(ACME_CUSIP, 50_000_000, "SH", "", "COM", 600)])]
    load(con, tmp_path, {"01mar2024-31may2024_form13f.zip": zip13f(q1), "01jun2024-31aug2024_form13f.zip": zip13f(q2)})
    r = screen_rows(con)["ACME"]
    assert (r["inst_holders"], r["inst_holders_new"], r["inst_holders_exited"]) == (3, 0, 0)


def test_a_quarter_without_on_time_reports_is_never_read(con, tmp_path):
    """Live: the first zip (2013q2) has no Q1 2013 report filed by 2013-05-15; SEC's data sets
    begin with the XML filings. Such a quarter is stored but not shown as 0 holders."""
    q = zip13f([hr("0000000001-24-000001", 1, date(2024, 5, 20), Q1, [(ACME_CUSIP, 100, "SH", "")])])
    load(con, tmp_path, {"01mar2024-31may2024_form13f.zip": q})
    assert con.execute("SELECT filers, late FROM form13f_periods").fetchall() == [(0, 1)]
    r = screen_rows(con)["ACME"]
    assert r["inst_period"] is None and r["inst_holders"] is None


def test_a_restatement_replaces_and_a_new_holdings_amendment_adds(con, tmp_path):
    q = zip13f([
        hr("0000000001-24-000001", 1, date(2024, 5, 1), Q1, [(ACME_CUSIP, 100, "SH", "")]),
        hr("0000000001-24-000009", 1, date(2024, 5, 10), Q1, [(ACME_CUSIP, 150, "SH", "")],
           type_="13F-HR/A", amend="RESTATEMENT"),
        hr("0000000001-24-000010", 1, date(2024, 5, 12), Q1, [("594918104", 7, "SH", "")],
           type_="13F-HR/A", amend="NEW HOLDINGS"),
        hr("0000000001-24-000011", 1, date(2024, 5, 20), Q1, [(ACME_CUSIP, 999, "SH", "")],   # after the deadline
           type_="13F-HR/A", amend="RESTATEMENT"),
        # Manager 2 files two originals: the newest stands alone, never the sum.
        hr("0000000002-24-000001", 2, date(2024, 5, 1), Q1, [(ACME_CUSIP, 40, "SH", "")]),
        hr("0000000002-24-000002", 2, date(2024, 5, 3), Q1, [(ACME_CUSIP, 50, "SH", "")]),
        # A new-holdings amendment filed before a later restatement is replaced with it.
        hr("0000000006-24-000001", 6, date(2024, 5, 1), Q1, [(ACME_CUSIP, 10, "SH", "")]),
        hr("0000000006-24-000002", 6, date(2024, 5, 2), Q1, [(ACME_CUSIP, 5, "SH", "")],
           type_="13F-HR/A", amend="NEW HOLDINGS"),
        hr("0000000006-24-000003", 6, date(2024, 5, 3), Q1, [(ACME_CUSIP, 12, "SH", "")],
           type_="13F-HR/A", amend="RESTATEMENT"),
        hr("0000000007-24-000001", 7, date(2024, 5, 1), Q1, [], type_="13F-NT", report="13F NOTICE"),
    ])
    load(con, tmp_path, {"01mar2024-31may2024_form13f.zip": q})
    assert quarter(con, Q1)[:2] == (3, 150 + 50 + 12)
    assert quarter(con, Q1, "594918104")[:2] == (1, 7)
    p = con.execute("SELECT filers, notices, restatements, new_holdings, late FROM form13f_periods").fetchall()[0]
    assert p == (3, 1, 2, 2, 1)


def test_only_share_rows_count_never_options_or_principal_amounts(con, tmp_path):
    q = zip13f([hr("0000000001-24-000001", 1, date(2024, 5, 1), Q1,
                   [(ACME_CUSIP, 100, "SH", ""), (ACME_CUSIP, 100, "SH", ""),       # two lines, one position
                    (ACME_CUSIP, 900, "SH", "Put"), (ACME_CUSIP, 800, "SH", "CALL"),
                    (ACME_CUSIP, 5_000, "PRN", "")]),
                hr("0000000002-24-000001", 2, date(2024, 5, 1), Q1, [(ACME_CUSIP, 70, "SH", "Call")])])
    load(con, tmp_path, {"01mar2024-31may2024_form13f.zip": q})
    assert quarter(con, Q1)[:2] == (1, 200)                    # manager 2 holds only an option


def test_a_quarter_filed_in_the_wrong_window_is_refused_and_retried(con, tmp_path):
    # A Q2 report inside the Mar-May window cannot be: the window's quarter is Q1.
    bad = zip13f([hr("0000000001-24-000001", 1, date(2024, 5, 1), Q1, [(ACME_CUSIP, 1, "SH", "")]),
                  hr("0000000001-24-000002", 1, date(2024, 2, 1), Q2, [(ACME_CUSIP, 1, "SH", "")])])
    s = load(con, tmp_path, {"01mar2024-31may2024_form13f.zip": bad})
    assert s.failed == 1 and "outside" in s.errors[0]
    assert con.execute("SELECT count(*) FROM form13f_quarters").fetchall()[0][0] == 0


def test_each_zip_is_loaded_once_and_deleted_and_a_replay_fetches_nothing(con, tmp_path):
    load(con, tmp_path)
    n = con.execute("SELECT count(*) FROM form13f_quarters").fetchall()[0][0]
    fake = FakeSec(two_quarters(), ftd_acme())
    s = f13.load(con, fake, tmp_path / "13f")
    assert fake.fetched == [] and s.windows == 0 and s.ftd_files == 0
    assert con.execute("SELECT count(*) FROM form13f_quarters").fetchall()[0][0] == n
    assert not list((tmp_path / "13f").glob("*.zip")) and not list((tmp_path / "13f").glob("**/*.tsv"))


def test_windows_load_in_date_order_so_changes_see_the_quarter_before(con, tmp_path):
    w = two_quarters()
    later_first = dict(reversed(list(w.items())))
    load(con, tmp_path, later_first)
    r = screen_rows(con)["ACME"]
    assert (r["inst_holders_new"], r["inst_holders_exited"]) == (1, 1)


def test_amendments_are_read_from_the_cover_page_not_the_submission_type(con, tmp_path):
    """Review (B6 design, 1): ISAMENDMENT is empty on most real originals, and one real 13F-HR is
    ISAMENDMENT Y / NEW HOLDINGS. An amendment without a type is counted and left out."""
    q = zip13f([
        hr("0000000001-24-000001", 1, date(2024, 5, 1), Q1, [(ACME_CUSIP, 100, "SH", "")]),
        hr("0000000001-24-000002", 1, date(2024, 5, 2), Q1, [(ACME_CUSIP, 30, "SH", "")],
           type_="13F-HR", amend="NEW HOLDINGS", isamend="Y"),
        hr("0000000001-24-000003", 1, date(2024, 5, 3), Q1, [(ACME_CUSIP, 999, "SH", "")],
           type_="13F-HR/A", amend="", isamend="Y"),
        hr("0000000002-24-000001", 2, date(2024, 5, 1), Q1, [(ACME_CUSIP, 5, "SH", "")], isamend="N"),
    ])
    load(con, tmp_path, {"01mar2024-31may2024_form13f.zip": q})
    assert quarter(con, Q1)[:2] == (2, 135)
    p = con.execute("SELECT filers, restatements, new_holdings, other_amendments FROM form13f_periods").fetchall()[0]
    assert p == (2, 0, 1, 1)


@pytest.mark.parametrize("flip", [False, True])
def test_same_day_amendments_follow_the_amendment_number_not_the_accession(con, tmp_path, flip):
    """Review (B6 design, 2): accession numbers are not chronological across filing agents."""
    fs = [hr("0000000001-24-000001", 1, date(2024, 5, 1), Q1, [(ACME_CUSIP, 100, "SH", "")]),
          hr("0000000009-24-000005", 1, date(2024, 5, 9), Q1, [(ACME_CUSIP, 111, "SH", "")],
             type_="13F-HR/A", amend="RESTATEMENT", amend_no=1),
          hr("0000000003-24-000001", 1, date(2024, 5, 9), Q1, [(ACME_CUSIP, 222, "SH", "")],
             type_="13F-HR/A", amend="RESTATEMENT", amend_no=2),
          hr("0000000002-24-000001", 1, date(2024, 5, 9), Q1, [("594918104", 1, "SH", "")],
             type_="13F-HR/A", amend="NEW HOLDINGS", amend_no=3),
          hr("0000000008-24-000001", 1, date(2024, 5, 9), Q1, [("594918104", 50, "SH", "")],
             type_="13F-HR/A", amend="NEW HOLDINGS", amend_no=1)]       # before restatement no. 2
    load(con, tmp_path, {"01mar2024-31may2024_form13f.zip": zip13f(fs[::-1] if flip else fs)})
    assert quarter(con, Q1)[:2] == (1, 222)
    assert quarter(con, Q1, "594918104")[:2] == (1, 1)


def test_cusips_are_upper_cased_and_bad_ones_counted(con, tmp_path):
    """Review (B6 design, 3): 6,986 real SH rows in Jun-Aug 2026 had lower-case CUSIPs. A CUSIP
    that is not 9 characters or fails its check digit is counted (it can never map)."""
    q = zip13f([hr("0000000001-24-000001", 1, date(2024, 5, 1), Q1,
                   [("12345678a", 1, "SH", ""), ("12345", 1, "SH", ""), ("037833109", 1, "SH", "")]),
                hr("0000000002-24-000001", 2, date(2024, 5, 1), Q1, [("12345678A", 2, "SH", "")])])
    load(con, tmp_path, {"01mar2024-31may2024_form13f.zip": q})
    assert quarter(con, Q1, "12345678A")[:2] == (2, 3)
    assert con.execute("SELECT bad_cusip_rows FROM form13f_periods").fetchall()[0][0] == 4


@pytest.mark.parametrize("cusip, ok", [("037833100", True), ("594918104", True), ("38259P508", True),
                                       ("037833109", False), ("12345678A", False), ("0378331", False)])
def test_cusip_check_digit(cusip, ok):
    assert f13.valid_cusip(cusip) is ok


def test_a_report_for_another_quarter_filed_on_time_in_this_window_is_counted(con, tmp_path):
    """Review (B6 design, 1): every report filed by its deadline should sit in its quarter's own
    zip; one that does not would be lost, so it is counted (0 on real data is the check)."""
    q = zip13f([hr("0000000001-24-000001", 1, date(2024, 5, 1), Q1, [(ACME_CUSIP, 1, "SH", "")]),
                hr("0000000002-24-000001", 2, date(2024, 5, 31), date(2024, 5, 31), [(ACME_CUSIP, 1, "SH", "")])])
    load(con, tmp_path, {"01mar2024-31may2024_form13f.zip": q})
    assert con.execute("SELECT elsewhere FROM form13f_periods").fetchall()[0][0] == 1


def test_loading_the_zips_in_reverse_order_gives_the_same_tables(tmp_path):
    """Review (B6 design, 5): a quarter's rows depend only on its zip and the one before."""
    def tables(order, d):
        c = connect(":memory:")
        w = two_quarters()
        names = list(w)[::-1] if order else list(w)
        for n in names:                                   # one run per zip, in the given order
            f13.load(c, FakeSec({n: w[n]}, ftd_acme()), d, now=datetime(2026, 11, 27, 12))
        return (c.execute("SELECT * FROM form13f_quarters ORDER BY ALL").fetchall(),
                c.execute("SELECT * EXCLUDE (loaded_at) FROM form13f_periods ORDER BY ALL").fetchall())
    rev, fwd = tables(True, tmp_path / "a"), tables(False, tmp_path / "b")
    assert rev == fwd
    assert any(r[4] is not None for r in fwd[0])           # Q2's new/exited were counted


# --- CUSIP to company ---------------------------------------------------------------

def test_fails_to_deliver_files_give_each_cusip_its_symbols(con, tmp_path):
    ftd = {"cnsfails202406b.zip": zipftd([(date(2024, 6, 20), ACME_CUSIP, "ACM", "ACME CORP"),
                                          (date(2024, 6, 21), ACME_CUSIP, "ACM", "ACME CORP")]),
           "cnsfails202407a.zip": zipftd([(date(2024, 7, 1), ACME_CUSIP, "ACME", "ACME CORP COM")])}
    s = load(con, tmp_path, {}, ftd)
    assert s.ftd_files == 2
    rows = con.execute("SELECT cusip, symbol, first_seen, last_seen FROM cusip_symbols ORDER BY symbol").fetchall()
    assert rows == [(ACME_CUSIP, "ACM", date(2024, 6, 20), date(2024, 6, 21)),
                    (ACME_CUSIP, "ACME", date(2024, 7, 1), date(2024, 7, 1))]


# --- screen ------------------------------------------------------------------------

def test_a_same_ticker_cusip_change_keeps_the_history(con, tmp_path):
    """Review (B6 design, 4): a reverse split or reorganisation changes the CUSIP, not the ticker."""
    old = "594918104"
    w = {"01mar2024-31may2024_form13f.zip": zip13f([hr("0000000001-24-000001", 1, date(2024, 5, 1), Q1,
                                                       [(old, 70, "SH", "")])]),
         "01jun2024-31aug2024_form13f.zip": zip13f([hr("0000000001-24-000002", 1, date(2024, 8, 1), Q2,
                                                       [(ACME_CUSIP, 80, "SH", "")])])}
    ftd = {"cnsfails202301a.zip": zipftd([(date(2023, 1, 5), old, "ACME", "ACME CORP"),
                                          (date(2024, 4, 20), old, "ACME", "ACME CORP")]),
           "cnsfails202405a.zip": zipftd([(date(2024, 5, 1), ACME_CUSIP, "ACME", "ACME CORP NEW")])}
    load(con, tmp_path, w, ftd)
    assert screen_rows(con, date(2024, 6, 3))["ACME"]["inst_holders"] == 1          # Q1, the old CUSIP
    r = screen_rows(con)["ACME"]
    assert r["inst_period"] == Q2 and r["inst_pct"] == pytest.approx(80 / 1_000_000)


def test_an_old_issuer_under_a_reused_ticker_never_maps_to_the_new_company(con, tmp_path):
    """The old CUSIP was last seen in 2015; the company's prices start 2024-01-02 and its own
    CUSIP is first seen 2024-07-01. Q1 2024 is the new company's, not the old issuer's."""
    w = {"01mar2024-31may2024_form13f.zip": zip13f([
        hr("0000000001-24-000001", 1, date(2024, 5, 1), Q1, [(ACME_CUSIP, 70, "SH", "")]),
        hr("0000000002-24-000001", 2, date(2024, 5, 1), Q1, [("594918104", 9, "SH", "")])])}
    ftd = {"cnsfails201501a.zip": zipftd([(date(2015, 1, 5), "594918104", "ACME", "OLD ACME MINING")]),
           "cnsfails202407a.zip": zipftd([(date(2024, 7, 1), ACME_CUSIP, "ACME", "ACME CORP")])}
    load(con, tmp_path, w, ftd)
    r = screen_rows(con)["ACME"]          # Q1 is the newest quarter loaded; shares are known by AS_OF
    assert r["inst_period"] == Q1 and r["inst_holders"] == 1 and r["inst_pct"] == pytest.approx(70 / 1_000_000)


def test_a_same_ticker_cusip_change_makes_no_new_or_exited_holders(con, tmp_path):
    """Review C2. Live: after a CUSIP change the company's holders under the new CUSIP are a median
    94% "new" (baseline 12.9%), with ~0 exited: HON 2026-06-30 1,902 new of 1,988; LRCX 2024-12-31
    1,244 of 1,501; GE 2021-09-30 1,283 of 1,383 (525 company-quarters with 20+ holders)."""
    old = "594918104"
    w = {"01mar2024-31may2024_form13f.zip": zip13f([hr("0000000001-24-000001", 1, date(2024, 5, 1), Q1,
                                                       [(old, 70, "SH", "")])]),
         "01jun2024-31aug2024_form13f.zip": zip13f([hr("0000000001-24-000002", 1, date(2024, 8, 1), Q2,
                                                       [(ACME_CUSIP, 80, "SH", "")])])}
    ftd = {"cnsfails202301a.zip": zipftd([(date(2023, 1, 5), old, "ACME", "ACME CORP"),
                                          (date(2024, 4, 20), old, "ACME", "ACME CORP")]),
           "cnsfails202405a.zip": zipftd([(date(2024, 5, 1), ACME_CUSIP, "ACME", "ACME CORP NEW")])}
    load(con, tmp_path, w, ftd)
    r = screen_rows(con)["ACME"]
    assert r["inst_period"] == Q2 and r["inst_holders"] == 1
    assert (r["inst_holders_new"], r["inst_holders_exited"]) == (0, 0)      # manager 1 held it all along


def test_a_cusip_that_left_the_ticker_never_stands_for_the_company_before_it(con, tmp_path):
    """Review C3. Live META (CIK 1326801): the Roundhill Metaverse ETF (53656F417) traded as META
    2021-07..2022-01, then METV. It is the first CUSIP under META, so it was valid from year 1 to
    2022-04-30: Meta's 2013-06..2022-03 quarters read the ETF (2022-03-31: 84 holders, 4.5M shares;
    Meta's own 30303M102, under FB until 2022-06: 3,069 holders, 1.65B shares)."""
    etf = "594918104"
    w = {"01mar2024-31may2024_form13f.zip": zip13f([
        hr("0000000001-24-000001", 1, date(2024, 5, 1), Q1, [(ACME_CUSIP, 70, "SH", "")]),
        hr("0000000002-24-000001", 2, date(2024, 5, 1), Q1, [(ACME_CUSIP, 30, "SH", "")]),
        hr("0000000003-24-000001", 3, date(2024, 5, 1), Q1, [(etf, 9, "SH", "")])])}
    ftd = {"cnsfails202306a.zip": zipftd([(date(2023, 6, 5), etf, "ACME", "ROUNDHILL ACME ETF"),
                                          (date(2023, 6, 6), ACME_CUSIP, "OLDT", "ACME CORP")]),
           "cnsfails202401b.zip": zipftd([(date(2024, 1, 31), etf, "ACME", "ROUNDHILL ACME ETF")]),
           "cnsfails202402a.zip": zipftd([(date(2024, 2, 5), etf, "ACMV", "ROUNDHILL ACME ETF")]),
           "cnsfails202405b.zip": zipftd([(date(2024, 5, 31), ACME_CUSIP, "OLDT", "ACME CORP")]),
           "cnsfails202406a.zip": zipftd([(date(2024, 6, 3), ACME_CUSIP, "ACME", "ACME CORP")])}
    load(con, tmp_path, w, ftd)
    r = screen_rows(con, date(2024, 6, 3))["ACME"]                # Q1, read after May 15
    assert r["inst_period"] == Q1 and r["inst_holders"] == 2


def test_an_old_cusip_briefly_under_a_temporary_symbol_still_carries_the_history(con, tmp_path):
    """Live HON (C2/C3 re-check): at its 2026 CUSIP change, fails-to-deliver list the old CUSIP
    438516106 under HONZZZZ for 15 days after its last HON day (LRCX: LRCXXXXX, 1 day). It did not
    move to another security, so Q1 still reads it and nobody is new."""
    old = "594918104"
    w = {"01mar2024-31may2024_form13f.zip": zip13f([hr("0000000001-24-000001", 1, date(2024, 5, 1), Q1,
                                                       [(old, 70, "SH", "")])]),
         "01jun2024-31aug2024_form13f.zip": zip13f([hr("0000000001-24-000002", 1, date(2024, 8, 1), Q2,
                                                       [(ACME_CUSIP, 80, "SH", "")])])}
    ftd = {"cnsfails202301a.zip": zipftd([(date(2023, 1, 5), old, "ACME", "ACME CORP"),
                                          (date(2024, 4, 29), old, "ACME", "ACME CORP")]),
           "cnsfails202405a.zip": zipftd([(date(2024, 4, 30), old, "ACMEZZZZ", "ACME CORP"),
                                          (date(2024, 5, 14), old, "ACMEZZZZ", "ACME CORP"),
                                          (date(2024, 4, 30), ACME_CUSIP, "ACME", "ACME CORP NEW")])}
    load(con, tmp_path, w, ftd)
    assert screen_rows(con, date(2024, 6, 3))["ACME"]["inst_holders"] == 1          # Q1, the old CUSIP
    r = screen_rows(con)["ACME"]
    assert (r["inst_holders"], r["inst_holders_new"], r["inst_holders_exited"]) == (1, 0, 0)


def test_managers_still_reporting_the_old_cusip_in_the_change_quarter_hold_and_stay(con, tmp_path):
    """Live HON 2026-06-30: the new CUSIP is first seen 2026-06-16, so at the quarter end some
    managers report the new CUSIP and others the old one (833 looked "exited", GE 2021-09-30 416).
    A manager reporting any CUSIP valid for the company during the quarter holds it."""
    old = "594918104"
    w = {"01mar2024-31may2024_form13f.zip": zip13f([
            hr("0000000001-24-000001", 1, date(2024, 5, 1), Q1, [(old, 70, "SH", "")]),
            hr("0000000002-24-000001", 2, date(2024, 5, 1), Q1, [(old, 30, "SH", "")])]),
         "01jun2024-31aug2024_form13f.zip": zip13f([
            hr("0000000001-24-000002", 1, date(2024, 8, 1), Q2, [(ACME_CUSIP, 80, "SH", "")]),
            hr("0000000002-24-000002", 2, date(2024, 8, 1), Q2, [(old, 30, "SH", "")])])}
    ftd = {"cnsfails202301a.zip": zipftd([(date(2023, 1, 5), old, "ACME", "ACME CORP"),
                                          (date(2024, 6, 7), old, "ACME", "ACME CORP")]),
           "cnsfails202406a.zip": zipftd([(date(2024, 6, 10), ACME_CUSIP, "ACME", "ACME CORP NEW")])}
    load(con, tmp_path, w, ftd)
    r = screen_rows(con)["ACME"]
    assert r["inst_period"] == Q2
    assert (r["inst_holders"], r["inst_holders_new"], r["inst_holders_exited"]) == (2, 0, 0)


def test_a_ticker_two_companies_hold_maps_to_neither(con, tmp_path):
    """Review (B6 design, 4): SUPN is held by two CIKs on the 11-21 backup."""
    add_company(con, CIK + 1, "ACME", cheap_company())
    load(con, tmp_path)
    from src.screen import screen
    rel = screen(con, AS_OF)
    rows = [r for r in (dict(zip(rel.columns, t)) for t in rel.fetchall()) if r["ticker"] == "ACME"]
    assert len(rows) == 2 and all(r["inst_holders"] is None for r in rows)



def test_the_newest_quarter_past_its_deadline_is_read(con, tmp_path):
    load(con, tmp_path)
    r = screen_rows(con)["ACME"]                               # AS_OF 2024-09-03 > Aug 14
    assert r["inst_period"] == Q2 and r["inst_known_at"] == D2
    assert (r["inst_holders"], r["inst_holders_new"], r["inst_holders_exited"]) == (3, 1, 1)
    assert r["inst_pct"] == pytest.approx(1010 / 1_000_000)
    early = screen_rows(con, date(2024, 8, 13))["ACME"]       # before the Q2 deadline: Q1
    assert early["inst_period"] == Q1 and early["inst_holders"] == 3


def test_a_mapped_company_no_manager_reports_has_zero_holders(con, tmp_path):
    q = zip13f([hr("0000000001-24-000001", 1, date(2024, 5, 1), Q1, [("999999999", 1, "SH", "")])])
    load(con, tmp_path, {"01mar2024-31may2024_form13f.zip": q})
    r = screen_rows(con)["ACME"]
    assert r["inst_period"] == Q1 and r["inst_holders"] == 0 and r["inst_pct"] == 0


def test_a_company_without_a_cusip_or_without_13f_data_is_null(con, tmp_path):
    assert screen_rows(con)["ACME"]["inst_holders"] is None   # nothing loaded
    load(con, tmp_path, ftd={"cnsfails202407a.zip": zipftd([(date(2024, 7, 1), ACME_CUSIP, "OTHER", "OTHER")])})
    r = screen_rows(con)["ACME"]
    assert r["inst_holders"] is None and r["inst_period"] is None and r["inst_pct"] is None


def test_institutional_share_is_not_a_share_of_an_untrusted_count(tmp_path):
    from tests.test_m4_screen import DEI, inst
    c = connect(":memory:")
    tags = cheap_company()
    tags[(DEI, "EntityCommonStockSharesOutstanding", "shares")] = [inst("2023-12-01", 1_000_000)]
    add_company(c, CIK, "ACME", tags)
    load(c, tmp_path)
    r = screen_rows(c)["ACME"]
    assert "stale_shares" in r["issues"] and r["inst_holders"] == 3 and r["inst_pct"] is None


@pytest.mark.parametrize("title, note", [("SPONSORED ADR", "adr"), ("ADS", "adr"), ("CL A", "share_class"),
                                         ("CLASS B", "share_class"), ("COM", None)])
def test_an_adr_or_one_share_class_gets_no_share_of_shares(con, tmp_path, title, note):
    """Review (B6 design, 6): 13F counts ADSs or one class; the cover counts all shares."""
    w = {"01mar2024-31may2024_form13f.zip": zip13f([hr("0000000001-24-000001", 1, date(2024, 5, 1), Q1,
                                                       [(ACME_CUSIP, 70, "SH", "", title)])])}
    load(con, tmp_path, w)
    r = screen_rows(con)["ACME"]
    assert r["inst_holders"] == 1 and r["inst_pct_note"] == note
    assert (r["inst_pct"] is None) == (note is not None)


def test_the_note_says_why_there_is_no_share_of_shares(con, tmp_path):
    add_buy(con, CIK, "b1")
    w = {"01mar2024-31may2024_form13f.zip": zip13f([hr("0000000001-24-000001", 1, date(2024, 5, 1), Q1,
                                                       [(ACME_CUSIP, 70, "SH", "", "SPONSORED ADR")])])}
    load(con, tmp_path, w)
    sync_vault(con, tmp_path / "vault", AS_OF)
    note = (tmp_path / "vault" / "Companies" / "ACME.md").read_text()
    assert "(filed by 2024-05-15): 1, no share of shares (13F counts depositary shares)." in note
    assert dict(split_note(note)[0])["inst_pct_note"] == "adr"


def test_more_shares_than_outstanding_are_flagged(con, tmp_path):
    w = {"01mar2024-31may2024_form13f.zip": zip13f([hr("0000000001-24-000001", 1, date(2024, 5, 1), Q1,
                                                       [(ACME_CUSIP, 1_200_000, "SH", "")])])}
    load(con, tmp_path, w)
    r = screen_rows(con)["ACME"]
    assert r["inst_pct"] == pytest.approx(1.2) and r["inst_pct_note"] == "above_100pct"


def test_13f_data_never_changes_status_rank_or_shortlist(tmp_path):
    def build(with_13f, d):
        c = connect(":memory:")
        add_company(c, CIK, "ACME", cheap_company())
        add_buy(c, CIK, "b1")
        add_tied(c)
        if with_13f:
            load(c, d)
        return screen_list(c, lambda r: (r["status"], r["failed_filters"], r["issues"], r["flags"], r["signals"]))
    assert_screen_unchanged(lambda w: build(w, tmp_path / ("a" if w else "b")))


# --- vault and CLI --------------------------------------------------------------------

def test_company_note_dashboard_and_source_note_show_13f(con, tmp_path):
    add_buy(con, CIK, "b1")
    load(con, tmp_path)
    vault = tmp_path / "vault"
    sync_vault(con, vault, AS_OF)
    note = (vault / "Companies" / "ACME.md").read_text()
    meta = dict(split_note(note)[0])
    assert meta["inst_holders"] == 3 and meta["inst_pct"] == pytest.approx(0.001)
    assert ("13F managers reporting a position at 2024-06-30 (filed by 2024-08-14): 3, 0.1% of shares; "
            "1 new and 1 gone among managers who filed both quarters.") in note
    assert "13F quarter 2024-06-30" in (vault / "Dashboard.md").read_text()
    source = (vault / "Sources" / "SEC Form 13F data sets.md").read_text()
    assert "45 days" in source and "fails-to-deliver" in source
    assert sum(sync_vault(con, vault, AS_OF).written.values()) == 0


def test_ingest_13f_is_a_manual_job_outside_the_schedule(con, tmp_path, monkeypatch, capsys):
    from types import SimpleNamespace
    from src import cli, config
    monkeypatch.setattr(f13, "Form13fClient", lambda: FakeSec(two_quarters(), ftd_acme()))
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    cli.ingest_13f(con, SimpleNamespace())
    out = capsys.readouterr().out
    assert "13f: 1 FTD files, 2 windows" in out
    assert cli.INGEST_JOBS["13f"] == [cli.ingest_13f]
    assert cli.ingest_13f not in cli.INGEST_JOBS["all"]
    assert all("13f" not in step for steps in cli.RUN_STEPS.values() for step in steps)
