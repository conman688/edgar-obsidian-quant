"""The forward benchmark file (reports/m13-forward-criteria-2026-12-20.md, "Retention").

Each forward slot freezes its benchmark membership and entries (cik, ticker, entry date, entry
close) from the slot's dated copy into reports/forward/<date>-benchmark.json, written with the
record. Membership is every row of the record's own screen (`default` on the as_last_known
metrics, any status) with a close of at least MIN_PRICE on or before the slot date; the entry is
that close. It is never rebuilt from a later database.
"""
import json
from datetime import date

import pytest

from src import cli, m13
from src.db.queries import MIN_PRICE
from tests.test_failure_modes import CIK
from tests.test_m13_forward_schedule import live, ready, record  # noqa: F401
from tests.test_m13_runner import fixture_file, sha
from tests.test_m4_screen import AS_OF, add_company, cheap_company

PENNY, DEAR = CIK + 1, CIK + 2


def three_companies(tmp_path):
    """ACME on the shortlist at $12; PENNY at $0.50 (under the floor); DEAR at $500 (EV/EBIT fails)."""
    from src.db.schema import connect
    path = fixture_file(tmp_path)
    c = connect(str(path))
    add_company(c, PENNY, "PNY", cheap_company(), price_now=0.5)
    add_company(c, DEAR, "DEAR", cheap_company(), price_now=500.0)
    c.close()
    return path


def bench_of(path, as_of=AS_OF):
    con = m13.open_read_only(str(path))
    try:
        rec = m13.forward(con, as_of, [], commit="c", db_sha256=sha(path))
        return rec, m13.forward_benchmark(con, rec)
    finally:
        con.close()


def test_membership_is_every_screen_row_at_or_above_the_floor_with_its_entry_close(tmp_path):
    rec, bench = bench_of(three_companies(tmp_path))
    assert rec["default"] == [CIK]
    assert [m["cik"] for m in bench["members"]] == [CIK, DEAR]           # any status; PENNY under $1
    acme, dear = bench["members"]
    assert acme == {"cik": CIK, "ticker": "ACME", "entry_date": "2024-09-03", "entry_close": 12.0,
                    "status": "shortlist"}
    assert dear["status"] == "fail" and dear["entry_close"] == 500.0
    assert bench["as_of"] == rec["as_of"] and bench["db_sha256"] == rec["db_sha256"]
    assert bench["commit"] == rec["commit"] and bench["min_price"] == MIN_PRICE
    assert bench["entry"] == "close" and bench["screen"] == rec["filters"]["default"]
    assert bench["n"] == 2


def test_no_entry_is_a_close_after_the_slot_date(tmp_path):
    """A close dated after the slot (a later copy) never becomes an entry."""
    import duckdb
    path = three_companies(tmp_path)
    c = duckdb.connect(str(path))
    c.execute("INSERT INTO prices (cik, ticker, price_date, close_raw, source) VALUES (?, 'ACME', DATE '2024-09-04', 99.0, 't')",
              [CIK])
    c.close()
    _, bench = bench_of(path)
    assert {m["entry_date"] for m in bench["members"]} == {"2024-09-03"}
    assert [m["entry_close"] for m in bench["members"]] == [12.0, 500.0]


def test_the_benchmark_file_is_written_once(tmp_path):
    rec, bench = bench_of(three_companies(tmp_path))
    p = m13.write_benchmark(bench, tmp_path)
    assert p == tmp_path / "forward" / f"{rec['as_of']}-benchmark.json"
    assert json.loads(p.read_text()) == json.loads(m13.to_json(bench))
    assert m13.write_benchmark(bench, tmp_path) == p                      # the same file again: kept
    with pytest.raises(RuntimeError, match="differs"):
        m13.write_benchmark(dict(bench, members=[]), tmp_path)
    assert json.loads(p.read_text())["n"] == 2
    assert not [q for q in p.parent.iterdir() if q.name.startswith(".")]  # no staging file left


def test_the_scheduled_run_writes_the_benchmark_with_the_record(live, tmp_path):  # noqa: F811
    ready(live)
    cli.main(["run", "forward"])
    rec = json.loads(record(tmp_path).read_text())
    bench = json.loads((record(tmp_path).parent / "2026-12-31-benchmark.json").read_text())
    assert bench["as_of"] == "2026-12-31" and bench["db_sha256"] == rec["db_sha256"]
    assert [m["cik"] for m in bench["members"]] == [CIK]
    assert bench["members"][0]["entry_date"] == "2026-12-31"


def test_a_benchmark_left_by_a_failed_run_is_finished_the_same_day(live, tmp_path, monkeypatch):  # noqa: F811
    """The benchmark is written before the record: a run that stops between them leaves no record,
    and the next start from the same copy writes the record, keeping the identical benchmark."""
    ready(live)
    real = m13.write_forward
    monkeypatch.setattr(m13, "write_forward", lambda *a, **k: (_ for _ in ()).throw(OSError("disk")))
    with pytest.raises(OSError):
        cli.main(["run", "forward"])
    bench = record(tmp_path).parent / "2026-12-31-benchmark.json"
    assert bench.exists() and not record(tmp_path).exists()
    first = bench.read_text()
    monkeypatch.setattr(m13, "write_forward", real)
    cli.main(["run", "forward"])
    assert record(tmp_path).exists() and bench.read_text() == first


def test_the_manual_command_writes_both_files(tmp_path, monkeypatch):
    path = three_companies(tmp_path)
    monkeypatch.setattr(m13, "today", lambda: date(2024, 9, 3))
    monkeypatch.setattr(m13, "forward_date_problem", lambda as_of, on: None)
    monkeypatch.setattr(cli, "_forward_prices_problem", lambda con, d: None)
    monkeypatch.setattr(cli, "_m13_copy", lambda args: (path, sha(path)))
    cli.main(["m13-forward", "--db", str(path), "--live", str(path), "--as-of", "2024-09-03", "--reports", str(tmp_path / "rep")])
    out = tmp_path / "rep" / "forward"
    assert (out / "2024-09-03.json").exists()
    assert json.loads((out / "2024-09-03-benchmark.json").read_text())["n"] == 2


def test_the_manual_command_adds_no_benchmark_to_an_existing_record(tmp_path, monkeypatch):
    """Codex C1 (#140): a record already there (here written from copy A, with no benchmark) is
    refused before anything is written, so copy B's benchmark never sits beside A's record."""
    import shutil

    import duckdb
    a = three_companies(tmp_path)
    rec, _ = bench_of(a)
    reports = tmp_path / "rep"
    p = m13.write_forward(rec, reports)
    before = p.read_bytes()
    b = tmp_path / "b.duckdb"
    shutil.copy(a, b)
    c = duckdb.connect(str(b))
    c.execute("UPDATE prices SET close_raw = 13.0 WHERE cik = ? AND price_date = DATE '2024-09-03'", [CIK])
    c.close()
    monkeypatch.setattr(m13, "today", lambda: date(2024, 9, 3))
    monkeypatch.setattr(m13, "forward_date_problem", lambda as_of, on: None)
    monkeypatch.setattr(cli, "_forward_prices_problem", lambda con, d: None)
    monkeypatch.setattr(cli, "_m13_copy", lambda args: (b, sha(b)))
    with pytest.raises(SystemExit, match="already exists"):
        cli.main(["m13-forward", "--db", str(b), "--live", str(b), "--as-of", "2024-09-03", "--reports", str(reports)])
    assert p.read_bytes() == before
    assert sorted(q.name for q in p.parent.iterdir()) == ["2024-09-03.json"]
