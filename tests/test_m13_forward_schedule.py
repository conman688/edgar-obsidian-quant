"""M13 step 6 on a schedule (ROADMAP: a monthly schedule for `m13-forward`, from 2026-12-31).

`run forward` runs every day at 22:30, after the 21:00 daily: a calendar month-end can fall on a
weekend (Codex C1). On any day that is not a forward month-end it does nothing. On one it needs the
month-end's market session (the latest weekday on or before it that is not an NYSE holiday) to have
its daily run finished ok and its closes loaded (C3), copies the live database under the run lock (no
writer can be mid-run), and records the month-end from that read-only copy, exactly as `m13-forward`
does by hand: written once, on the day. A copy is published only when complete, and a failed record
can be finished from it the same day (C2).
"""
import json
import os
import plistlib
from datetime import date, datetime
from pathlib import Path

import pytest

from src import cli, config, m13, ops
from tests.test_m13_runner import fixture_file, sha

DAY = date(2026, 12, 31)


@pytest.fixture
def live(tmp_path, monkeypatch):
    db = fixture_file(tmp_path)
    listed(db)                                                 # in the price refresh's universe, as live
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    monkeypatch.setattr(config, "DB_PATH", db)
    monkeypatch.setattr(cli, "FORWARD_REPORTS", str(tmp_path / "rep"))
    monkeypatch.setattr(m13, "today", lambda: DAY)
    return db


def listed(db, cik=1234, ticker="ACME"):
    """A company the price refresh covers (prices.universe): a listed ticker on an exchange."""
    import duckdb
    c = duckdb.connect(str(db))
    c.execute("INSERT INTO tickers (ticker, cik, exchange, fetched_on) VALUES (?, ?, 'NYSE', DATE '2026-12-01')",
              [ticker, cik])
    c.close()


def daily(db, day=DAY, status="ok"):
    from src.db.schema import connect
    c = connect(str(db))
    c.execute("INSERT INTO run_log VALUES (?, ?, 'daily', ?, '[]', '{}', 0, NULL, '[]')",
              [datetime(day.year, day.month, day.day, 21, 0), datetime(day.year, day.month, day.day, 21, 6), status])
    c.close()


def close(db, day=DAY):
    """One close on `day` for the fixture's company."""
    import duckdb
    c = duckdb.connect(str(db))
    c.execute("INSERT INTO prices (cik, ticker, price_date, close_raw, source) SELECT cik, ticker, ?, close_raw, source FROM prices "
              "ORDER BY price_date DESC LIMIT 1", [day])
    c.close()


def ready(db, day=DAY):
    daily(db, day)
    close(db, day)


def record(tmp_path, day=DAY):
    return tmp_path / "rep" / "forward" / f"{day}.json"


def copy_of(tmp_path, day=DAY):
    return tmp_path / "m13-forward" / f"edgar-{day}.duckdb"


def test_a_day_that_is_not_a_forward_month_end_does_nothing(live, tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(m13, "today", lambda: date(2026, 12, 30))
    before = sha(live)
    cli.main(["run", "forward"])
    assert "no forward record today" in capsys.readouterr().out
    assert not (tmp_path / "m13-forward").exists() and not (tmp_path / "rep").exists()
    assert sha(live) == before


def test_a_month_end_is_recorded_from_a_read_only_copy_taken_under_the_lock(live, tmp_path):
    ready(live)
    before = sha(live)
    cli.main(["run", "forward"])
    copy = tmp_path / "m13-forward" / "edgar-2026-12-31.duckdb"
    assert copy.exists() and not os.access(copy, os.W_OK)
    rec = json.loads((tmp_path / "rep" / "forward" / "2026-12-31.json").read_text())
    assert rec["db_sha256"] == sha(copy) == before
    assert sha(live) == before


@pytest.mark.parametrize("status", [None, "failed"])
def test_no_record_without_todays_daily_run_ok(live, tmp_path, status):
    if status:
        daily(live, status=status)
    daily(live, day=date(2026, 12, 30))                        # yesterday's does not count
    with pytest.raises(SystemExit, match="daily"):
        cli.main(["run", "forward"])
    assert not (tmp_path / "m13-forward").exists() and not (tmp_path / "rep").exists()


def test_a_run_lock_held_past_the_wait_records_nothing(live, tmp_path, monkeypatch):
    daily(live)
    monkeypatch.setattr(cli, "FORWARD_LOCK_WAIT", 1)
    with ops.run_lock(tmp_path / ".run.lock"):
        with pytest.raises(SystemExit, match="not started"):
            cli.main(["run", "forward"])
    assert not (tmp_path / "rep").exists()


def test_a_month_end_waits_for_a_run_that_holds_the_lock(live, tmp_path):
    """ROADMAP item 10: a daily still running at 22:30 made the forward give up at once, and a
    month-end not recorded on the day is lost."""
    import fcntl
    import threading
    ready(live)
    held = open(tmp_path / ".run.lock", "w")
    fcntl.flock(held, fcntl.LOCK_EX | fcntl.LOCK_NB)
    threading.Timer(0.5, held.close).start()
    cli.main(["run", "forward"])
    assert record(tmp_path).exists() and copy_of(tmp_path).exists()


def test_the_forward_lock_wait_ends_before_midnight():
    """Started at 22:30, the wait must leave the record the rest of the day (written on the day)."""
    assert 30 * 60 <= cli.FORWARD_LOCK_WAIT <= 75 * 60


def test_a_second_run_the_same_day_writes_nothing_new(live, tmp_path):
    ready(live)
    cli.main(["run", "forward"])
    first = record(tmp_path).read_bytes()
    with pytest.raises(SystemExit, match="already"):
        cli.main(["run", "forward"])
    assert record(tmp_path).read_bytes() == first


def test_the_schedule_adds_the_forward_job_after_the_daily(tmp_path):
    paths = ops.write_schedule(tmp_path / "launchd", repo=Path("/repo"), uv="/bin/uv")
    fwd = plistlib.loads(next(p for p in paths if p.name == "com.edgar-obsidian-quant.forward.plist").read_bytes())
    assert fwd["ProgramArguments"][-2:] == ["run", "forward"] and fwd["WorkingDirectory"] == "/repo"
    assert fwd["StartCalendarInterval"] == {"Hour": 22, "Minute": 30}          # every day (Codex C1)
    assert fwd["StandardOutPath"] == "/repo/data/logs/forward.log"


def test_a_live_file_with_a_wal_is_not_copied(live, tmp_path):
    """A .wal next to the live file holds changes the file does not: a copy would miss them."""
    daily(live)
    Path(str(live) + ".wal").write_bytes(b"pending")
    with pytest.raises(SystemExit, match="wal"):
        cli.main(["run", "forward"])
    assert not (tmp_path / "m13-forward" / "edgar-2026-12-31.duckdb").exists()


# Codex C1: a calendar month-end on a weekend is recorded on the day, from its market session.
SUNDAY, FRIDAY, THURSDAY = date(2027, 1, 31), date(2027, 1, 29), date(2027, 1, 28)


def test_a_sunday_month_end_is_recorded_from_fridays_daily_and_closes(live, tmp_path, monkeypatch):
    monkeypatch.setattr(m13, "today", lambda: SUNDAY)
    ready(live, FRIDAY)
    cli.main(["run", "forward"])
    assert json.loads(record(tmp_path, SUNDAY).read_text())["as_of"] == "2027-01-31"
    assert copy_of(tmp_path, SUNDAY).exists()


@pytest.mark.parametrize("last_daily, status", [(FRIDAY, "failed"), (THURSDAY, "ok")])
def test_a_sunday_month_end_needs_the_sessions_daily_ok(live, tmp_path, monkeypatch, last_daily, status):
    monkeypatch.setattr(m13, "today", lambda: SUNDAY)
    daily(live, THURSDAY)
    if last_daily == FRIDAY:
        daily(live, FRIDAY, status)
    close(live, FRIDAY)
    with pytest.raises(SystemExit, match="daily"):
        cli.main(["run", "forward"])
    assert not copy_of(tmp_path, SUNDAY).exists() and not (tmp_path / "rep").exists()


# Codex C3: a daily marked ok is not proof of the session's closes.
@pytest.mark.parametrize("closes", [[], [date(2026, 12, 30)], [date(2027, 1, 4)]],
                         ids=["fixture-only", "day-before", "future-only"])
def test_no_record_without_closes_for_the_session(live, tmp_path, closes):
    daily(live)
    for d in closes:
        close(live, d)
    with pytest.raises(SystemExit, match="close"):
        cli.main(["run", "forward"])
    assert not copy_of(tmp_path).exists() and not (tmp_path / "rep").exists()


# Codex C2: a copy is published only when complete; a failed record is finished from it.
def test_a_failed_report_is_finished_from_the_complete_copy_the_same_day(live, tmp_path, monkeypatch):
    ready(live)
    real = m13.forward
    monkeypatch.setattr(m13, "forward", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("boom")))
    with pytest.raises(RuntimeError, match="boom"):
        cli.main(["run", "forward"])
    assert copy_of(tmp_path).exists() and not record(tmp_path).exists()
    monkeypatch.setattr(m13, "forward", real)
    cli.main(["run", "forward"])
    assert json.loads(record(tmp_path).read_text())["db_sha256"] == sha(copy_of(tmp_path)) == sha(live)


def test_an_interrupted_copy_is_never_published_and_does_not_block_a_retry(live, tmp_path, monkeypatch):
    import shutil
    ready(live)
    real = shutil.copyfile

    def cut_short(src, dst):
        Path(dst).write_bytes(Path(src).read_bytes()[:4096])
        raise OSError("disk went away")
    monkeypatch.setattr(shutil, "copyfile", cut_short)
    with pytest.raises(OSError, match="disk went away"):
        cli.main(["run", "forward"])
    assert not copy_of(tmp_path).exists() and not (tmp_path / "rep").exists()
    monkeypatch.setattr(shutil, "copyfile", real)
    cli.main(["run", "forward"])
    assert sha(copy_of(tmp_path)) == sha(live)
    assert json.loads(record(tmp_path).read_text())["db_sha256"] == sha(live)
    assert not list((tmp_path / "m13-forward").glob("*.part"))


def test_a_record_written_meanwhile_by_another_start_is_kept(live, tmp_path, monkeypatch):
    """Two starts that both pass the guard: the second finds the record and changes nothing."""
    ready(live)
    real = m13.forward

    def racing(*a, **k):
        rec = real(*a, **k)
        record(tmp_path).parent.mkdir(parents=True, exist_ok=True)
        record(tmp_path).write_text('{"other": true}')
        return rec
    monkeypatch.setattr(m13, "forward", racing)
    with pytest.raises(SystemExit, match="already"):
        cli.main(["run", "forward"])
    assert record(tmp_path).read_text() == '{"other": true}'


# Codex C4: the live preflight keeps the project's DuckDB caps.
def test_the_live_preflight_is_read_only_and_capped(live, tmp_path, monkeypatch):
    import duckdb
    ready(live)
    seen, real = [], duckdb.connect

    def spy(path=":memory:", *a, **k):
        con = real(path, *a, **k)
        if Path(str(path)) == Path(live):
            seen.append(con.execute("SELECT current_setting('memory_limit'), current_setting('threads'), "
                                    "current_setting('access_mode')").fetchone())
        return con
    monkeypatch.setattr(duckdb, "connect", spy)
    cli.main(["run", "forward"])
    want = real(":memory:", config={"memory_limit": config.DB_MEMORY_LIMIT}).execute(
        "SELECT current_setting('memory_limit')").fetchone()[0]
    assert seen and all(s == (want, config.DB_THREADS, "read_only") for s in seen)


def test_no_other_process_can_write_live_while_it_is_copied(live, tmp_path, monkeypatch):
    """Codex follow-up: the run lock binds only scheduled commands. The read-only connection is held
    across the readiness check, the .wal check and the copy, so DuckDB's file lock keeps any other
    writer out until the copy is taken: the copy is the state that was checked."""
    import shutil
    import subprocess
    import sys
    ready(live)
    real, writes = shutil.copyfile, []

    def copy_after_a_write_attempt(src, dst):
        writes.append(subprocess.run(
            [sys.executable, "-c", "import duckdb, sys; c = duckdb.connect(sys.argv[1]); "
             "c.execute(\"UPDATE run_log SET status = 'failed' WHERE job = 'daily'\"); c.close()", str(live)],
            capture_output=True, text=True))
        return real(src, dst)
    monkeypatch.setattr(shutil, "copyfile", copy_after_a_write_attempt)
    cli.main(["run", "forward"])
    assert writes and writes[0].returncode != 0 and "lock" in writes[0].stderr.lower()
    assert json.loads(record(tmp_path).read_text())["db_sha256"] == sha(live) == sha(copy_of(tmp_path))


# --- Codex C6: the record is published whole or not at all ---------------------------------

def test_an_interrupted_record_write_leaves_no_record_and_the_retry_uses_the_copy(live, tmp_path, monkeypatch):
    """The JSON writer fails after 12 bytes (`{\\n  "as_of":`). Nothing appears at the record's
    path and no staging file is left; the same-day retry records from the retained copy."""
    import builtins
    ready(live)
    real_open = builtins.open

    class Cut:
        def __init__(self, f):
            self.f = f

        def write(self, s):
            self.f.write(s[:12])
            self.f.flush()
            raise OSError("disk went away")

        def __getattr__(self, k):
            return getattr(self.f, k)

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return self.f.__exit__(*a)

    def cut_open(path, mode="r", *a, **k):
        f = real_open(path, mode, *a, **k)
        return Cut(f) if "w" in mode or "x" in mode else f             # every file m13 writes
    monkeypatch.setattr(m13, "open", cut_open, raising=False)
    with pytest.raises(OSError, match="disk went away"):
        cli.main(["run", "forward"])
    assert not record(tmp_path).exists()
    assert not list((tmp_path / "rep" / "forward").iterdir())          # no staging file left
    kept = sha(copy_of(tmp_path))
    monkeypatch.delattr(m13, "open")
    cli.main(["run", "forward"])
    rec = json.loads(record(tmp_path).read_text())
    assert rec["db_sha256"] == kept == sha(live)
    assert sorted(p.name for p in (tmp_path / "rep" / "forward").iterdir()) == ["2026-12-31-benchmark.json",
                                                                               "2026-12-31.json"]


def test_publishing_never_replaces_a_record_another_writer_completed(tmp_path):
    """write_forward stages the record and links it into place: a record that appears first is
    kept byte for byte, and the staging file is removed."""
    rec = {"as_of": "2026-12-31", "x": 1}
    d = tmp_path / "forward"
    d.mkdir()
    (d / "2026-12-31.json").write_text('{"other": true}')
    with pytest.raises(FileExistsError):
        m13.write_forward(rec, tmp_path)
    assert (d / "2026-12-31.json").read_text() == '{"other": true}'
    assert [p.name for p in d.iterdir()] == ["2026-12-31.json"]


# Forward price-coverage gate (swarm 2026-12-20, Q6; approved by the user 2026-12-20). On 2026-12-17 one
# provider answer left 2,412 of 4,177 companies without the session's close; each of them would be
# stale_price and out of the screen, in a record written once.

def second_company_without_the_session_close(db, cik=5678, ticker="BETA"):
    import duckdb
    c = duckdb.connect(str(db))
    c.execute("INSERT INTO companies (cik, name, tickers, is_financial, is_shell) VALUES (?, 'BETA Corp', [?], false, false)",
              [cik, ticker])
    c.execute("INSERT INTO loaded_filings (cik, accn) VALUES (?, 'b-1')", [cik])
    c.execute("INSERT INTO prices (cik, ticker, price_date, close_raw, source) VALUES (?, ?, DATE '2026-12-30', 10, 't')",
              [cik, ticker])
    c.close()
    listed(db, cik, ticker)


def test_no_record_when_more_than_one_percent_miss_the_session_close(live, tmp_path):
    ready(live)
    second_company_without_the_session_close(live)               # 1 of 2 companies has the close
    with pytest.raises(SystemExit, match="1 of 2 companies have a close for the 2026-12-31 session"):
        cli.main(["run", "forward"])
    assert not copy_of(tmp_path).exists() and not (tmp_path / "rep").exists()


def test_no_record_when_coverage_cannot_be_checked(live, tmp_path):
    import duckdb
    ready(live)
    c = duckdb.connect(str(live))
    c.execute("DELETE FROM tickers")                             # no company the refresh covers
    c.close()
    with pytest.raises(SystemExit, match="price coverage .* cannot be checked"):
        cli.main(["run", "forward"])
    assert not copy_of(tmp_path).exists() and not (tmp_path / "rep").exists()


def test_a_copy_taken_earlier_the_same_day_is_checked_before_it_is_used(live, tmp_path):
    """_forward_copy returns a copy already at its path; it must pass the same checks (Codex)."""
    import shutil
    ready(live)
    second_company_without_the_session_close(live)
    copy_of(tmp_path).parent.mkdir(parents=True)
    shutil.copyfile(live, copy_of(tmp_path))
    with pytest.raises(SystemExit, match="1 of 2 companies"):
        cli.main(["run", "forward"])
    assert not record(tmp_path).exists()
    # Codex C1 (round 1): the manual command reads the same copy and must refuse it too.
    with pytest.raises(SystemExit, match="1 of 2 companies have a close for the 2026-12-31 session"):
        cli.main(manual(tmp_path, live))
    assert not record(tmp_path).exists()


def manual(tmp_path, live, day=DAY):
    return ["m13-forward", "--db", str(copy_of(tmp_path, day)), "--live", str(live), "--as-of", str(day),
            "--reports", str(tmp_path / "rep")]


def test_the_manual_command_refuses_a_copy_whose_coverage_cannot_be_checked(live, tmp_path):
    """Codex C1 (round 1): no company the price refresh covers is refused by hand as on the schedule."""
    import duckdb
    import shutil
    ready(live)
    c = duckdb.connect(str(live))
    c.execute("DELETE FROM tickers")
    c.close()
    copy_of(tmp_path).parent.mkdir(parents=True)
    shutil.copyfile(live, copy_of(tmp_path))
    with pytest.raises(SystemExit, match="price coverage .* cannot be checked"):
        cli.main(manual(tmp_path, live))
    assert not record(tmp_path).exists()


@pytest.mark.parametrize("fresh, ok", [(198, True), (197, False)])
def test_the_gate_is_the_health_threshold(fresh, ok):
    """ops.PRICE_GAP (1%): 2 of 200 missing pass, 3 do not."""
    from tests.test_price_coverage import THU, seeded
    con = seeded(200, fresh)
    con.execute("INSERT INTO run_log VALUES (TIMESTAMP '2026-12-17 21:00', TIMESTAMP '2026-12-17 21:06', 'daily', "
                "'ok', '[]', '{}', 0, NULL, '[]')")
    assert (cli._forward_not_ready(con, THU) is None) is ok


# Codex C1, #143: the daily's last writes sit in a .wal until its connection closes, and a waiting
# `run forward` takes the lock the moment the daily lets go of it.
def test_a_month_end_can_be_copied_as_soon_as_the_daily_releases_the_lock(live, tmp_path, monkeypatch):
    ready(live)
    monkeypatch.setattr(config, "VAULT_DIR", None)
    monkeypatch.setattr(cli, "_step", lambda *a: None)
    real, copies = ops.render_health, []

    def health(r):                                                # the first thing after the lock
        copies.append(cli._forward_copy(DAY))
        return real(r)
    monkeypatch.setattr(ops, "render_health", health)
    monkeypatch.setattr(cli, "date", type("Today", (date,), {"today": classmethod(lambda cls: DAY)}))
    cli.main(["run", "daily"])
    assert copies == [copy_of(tmp_path)]


@pytest.mark.parametrize("fails", [False, True])
def test_a_run_closes_its_database_before_it_releases_the_lock(live, monkeypatch, fails):
    import contextlib
    import duckdb
    real_lock, real_connect, cons, open_at_release = ops.run_lock, cli.connect, [], []

    def connect(*a):
        cons.append(real_connect(*a))
        return cons[-1]

    @contextlib.contextmanager
    def lock(*a, **k):
        with real_lock(*a, **k):
            try:
                yield
            finally:
                try:
                    cons[0].execute("SELECT 1")
                    open_at_release.append(True)
                except duckdb.ConnectionException:
                    open_at_release.append(False)
    monkeypatch.setattr(config, "VAULT_DIR", None)
    monkeypatch.setattr(cli, "connect", connect)
    monkeypatch.setattr(ops, "run_lock", lock)
    monkeypatch.setattr(cli, "_step", lambda *a: None)
    if fails:
        monkeypatch.setattr(ops, "run_steps", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("boom")))
        with pytest.raises(RuntimeError, match="boom"):
            cli.main(["run", "daily"])
    else:
        cli.main(["run", "daily"])
    assert open_at_release == [False]


# Adversarial review F1 (2026-12-27): the date was checked only at the start, so a run that crossed
# midnight still published the month-end's files, outside the registered day.
@pytest.mark.parametrize("rolls_over, benchmark_kept", [("benchmark built", False), ("benchmark staged", False),
                                                        ("benchmark written", True), ("record staged", True)])
def test_a_run_that_crosses_midnight_publishes_nothing_more(live, tmp_path, monkeypatch, rolls_over, benchmark_kept):
    """The date is read again after each file is staged and synced, right before it appears. A benchmark
    already published on the day stays, as evidence of an attempt without a record."""
    ready(live)
    clock = [DAY]
    monkeypatch.setattr(m13, "today", lambda: clock[0])
    bench = record(tmp_path).with_name(f"{DAY}-benchmark.json")

    def midnight():
        clock[0] = date(2027, 1, 1)

    if rolls_over in ("benchmark built", "benchmark written"):
        name = "forward_benchmark" if rolls_over == "benchmark built" else "write_benchmark"
        real = getattr(m13, name)

        def then_midnight(*a, **k):
            out = real(*a, **k)
            midnight()
            return out
        monkeypatch.setattr(m13, name, then_midnight)
    else:
        staged = bench if rolls_over == "benchmark staged" else record(tmp_path)
        real_fsync = os.fsync

        def fsync(fd):
            real_fsync(fd)
            if list(staged.parent.glob(f".{staged.name}.*.part")):
                midnight()
        monkeypatch.setattr(os, "fsync", fsync)

    with pytest.raises(SystemExit, match="is recorded on the day .2026-12-31.; today is 2027-01-01"):
        cli.main(["run", "forward"])
    assert clock == [date(2027, 1, 1)]
    assert not record(tmp_path).exists()
    assert bench.exists() is benchmark_kept
    assert not list(bench.parent.glob(".*.part"))
    with pytest.raises(SystemExit, match="today is 2027-01-01"):              # nor by hand the next day
        cli.main(manual(tmp_path, live))
    assert not record(tmp_path).exists()
