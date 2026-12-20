"""Health after a price refresh: closes for the expected session, per company. On 2026-12-17 the
strict price step was ok (4,176 priced, 0 errors) while 2,412 of 4,177 companies had no close for
that session: the newest close in the table hid the gap."""
import json
from datetime import date

import pytest

from src import ops
from src.db.schema import connect

THU, WED = date(2026, 12, 17), date(2026, 12, 16)
PRICES = "ingest prices --strict"


def seeded(n: int, fresh: int, session: date = THU, before: date = WED):
    """n eligible companies with a close on `before`; the first `fresh` also have one on `session`."""
    con = connect(":memory:")
    for cik in range(1, n + 1):
        t = f"T{cik}"
        con.execute("INSERT INTO companies (cik, name, tickers, is_financial, is_shell) VALUES (?, ?, ?, false, false)",
                    [cik, t, [t]])
        con.execute("INSERT INTO tickers (ticker, cik, exchange, fetched_on) VALUES (?, ?, 'NYSE', DATE '2026-12-01')", [t, cik])
        con.execute("INSERT INTO loaded_filings (cik, accn) VALUES (?, ?)", [cik, f"a{cik}"])
        days = [before] + ([session] if cik <= fresh else [])
        for d in days:
            con.execute("INSERT INTO prices VALUES (?, ?, ?, 10, NULL, 't')", [cik, t, d])
        con.execute("INSERT INTO price_status VALUES (?, ?, 'ok', ?, ?, NULL, now())", [cik, t, before, days[-1]])
    return con


def run(con, today: date, step: str = PRICES, fn=lambda: None):
    return ops.run_steps(con, "daily", [(step, fn)], today)


def gap(r) -> list[str]:
    return [w for w in r["warnings"] if w.startswith("price coverage")]


@pytest.mark.parametrize("fresh", [1, 0])
def test_a_thin_refresh_warns_with_the_missing_count(fresh):
    con = seeded(3, fresh)
    r = run(con, THU)
    assert gap(r) == [f"price coverage: {fresh} of 3 companies have a close for the 2026-12-17 session, "
                      f"{3 - fresh} missing"]
    md = ops.render_health(r)
    assert "## Price coverage" in md and f"{3 - fresh} missing" in md
    # Saved with the step, so the figure at refresh time survives a later backfill.
    saved = json.loads(con.execute("SELECT steps FROM run_log").fetchall()[0][0])[0]["price_coverage"]
    assert saved == {"session": "2026-12-17", "companies": 3, "fresh": fresh, "missing": 3 - fresh}


def test_full_coverage_and_a_few_quiet_stocks_do_not_warn_but_are_shown():
    assert gap(run(seeded(3, 3), THU)) == []
    r = run(seeded(200, 198), THU)        # 1%: more than the worst normal night (16 of 4,177)
    assert gap(r) == []
    assert "198 of 200 companies have a close for the 2026-12-17 session, 2 missing" in ops.render_health(r)
    assert gap(run(seeded(200, 197), THU)) != []


def test_a_holiday_or_weekend_run_expects_the_session_before():
    wed, thanksgiving = date(2026, 11, 25), date(2026, 11, 26)
    assert gap(run(seeded(3, 3, wed, date(2026, 11, 24)), thanksgiving)) == []
    assert gap(run(seeded(3, 1, wed, date(2026, 11, 24)), thanksgiving)) != []
    assert gap(run(seeded(3, 3, date(2026, 12, 18), THU), date(2026, 12, 19))) == []     # Saturday


def test_a_run_that_did_not_refresh_prices_makes_no_claim():
    def down():
        raise ConnectionError("Yahoo unreachable")
    for r in (run(seeded(3, 1), THU, "ingest form4 --strict"), run(seeded(3, 1), THU, fn=down)):
        assert gap(r) == [] and "## Price coverage" not in ops.render_health(r)


def test_only_companies_the_refresh_covers_are_counted():
    con = seeded(3, 3)
    for cik, exchange, fin, priced in ((11, "OTC", False, True), (12, "NYSE", True, True), (13, "NYSE", False, False)):
        con.execute("INSERT INTO companies (cik, name, tickers, is_financial, is_shell) VALUES (?, 'x', ?, ?, false)",
                    [cik, [f"X{cik}"], fin])
        con.execute("INSERT INTO tickers (ticker, cik, exchange, fetched_on) VALUES (?, ?, ?, DATE '2026-12-01')", [f"X{cik}", cik, exchange])
        con.execute("INSERT INTO loaded_filings (cik, accn) VALUES (?, ?)", [cik, f"a{cik}"])
        if priced:
            con.execute("INSERT INTO prices VALUES (?, ?, ?, 10, NULL, 't')", [cik, f"X{cik}", WED])
    r = run(con, THU)
    assert gap(r) == [] and "3 of 3 companies" in ops.render_health(r)


def test_a_close_under_the_old_ticker_is_not_a_refreshed_close():
    """Cody, 2026-12-18: the refresh target is (company, primary ticker). A session close stored
    under a former symbol says nothing about the symbol this run asked for."""
    con = seeded(1, 0)
    con.execute("INSERT INTO prices VALUES (1, 'OLD', ?, 10, NULL, 't')", [THU])
    r = run(con, THU)
    assert gap(r) == ["price coverage: 0 of 1 companies have a close for the 2026-12-17 session, 1 missing"]


def test_a_company_the_facts_step_adds_after_the_refresh_is_not_a_missed_download():
    con = seeded(2, 1)
    con.execute("DELETE FROM loaded_filings WHERE cik = 2")          # not eligible when prices ran
    r = ops.run_steps(con, "daily", [
        (PRICES, lambda: None),
        ("ingest facts-daily", lambda: con.execute("INSERT INTO loaded_filings (cik, accn) VALUES (2, 'a2')"))], THU)
    assert gap(r) == [] and "1 of 1 companies" in ops.render_health(r)


def test_coverage_survives_a_later_step_that_fails():
    def down():
        raise ConnectionError("SEC unreachable")
    r = ops.run_steps(seeded(3, 1), "daily", [(PRICES, lambda: None), ("ingest facts-daily", down)], THU)
    assert r["status"] == "failed" and len(gap(r)) == 1


def test_c1_a_failed_coverage_query_is_a_warning_not_the_end_of_the_run(monkeypatch):
    """Review C1: the count is a diagnostic. When it cannot be taken, the later steps still run, the
    run is logged, and Health names the error instead of a count."""
    import duckdb

    def broken(con, today):
        raise duckdb.OutOfMemoryException("could not allocate\nblock")
    monkeypatch.setattr(ops, "price_coverage", broken)
    con, synced = seeded(3, 3), []
    r = ops.run_steps(con, "daily", [(PRICES, lambda: None), ("sync-vault", lambda: synced.append(1))], THU)
    assert synced == [1] and r["status"] == "ok" and [s["status"] for s in r["steps"]] == ["ok", "ok"]
    assert gap(r) == ["price coverage: not measured, OutOfMemoryException: could not allocate block"]
    md = ops.render_health(r)
    assert "## Price coverage" in md and "not measured, OutOfMemoryException" in md and "companies have a close" not in md
    (status, steps, warnings), = con.execute("SELECT status, steps, warnings FROM run_log").fetchall()
    assert status == "ok" and json.loads(warnings) == r["warnings"]
    assert json.loads(steps)[0]["price_coverage"] == {"error": "OutOfMemoryException: could not allocate block"}


def test_c1_a_real_query_error_leaves_the_connection_usable():
    """The same through DuckDB itself: the query fails, the connection and the next step do not."""
    con, seen = seeded(3, 3), []
    con.execute("ALTER TABLE tickers RENAME COLUMN exchange TO exchange_gone")
    r = ops.run_steps(con, "daily", [(PRICES, lambda: None),
                                     ("sync-vault", lambda: seen.append(con.execute("SELECT 1").fetchone()))], THU)
    assert seen == [(1,)] and r["status"] == "ok"
    assert len(gap(r)) == 1 and "not measured, BinderException" in gap(r)[0]
    assert con.execute("SELECT count(*) FROM run_log").fetchone() == (1,)
