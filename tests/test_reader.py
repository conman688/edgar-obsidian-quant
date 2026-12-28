"""Reading the live database without being able to change it, or to cost a scheduled run its night."""
import builtins
import hashlib
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

import duckdb
import pytest

from src import cli, config, ops, reader
from src.db.schema import connect


@pytest.fixture
def db(tmp_path, monkeypatch):
    path = tmp_path / "data" / "edgar.duckdb"
    path.parent.mkdir()
    con = connect(str(path))
    con.executemany("INSERT INTO companies (cik, name, is_financial, is_shell) VALUES (?, ?, false, false)",
                    [(i, f"Co {i}") for i in range(5)])
    con.close()
    monkeypatch.setattr(config, "DATA_DIR", path.parent)
    monkeypatch.setattr(config, "DB_PATH", path)
    return path


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def query(capsys, *argv):
    cli.main(["query", *argv])
    return capsys.readouterr().out


def test_a_query_prints_a_header_and_its_rows(db, capsys):
    assert query(capsys, "SELECT cik, name FROM companies WHERE cik < 2 ORDER BY cik") == "cik,name\n0,Co 0\n1,Co 1\n"


def test_a_long_answer_is_cut_and_says_so(db, capsys):
    out = query(capsys, "SELECT cik FROM companies ORDER BY cik", "--limit", "2").splitlines()
    assert out[:3] == ["cik", "0", "1"] and "more rows" in out[3]
    assert "more rows" not in query(capsys, "SELECT cik FROM companies", "--limit", "5")


def test_the_tables_and_their_columns_are_listed(db, capsys):
    out = query(capsys, "--tables")
    assert "companies: cik INTEGER, " in out and "prices: " in out


@pytest.mark.parametrize("sql", ["INSERT INTO companies (cik, name) VALUES (9, 'x')", "DELETE FROM companies", "DROP TABLE prices",
                                 "SELECT * FROM read_csv('{dir}/secret.csv')", "COPY companies TO '{dir}/out.csv'",
                                 "ATTACH '{dir}/new.duckdb'", "SET enable_external_access = true",
                                 "SET memory_limit = '64GB'"])
def test_nothing_can_be_changed_or_reached_outside_the_database(db, capsys, sql):
    (db.parent / "secret.csv").write_text("a\nSECRET\n")
    before, files = digest(db), sorted(p.name for p in db.parent.iterdir())
    with pytest.raises(SystemExit, match="query refused"):
        query(capsys, sql.format(dir=db.parent))
    assert digest(db) == before and "SECRET" not in capsys.readouterr().out
    assert set(p.name for p in db.parent.iterdir()) - set(files) <= {".run.lock", ".run.lock.next"}


@pytest.mark.parametrize("sql", ["SELECT text FROM filing_sections", 'SELECT * FROM main."Filing_Sections"'])
def test_the_held_back_10k_text_is_refused(db, capsys, sql):
    with pytest.raises(SystemExit, match="held back"):
        query(capsys, sql)


@pytest.mark.parametrize("argv", [["stats"], ["query", "SELECT 1"], ["screen", "--as-of", "2024-09-03"]])
def test_a_reading_command_never_writes_the_database(db, tmp_path, argv):
    before = digest(db)
    cli.main(argv + (["--out", str(tmp_path / "screens")] if argv[0] == "screen" else []))
    assert digest(db) == before


def test_a_query_that_runs_too_long_is_stopped(db, capsys, monkeypatch):
    monkeypatch.setattr(reader, "LIMIT", 0.5)
    t = time.monotonic()
    with pytest.raises(SystemExit, match="stopped after 0.5 s"):
        query(capsys, "SELECT count(*) FROM range(10000000) a, range(10000000) b WHERE a.range + b.range = 7")
    assert time.monotonic() - t < 10


def test_a_read_is_refused_while_a_run_holds_the_lock(db, capsys):
    with ops.run_lock(db.parent / ".run.lock"), pytest.raises(SystemExit, match="try again later"):
        query(capsys, "SELECT 1")


def test_two_processes_never_read_at_the_same_time(db, capsys):
    """Codex C4: AGENTS.md allows one process at a time in the database, and each reader has a 2 GB limit of its own."""
    first = stuck_reader(db, "reader.LIMIT = 60; body = lambda con: (print(con.execute('SELECT 42').fetchall(), flush=True), time.sleep(60))")
    try:
        assert first.stdout.readline() + first.stdout.readline() == "held\n[(42,)]\n"
        second = stuck_reader(db, "body = lambda con: print(con.execute('SELECT 42').fetchall(), flush=True)")
        out, err = second.communicate(timeout=20)
        assert (out, second.returncode) == ("", 1) and "in use by a run or another read; try again later" in err
        with pytest.raises(SystemExit, match="try again later"):
            query(capsys, "SELECT 1")
        assert first.poll() is None                                   # and the first read goes on
    finally:
        first.kill()
        first.communicate()
    assert query(capsys, "SELECT 1 AS one") == "one\n1\n"


def test_a_scheduled_run_waits_for_a_read_to_end(db, monkeypatch):
    monkeypatch.setattr(config, "VAULT_DIR", None)
    monkeypatch.setitem(cli.RUN_STEPS, "daily", [["stats"]])
    inside, done = threading.Event(), []

    def read():
        with reader.reading():
            inside.set()
            time.sleep(1.5)
            done.append("read")
    t = threading.Thread(target=read)
    t.start()
    inside.wait()
    cli.main(["run", "daily"])
    assert done == ["read"]
    t.join()
    con = connect(str(db))
    assert con.execute("SELECT status FROM run_log").fetchall() == [("ok",)]


def test_a_new_read_does_not_overtake_a_run_that_is_waiting(db, capsys):
    """Codex C1: one read after another would keep the lock from the run until its wait is over."""
    lock, got, held = db.parent / ".run.lock", [], threading.Event()

    def run():
        with ops.run_lock(lock, wait=10):
            got.append("run")
            held.wait(5)
    t = threading.Thread(target=run)
    with ops.run_lock(lock, read=True):                            # read A, there before the run
        t.start()
        time.sleep(0.3)                                              # the run waits
    # Read A has ended and the run looks again only once a second: read B comes first, and must not get in.
    with pytest.raises(SystemExit, match="try again later"):
        query(capsys, "SELECT 1")
    end = time.monotonic() + 5
    while not got and time.monotonic() < end:
        time.sleep(0.05)
    assert got == ["run"]
    held.set()
    t.join()
    assert query(capsys, "SELECT 1 AS one") == "one\n1\n"             # and nothing is left behind


def test_a_run_that_gives_up_waiting_lets_reads_in_again(db, capsys):
    lock = db.parent / ".run.lock"
    with ops.run_lock(lock, read=True):
        with pytest.raises(ops.RunLocked), ops.run_lock(lock, wait=0.3):
            pass
    assert query(capsys, "SELECT 1 AS one") == "one\n1\n"


def test_a_read_that_fails_to_open_leaves_both_locks_free(db, monkeypatch):
    def broken(path):
        raise RuntimeError("macros differ")
    monkeypatch.setattr("src.m13.open_read_only", broken)
    with pytest.raises(SystemExit, match="macros differ"), reader.reading():
        pass
    with ops.run_lock(db.parent / ".run.lock"):
        pass
    with ops.run_lock(db.parent / ".run.lock", wait=0.1):
        pass


def test_the_connection_is_closed_when_the_read_ends(db):
    with reader.reading() as con:
        execute = con.execute
    with pytest.raises(duckdb.ConnectionException):
        execute("SELECT 1")


def test_the_limit_holds_between_queries(db, monkeypatch):
    """Codex C2: interrupting an idle connection does nothing, and the next query ran."""
    monkeypatch.setattr(reader, "LIMIT", 0.5)
    asked = []
    with pytest.raises(SystemExit, match="stopped after 0.5 s"), reader.reading() as con:
        assert con.execute("SELECT 41 + 1").fetchall() == [(42,)]
        time.sleep(0.7)
        asked.append("late")
        con.execute("SELECT 41 + 1")
        asked.append("answered")
    assert asked == ["late"]
    with ops.run_lock(db.parent / ".run.lock"):
        pass


def test_a_query_that_starts_just_before_the_limit_is_stopped_too(db, monkeypatch):
    """One interrupt can come between the check and the query; it is sent again until the read ends."""
    monkeypatch.setattr(reader, "LIMIT", 0.5)
    t = time.monotonic()
    with pytest.raises(SystemExit, match="stopped after 0.5 s"), reader.reading() as con:
        run = con.execute
        time.sleep(0.7)
        run("SELECT count(*) FROM range(10000000) a, range(10000000) b WHERE a.range + b.range = 7")
    assert time.monotonic() - t < 10


def test_opening_the_database_counts_towards_the_limit(db, monkeypatch):
    from src import m13
    real = m13.open_read_only
    monkeypatch.setattr(reader, "LIMIT", 0.3)
    monkeypatch.setattr(m13, "open_read_only", lambda path: (time.sleep(0.5), real(path))[1])
    with pytest.raises(SystemExit, match="stopped after 0.3 s"), reader.reading() as con:
        con.execute("SELECT 1")
    with ops.run_lock(db.parent / ".run.lock"):
        pass


STUCK = {"the open": "",                                                       # the file is a pipe: DuckDB waits in open()
         "after the open": "real = m13.open_read_only; m13.open_read_only = lambda p: (real(p), time.sleep(60))[0]",
         "inside the read": "body = lambda con: time.sleep(60)",
         "the read, and the message is slow": "body = lambda con: time.sleep(60); w = os.write; os.write = lambda *a: (time.sleep(0.4), w(*a))",
         "the close": "real = m13.open_read_only; m13.open_read_only = lambda p: Slow(real(p))"}


def stuck_reader(db, setup, stderr=subprocess.PIPE):
    """A reader in its own process, stopped 1.5 s after it starts. It says "held" once it has the lock."""
    return subprocess.Popen([sys.executable, "-B", "-c", f"""
import os, threading, time
from contextlib import contextmanager
from pathlib import Path
from src import config, m13, ops, reader
lock = ops.run_lock
@contextmanager
def told(*a, **k):
    with lock(*a, **k):
        print("held", flush=True)
        yield
ops.run_lock = told
class Slow:
    def __init__(self, con): self.con = con
    def close(self): time.sleep(60)
    def __getattr__(self, name): return getattr(self.con, name)
class Deaf(Slow):
    def interrupt(self): stopped()
def refused(*a): raise RuntimeError("no")
body = lambda con: None
config.DB_PATH, reader.LIMIT, reader.GRACE = Path({str(db)!r}), 1.0, 0.5
{setup}
with reader.reading() as con:
    body(con)
"""], cwd=Path(__file__).parents[1], stdout=subprocess.PIPE, stderr=stderr, text=True)


def pipe_for_a_database(db):
    db.unlink()
    os.mkfifo(db)


@pytest.mark.parametrize("where", STUCK)
def test_a_read_that_is_stuck_gives_up_the_lock_and_the_database(db, where):
    """Codex C2: the lock was held for as long as the open took. Nothing in Python can stop a blocked open, so the process ends,
    and the system frees both locks, the run's and DuckDB's own."""
    if where == "the open":
        pipe_for_a_database(db)
    child = stuck_reader(db, STUCK[where])
    try:
        assert child.stdout.readline() == "held\n"
        with ops.run_lock(db.parent / ".run.lock", wait=8):          # the scheduled run
            if where != "the open":
                connect(str(db)).close()                             # and it can write
        assert child.wait(5) == 1 and "stopped after 1.0 s" in child.stderr.read()
    finally:
        child.kill()
        child.communicate()


DEAF = "real = m13.open_read_only; m13.open_read_only = lambda p: Deaf(real(p)); body = lambda con: time.sleep(60); "
LAST_STEPS = {"standard error cannot be written": "",
              "standard error is closed": "os.close(2)",
              "standard error is full": "",
              "the message never returns": "os.write = lambda *a: time.sleep(60)",
              "no thread is left": "start = threading.Thread.start; threading.Thread.start = "
                                   "lambda t: start(t) if time.monotonic() < born + 1 else refused(); born = time.monotonic()",
              "the interrupt fails": DEAF + "stopped = refused",
              "the interrupt never returns": DEAF + "stopped = lambda: time.sleep(60)"}


@pytest.mark.parametrize("step", LAST_STEPS)
def test_nothing_on_the_way_out_can_keep_the_lock(db, step):
    """Codex C3: the message was written before the exit, and a message that failed kept the reader, and the lock, for good."""
    if "interrupt" not in step:
        pipe_for_a_database(db)
    r, w = os.pipe()
    if step == "standard error is full":
        os.set_blocking(w, False)
        with pytest.raises(BlockingIOError):
            while True:
                os.write(w, b"x" * 512)
        os.set_blocking(w, True)
    child = stuck_reader(db, LAST_STEPS[step], stderr=r if step == "standard error cannot be written" else w)
    try:
        assert child.stdout.readline() == "held\n"
        with ops.run_lock(db.parent / ".run.lock", wait=8):
            pass
        assert child.wait(5) == 1
    finally:
        child.kill()
        child.communicate()
        os.close(r)
        os.close(w)


def test_a_read_that_has_ended_is_left_alone(db, monkeypatch):
    """The answer is printed after the read, and may take longer than the limit."""
    ended = []
    monkeypatch.setattr(reader, "LIMIT", 0.5)
    monkeypatch.setattr(reader, "GRACE", 0.1)
    monkeypatch.setattr(reader.os, "_exit", ended.append)
    with reader.reading() as con:
        con.execute("SELECT 1")
    with ops.run_lock(db.parent / ".run.lock"), pytest.raises(SystemExit, match="try again later"), reader.reading():
        pass
    time.sleep(1)
    assert ended == []


def test_a_run_waits_longer_than_any_read_can_last():
    assert cli.READ_WAIT >= reader.LIMIT + reader.GRACE + 10


@pytest.mark.parametrize("argv", [["query", "SELECT 1"], ["query", "--tables"], ["stats"], ["facts", "1", "revenue"],
                                  ["screen", "--as-of", "2024-09-03"]], ids=lambda a: a[0] + str(len(a)))
def test_the_answer_is_printed_after_the_lock_is_free(db, tmp_path, monkeypatch, argv):
    real, free = builtins.print, []

    def spy(*a, **k):                       # a reader that stops reading its pipe must not hold the lock
        with ops.run_lock(db.parent / ".run.lock"):
            free.append(True)
        real(*a, **k)
    monkeypatch.setattr(builtins, "print", spy)
    cli.main(argv + (["--out", str(tmp_path / "screens")] if argv[0] == "screen" else []))
    assert free


def test_a_database_older_than_the_code_is_named_not_migrated(db, capsys):
    con = connect(str(db))
    con.execute("DELETE FROM schema_migrations WHERE version = (SELECT max(version) FROM schema_migrations)")
    con.close()
    before = digest(db)
    with pytest.raises(SystemExit, match="next scheduled run"):
        query(capsys, "SELECT 1")
    assert digest(db) == before


def test_no_database_is_said_and_none_is_made(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "edgar.duckdb")
    with pytest.raises(SystemExit, match="no database"):
        query(capsys, "SELECT 1")
    assert not (tmp_path / "edgar.duckdb").exists()
