"""The live database for reading only, for a person or any LLM at a terminal.

connect() migrates and syncs on every open, so a question asked through it writes, and one asked at 21:00 could
cost the daily its night. reading() cannot write, reaches no file, network or setting outside the database, and
ends after LIMIT seconds: a read that cannot be stopped ends its process GRACE seconds later. It shares the run lock with other reads: a scheduled run waits for it (cli.READ_WAIT),
and it is refused while a run is going or waiting.
"""
from __future__ import annotations

import os
import select
import threading
import time
from contextlib import contextmanager

import duckdb

from src import config, ops

LIMIT = 90          # seconds; the screen, the slowest read, takes about 40
GRACE = 10          # more, for a stopped query to end by itself


class _Limited:
    """The connection, refusing whatever is asked of it once the limit has passed."""

    def __init__(self, con: duckdb.DuckDBPyConnection, end: float):
        self._con, self._end = con, end

    def __getattr__(self, name):
        if time.monotonic() >= self._end:
            raise duckdb.InterruptException("the read's time is over")
        return getattr(self._con, name)


@contextmanager
def reading():
    """The limit runs from before the lock is taken: it covers the opening, every query and the time between
    them. Print after this block, not in it: a reader that stops reading its pipe must not hold the lock.

    Python cannot stop a blocked open or close, and letting go of the run lock alone would leave DuckDB's own lock
    on the file. So a read still going at LIMIT + GRACE ends the process, and the system frees both (Codex C2, #150)."""
    if not config.DB_PATH.exists():
        raise SystemExit(f"no database at {config.DB_PATH}; run this from the main project folder")
    from src.m13 import open_read_only
    end, over, using, live = time.monotonic() + LIMIT, threading.Event(), threading.Lock(), []

    def stop():                          # again and again: an interrupt does nothing to a query that starts after it
        if over.wait(max(0.0, end - time.monotonic())):
            return
        while not over.wait(0.1):
            with using:
                for con in live:
                    con.interrupt()
            if time.monotonic() >= end + GRACE:
                if select.select([], [2], [], 0)[1]:                 # a full pipe must not hold the lock either
                    os.write(2, f"stopped after {LIMIT} s: the database did not answer\n".encode())
                os._exit(1)
    threading.Thread(target=stop, daemon=True).start()
    try:
        with ops.run_lock(config.DB_PATH.with_name(".run.lock"), shared=True):
            try:
                con = open_read_only(str(config.DB_PATH))
            except RuntimeError as e:                    # its schema or macros are not this code's
                raise SystemExit(f"{e}\nThe next scheduled run brings the database up to this code.") from None
            live.append(con)
            try:
                con.execute("SET enable_external_access = false")
                con.execute("SET lock_configuration = true")
                yield _Limited(con, end)
            except duckdb.InterruptException:
                raise SystemExit(f"stopped after {LIMIT} s: ask for less at a time") from None
            finally:
                with using:                              # never an interrupt to a connection being closed
                    live.clear()
                con.close()
    except (ops.RunLocked, duckdb.IOException):          # IOException: a command outside the runs is writing
        raise SystemExit("the database is in use by a run; try again later") from None
    finally:
        over.set()
