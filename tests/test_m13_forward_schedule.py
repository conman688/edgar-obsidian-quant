"""M13 step 6 on a schedule (ROADMAP: a monthly schedule for `m13-forward`, from 2026-12-31).

`run forward` runs every weekday at 22:30, after the 21:00 daily. On any day that is not a forward
month-end it does nothing. On one it needs today's daily run to have finished ok, copies the live
database under the run lock (no writer can be mid-run), and records the month-end from that
read-only copy, exactly as `m13-forward` does by hand: written once, on the day.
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
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    monkeypatch.setattr(config, "DB_PATH", db)
    monkeypatch.setattr(cli, "FORWARD_REPORTS", str(tmp_path / "rep"))
    monkeypatch.setattr(m13, "today", lambda: DAY)
    return db


def daily(db, day=DAY, status="ok"):
    from src.db.schema import connect
    c = connect(str(db))
    c.execute("INSERT INTO run_log VALUES (?, ?, 'daily', ?, '[]', '{}', 0, NULL, '[]')",
              [datetime(day.year, day.month, day.day, 21, 0), datetime(day.year, day.month, day.day, 21, 6), status])
    c.close()


def test_a_day_that_is_not_a_forward_month_end_does_nothing(live, tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(m13, "today", lambda: date(2026, 12, 30))
    before = sha(live)
    cli.main(["run", "forward"])
    assert "no forward record today" in capsys.readouterr().out
    assert not (tmp_path / "m13-forward").exists() and not (tmp_path / "rep").exists()
    assert sha(live) == before


def test_a_month_end_is_recorded_from_a_read_only_copy_taken_under_the_lock(live, tmp_path):
    daily(live)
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


def test_a_held_run_lock_records_nothing(live, tmp_path):
    daily(live)
    with ops.run_lock(tmp_path / ".run.lock"):
        with pytest.raises(SystemExit, match="not started"):
            cli.main(["run", "forward"])
    assert not (tmp_path / "rep").exists()


def test_a_second_run_the_same_day_writes_nothing_new(live, tmp_path):
    daily(live)
    cli.main(["run", "forward"])
    with pytest.raises(SystemExit, match="already"):
        cli.main(["run", "forward"])


def test_the_schedule_adds_the_forward_job_after_the_daily(tmp_path):
    paths = ops.write_schedule(tmp_path / "launchd", repo=Path("/repo"), uv="/bin/uv")
    fwd = plistlib.loads(next(p for p in paths if p.name == "com.edgar-obsidian-quant.forward.plist").read_bytes())
    assert fwd["ProgramArguments"][-2:] == ["run", "forward"] and fwd["WorkingDirectory"] == "/repo"
    assert fwd["StartCalendarInterval"] == [{"Weekday": d, "Hour": 22, "Minute": 30} for d in range(1, 6)]
    assert fwd["StandardOutPath"] == "/repo/data/logs/forward.log"


def test_a_live_file_with_a_wal_is_not_copied(live, tmp_path):
    """A .wal next to the live file holds changes the file does not: a copy would miss them."""
    daily(live)
    Path(str(live) + ".wal").write_bytes(b"pending")
    with pytest.raises(SystemExit, match="wal"):
        cli.main(["run", "forward"])
    assert not (tmp_path / "m13-forward" / "edgar-2026-12-31.duckdb").exists()
