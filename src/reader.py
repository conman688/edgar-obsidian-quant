"""The live database for reading only, for a person or any LLM at a terminal.

connect() migrates and syncs on every open, so a question asked through it writes, and one asked at 21:00 could
cost the daily its night. reading() cannot write, reaches no file, network or setting outside the database, and
ends after LIMIT seconds. It shares the run lock with other reads: a scheduled run waits for it (cli.READ_WAIT),
and it is refused while a run is going.
"""
from __future__ import annotations

import threading
from contextlib import contextmanager

import duckdb

from src import config, ops

LIMIT = 90          # seconds; the screen, the slowest read, takes about 40


@contextmanager
def reading():
    if not config.DB_PATH.exists():
        raise SystemExit(f"no database at {config.DB_PATH}; run this from the main project folder")
    from src.m13 import open_read_only
    try:
        with ops.run_lock(config.DB_PATH.with_name(".run.lock"), shared=True):
            try:
                con = open_read_only(str(config.DB_PATH))
            except RuntimeError as e:                    # its schema or macros are not this code's
                raise SystemExit(f"{e}\nThe next scheduled run brings the database up to this code.") from None
            timer = threading.Timer(LIMIT, con.interrupt)
            try:
                con.execute("SET enable_external_access = false")
                con.execute("SET lock_configuration = true")
                timer.start()
                yield con
            except duckdb.InterruptException:
                raise SystemExit(f"stopped after {LIMIT} s: ask for less at a time") from None
            finally:
                timer.cancel()
                con.close()
    except (ops.RunLocked, duckdb.IOException):          # IOException: a command outside the runs is writing
        raise SystemExit("the database is in use by a run; try again later") from None
