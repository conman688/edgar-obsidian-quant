"""M13 step 5: the NT and 8-K index check (plan reports/m13-nt8k-plan-2026-12-04.md).

Every worked case of the plan's tables is here, moved to this suite's AS_OF (2024-09-03, a
Tuesday): the 8-K window is (2023-09-04, 2024-09-03], quarters 2023q3 to 2024q3; the NT window
is (2024-06-05, 2024-09-03], 2024q2 and 2024q3. The company (CIK) has closes in 2024q1 and
2024q3 only, so only those quarters count it in the per-quarter check.

Live fact behind the body rules (2026-12-05, edgar-obsidian-quant-checks/nt8k-plan/): SEC's
form.idx ends in a space-padded line, not a newline (2011q1, 2016q2, 2026q4), and 2016q2's
form.gz decompresses to the same SHA-256 as its form.idx.
"""
import gzip
import zlib
from datetime import date, datetime, timedelta

import pytest

from src import m13, nt8k_check
from src.ingestion import nt8k_index as nx
from tests.test_failure_modes import CIK
from tests.test_m12_13dg import form_idx, idx_line
from tests.test_m4_screen import AS_OF, add_buy, add_company, cheap_company, con  # noqa: F401

FETCHED = datetime(2026, 12, 5, 12, 0)
OTHER = 320193                                   # a second priced company


def accn(n: int, yy: int = 24) -> str:
    return f"{CIK:010d}-{yy}-{n:06d}"


def gz(text: str) -> bytes:
    return gzip.compress(text.encode("latin-1"))


def headers(raw: bytes, **extra) -> dict:
    return {"Content-Length": str(len(raw)), "Last-Modified": "Sat, 05 Dec 2026 07:35:19 GMT", **extra}


def last_business_day(q: str) -> date:
    d = nx.quarter_bounds(q)[1]
    while d.isoweekday() > 5:
        d -= timedelta(days=1)
    return d


def read(con, q: str, lines: list[str], through: date | None = None, fetched: datetime = FETCHED) -> int:
    """Load one quarter's bytes. through (default: the quarter's last weekday) dates the newest
    line of another form, so the bytes reach it."""
    raw = gz(form_idx(lines, through or last_business_day(q)))
    return nx.load_quarter(con, q, raw, headers(raw), fetched)


def eightk(filed: date, n: int, cik: int = CIK, form: str = "8-K") -> str:
    return idx_line(form, "ACME CORP", cik, filed, accn(n))


def ntline(filed: date, n: int, form: str = "NT 10-Q", cik: int = CIK) -> str:
    return idx_line(form, "ACME CORP", cik, filed, accn(n))


def load_8k(con, n: int, filed: date, items: str | None, cik: int = CIK, form: str = "8-K"):
    con.execute("INSERT INTO filings_8k VALUES (?, ?, ?, ?, NULL, NULL, ?, NULL)",
                [accn(n), cik, form, filed, items])


def load_nt(con, n: int, filed: date, form: str = "NT 10-Q", cik: int = CIK):
    con.execute("INSERT INTO filings_nt VALUES (?, ?, ?, ?, NULL, NULL, NULL, NULL)", [accn(n), cik, form, filed])


WINDOW_8K = ("2023q3", "2023q4", "2024q1", "2024q2", "2024q3")


def read_all(con, lines_by_q: dict[str, list[str]] | None = None, quarters=WINDOW_8K):
    for q in quarters:
        read(con, q, (lines_by_q or {}).get(q, []))


@pytest.fixture
def db(con):
    add_company(con, CIK, "ACME", cheap_company())
    return con


def labels(con, flags=None):
    ix = nt8k_check.load(con)
    flags = flags if flags is not None else {CIK: {"late_filing": False, "8k_red_flag": False}}
    return ix.labels(con, [CIK], AS_OF, flags)[CIK], ix


def red(con, **kw):
    return labels(con, **kw)[0]["8k_red_flag"]


# ---- part 1: reading form.gz -----------------------------------------------------------------

def test_a_quarter_loads_only_nt_and_8k_lines_with_its_record(db):
    lines = [eightk(date(2024, 7, 1), 1), eightk(date(2024, 7, 2), 2, form="8-K/A"),
             ntline(date(2024, 8, 14), 3), ntline(date(2024, 8, 15), 4, form="NT 10-Q/A"),
             idx_line("10-Q", "ACME CORP", CIK, date(2024, 8, 1), accn(5))]
    raw = gz(form_idx(lines, date(2024, 9, 30)))
    assert nx.load_quarter(db, "2024q3", raw, headers(raw), FETCHED) == 3
    assert db.execute("SELECT form_type FROM nt8k_index ORDER BY accn").fetchall() == [("8-K",), ("8-K/A",), ("NT 10-Q",)]
    q, lines_n, sha, nbytes, lm, at, source = db.execute("SELECT * FROM nt8k_quarters").fetchall()[0]
    assert (q, lines_n, nbytes, source) == ("2024q3", 3, len(raw), "full-index") and len(sha) == 64
    assert lm == datetime(2026, 12, 5, 7, 35, 19)
    assert at == datetime(2024, 10, 1)           # the day after the newest line, not the fetch


def test_the_bound_is_never_after_the_fetch(db):
    raw = gz(form_idx([], date(2024, 9, 30)))
    nx.load_quarter(db, "2024q3", raw, headers(raw), datetime(2024, 9, 30, 15, 0))
    assert db.execute("SELECT indexed_at FROM nt8k_quarters").fetchall()[0][0] == datetime(2024, 9, 30, 15, 0)


def test_a_pair_listed_under_two_ciks_is_two_rows(db):
    read(db, "2024q3", [eightk(date(2024, 7, 1), 1), eightk(date(2024, 7, 1), 1, cik=OTHER)])
    assert db.execute("SELECT cik FROM nt8k_index ORDER BY cik").fetchall() == [(CIK,), (OTHER,)]


def test_a_later_read_replaces_the_quarter(db):
    read(db, "2024q3", [eightk(date(2024, 7, 1), 1), eightk(date(2024, 7, 2), 2)])
    read(db, "2024q3", [eightk(date(2024, 7, 1), 1)])
    assert db.execute("SELECT count(*) FROM nt8k_index").fetchall()[0][0] == 1
    assert db.execute("SELECT lines FROM nt8k_quarters").fetchall()[0][0] == 1


def test_a_real_body_with_no_final_newline_is_accepted(db):
    text = form_idx([eightk(date(2024, 7, 1), 1)], date(2024, 9, 30)).rstrip("\n") + "         "
    raw = gz(text)
    assert nx.load_quarter(db, "2024q3", raw, headers(raw), FETCHED) == 1


def flushed_gzip(text: str, cut_after_lines: int) -> bytes:
    """A gzip stream flushed after every line and cut after `cut_after_lines` lines: it
    decompresses to whole lines but has no end of stream and no trailer."""
    lines = text.splitlines(keepends=True)
    c = zlib.compressobj(9, zlib.DEFLATED, 31)
    out = b""
    for line in lines[:cut_after_lines]:
        out += c.compress(line.encode("latin-1")) + c.flush(zlib.Z_FULL_FLUSH)
    return out


def bad_bodies():
    good = form_idx([eightk(date(2024, 7, 1), 1), eightk(date(2024, 7, 2), 2)], date(2024, 9, 30))
    raw = gz(good)
    n_lines = len(good.splitlines())
    cut_line = flushed_gzip(good, n_lines - 1)
    yield "cut at a line boundary", cut_line, headers(cut_line)
    cut_mid = raw[: len(raw) // 2]
    yield "cut mid-stream", cut_mid, headers(cut_mid)
    yield "short of Content-Length", raw[:-5], headers(raw)
    yield "no Content-Length", raw, {"Last-Modified": "Sat, 05 Dec 2026 07:35:19 GMT"}
    yield "content-encoded", raw, headers(raw, **{"Content-Encoding": "gzip"})
    html = b"<html><body>Service unavailable</body></html>"
    yield "not gzip (HTML)", html, headers(html)
    page = gz("<html><body>Service unavailable</body></html>")
    yield "gzip of an HTML page", page, headers(page)
    outside = gz(form_idx([eightk(date(2024, 10, 1), 1)], date(2024, 9, 30)))
    yield "a line dated outside its quarter", outside, headers(outside)
    broken = gz(good.replace(f"{accn(2)}.txt", f"{accn(2)}.tx"))
    yield "a line cut short", broken, headers(broken)
    blank = gz(good.replace("\n" + eightk(date(2024, 7, 2), 2), "\n\n" + eightk(date(2024, 7, 2), 2)))
    yield "a blank line in the body", blank, headers(blank)


@pytest.mark.parametrize("case", list(bad_bodies()), ids=lambda c: c[0])
def test_an_incomplete_body_changes_nothing(db, case):
    _, raw, hdr = case
    read(db, "2024q3", [eightk(date(2024, 7, 1), 1)])
    before = (db.execute("SELECT * FROM nt8k_index").fetchall(), db.execute("SELECT * FROM nt8k_quarters").fetchall())
    with pytest.raises(nx.BadIndex):
        nx.load_quarter(db, "2024q3", raw, hdr, FETCHED + timedelta(days=1))
    assert (db.execute("SELECT * FROM nt8k_index").fetchall(), db.execute("SELECT * FROM nt8k_quarters").fetchall()) == before


@pytest.mark.parametrize("case", list(bad_bodies()), ids=lambda c: c[0])
def test_an_incomplete_body_never_certifies_a_zero(db, case):
    """No earlier read: the quarter stays unread and every month touching it unknown."""
    _, raw, hdr = case
    read_all(db, quarters=("2023q3", "2023q4", "2024q1", "2024q2"))
    with pytest.raises(nx.BadIndex):
        nx.load_quarter(db, "2024q3", raw, hdr, FETCHED)
    assert db.execute("SELECT count(*) FROM nt8k_quarters WHERE quarter = '2024q3'").fetchall()[0][0] == 0
    assert nt8k_check.load(db).month_known("8k_red_flag", AS_OF) is False


# ---- part 2: the per-quarter check -----------------------------------------------------------

def priced_8ks(con, q: str, start: date, listed: int, loaded: int):
    """`listed` 8-Ks of OTHER in quarter q, the first `loaded` of them loaded with the same date."""
    con.execute("INSERT INTO prices (cik, ticker, price_date, close_raw, source) VALUES (?, 'OTH', ?, 10.0, 't')", [OTHER, start])
    lines = []
    for i in range(listed):
        filed = start + timedelta(days=i % 60)
        lines.append(idx_line("8-K", "OTHER CO", OTHER, filed, f"0000320193-24-{i:06d}"))
        if i < loaded:
            con.execute("INSERT INTO filings_8k VALUES (?, ?, '8-K', ?, NULL, NULL, '2.02', NULL)",
                        [f"0000320193-24-{i:06d}", OTHER, filed])
    return lines


def pad(con, q: str, start: date, nt: bool = False) -> list[str]:
    """100 matched pairs of OTHER in quarter q, so one unmatched pair of CIK keeps the quarter
    above 99% and the case is decided by the pick's own pairs, not by the month."""
    if not nt:
        return priced_8ks(con, q, start, 100, 100)
    con.execute("INSERT INTO prices (cik, ticker, price_date, close_raw, source) VALUES (?, 'OTH', ?, 10.0, 't')",
                [OTHER, start])
    lines = []
    for i in range(100):
        a, filed = f"0000320193-24-{500 + i:06d}", start + timedelta(days=i % 60)
        lines.append(idx_line("NT 10-Q", "OTHER CO", OTHER, filed, a))
        con.execute("INSERT INTO filings_nt VALUES (?, ?, 'NT 10-Q', ?, NULL, NULL, NULL, NULL)", [a, OTHER, filed])
    return lines


def test_99_of_100_passes_and_98_fails(db):
    read(db, "2024q3", priced_8ks(db, "2024q3", date(2024, 7, 1), 100, 99))
    c = nt8k_check.load(db).checks[("8k_red_flag", "2024q3")]
    assert (c["listed"], c["matched"], c["pass"]) == (100, 99, True)
    db.execute("DELETE FROM filings_8k WHERE accn = '0000320193-24-000098'")
    c = nt8k_check.load(db).checks[("8k_red_flag", "2024q3")]
    assert (c["listed"], c["matched"], c["pass"]) == (100, 98, False)


def test_unpriced_companies_are_not_counted(db):
    """OTHER has no close in 2024q3 here: its unloaded 8-K does not count against the quarter."""
    read(db, "2024q3", [idx_line("8-K", "OTHER CO", OTHER, date(2024, 7, 1), "0000320193-24-000001")])
    c = nt8k_check.load(db).checks[("8k_red_flag", "2024q3")]
    assert (c["listed"], c["matched"], c["pass"]) == (0, 0, True)


def test_a_conflict_and_an_unlisted_pair_are_reported_and_not_credited(db):
    read(db, "2024q3", [eightk(date(2024, 7, 1), 1)])
    load_8k(db, 1, date(2024, 7, 2), "2.02")                 # loaded with another date
    load_8k(db, 2, date(2024, 7, 3), "2.02")                 # loaded, never listed
    c = nt8k_check.load(db).checks[("8k_red_flag", "2024q3")]
    assert (c["listed"], c["matched"], c["conflicts"], c["unlisted"], c["pass"]) == (1, 0, 1, 1, False)


def test_an_nt_amendment_is_not_a_notice(db):
    read(db, "2024q3", [ntline(date(2024, 8, 14), 1)])
    load_nt(db, 1, date(2024, 8, 14), form="NT 10-Q/A")
    c = nt8k_check.load(db).checks[("late_filing", "2024q3")]
    assert (c["listed"], c["matched"]) == (1, 0)


def test_an_empty_quarter_passes_only_when_read(db):
    read(db, "2024q2", [])
    ix = nt8k_check.load(db)
    assert ix.checks[("late_filing", "2024q2")]["pass"] is True
    assert ("late_filing", "2024q3") not in ix.checks
    assert ix.month_known("late_filing", AS_OF) is False      # 2024q3 never read


def test_a_quarter_listing_nothing_fails_when_loaded_pairs_are_unlisted(db):
    """Review fix 5 (plan amendment 2026-12-06): SEC serves 2012q2-q4 header only, so the quarter
    lists no pair while thousands of loaded 8-Ks are unlisted. That is not a passing quarter."""
    read(db, "2024q3", [])
    load_8k(db, 1, date(2024, 7, 3), "2.02")
    load_nt(db, 2, date(2024, 8, 14))
    ix = nt8k_check.load(db)
    for src in ("8k_red_flag", "late_filing"):
        c = ix.checks[(src, "2024q3")]
        assert (c["listed"], c["unlisted"], c["pass"]) == (0, 1, False)


@pytest.mark.parametrize("unlisted, ok", [(1, True), (2, False)])
def test_unlisted_pairs_above_one_percent_fail_the_quarter(db, unlisted, ok):
    """100 - unlisted pairs listed and matched, plus `unlisted` loaded pairs listed nowhere: 1 of
    100 (1%) passes, 2 of 100 fails."""
    read(db, "2024q3", priced_8ks(db, "2024q3", date(2024, 7, 1), 100 - unlisted, 100 - unlisted))
    for n in range(unlisted):
        load_8k(db, 900 + n, date(2024, 7, 3), "2.02")
    c = nt8k_check.load(db).checks[("8k_red_flag", "2024q3")]
    assert (c["matched"], c["unlisted"], c["pass"]) == (100 - unlisted, unlisted, ok)


def test_a_pair_filed_after_the_quarters_read_bound_is_not_unlisted(db):
    """The current quarter is read mid-quarter (the live 2026q4 bound is 2026-12-05) and the daily
    keeps loading 8-Ks after it. Those are not missing from the index, so they never fail the
    quarter; the bound already limits which months are known."""
    read(db, "2024q3", [eightk(date(2024, 7, 1), 1)], through=date(2024, 8, 1))
    load_8k(db, 1, date(2024, 7, 1), "2.02")
    load_8k(db, 2, date(2024, 8, 20), "2.02")                 # after the bound
    c = nt8k_check.load(db).checks[("8k_red_flag", "2024q3")]
    assert (c["matched"], c["unlisted"], c["pass"]) == (1, 0, True)


def test_a_month_touching_a_quarter_with_unlisted_pairs_is_unknown(db):
    read_all(db)
    assert nt8k_check.load(db).month_known("8k_red_flag", AS_OF) is True
    load_8k(db, 1, date(2024, 7, 3), "2.02")
    assert nt8k_check.load(db).month_known("8k_red_flag", AS_OF) is False


# ---- coverage --------------------------------------------------------------------------------

def test_no_index_evidence_keeps_both_signals_unproved(db):
    assert nt8k_check.load(db) is None
    cov = m13.source_coverage(db, [AS_OF])
    assert cov["late_filing"]["reason"] == m13.INDEX_UNPROVED and cov["8k_red_flag"]["reason"] == m13.INDEX_UNPROVED


def test_multi_quarter_window_known(db):
    read_all(db)
    ix = nt8k_check.load(db)
    assert ix.month_known("8k_red_flag", AS_OF) is True and ix.month_known("late_filing", AS_OF) is True
    cov = m13.source_coverage(db, [AS_OF])
    assert cov["8k_red_flag"]["all"] is True and cov["8k_red_flag"]["reason"] == ""


def test_a_failing_quarter_leaves_the_month_unknown(db):
    read_all(db, {"2023q4": priced_8ks(db, "2023q4", date(2023, 10, 2), 100, 98)})
    ix = nt8k_check.load(db)
    assert ix.month_known("8k_red_flag", AS_OF) is False
    assert ix.month_known("late_filing", AS_OF) is True        # its window does not touch 2023q4


def test_weekend_quarter_end(db):
    read(db, "2023q4", [], through=date(2023, 12, 29))         # Friday
    assert nt8k_check.load(db).month_known("late_filing", date(2023, 12, 31)) is True


def test_closed_quarter_stopped_early(db):
    read(db, "2023q3", [])                                     # the 90-day window starts 2023-09-29
    read(db, "2023q4", [], through=date(2023, 12, 27))
    ix = nt8k_check.load(db)
    assert ix.month_known("late_filing", date(2023, 12, 27)) is True
    assert ix.month_known("late_filing", date(2023, 12, 28)) is False
    assert ix.month_known("late_filing", date(2023, 12, 31)) is False


def test_partial_current_quarter(db):
    read(db, "2026q3", [])                                     # the window starts in September
    read(db, "2026q4", [], through=date(2026, 12, 3), fetched=datetime(2026, 12, 4, 9, 0))
    ix = nt8k_check.load(db)
    assert ix.month_known("late_filing", date(2026, 12, 3)) is True
    assert ix.month_known("late_filing", date(2026, 12, 4)) is False


@pytest.mark.parametrize("fetched", [datetime(2026, 12, 10, 9, 0), datetime(2027, 1, 15, 9, 0)])
def test_stale_but_intact(db, fetched):
    read(db, "2026q3", [])
    read(db, "2026q4", [], through=date(2026, 12, 3), fetched=fetched)
    ix = nt8k_check.load(db)
    for d in (date(2026, 12, 4), date(2026, 12, 9), date(2026, 12, 31)):
        assert ix.month_known("late_filing", d) is False


# ---- part 3: the per-pick label (8-K cases of the plan, moved to AS_OF) ----------------------

CLEAN = [(1, date(2023, 12, 11), "2.02"), (2, date(2024, 5, 6), "5.07")]


def clean(con, skip=(), items=None):
    read_all(con, {"2023q4": [eightk(CLEAN[0][1], 1)], "2024q2": [eightk(CLEAN[1][1], 2)]})
    for n, filed, it in CLEAN:
        if n not in skip:
            load_8k(con, n, filed, (items or {}).get(n, it))


def test_clean_is_a_known_negative(db):
    clean(db)
    assert red(db) is False


def test_missing_is_unknown(db):
    clean(db, skip=(2,))
    assert red(db) is None


def test_null_items_is_unknown(db):
    clean(db, items={1: None})
    assert red(db) is None


def test_known_positive_despite_a_missing_pair(db):
    clean(db, skip=(2,), items={1: "4.01"})
    assert red(db, flags={CIK: {"late_filing": False, "8k_red_flag": True}}) is True


def test_edge_of_the_window(db):
    """365 days before AS_OF is outside the window; the day after is inside."""
    read_all(db, {"2023q3": [eightk(date(2023, 9, 4), 1)]})
    load_8k(db, 1, date(2023, 9, 4), "4.02")
    assert red(db) is False
    db.execute("DELETE FROM filings_8k")
    db.execute("DELETE FROM nt8k_index")
    db.execute("DELETE FROM nt8k_quarters")
    read_all(db, {"2023q3": [eightk(date(2023, 9, 5), 1)]})
    load_8k(db, 1, date(2023, 9, 5), "4.02")
    assert red(db, flags={CIK: {"late_filing": False, "8k_red_flag": True}}) is True


def test_date_conflict_later(db):
    """Listed in the window (2024-09-03), stored after AS_OF: unknown, never a positive."""
    read_all(db, {"2024q3": pad(db, "2024q3", date(2024, 7, 1)) + [eightk(date(2024, 9, 3), 1)]})
    load_8k(db, 1, date(2024, 9, 4), "4.01")
    lab, ix = labels(db)
    assert ix.month_known("8k_red_flag", AS_OF) is True and lab["8k_red_flag"] is None


def test_date_conflict_earlier(db):
    """Stored in the window, listed after AS_OF (2024-09-04): unknown, never a positive."""
    read_all(db, {"2024q3": pad(db, "2024q3", date(2024, 7, 1)) + [eightk(date(2024, 9, 4), 1)]})
    load_8k(db, 1, date(2024, 9, 3), "4.01")
    lab, ix = labels(db, flags={CIK: {"late_filing": False, "8k_red_flag": True}})
    assert ix.month_known("8k_red_flag", AS_OF) is True and lab["8k_red_flag"] is None


def test_conflict_and_a_positive(db):
    read_all(db, {"2024q3": pad(db, "2024q3", date(2024, 7, 1)) + [eightk(date(2024, 9, 3), 1)],
                  "2024q1": [eightk(date(2024, 3, 4), 2)]})
    load_8k(db, 1, date(2024, 9, 4), "4.01")
    load_8k(db, 2, date(2024, 3, 4), "4.02")
    assert red(db, flags={CIK: {"late_filing": False, "8k_red_flag": True}}) is True


def test_an_unlisted_pair_is_unknown(db):
    read_all(db)
    load_8k(db, 7, date(2024, 7, 1), "2.02")
    assert red(db) is None


def test_an_unknown_month_is_unknown_even_with_a_positive(db):
    read_all(db, {"2024q1": [eightk(date(2024, 3, 4), 2)]}, quarters=WINDOW_8K[1:])   # 2023q3 unread
    load_8k(db, 2, date(2024, 3, 4), "4.02")
    assert red(db, flags={CIK: {"late_filing": False, "8k_red_flag": True}}) is None


def test_late_filing_labels(db):
    read_all(db, {"2024q3": [ntline(date(2024, 8, 14), 1)]})
    load_nt(db, 1, date(2024, 8, 14))
    lab, _ = labels(db, flags={CIK: {"late_filing": True, "8k_red_flag": False}})
    assert lab["late_filing"] is True
    db.execute("DELETE FROM filings_nt WHERE cik = ?", [CIK])
    db.execute("DELETE FROM nt8k_quarters")
    read_all(db, {"2024q3": pad(db, "2024q3", date(2024, 7, 1), nt=True) + [ntline(date(2024, 8, 14), 1)]})
    lab, ix = labels(db)
    assert ix.month_known("late_filing", AS_OF) is True
    assert lab["late_filing"] is None                          # listed, not loaded
    db.execute("DELETE FROM nt8k_index WHERE cik = ?", [CIK])
    assert labels(db)[0]["late_filing"] is False               # nothing listed or loaded


# ---- parity with the screen (Codex C6) -------------------------------------------------------

def test_parity_case_runs_on(db):
    """A matched 4.01 8-K in a month whose 2024q1 matched 98 of 100: the label is unknown, the
    ungated predicate (true) equals the screen's flag (true), so it goes on."""
    read_all(db, {"2024q1": priced_8ks(db, "2024q1", date(2024, 1, 2), 100, 98) + [eightk(date(2024, 3, 4), 2)]})
    load_8k(db, 2, date(2024, 3, 4), "4.01")
    lab, ix = labels(db, flags={CIK: {"late_filing": False, "8k_red_flag": True}})
    assert lab["8k_red_flag"] is None
    assert ix.parity["8k_red_flag"] == {"compared": 1, "left_out": 0}


def test_a_parity_difference_stops_the_run(db):
    clean(db, items={1: "4.01"})
    with pytest.raises(nt8k_check.ParityError):
        labels(db, flags={CIK: {"late_filing": False, "8k_red_flag": False}})


def test_a_pick_with_an_unmatched_loaded_pair_is_left_out_of_parity(db):
    read_all(db)
    load_8k(db, 7, date(2024, 7, 1), "4.01")                   # loaded, unlisted
    lab, ix = labels(db, flags={CIK: {"late_filing": False, "8k_red_flag": False}})
    assert lab["8k_red_flag"] is None
    assert ix.parity["8k_red_flag"] == {"compared": 0, "left_out": 1}


# ---- through m13 -----------------------------------------------------------------------------

def ranked(con):
    from tests.test_m13_runner import ranked as rk
    return rk(con)


def test_m13_labels_take_the_index_check(db):
    add_buy(db, CIK, "b1")
    clean(db)
    lab = m13.labels(db, ranked(db), AS_OF)[CIK]
    assert lab["8k_red_flag"] is False and lab["late_filing"] is False


def test_m13_labels_without_index_evidence_are_unchanged(db):
    add_buy(db, CIK, "b1")
    lab = m13.labels(db, ranked(db), AS_OF)[CIK]
    assert lab["late_filing"] is None and lab["8k_red_flag"] is None


# ---- the ingest job --------------------------------------------------------------------------

def test_ingest_reads_each_quarter_not_read_through_and_reports_failures(db, monkeypatch):
    from argparse import Namespace
    from src import cli
    read(db, "2024q1", [])                                     # read through its end: skipped
    good = gz(form_idx([eightk(date(2024, 7, 1), 1)], date(2024, 9, 30)))
    asked = []

    class Client:
        def get_exact(self, url):
            asked.append(url)
            if "QTR2" in url:
                return b"<html>busy</html>", {"Content-Length": "17"}
            return good, headers(good)
    monkeypatch.setattr(cli, "_client", lambda: Client())
    with pytest.raises(RuntimeError, match="1 quarters failed: 2024q2"):
        cli.ingest_nt8k_index(db, Namespace(since="2024q1", until="2024q3"))
    assert asked == ["https://www.sec.gov/Archives/edgar/full-index/2024/QTR2/form.gz",
                     "https://www.sec.gov/Archives/edgar/full-index/2024/QTR3/form.gz"]
    assert [q for (q,) in db.execute("SELECT quarter FROM nt8k_quarters ORDER BY 1").fetchall()] == ["2024q1", "2024q3"]


def test_a_name_with_a_latin1_line_separator_byte_is_one_line(db):
    """A UTF-8 name read as latin-1 can hold \\x85 (NEL, e.g. 'Å' is c3 85) or \\x1c-\\x1e, which
    str.splitlines() treats as line ends. form.idx ends lines with \\n only."""
    lines = [idx_line("8-K", "Ã\x85SA AB \x1c\x0b", CIK, date(2024, 7, 1), accn(1))]
    raw = gz(form_idx(lines, date(2024, 9, 30)))
    assert nx.load_quarter(db, "2024q3", raw, headers(raw), FETCHED) == 1
    assert db.execute("SELECT accn, cik FROM nt8k_index").fetchall() == [(accn(1), CIK)]


def test_step_6_forward_never_reads_the_index(db, monkeypatch):
    """Self-review S1: the index feeds only step 5 (plan, "What this does not change"). Step 6
    writes each month-end once, on the day: a parity stop there would lose the record."""
    add_buy(db, CIK, "b1")
    clean(db)

    def boom(*a, **k):
        raise AssertionError("step 6 read the index check")
    monkeypatch.setattr(nt8k_check.IndexCheck, "labels", boom)
    monkeypatch.setattr(nt8k_check, "load", boom)
    rec = m13.forward(db, AS_OF, [], commit="c", db_sha256="s")
    assert rec["labels"][str(CIK)]["late_filing"] is None and rec["labels"][str(CIK)]["8k_red_flag"] is None


def test_codex_c1_a_pair_listed_in_two_quarters_is_a_conflict_in_the_quarter_check(db):
    """Codex C1 (2026-12-05): a pair listed in 2024q3 and again in 2024q4 with another date is a
    conflict, as in the pick label, even in the quarter whose date matches the load. 98 matched,
    1 missing, 1 such pair: 98 of 100, a fail (99 of 100 before the fix)."""
    lines = priced_8ks(db, "2024q3", date(2024, 7, 1), 99, 98)        # 98 matched, 1 missing
    twice = "0000320193-24-000999"
    lines.append(idx_line("8-K", "OTHER CO", OTHER, date(2024, 9, 30), twice))
    db.execute("INSERT INTO filings_8k VALUES (?, ?, '8-K', DATE '2024-09-30', NULL, NULL, '2.02', NULL)", [twice, OTHER])
    read(db, "2024q3", lines)
    read(db, "2024q4", [idx_line("8-K", "OTHER CO", OTHER, date(2024, 10, 1), twice)])
    c = nt8k_check.load(db).checks[("8k_red_flag", "2024q3")]
    assert (c["listed"], c["matched"], c["conflicts"], c["pass"]) == (100, 98, 1, False)
