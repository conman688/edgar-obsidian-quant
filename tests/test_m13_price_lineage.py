"""M13 price lineage (plan reports/m13-price-lineage-plan-2026-12-14.md, self-review resolved).

Today's ticker map stores a ticker's whole history under its current CIK, so after a holding-company
succession the predecessor's years of trading sit under the successor (Exxon 34088 -> 2115436,
Google 1288776 -> 1652044). Inside `price_lineage(con)`, an edge with a continuity quote copies the
successor's series, splits, dividends and price status to the predecessor from `continuity_from`
on (A.1, A.2, A.4). One member per date: before `active_from` the predecessor, from it the
successor (A.3). Outside the context nothing changes (A.6).
"""
from datetime import date

import pytest

from src.backtest import returns_sql
from src.db.lineage import LINEAGE_SEED, price_lineage
from src.db.schema import connect
from src.screen import metrics_sql
from tests.test_m4_screen import AS_OF, add_company, cheap_company

PRED, SUCC = 1111, 2222
CONT = {(PRED, SUCC): (date(2024, 1, 1), "acc-10k", "common stock (SUCC) is traded on the NYSE")}


@pytest.fixture
def con():
    c = connect(":memory:")
    c.execute("DELETE FROM issuer_lineage_classes"); c.execute("DELETE FROM issuer_lineage")   # seeds aside
    # The predecessor files and has no prices; the successor holds the series and has no facts yet.
    add_company(c, PRED, "PRED", cheap_company())
    c.execute("DELETE FROM prices WHERE cik = ?", [PRED]); c.execute("DELETE FROM price_status WHERE cik = ?", [PRED])
    add_company(c, SUCC, "SUCC", {})
    c.execute("INSERT INTO prices (cik, ticker, price_date, close_raw, source) VALUES (?, 'SUCC', DATE '2024-10-31', 15.0, 't')",
              [SUCC])
    return c


def edge(con, effective="2024-10-01", ratio=1.0, symbol="SUCC"):
    con.execute("INSERT INTO issuer_lineage VALUES (?, ?, ?, 'acc-12b', '8-K12B', ?, 'Item 2.01', 'exchanged for one share', "
                "'acc-12b', ?, 'cover page', 'Common Stock SUCC', ?)", [PRED, SUCC, effective, effective, effective, ratio])
    con.execute("INSERT INTO issuer_lineage_classes VALUES (?, ?, 'Old common', 'New common', ?)", [PRED, SUCC, symbol])


def rows(con, d=AS_OF, continuity=CONT, lineage=True):
    def get():
        rel = con.sql(metrics_sql(90, "as_first_reported", lineage=lineage), params={"as_of": d})
        return {r["cik"]: r for r in (dict(zip(rel.columns, t)) for t in rel.fetchall())}
    if not lineage:
        return get()
    with price_lineage(con, continuity):
        return get()


# --- A.1, A.3: the predecessor is priced from the copy, one member per date ---------------

def test_before_active_from_the_predecessor_is_priced_and_the_successor_is_not_a_member(con):
    edge(con)
    got = rows(con)
    assert set(got) == {PRED}
    assert (got[PRED]["ticker"], got[PRED]["close_raw"], got[PRED]["mcap"]) == ("SUCC", 12.0, 12_000_000)


def test_one_member_per_date_and_the_same_count_as_without_lineage(con):
    edge(con)
    assert len(rows(con)) == len(rows(con, lineage=False)) == 1
    assert set(rows(con, lineage=False)) == {SUCC}


def test_from_active_from_the_successor_is_the_member(con):
    edge(con)
    assert set(rows(con, date(2024, 11, 1))) == {SUCC}


def test_a_leg_opened_before_the_switch_gets_its_exit_after_it(con):
    edge(con)
    con.execute(f"CREATE TEMP TABLE src AS SELECT {PRED} AS cik, DATE '2024-09-30' AS as_of, "
                "DATE '2024-08-30' AS price_date, 12.0 AS close_raw")
    with price_lineage(con, CONT):
        ret = con.execute(f"SELECT ret_1m FROM ({returns_sql('src')})").fetchone()[0]
    assert ret == pytest.approx(15.0 / 12.0 - 1)
    assert con.execute(f"SELECT ret_1m FROM ({returns_sql('src')})").fetchone()[0] is None   # without: no exit


def test_the_successors_window_after_the_switch_keeps_the_closes_before_it(con):
    edge(con)
    assert rows(con, date(2024, 11, 1))[SUCC]["hi_52w"] == 30.0     # the 2024-01-02 close


# --- A.2: conditions -------------------------------------------------------------------

def test_no_close_before_continuity_from_is_copied(con):
    edge(con)
    late = {(PRED, SUCC): (date(2024, 6, 1), "acc-10k", "quote")}
    assert rows(con)[PRED]["hi_52w"] == 30.0
    assert rows(con, continuity=late)[PRED]["hi_52w"] == 12.0


@pytest.mark.parametrize("kw, cont", [({}, {}), ({"ratio": 2.0}, CONT), ({"symbol": "OTHER"}, CONT)])
def test_an_edge_without_continuity_a_1_1_ratio_or_the_series_symbol_copies_nothing(con, kw, cont):
    edge(con, **kw)
    assert set(rows(con, continuity=cont)) == {SUCC}


# --- A.4: splits and dividends move with the series -------------------------------------

def test_a_successor_split_adjusts_the_predecessors_closes(con):
    edge(con)
    con.execute("INSERT INTO splits VALUES (?, DATE '2024-05-01', 2.0, 'yahoo')", [SUCC])
    assert rows(con)[PRED]["hi_52w"] == 15.0      # 30 before a 2-for-1 split is 15 on today's basis


def test_a_successor_dividend_counts_in_the_predecessors_return(con):
    edge(con)
    con.execute("INSERT INTO dividends VALUES (?, DATE '2024-10-15', 0.6, 'yahoo')", [SUCC])
    con.execute(f"CREATE TEMP TABLE src AS SELECT {PRED} AS cik, DATE '2024-09-30' AS as_of, "
                "DATE '2024-08-30' AS price_date, 12.0 AS close_raw")
    with price_lineage(con, CONT):
        ret = con.execute(f"SELECT ret_1m FROM ({returns_sql('src')})").fetchone()[0]
    assert ret == pytest.approx((15.0 + 0.6) / 12.0 - 1)


# --- A.6: outside the context nothing changes --------------------------------------------

def test_the_context_leaves_no_trace(con):
    edge(con)
    n = lambda: con.execute("SELECT count(*) FROM prices").fetchall()[0][0]    # noqa: E731
    temp = lambda: con.execute("SELECT count(*) FROM duckdb_tables() WHERE temporary").fetchall() + \
        con.execute("SELECT list_sort(list(view_name)) FROM duckdb_views() WHERE temporary").fetchall()  # noqa: E731
    before, objects = n(), temp()
    with price_lineage(con, CONT):
        assert n() > before
    assert (n(), temp()) == (before, objects)
    assert set(rows(con, lineage=False)) == {SUCC}


def test_lineage_sql_outside_the_context_is_refused(con):
    with pytest.raises(Exception, match="lineage_copy"):
        con.sql(metrics_sql(90, "as_first_reported", lineage=True), params={"as_of": AS_OF}).fetchall()


def test_the_seeded_edges_carry_continuity():
    by = {(e.predecessor_cik, e.successor_cik): e for e in LINEAGE_SEED}
    assert by[(34088, 2115436)].continuity_from == date(2009, 1, 1)
    assert by[(1288776, 1652044)].continuity_from == date(2004, 8, 19)
    assert all(e.continuity_accn and e.continuity_quote for e in LINEAGE_SEED)
