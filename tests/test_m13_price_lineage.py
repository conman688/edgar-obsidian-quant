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
from src.db.lineage import LINEAGE_SEED, holding_sql, price_lineage
from src.db.schema import connect
from src.screen import metrics_sql
from tests.test_m4_screen import AS_OF, add_company, cheap_company

PRED, SUCC = 1111, 2222
# (continuity_from, accession, quote, symbols): the feed symbols that identify the proved class on a
# row date, each (symbol, last day or None for the current one). Review C2.
SYMS = (("SUCC", None),)
CONT = {(PRED, SUCC): (date(2024, 1, 1), "acc-10k", "common stock (SUCC) is traded on the NYSE", SYMS)}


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
    late = {(PRED, SUCC): (date(2024, 6, 1), "acc-10k", "quote", SYMS)}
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
    with pytest.raises(Exception, match="lineage_(copy|stored)"):
        con.sql(metrics_sql(90, "as_first_reported", lineage=True), params={"as_of": AS_OF}).fetchall()


def test_the_seeded_edges_carry_continuity():
    by = {(e.predecessor_cik, e.successor_cik): e for e in LINEAGE_SEED}
    assert by[(34088, 2115436)].continuity_from == date(2009, 1, 1)
    assert by[(1288776, 1652044)].continuity_from == date(2004, 8, 19)
    assert all(e.continuity_accn and e.continuity_quote for e in LINEAGE_SEED)


# --- Codex review round 1 -------------------------------------------------------------------

def src_leg(con):
    con.execute(f"CREATE OR REPLACE TEMP TABLE src AS SELECT {PRED} AS cik, DATE '2024-09-30' AS as_of, "
                "DATE '2024-08-30' AS price_date, 12.0 AS close_raw")
    with price_lineage(con, CONT):
        return con.execute(f"SELECT ret_1m FROM ({returns_sql('src')})").fetchone()[0]


def restore_predecessor_series(con):
    """The predecessor keeps a stored status and closes overlapping the copy (C1)."""
    con.execute("INSERT INTO price_status VALUES (?, 'PRED', 'ok', DATE '2023-01-03', DATE '2024-08-30', NULL, now())", [PRED])
    con.executemany("INSERT INTO prices (cik, ticker, price_date, close_raw, source) VALUES (?, 'PRED', ?, ?, 't')",
                    [(PRED, date(2023, 6, 1), 9.0), (PRED, date(2024, 8, 30), 11.0)])


def test_c1_overlapping_stored_rows_give_one_member_on_one_series(con):
    edge(con)
    restore_predecessor_series(con)
    with price_lineage(con, CONT):
        assert con.execute(f"SELECT count(*) FROM price_status WHERE cik = {PRED}").fetchone()[0] == 1
        assert con.execute(f"SELECT count(*) FROM prices WHERE cik = {PRED} AND price_date = DATE '2024-08-30'"
                           ).fetchone()[0] == 1
    got = rows(con)
    assert list(got) == [PRED]
    assert got[PRED]["close_raw"] == 12.0          # the copied series wins from continuity_from on
    assert got[PRED]["hi_52w"] == 30.0             # the predecessor's own 2023 close is before it


def test_c1_an_action_stored_under_both_ciks_counts_once(con):
    edge(con)
    restore_predecessor_series(con)
    for c in (PRED, SUCC):
        con.execute("INSERT INTO dividends VALUES (?, DATE '2024-10-15', 0.6, 'yahoo')", [c])
        con.execute("INSERT INTO splits VALUES (?, DATE '2024-05-01', 2.0, 'yahoo')", [c])
    assert rows(con)[PRED]["hi_52w"] == 15.0       # one 2-for-1 split, not two
    assert src_leg(con) == pytest.approx((15.0 + 0.6) / 12.0 - 1)


def stamp(con, ticker, before=None):
    con.execute(f"UPDATE prices SET ticker = ? WHERE cik = {SUCC}" + (f" AND price_date < DATE '{before}'" if before else ""),
                [ticker])


def test_c2_a_close_stamped_with_another_symbol_is_not_copied(con):
    edge(con)
    stamp(con, "UNBOUND", before="2024-06-01")
    assert rows(con)[PRED]["hi_52w"] == 12.0       # only the bound closes, from June on


def test_c2_no_bound_close_copies_nothing_and_leaves_one_member(con):
    edge(con)
    stamp(con, "UNBOUND")
    for d in (AS_OF, date(2024, 11, 1)):
        assert PRED not in rows(con, d)


def test_c2_a_proved_symbol_change_is_copied(con):
    edge(con)
    stamp(con, "OLD", before="2024-06-01")
    cont = {(PRED, SUCC): (date(2024, 1, 1), "acc-10k", "quote", (("OLD", date(2024, 5, 31)), ("SUCC", None)))}
    assert rows(con, continuity=cont)[PRED]["hi_52w"] == 30.0


def test_c2_the_continuity_class_must_be_the_priced_series(con):
    """A quote proving class A never copies a class C series (the seeded Alphabet case, C2)."""
    edge(con)
    con.execute("INSERT INTO issuer_lineage_classes VALUES (?, ?, 'Old class C', 'New class C', 'CLC')", [PRED, SUCC])
    con.execute(f"UPDATE price_status SET ticker = 'CLC' WHERE cik = {SUCC}")
    stamp(con, "CLC")
    assert PRED not in rows(con)


def test_c2_a_dated_ticker_mismatch_after_the_switch_leaves_one_member(con):
    edge(con)
    con.execute(f"UPDATE prices SET ticker = 'NEWTK' WHERE cik = {SUCC} AND price_date = DATE '2024-10-31'")
    assert PRED not in rows(con, date(2024, 11, 1))


def test_c3_the_insider_price_check_reads_the_stored_closes(con):
    """Plan Part B: lineage changes valuation, not the insider gate. A $40 buy on 2024-08-15 has no
    stored close under the predecessor, so it counts as it does in the live screen."""
    from tests.test_m4_screen import add_buy
    edge(con)
    add_buy(con, PRED, "buy-1", price=40.0)
    assert rows(con)[PRED]["insider_buy_90d_usd"] == 400_000


def test_c4_a_proved_1_1_switch_is_no_trade(con):
    from src.backtest import evaluate
    edge(con)
    con.execute(f"""CREATE TEMP TABLE rk AS SELECT * FROM (VALUES
        (DATE '2024-09-30', {PRED}, 'shortlist', 0.0), (DATE '2024-09-30', 9, 'pass', 0.0),
        (DATE '2024-10-31', {SUCC}, 'shortlist', 0.0), (DATE '2024-10-31', 9, 'pass', 0.0))
        t(as_of, cik, status, r)""")
    con.execute("ALTER TABLE rk ADD COLUMN ret_1m DOUBLE"); con.execute("UPDATE rk SET ret_1m = r")
    for h in (3, 6, 12):
        con.execute(f"ALTER TABLE rk ADD COLUMN ret_{h}m DOUBLE")
    charged = [m["strategy"] for m in evaluate(con, "rk", 50)["series"]]
    assert charged[1] == pytest.approx(-0.01)              # unrelated CIKs: a sale and a purchase
    with price_lineage(con, CONT):
        con.execute(f"CREATE TEMP TABLE rk2 AS {holding_sql('rk')}")
    assert [m["strategy"] for m in evaluate(con, "rk2", 50)["series"]][1] == 0.0


def test_the_seeded_edges_name_the_proved_class_symbols():
    by = {(e.predecessor_cik, e.successor_cik): e for e in LINEAGE_SEED}
    assert by[(34088, 2115436)].continuity_symbols == (("XOM", None),)
    assert by[(1288776, 1652044)].continuity_symbols == (("GOOG", date(2014, 4, 2)), ("GOOGL", None))


# --- Codex review round 2 -------------------------------------------------------------------

def snapshot_buys(con, cache):
    """A lineage snapshot at AS_OF from `cache`: (snapshots rebuilt, PRED's insider_buy_90d_usd)."""
    import pyarrow.parquet as pq
    from src.backtest import _snapshot_dir, snapshots
    n = snapshots(con, [AS_OF], "as_first_reported", cache, lineage=True)
    t = pq.read_table(_snapshot_dir(cache, "as_first_reported", "today", True) / f"metrics-{AS_OF}.parquet").to_pylist()
    return n, next(r["insider_buy_90d_usd"] for r in t if r["cik"] == PRED)


def test_c5_a_stored_close_read_by_the_insider_gate_invalidates_a_warm_cache(con, tmp_path, monkeypatch):
    """The insider gate reads the stored closes (C3); the lineage fingerprint hashed only the scoped
    series, so a stored predecessor close behind the copy left a stale $400,000 cluster cached."""
    from tests.test_m4_screen import add_buy
    import src.db.lineage as lin
    monkeypatch.setattr(lin, "seed_continuity", lambda: CONT)
    edge(con)
    add_buy(con, PRED, "buy-1", price=40.0)
    assert snapshot_buys(con, tmp_path / "warm") == (1, 400_000)
    con.execute("INSERT INTO prices (cik, ticker, price_date, close_raw, source) VALUES (?, 'PRED', DATE '2024-08-15', 12.0, 't')",
                [PRED])
    clean = snapshot_buys(con, tmp_path / "clean")
    assert clean[1] != 400_000                          # the $40 buy is now off the stored close
    assert snapshot_buys(con, tmp_path / "warm") == clean


def test_c5_a_stored_split_read_by_the_insider_gate_invalidates_a_warm_cache(con, tmp_path, monkeypatch):
    from tests.test_m4_screen import add_buy
    import src.db.lineage as lin
    monkeypatch.setattr(lin, "seed_continuity", lambda: CONT)
    edge(con)
    add_buy(con, PRED, "buy-1", price=40.0)
    # A stored close the day before the buy; a stored split between them puts the $40 buy at $160.
    con.execute("INSERT INTO prices (cik, ticker, price_date, close_raw, source) VALUES (?, 'PRED', DATE '2024-08-14', 40.0, 't')",
                [PRED])
    first = snapshot_buys(con, tmp_path / "warm")
    assert first == (1, 400_000)
    con.execute("INSERT INTO splits VALUES (?, DATE '2024-08-15', 4.0, 'yahoo')", [PRED])    # stored only
    clean = snapshot_buys(con, tmp_path / "clean")
    assert clean[1] != first[1]
    assert snapshot_buys(con, tmp_path / "warm") == clean


def renamed_series(con):
    """OLD until 2024-05-31 ($12 that day), SUCC from June ($13 on 06-28), a close on 07-01 so the
    June exit is known. The quote proves both symbols."""
    edge(con)
    stamp(con, "OLD", before="2024-06-01")
    con.executemany("INSERT INTO prices (cik, ticker, price_date, close_raw, source) VALUES (?, ?, ?, ?, 't')",
                    [(SUCC, "OLD", date(2024, 5, 31), 12.0), (SUCC, "SUCC", date(2024, 6, 28), 13.0),
                     (SUCC, "SUCC", date(2024, 7, 1), 13.5)])
    return {(PRED, SUCC): (date(2024, 1, 1), "acc-10k", "quote", (("OLD", date(2024, 5, 31)), ("SUCC", None)))}


def may_leg(con, cik, cont):
    from src.backtest import returns_sql
    con.execute(f"CREATE OR REPLACE TEMP TABLE src AS SELECT {cik} AS cik, DATE '2024-05-31' AS as_of, "
                "DATE '2024-05-31' AS price_date, 12.0 AS close_raw")
    with price_lineage(con, cont):
        return con.execute(f"SELECT ret_1m, price_break_1m FROM ({returns_sql('src', lineage=True)})").fetchone()


@pytest.mark.parametrize("cik", [PRED, SUCC])
def test_c6_a_proved_symbol_change_keeps_the_return(con, cik):
    ret, broke = may_leg(con, cik, renamed_series(con))
    assert broke is False and ret == pytest.approx(13.0 / 12.0 - 1)


def test_c6_an_unproved_symbol_change_still_breaks_the_return(con):
    renamed_series(con)
    assert may_leg(con, SUCC, CONT) == (None, True)          # the quote proves SUCC only
    con.execute(f"CREATE OR REPLACE TEMP TABLE src AS SELECT {SUCC} AS cik, DATE '2024-05-31' AS as_of, "
                "DATE '2024-05-31' AS price_date, 12.0 AS close_raw")
    assert con.execute(f"SELECT ret_1m, price_break_1m FROM ({returns_sql('src')})").fetchone() == (None, True)


def test_c6_the_cover_check_keeps_the_dated_symbols(con):
    cont = renamed_series(con)
    with price_lineage(con, cont):
        got = con.execute(f"SELECT ticker FROM prices WHERE cik = {PRED} AND price_date IN "
                          "(DATE '2024-05-31', DATE '2024-06-28') ORDER BY price_date").fetchall()
    assert got == [("OLD",), ("SUCC",)]
