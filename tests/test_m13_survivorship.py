"""M13 item 9: the survivorship correction (plan reports/m13-survivorship-plan-2026-12-08.md).

Part 1: Forms 25 and 15 from EDGAR's form.idx, read as the NT and 8-K evidence is (the same body
proofs, the same daily-index rebuild), into their own tables.
"""
from datetime import date, datetime

import pytest

from src.ingestion import nt8k_index as nx
from tests.test_failure_modes import CIK
from tests.test_m12_13dg import form_idx, idx_line
from tests.test_m13_nt8k_index import FETCHED, accn, gz, headers
from tests.test_header_only_index import HEADER_ONLY
from tests.test_m4_screen import con  # noqa: F401


def exit_line(form: str, filed: date, n: int, cik: int = CIK) -> str:
    return idx_line(form, "ACME CORP", cik, filed, accn(n))


# ---- part 1: Forms 25 and 15 -------------------------------------------------------------------

def test_an_exit_quarter_keeps_only_forms_25_and_15(con):
    lines = [exit_line("25", date(2024, 7, 1), 1), exit_line("25-NSE", date(2024, 7, 2), 2),
             exit_line("15-12B", date(2024, 7, 3), 3), exit_line("15-12G", date(2024, 7, 5), 4),
             exit_line("15-15D", date(2024, 7, 8), 5), exit_line("25-NSE/A", date(2024, 7, 9), 6),
             exit_line("15F-12B", date(2024, 7, 10), 7), exit_line("8-K", date(2024, 7, 11), 8)]
    raw = gz(form_idx(lines, date(2024, 9, 30)))
    assert nx.load_quarter(con, "2024q3", raw, headers(raw), FETCHED, nx.EXITS) == 5
    assert con.execute("SELECT form_type FROM exit_index ORDER BY accn").fetchall() == [
        ("25",), ("25-NSE",), ("15-12B",), ("15-12G",), ("15-15D",)]
    q, n, _, nbytes, _, at, source = con.execute("SELECT * FROM exit_quarters").fetchall()[0]
    assert (q, n, nbytes, at, source) == ("2024q3", 5, len(raw), datetime(2024, 10, 1), "full-index")
    # the NT and 8-K evidence is not touched
    assert con.execute("SELECT count(*) FROM nt8k_index").fetchall() == [(0,)]
    assert con.execute("SELECT count(*) FROM nt8k_quarters").fetchall() == [(0,)]


def test_an_nt8k_read_does_not_touch_the_exit_tables(con):
    raw = gz(form_idx([exit_line("25", date(2024, 7, 1), 1), exit_line("8-K", date(2024, 7, 2), 2)],
                      date(2024, 9, 30)))
    assert nx.load_quarter(con, "2024q3", raw, headers(raw), FETCHED) == 1
    assert con.execute("SELECT count(*) FROM exit_index").fetchall() == [(0,)]
    assert con.execute("SELECT count(*) FROM exit_quarters").fetchall() == [(0,)]


def test_an_incomplete_exit_body_changes_nothing(con):
    good = gz(form_idx([exit_line("25", date(2024, 7, 1), 1)], date(2024, 9, 30)))
    nx.load_quarter(con, "2024q3", good, headers(good), FETCHED, nx.EXITS)
    cut = good[:-4]
    with pytest.raises(nx.BadIndex):
        nx.load_quarter(con, "2024q3", cut, headers(cut), FETCHED, nx.EXITS)
    assert con.execute("SELECT count(*) FROM exit_index").fetchall() == [(1,)]


def test_read_through_is_per_table(con):
    raw = gz(form_idx([], date(2024, 9, 30)))
    nx.load_quarter(con, "2024q3", raw, headers(raw), FETCHED, nx.EXITS)
    assert nx.read_through(con, nx.EXITS) == {"2024q3"}
    assert nx.read_through(con) == set()


def test_ingest_exit_index_reads_each_quarter_and_rebuilds_a_header_only_one(con, monkeypatch):
    from argparse import Namespace

    from src import cli
    from src.ingestion import daily_index
    good = gz(form_idx([exit_line("15-12G", date(2024, 7, 1), 1)], date(2024, 9, 30)))
    empty = gz(HEADER_ONLY)                                        # header only, quarter ended

    class Client:
        def get_exact(self, url):
            return (empty, headers(empty)) if "QTR2" in url else (good, headers(good))

    rebuilt_text = form_idx([exit_line("25-NSE", date(2024, 5, 1), 2)], date(2024, 6, 28))

    class Rebuilt:
        text, sha256, nbytes, last_modified, files = rebuilt_text, "0" * 64, 10, None, 63
    monkeypatch.setattr(cli, "_client", lambda: Client())
    monkeypatch.setattr(daily_index, "rebuild", lambda client, q, now: Rebuilt())
    cli.ingest_exit_index(con, Namespace(since="2024q2", until="2024q3"))
    assert con.execute("SELECT quarter, form_type FROM exit_index ORDER BY 1").fetchall() == [
        ("2024q2", "25-NSE"), ("2024q3", "15-12G")]
    assert con.execute("SELECT quarter, source FROM exit_quarters ORDER BY 1").fetchall() == [
        ("2024q2", "daily-index"), ("2024q3", "full-index")]
