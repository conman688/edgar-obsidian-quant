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


# ---- part 2: exits from filings ----------------------------------------------------------------

AS_OF_X = date(2020, 6, 30)
TARGET = date(2021, 6, 30)                                          # the 12-month horizon's end
_n = iter(range(100, 10_000))


def eight_k(con, filed: date, items: str, cik: int = CIK, form: str = "8-K"):
    con.execute("INSERT INTO filings_8k VALUES (?, ?, ?, ?, NULL, NULL, ?, NULL)",
                [accn(next(_n), 20), cik, form, filed, items])


def exit_form(con, form: str, filed: date, cik: int = CIK):
    con.execute("INSERT INTO exit_index VALUES ('x', ?, ?, ?, ?)", [accn(next(_n), 20), cik, form, filed])


def periodic(con, filed: date, cik: int = CIK, form: str = "10-Q"):
    con.execute("""INSERT INTO xbrl_facts (cik, taxonomy, tag, unit, period_start, period_end, period_days, period_kind, value,
                                         accn, fy, fp, form, filed, frame)
                   VALUES (?, 'us-gaap', 'Assets', 'USD', ?, ?, 0, 'instant', 1, ?, 2020, 'Q1', ?, ?, NULL)""",
                [cik, filed, filed, accn(next(_n), 20), form, filed])


def exit_type(con, cik: int = CIK, as_of: date = AS_OF_X, target: date = TARGET) -> str:
    from src import survivorship as sv
    sv.prepare(con)
    con.execute("CREATE OR REPLACE TEMP TABLE w AS SELECT ?::INTEGER AS cik, ?::DATE AS as_of, ?::DATE AS target",
                [cik, as_of, target])
    return con.execute(f"SELECT exit_type FROM ({sv.exit_type_sql('w')})").fetchall()[0][0]


def test_bankruptcy_is_an_8k_item_1_03_in_the_window(con):
    eight_k(con, date(2020, 9, 1), "1.03,9.01")
    assert exit_type(con) == "bankruptcy"


def test_a_merger_is_items_2_01_and_5_01_in_one_8k(con):
    eight_k(con, date(2020, 9, 1), "2.01,5.01,9.01")
    assert exit_type(con) == "merger"


def test_2_01_alone_is_not_a_merger(con):
    eight_k(con, date(2020, 9, 1), "2.01,9.01")
    assert exit_type(con) == "unknown"


def test_a_form_25_soon_after_a_merger_belongs_to_the_merger(con):
    eight_k(con, date(2020, 8, 1), "3.01")
    eight_k(con, date(2020, 9, 1), "2.01,5.01")
    exit_form(con, "25-NSE", date(2020, 10, 15))
    assert exit_type(con) == "merger"
    con.execute("DELETE FROM filings_8k WHERE items = '2.01,5.01'")
    assert exit_type(con) == "delisting"


def test_a_delisting_is_a_3_01_then_a_form_25_within_a_year_dated_by_the_form_25(con):
    eight_k(con, date(2020, 1, 15), "3.01")                       # before as_of
    exit_form(con, "25", date(2020, 12, 1))                       # inside the window
    assert exit_type(con) == "delisting"
    con.execute("DELETE FROM exit_index")
    exit_form(con, "25", date(2021, 1, 20))                       # more than 365 days after the 3.01
    assert exit_type(con) == "unknown"


def test_a_3_01_with_no_form_25_is_not_an_exit(con):
    eight_k(con, date(2020, 9, 1), "3.01")
    periodic(con, date(2021, 5, 14))
    assert exit_type(con) == "none"


def test_a_form_15_is_a_deregistration_unless_a_merger_or_bankruptcy_came_first(con):
    exit_form(con, "15-12G", date(2020, 11, 2))
    assert exit_type(con) == "deregistration"
    eight_k(con, date(2020, 3, 2), "1.03")                        # before as_of, within a year
    assert exit_type(con) == "unknown"                            # the Form 15 is the bankruptcy's


def test_the_first_exit_in_the_window_decides(con):
    exit_form(con, "15-15D", date(2020, 8, 3))
    eight_k(con, date(2020, 12, 1), "1.03")
    assert exit_type(con) == "deregistration"


def test_one_day_with_two_exits_takes_the_worse(con):
    eight_k(con, date(2020, 8, 3), "2.01,5.01,1.03")
    assert exit_type(con) == "bankruptcy"


def test_still_filing_is_none_and_stopping_is_unknown(con):
    periodic(con, date(2021, 2, 1))                               # 149 days before the target
    assert exit_type(con) == "none"
    con.execute("DELETE FROM xbrl_facts")
    periodic(con, date(2021, 1, 30))                              # 151 days before: stopped
    assert exit_type(con) == "unknown"


def test_an_exit_after_the_horizon_counts_as_none(con):
    eight_k(con, date(2021, 7, 1), "1.03")
    assert exit_type(con) == "none"


def test_an_exit_on_the_rebalance_date_is_before_the_window(con):
    eight_k(con, AS_OF_X, "1.03")
    assert exit_type(con) == "unknown"


def test_a_lineage_continuation_in_the_window_is_not_an_exit(con):
    exit_form(con, "25", date(2020, 9, 1))
    eight_k(con, date(2020, 8, 1), "3.01")
    con.execute("INSERT INTO issuer_lineage (predecessor_cik, successor_cik, effective) VALUES (?, 1, DATE '2020-09-01')",
                [CIK])
    assert exit_type(con) == "none"
