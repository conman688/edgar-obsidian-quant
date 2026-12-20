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
    with pytest.raises(Exception, match="lineage_(copy|stored|series)"):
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


# --- Codex review round 3 (re-check round 2) -------------------------------------------------

def ranked(con, cont, cik=PRED):
    from src.screen import Filters, rank_sql
    with price_lineage(con, cont):
        rel = con.sql(rank_sql(Filters(), f"({metrics_sql(90, 'as_first_reported', lineage=True)})"), params={"as_of": AS_OF})
        return {r["cik"]: r for r in (dict(zip(rel.columns, t)) for t in rel.fetchall())}[cik]


def own_close(con, day, close, ticker="SUCC", cik=PRED):
    con.execute("INSERT INTO prices (cik, ticker, price_date, close_raw, source) VALUES (?, ?, ?, ?, 't')",
                [cik, ticker, day, close])


def test_c7_a_proved_symbol_change_does_not_quarantine_the_rank(con):
    """The return check (C6) reads a proved OLD -> SUCC as one series; the valuation's ticker_change
    still counted raw tickers, so an eligible pick was quarantined."""
    from tests.test_m4_screen import add_buy
    edge(con)
    add_buy(con, PRED, "buy-1", price=12.0)
    control = ranked(con, CONT)
    assert (control["status"], control["issues"]) == ("shortlist", [])
    stamp(con, "OLD", before="2024-06-01")
    cont = {(PRED, SUCC): (date(2024, 1, 1), "acc-10k", "quote", (("OLD", date(2024, 5, 31)), ("SUCC", None)))}
    got = ranked(con, cont)
    assert (got["status"], got["issues"], got["ticker"]) == ("shortlist", [], "SUCC")


def test_c7_an_unproved_symbol_change_is_still_quarantined(con):
    from tests.test_m4_screen import add_buy
    edge(con)
    add_buy(con, PRED, "buy-1", price=12.0)
    own_close(con, date(2023, 12, 29), 12.0, "ODD")      # inside the year, before the copy starts
    got = ranked(con, CONT)
    assert got["status"] == "quarantine" and got["issues"] == ["ticker_change"]


@pytest.mark.parametrize("cik", [PRED, SUCC])
def test_c7_one_stored_symbol_across_the_copy_start_is_not_a_change(con, cik):
    """SUCC before continuity_from is not proved by the quote, but the symbol never changed."""
    edge(con)
    if cik == PRED:
        own_close(con, date(2024, 1, 2), 30.0)
    late = {(PRED, SUCC): (date(2024, 6, 1), "acc-10k", "quote", SYMS)}
    d = AS_OF if cik == PRED else date(2024, 11, 1)
    assert "ticker_change" not in rows(con, d, continuity=late)[cik]["issues"]
    con.execute(f"CREATE OR REPLACE TEMP TABLE src AS SELECT {cik} AS cik, DATE '2024-05-31' AS as_of, "
                "DATE '2024-01-02' AS price_date, 30.0 AS close_raw")
    own_close(con, date(2024, 6, 28), 28.0, cik=SUCC)
    own_close(con, date(2024, 7, 1), 28.0, cik=SUCC)
    with price_lineage(con, late):
        got = con.execute(f"SELECT ret_1m, price_break_1m FROM ({returns_sql('src', lineage=True)})").fetchone()
    assert got == (pytest.approx(28.0 / 30.0 - 1), False)


def scoped(con, sql):
    with price_lineage(con, CONT):
        return con.execute(sql).fetchall()


def only_the_october_close(con):
    edge(con)
    con.execute(f"DELETE FROM prices WHERE cik = {SUCC} AND price_date < DATE '2024-10-31'")


def test_c8_a_later_successor_close_does_not_erase_the_predecessors_own(con):
    only_the_october_close(con)
    own_close(con, AS_OF, 12.0)
    assert rows(con)[PRED]["close_raw"] == 12.0
    assert scoped(con, f"SELECT price_date, close_raw FROM prices WHERE cik = {PRED} ORDER BY 1") == [
        (AS_OF, 12.0), (date(2024, 10, 31), 15.0)]


def test_c8_a_shared_date_has_one_close_and_a_gap_in_the_copy_is_filled(con):
    edge(con)
    own_close(con, date(2024, 8, 30), 11.0)              # the copy has $12 that day: it wins
    own_close(con, date(2024, 10, 15), 14.0)             # the copy has none that day
    own_close(con, date(2024, 10, 16), 99.0, "PRED")     # not a proved symbol, inside the copied series
    assert scoped(con, f"SELECT price_date, close_raw FROM prices WHERE cik = {PRED} "
                       "AND price_date >= DATE '2024-08-30' AND price_date NOT IN "
                       f"(SELECT price_date FROM lineage_stored_prices WHERE cik = {SUCC} AND price_date > DATE '2024-08-30') "
                       "ORDER BY 1") == [(date(2024, 8, 30), 12.0), (date(2024, 10, 15), 14.0)]


def test_c8_an_unproved_own_series_stays_available_but_separate(con):
    """Before the copy's first close the predecessor's own series is all there is, so it is kept
    whatever its symbol; a return from it into the copied series is still a break."""
    from src.backtest import returns_sql
    only_the_october_close(con)
    own_close(con, AS_OF, 12.0, "PRED")
    own_close(con, date(2024, 11, 1), 15.0, cik=SUCC)
    assert rows(con)[PRED]["close_raw"] == 12.0
    con.execute(f"CREATE OR REPLACE TEMP TABLE src AS SELECT {PRED} AS cik, DATE '2024-09-30' AS as_of, "
                "DATE '2024-09-03' AS price_date, 12.0 AS close_raw")
    with price_lineage(con, CONT):
        assert con.execute(f"SELECT ret_1m, price_break_1m FROM ({returns_sql('src', lineage=True)})").fetchone() == (None, True)


def test_c8_an_own_action_follows_the_close_it_belongs_to(con):
    only_the_october_close(con)
    own_close(con, AS_OF, 12.0)
    con.executemany("INSERT INTO dividends VALUES (?, ?, ?, 'yahoo')", [
        (PRED, date(2024, 9, 10), 0.5),                                          # the own close's span: kept
        (PRED, date(2024, 9, 20), 0.6), (SUCC, date(2024, 9, 20), 0.6),          # under both CIKs: once
        (PRED, date(2024, 11, 5), 0.7)])                                         # the copy's span, not in the copy: held (C9)
    con.execute("INSERT INTO splits VALUES (?, DATE '2024-09-10', 2.0, 'yahoo')", [PRED])
    con.execute("INSERT INTO price_actions_held VALUES (?, 'split', DATE '2024-09-10', 2.0, 'SUCC', 'yahoo', now())", [PRED])
    assert scoped(con, f"SELECT ex_date, amount_raw FROM dividends WHERE cik = {PRED} ORDER BY 1") == [
        (date(2024, 9, 10), 0.5), (date(2024, 9, 20), 0.6)]
    assert scoped(con, f"SELECT ex_date FROM splits WHERE cik = {PRED}") == [(date(2024, 9, 10),)]
    assert scoped(con, f"SELECT ex_date, kind FROM price_actions_held WHERE cik = {PRED} ORDER BY 1") == [
        (date(2024, 9, 10), "split"), (date(2024, 11, 5), "dividend")]


# --- Codex review round 4 (re-check round 3) -------------------------------------------------

OCT31 = date(2024, 10, 31)


def boundary(con, ticker="SUCC", own_day=AS_OF):
    """Review C9: the proved series' $12 close is stored under the predecessor, then two $8 closes
    under the successor. A 2-for-1 split on the first copied close makes that +33.33%."""
    edge(con)
    con.execute("DELETE FROM prices WHERE cik IN (?, ?)", [PRED, SUCC])
    own_close(con, own_day, 12.0, ticker)
    own_close(con, OCT31, 8.0, cik=SUCC)
    own_close(con, date(2024, 11, 1), 8.0, cik=SUCC)


def split(con, cik, day=OCT31, ratio=2.0):
    con.execute("INSERT INTO splits VALUES (?, ?, ?, 'yahoo')", [cik, day, ratio])


def one_month(con, entry=AS_OF, as_of=date(2024, 9, 30), close=12.0, cont=CONT):
    """(ret_1m, price_break_1m) of the predecessor's leg, and its scoped split dates."""
    con.execute(f"CREATE OR REPLACE TEMP TABLE src AS SELECT {PRED} AS cik, DATE '{as_of}' AS as_of, "
                f"DATE '{entry}' AS price_date, {close} AS close_raw")
    with price_lineage(con, cont):
        got = con.execute(f"SELECT ret_1m, price_break_1m FROM ({returns_sql('src', lineage=True)})").fetchone()
        days = [d for (d,) in con.execute(f"SELECT ex_date FROM splits WHERE cik = {PRED} ORDER BY 1").fetchall()]
    return *got, days


@pytest.mark.parametrize("ciks", [[PRED], [SUCC], [PRED, SUCC]])
def test_c9_a_split_on_the_first_copied_close_counts_once_under_either_cik(con, ciks):
    boundary(con)
    for c in ciks:
        split(con, c)
    assert one_month(con) == (pytest.approx(8.0 / 6.0 - 1), False, [OCT31])


def test_c9_a_dividend_on_the_first_copied_close_counts(con):
    boundary(con)
    con.execute("INSERT INTO dividends VALUES (?, ?, 0.6, 'yahoo')", [PRED, OCT31])
    assert one_month(con)[:2] == (pytest.approx(8.6 / 12.0 - 1), False)


def test_c9_the_own_close_may_be_before_continuity_from(con):
    """The close before the split is outside the copy window; its symbol is the same, so the return
    check sees one series and the split must count."""
    boundary(con)
    split(con, PRED)
    late = {(PRED, SUCC): (date(2024, 10, 1), "acc-10k", "quote", SYMS)}
    assert one_month(con, cont=late) == (pytest.approx(8.0 / 6.0 - 1), False, [OCT31])


def test_c9_an_unproved_series_does_not_contribute_its_action(con):
    boundary(con, "PRED")
    split(con, PRED)
    assert one_month(con) == (None, True, [])
    assert scoped(con, f"SELECT count(*) FROM price_actions_held WHERE cik = {PRED}") == [(0,)]


def test_c9_a_split_only_the_predecessor_has_between_copied_closes_leaves_the_return_unknown(con):
    """Both closes are the successor's and its feed has no split: the two feeds disagree about one
    proved series, so the action is held, never dropped in silence."""
    boundary(con)
    own_close(con, AS_OF, 12.0, cik=SUCC)
    split(con, PRED)
    assert one_month(con) == (None, True, [])
    assert scoped(con, f"SELECT kind, ex_date, value FROM price_actions_held WHERE cik = {PRED}") == [("split", OCT31, 2.0)]


def test_c9_one_split_dated_differently_by_the_two_feeds_is_not_applied_twice(con):
    boundary(con)
    split(con, SUCC)
    split(con, PRED, date(2024, 10, 30))
    assert one_month(con) == (None, True, [date(2024, 10, 30)])      # the earlier record (C10)


@pytest.mark.parametrize("ticker, want", [("SUCC", (None, True)), ("OTHER", (pytest.approx(0.25), False))])
def test_c9_a_held_action_before_the_successors_first_close_blocks_only_its_own_class(con, ticker, want):
    """The importer holds an action dated before a company's first close. With the predecessor's close
    before it, that action is inside the proved series, unless its own symbol is not the proved one."""
    boundary(con)
    con.execute("UPDATE prices SET close_raw = 15.0 WHERE cik = ?", [SUCC])
    con.execute("INSERT INTO price_actions_held VALUES (?, 'split', DATE '2024-10-15', 2.0, ?, 'yahoo', now())", [SUCC, ticker])
    assert one_month(con)[:2] == want


# --- Codex review round 5 (re-check round 4) -------------------------------------------------

OCT29, OCT30 = date(2024, 10, 29), date(2024, 10, 30)


def own_split_fixture(con):
    """Review C10: the predecessor's own $12 and $6 closes around its 2-for-1 split on Oct 30; the
    succession is Nov 15 and the successor's closes start Oct 31."""
    edge(con, effective="2024-11-15")
    con.execute("DELETE FROM prices WHERE cik IN (?, ?)", [PRED, SUCC])
    own_close(con, OCT29, 12.0)
    own_close(con, OCT30, 6.0)
    own_close(con, OCT31, 6.0, cik=SUCC)
    own_close(con, date(2024, 11, 1), 6.0, cik=SUCC)
    con.execute("INSERT INTO price_status VALUES (?, 'SUCC', 'ok', ?, ?, NULL, now())", [PRED, OCT29, OCT30])


def screen_on(con, d):
    r = rows(con, d)[PRED]
    return {k: r[k] for k in ("close_raw", "mcap", "hi_52w", "issues")}


def test_c10_a_later_copied_split_does_not_change_the_earlier_screen(con):
    own_split_fixture(con)
    split(con, PRED, OCT30)
    before = screen_on(con, OCT30)
    assert before["hi_52w"] == 6.0 and "held_source_action" not in before["issues"]
    split(con, SUCC, OCT31)
    assert screen_on(con, OCT30) == before


def test_c10_once_both_dates_are_visible_the_split_is_held_and_never_applied_twice(con):
    """The earlier record stays the split; the later one is held from its own date."""
    own_split_fixture(con)
    split(con, PRED, OCT30)
    split(con, SUCC, OCT31)
    assert one_month(con, entry=OCT29, as_of=date(2024, 9, 30)) == (None, True, [OCT30])
    assert one_month(con, entry=OCT30, as_of=date(2024, 9, 30), close=6.0)[:2] == (None, True)
    assert scoped(con, f"SELECT kind, ex_date, value FROM price_actions_held WHERE cik = {PRED}") == [("split", OCT31, 2.0)]
    assert "held_source_action" in screen_on(con, OCT31)["issues"]


def test_c10_an_action_before_the_copys_first_close_waits_for_it(con):
    """The successor's split on Oct 29 is proved only by its Oct 31 close. The predecessor's own closes
    were screened in between: the split may not reach them. From Oct 31 it is held."""
    own_split_fixture(con)
    split(con, SUCC, OCT29)
    later = "cik = ? AND price_date >= DATE '2024-10-31'"
    kept = con.execute(f"SELECT * FROM prices WHERE {later}", [SUCC]).fetchall()
    con.execute(f"DELETE FROM prices WHERE {later}", [SUCC])
    before = screen_on(con, OCT30)
    con.executemany("INSERT INTO prices VALUES (?, ?, ?, ?, ?, ?)", kept)
    assert screen_on(con, OCT30) == before
    assert scoped(con, f"SELECT kind, ex_date, value FROM price_actions_held WHERE cik = {PRED}") == [("split", OCT31, 2.0)]
    assert one_month(con, entry=OCT30, as_of=date(2024, 9, 30), close=6.0)[:2] == (None, True)


def test_c10_an_action_before_the_copys_first_close_counts_when_there_is_no_own_close(con):
    """No earlier screen to protect: the share count still needs the split."""
    own_split_fixture(con)
    con.execute("DELETE FROM prices WHERE cik = ?", [PRED])
    split(con, SUCC, OCT29)
    assert scoped(con, f"SELECT ex_date FROM splits WHERE cik = {PRED}") == [(OCT29,)]
    assert scoped(con, f"SELECT count(*) FROM price_actions_held WHERE cik = {PRED}") == [(0,)]


def test_c10_no_row_dated_after_a_day_changes_what_that_day_reads(con):
    """Random own and copied closes, splits and holds in two weeks: the predecessor's scoped rows up to
    a day are the same with and without every stored row dated after it."""
    import random
    edge(con, effective="2024-11-15")
    days = [d for d in (date(2024, 10, n) for n in range(21, 32)) if d.weekday() < 5]
    rng = random.Random(10)

    def load(prices, actions):
        for t in ("prices", "splits", "price_actions_held"):
            con.execute(f"DELETE FROM {t} WHERE cik IN (?, ?)", [PRED, SUCC])
        for (cik, day), close in prices.items():
            own_close(con, day, close, cik=cik)
        for (cik, day), (ratio, held) in actions.items():
            if held:
                con.execute("INSERT INTO price_actions_held VALUES (?, 'split', ?, ?, 'SUCC', 'yahoo', now())", [cik, day, ratio])
            else:
                split(con, cik, day, ratio)

    def visible(d):
        with price_lineage(con, CONT):
            return [con.execute(f"SELECT {cols} FROM {t} WHERE cik = {PRED} AND {day} <= ? ORDER BY ALL", [d]).fetchall()
                    for t, cols, day in (("prices", "price_date, ticker, close_raw", "price_date"), ("splits", "ex_date, ratio", "ex_date"),
                                         ("price_actions_held", "ex_date, value", "ex_date"))]

    for _ in range(40):
        prices = {(c, d): float(rng.choice([6, 8, 12])) for c in (PRED, SUCC) for d in days if rng.random() < 0.4}
        prices[PRED, date(2024, 10, 18)] = 12.0
        actions = {(c, rng.choice(days)): (rng.choice([2.0, 2.0, 3.0]), rng.random() < 0.2) for c in (PRED, SUCC) for _ in range(2)}
        d = rng.choice(days[2:-1])
        load(prices, actions)
        full = visible(d)
        load(*({k: v for k, v in x.items() if k[1] <= d} for x in (prices, actions)))
        assert full == visible(d), (d, prices, actions)
