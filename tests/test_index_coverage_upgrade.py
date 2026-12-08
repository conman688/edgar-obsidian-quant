"""13D/G and Form 144 index coverage after the fetch-clock fix (Codex, #61 C1 follow-up).

Quarters indexed before the fix carry the fetch time, which proves nothing about how far the bytes
reached. The upgrade lowers each to a conservative bound from the quarter's own stored lines, and
the normal bounded ingest re-reads every quarter whose bound does not reach its end. Index rows and
loaded filings are kept."""
from datetime import date, datetime

import duckdb

from src.db.schema import MIGRATIONS, connect, migrate
from src.ingestion import form144 as f144
from src.ingestion import sched13 as s13
from tests.test_failure_modes import CIK
from tests.test_m4_screen import add_company, cheap_company, screen_rows
from tests.test_m12_13dg import form_idx, idx_line, quarter_end

FETCHED = datetime(2024, 10, 15, 6)          # the old clock: read after Q3 ended


def legacy(tmp_path, rows=(), lines=()):
    """A DB before the upgrade, with quarters stamped by the fetch clock."""
    p = str(tmp_path / "legacy.duckdb")
    con = duckdb.connect(p)
    migrate(con, [m for m in MIGRATIONS if m[0] < 20])
    for prefix in ("sched13", "form144"):
        for q in ("2024q2", "2024q3"):
            con.execute(f"INSERT INTO {prefix}_quarters VALUES (?, ?, ?)",
                        [q, sum(1 for r in lines if r[0] == prefix and r[1] == q), FETCHED])
    for prefix, q, accn, cik, form, filed in lines:
        con.execute(f"INSERT INTO {prefix}_index VALUES (?, ?, ?, ?, ?, ?)",
                    [q, accn, cik, form, filed, f"edgar/data/{cik}/{accn}.txt"])
    for prefix, accn in rows:
        con.execute(f"INSERT INTO {prefix}_filings VALUES (?, 'done', NULL, ?)", [accn, FETCHED])
    con.close()
    return p


def test_a_legacy_stale_quarter_is_unknown_after_the_upgrade(tmp_path):
    """Codex's case: Q3 bytes were a stale July 2 snapshot (no relevant line), fetched Oct 15."""
    con = connect(legacy(tmp_path))
    add_company(con, CIK, "ACME", cheap_company())
    r = screen_rows(con)["ACME"]                                  # AS_OF 2024-09-03
    assert r["holders_13d"] is None and r["form144_90d_usd"] is None


def test_the_upgrade_keeps_index_rows_and_loaded_filings(tmp_path):
    lines = [("sched13", "2024q3", "a-1", CIK, "SCHEDULE 13G", date(2024, 9, 27)),
             ("form144", "2024q3", "b-1", CIK, "144", date(2024, 9, 27))]
    con = connect(legacy(tmp_path, rows=[("sched13", "a-1"), ("form144", "b-1")], lines=lines))
    for prefix, accn in (("sched13", "a-1"), ("form144", "b-1")):
        assert con.execute(f"SELECT accn FROM {prefix}_index").fetchall() == [(accn,)]
        assert con.execute(f"SELECT accn, status FROM {prefix}_filings").fetchall() == [(accn, "done")]
    # The bound is the day after the newest own line, never later than the old stamp.
    assert con.execute("SELECT quarter, indexed_at FROM sched13_quarters ORDER BY 1").fetchall() == [
        ("2024q2", datetime(2024, 4, 1)), ("2024q3", datetime(2024, 9, 28))]


def test_the_normal_ingest_reindexes_quarters_whose_bound_stops_short(tmp_path):
    """Q3's own lines end Fri 09-27 and Mon 09-30 is a business day: re-read. A quarter that
    reaches its last business day (Fri 06-28; 06-29/30 a weekend) is complete and skipped."""
    lines = [("sched13", "2024q2", "a-0", CIK, "SCHEDULE 13G", date(2024, 6, 28)),
             ("sched13", "2024q3", "a-1", CIK, "SCHEDULE 13G", date(2024, 9, 27))]
    con = connect(legacy(tmp_path, lines=lines))
    assert s13.indexed_quarters(con) == {"2024q2"}
    s13.load_index(con, "2024q3", form_idx([], through=quarter_end("2024q3")))     # read again, complete
    assert s13.indexed_quarters(con) == {"2024q2", "2024q3"}
    assert f144.indexed_quarters(con) == set()                    # no own lines: nothing proved
