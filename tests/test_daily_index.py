"""A quarter rebuilt from EDGAR's daily form index when SEC serves its quarterly form.idx header
only (src/ingestion/daily_index.py).

Live facts (2026-12-08, Claude, read with the .env User-Agent):
- 2012q2-q4 full-index form.gz, form.idx, master.gz and company.gz are header only (214-457 bytes).
- The daily-index form files for those quarters are whole: one per EDGAR business day, each with
  an ETag equal to the MD5 of the file as stored (checked on all 62 files of 2012q1).
- 2012-12-24 has no daily file (federal closure, Executive Order 13631); 214 filings dated that
  day are listed in the 2012-12-26 file.
- Rebuilt from the daily files of the quarter and the next one (lines dated in the quarter), 2011q4
  and 2012q1 list every NT 10-K, NT 10-Q, 8-K and 8-K/A line of their quarterly form.gz; the
  extra daily lines (5 and 6) are filings SEC has since removed (403/404). For SC 13D/13G the
  rebuild misses 2 of 36,694 lines in 2012q1 (amendments filed in 2015, dated 2012-02-02).
"""
import gzip
import hashlib
import json
from argparse import Namespace
from datetime import date, datetime, timedelta
from types import SimpleNamespace

import pytest

from src.db.calendar import edgar_holidays
from src.db.schema import connect
from src.ingestion import daily_index, form_index
from src.ingestion import nt8k_index as nx
from tests.test_header_only_index import HEADER_ONLY
from tests.test_m13_nt8k_index import gz, headers

FETCHED = datetime(2026, 12, 8, 19, 0)
BASE = "https://www.sec.gov/Archives/edgar/daily-index/"


def path(cik: int, n: int, yy: int = 12) -> str:
    return f"edgar/data/{cik}/{cik:010d}-{yy}-{n:06d}.txt"


def dline(form: str, name: str, cik: int, filed: date, p: str) -> str:
    """One line of a daily form.idx: a 12-character form column, dates as YYYYMMDD."""
    return f"{form:<12}{name:<62}{cik:<12}{filed:%Y%m%d}    {p}         "


def daily_file(day: date, lines: list[str]) -> str:
    return ("Description:           Daily Index of EDGAR Dissemination Feed by Form Type\n"
            f"Last Data Received:    {day:%b %d, %Y}\n"
            "Comments:              webmaster@sec.gov\n"
            "Anonymous FTP:         ftp://ftp.sec.gov/edgar/\n \n \n \n \n"
            "Form Type   Company Name                                                  CIK\n"
            "      Date Filed  File Name\n" + "-" * 141 + "\n" + "".join(line + "\n" for line in lines))


def business_days(quarter: str) -> list[date]:
    start, end = form_index.quarter_bounds(quarter)
    hol = set(edgar_holidays(start.year))
    return [start + timedelta(days=i) for i in range((end - start).days + 1)
            if (start + timedelta(days=i)).weekday() < 5 and start + timedelta(days=i) not in hol]


class Daily:
    """SEC's daily-index directories for some quarters: every business day has a file (header
    only unless given lines). gz_quarters serve form.YYYYMMDD.idx.gz, as SEC does from 2013."""

    def __init__(self, quarters, lines=None, skip=(), gz_quarters=(), etag=None, encode=None):
        self.files, self.asked = {}, []
        lines = lines or {}
        for q in quarters:
            for d in business_days(q):
                if d in skip:
                    continue
                body = daily_file(d, lines.get(d, [])).encode("latin-1")
                name = f"form.{d:%Y%m%d}.idx"
                if q in gz_quarters:
                    body, name = gzip.compress(body), name + ".gz"
                self.files[f"{BASE}{q[:4]}/QTR{q[-1]}/{name}"] = body
        self.etag, self.encode = etag or {}, encode or set()

    def get(self, url):
        self.asked.append(url)
        assert url.endswith("/index.json"), url
        folder = url.removesuffix("index.json")
        items = [{"name": u.rsplit("/", 1)[1], "type": "file"} for u in self.files if u.startswith(folder)]
        items.append({"name": "master.20120402.idx", "type": "file"})     # other files are ignored
        return json.dumps({"directory": {"item": items}}).encode()

    def get_exact(self, url):
        self.asked.append(url)
        body = self.files[url]
        tag = self.etag.get(url, hashlib.md5(body).hexdigest())
        if url in self.encode:                # SEC gzips the transfer when asked to
            raw = gzip.compress(body)
            return raw, {"Content-Encoding": "gzip", "Content-Length": str(len(raw)), "ETag": f'"{tag}"'}
        return body, {"ETag": f'"{tag}"', "Last-Modified": "Fri, 24 Nov 2017 14:27:49 GMT"}


def listed(text: str, forms=("8-K", "SC 13G", "10-K/A", "NT 10-Q")) -> list[tuple]:
    return sorted((form, cik, filed, p) for _, cik, form, filed, p in form_index.parse_form_index(text, frozenset(forms)))


def test_a_rebuilt_quarter_lists_each_filing_dated_in_it_once():
    late = path(1_000_003, 3)
    client = Daily(["2012q2", "2012q3"], lines={
        date(2012, 4, 2): [dline("8-K", "ACME CORP", 1_000_001, date(2012, 4, 2), path(1_000_001, 1)),
                           # disseminated in 2012q2, dated in 2012q1: that quarter's line, not this one's
                           dline("10-K/A", "OLD CO", 1_000_002, date(2012, 3, 15), path(1_000_002, 2))],
        date(2012, 4, 3): [dline("8-K", "ACME CORP", 1_000_001, date(2012, 4, 2), path(1_000_001, 1))],   # again
        date(2012, 7, 2): [dline("SC 13G", "LATE FUND LP", 1_000_003, date(2012, 6, 29), late),
                           dline("8-K", "NEXT CO", 1_000_004, date(2012, 7, 2), path(1_000_004, 4))],
        date(2012, 6, 4): [dline("NT 10-Q", "", 1_000_005, date(2012, 6, 4), path(1_000_005, 5))]})   # no name
    r = daily_index.rebuild(client, "2012q2", FETCHED)
    assert listed(r.text) == [("8-K", 1_000_001, date(2012, 4, 2), path(1_000_001, 1)),
                              ("NT 10-Q", 1_000_005, date(2012, 6, 4), path(1_000_005, 5)),
                              ("SC 13G", 1_000_003, date(2012, 6, 29), late)]
    nx.check_lines("2012q2", r.text)                 # the same proof a quarterly body passes
    form_index.check_lists_filings("2012q2", r.text, FETCHED)
    assert r.files == len(business_days("2012q2")) + len(business_days("2012q3"))
    assert r.nbytes == sum(len(b) for b in client.files.values())
    assert r.last_modified == datetime(2017, 11, 24, 14, 27, 49)


def test_a_file_whose_etag_is_not_its_md5_refuses_the_quarter():
    bad = f"{BASE}2012/QTR2/form.20120515.idx"
    client = Daily(["2012q2", "2012q3"], etag={bad: "0" * 32})
    with pytest.raises(nx.BadIndex, match="2012q2: form.20120515.idx: ETag"):
        daily_index.rebuild(client, "2012q2", FETCHED)


def test_a_file_without_an_etag_refuses_the_quarter(monkeypatch):
    client = Daily(["2012q2", "2012q3"])
    sent = client.get_exact
    monkeypatch.setattr(client, "get_exact", lambda url: (sent(url)[0], {}))
    with pytest.raises(nx.BadIndex, match="no ETag"):
        daily_index.rebuild(client, "2012q2", FETCHED)


def test_a_business_day_without_a_file_refuses_the_quarter():
    client = Daily(["2012q2", "2012q3"], skip={date(2012, 8, 14)})
    with pytest.raises(nx.BadIndex, match="2012q3: no daily form file for 2012-08-14"):
        daily_index.rebuild(client, "2012q2", FETCHED)


def test_the_2012_12_24_closure_has_no_file_and_2013_files_are_gzipped():
    """2012q4's next quarter is read from form.YYYYMMDD.idx.gz files; the transfer may be gzipped too."""
    filed = date(2012, 12, 24)
    client = Daily(["2012q4", "2013q1"], skip={filed}, gz_quarters={"2013q1"},
                   lines={date(2012, 12, 26): [dline("8-K", "ACME CORP", 1_000_001, filed, path(1_000_001, 1))],
                          date(2013, 1, 2): [dline("8-K", "ACME CORP", 1_000_001, date(2012, 12, 31), path(1_000_001, 2))]},
                   encode={f"{BASE}2012/QTR4/form.20121226.idx"})
    r = daily_index.rebuild(client, "2012q4", FETCHED)
    assert listed(r.text) == [("8-K", 1_000_001, filed, path(1_000_001, 1)),
                              ("8-K", 1_000_001, date(2012, 12, 31), path(1_000_001, 2))]


def test_a_line_that_does_not_parse_refuses_the_quarter():
    client = Daily(["2012q2", "2012q3"], lines={date(2012, 5, 1): ["8-K         ACME CORP   not-a-cik  20120501  x.txt"]})
    with pytest.raises(nx.BadIndex, match="form.20120501.idx: line 1 does not parse"):
        daily_index.rebuild(client, "2012q2", FETCHED)


def test_only_a_quarter_that_has_ended_with_its_next_quarter_read_through_is_rebuilt():
    """The next quarter's files carry lines disseminated late: it must be read as far as it goes."""
    client = Daily(["2026q3", "2026q4"])
    with pytest.raises(nx.BadIndex, match="2026q4 has not ended"):
        daily_index.rebuild(client, "2026q4", FETCHED)
    r = daily_index.rebuild(client, "2026q3", datetime(2026, 12, 8))   # 2026q4 read through 12-07
    assert r.text.endswith("-" * 141 + "\n")


@pytest.fixture
def db():
    return connect(":memory:")


def test_ingest_nt8k_index_rebuilds_a_header_only_quarter_from_the_daily_index(db, monkeypatch, capsys):
    from src import cli
    days = {date(2012, 5, 1): [dline("8-K", "ACME CORP", 1_000_001, date(2012, 5, 1), path(1_000_001, 1))]}

    class Client(Daily):
        def get_exact(self, url):
            if url.endswith("form.gz"):
                raw = gz(HEADER_ONLY)
                return raw, headers(raw)
            return super().get_exact(url)
    monkeypatch.setattr(cli, "_client", lambda: Client(["2012q2", "2012q3"], lines=days))
    cli.ingest_nt8k_index(db, Namespace(since="2012q2", until="2012q2"))
    assert db.execute("SELECT accn, cik, form_type, filed FROM nt8k_index").fetchall() == [
        ("0001000001-12-000001", 1_000_001, "8-K", date(2012, 5, 1))]
    assert db.execute("SELECT quarter, lines, source, indexed_at FROM nt8k_quarters").fetchall() == [
        ("2012q2", 1, "daily-index", datetime(2012, 5, 2))]
    assert "nt8k-index 2012q2: 1 NT and 8-K lines, form.gz header only; rebuilt from 127 daily-index files" \
        in capsys.readouterr().out


def test_a_quarterly_body_is_recorded_as_the_full_index(db):
    from tests.test_m12_13dg import form_idx, idx_line
    raw = gz(form_idx([idx_line("8-K", "ACME CORP", 1_000_001, date(2024, 7, 1), "0001000001-24-000001")]))
    nx.load_quarter(db, "2024q3", raw, headers(raw), FETCHED)
    assert db.execute("SELECT source FROM nt8k_quarters").fetchall() == [("full-index",)]


def test_ingest_13dg_rebuilds_a_header_only_quarter_from_the_daily_index(db, monkeypatch, capsys):
    from src import cli
    days = {date(2012, 5, 1): [dline("SC 13D", "ACME CORP", 1_000_001, date(2012, 5, 1), path(1_000_001, 1))]}

    class Client(Daily):
        def get_exact(self, url):
            if url.endswith("form.gz"):
                raw = gz(HEADER_ONLY)
                return raw, headers(raw)
            return super().get_exact(url)
    monkeypatch.setattr(cli, "_client", lambda: Client(["2012q2", "2012q3"], lines=days))
    cli.ingest_13dg(db, SimpleNamespace(since="2012q2", until="2012q2", limit=None))
    assert db.execute("SELECT quarter, accn, cik FROM sched13_index").fetchall() == [
        ("2012q2", "0001000001-12-000001", 1_000_001)]
    assert "13dg 2012q2: daily index, 1 lines" in capsys.readouterr().out


def test_a_rebuilt_quarter_is_read_again_so_a_restored_form_gz_replaces_it(db, monkeypatch):
    """Self-review: once SEC serves 2012q2 whole again, the next ingest loads the quarterly file."""
    from tests.test_m12_13dg import form_idx, idx_line
    client = Daily(["2012q2", "2012q3"], lines={
        date(2012, 6, 29): [dline("8-K", "ACME CORP", 1_000_001, date(2012, 6, 29), path(1_000_001, 1))]})
    nx.load_rebuilt(db, "2012q2", daily_index.rebuild(client, "2012q2", FETCHED), FETCHED)
    assert "2012q2" not in nx.read_through(db)
    raw = gz(form_idx([idx_line("8-K", "ACME CORP", 1_000_001, date(2012, 6, 29), "0001000001-12-000001")]))
    nx.load_quarter(db, "2012q2", raw, headers(raw), FETCHED)
    assert "2012q2" in nx.read_through(db)
    assert db.execute("SELECT source FROM nt8k_quarters").fetchall() == [("full-index",)]


def test_a_filing_listed_again_with_a_corrected_date_keeps_the_latest_files_line():
    """Live 2026-12-08: the first live 2012q4 load stopped on a duplicate key (an 8-K listed in two
    daily files with two dates). EDGAR lists a filing again when its date is corrected; in 2012q1 all
    16 such filings carry the later file's date in the quarterly form.idx. A correction that moves
    the date out of the quarter takes the line out of it."""
    p1, p2 = path(1_000_001, 1), path(1_000_002, 2)
    client = Daily(["2012q4", "2013q1"], skip={date(2012, 12, 24)}, lines={
        date(2012, 10, 31): [dline("8-K", "ACME CORP", 1_000_001, date(2012, 10, 31), p1)],
        date(2012, 11, 19): [dline("8-K", "ACME CORP", 1_000_001, date(2012, 10, 30), p1)],
        date(2012, 12, 31): [dline("8-K", "BETA CORP", 1_000_002, date(2012, 12, 31), p2)],
        date(2013, 1, 3): [dline("8-K", "BETA CORP", 1_000_002, date(2013, 1, 2), p2)]})
    r = daily_index.rebuild(client, "2012q4", FETCHED)
    assert listed(r.text) == [("8-K", 1_000_001, date(2012, 10, 30), p1)]
