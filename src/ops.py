"""Unattended operations (M9): DuckDB backup, scheduled runs, run log and health report.

- `backup` copies data/edgar.duckdb to a folder on another disk (an external drive) and keeps the
  last KEEP copies. It never creates the folder (an unplugged drive would turn /Volumes/<name>
  into a plain folder on the internal disk), refuses a folder on the database's own disk, and
  deletes only its own files: `edgar-YYYY-MM-DD.duckdb`, and its own unfinished `.part` copies.
- `run_steps` runs a job's steps in order and stops at the first failure. Every load is
  idempotent with a ledger, so the next run resumes where this one stopped.
- Each run is one row in `run_log`; its row counts are the next run's baseline for drift.
- `run_lock` keeps two runs (weekly and daily, or a manual one) from overlapping.
"""
from __future__ import annotations

import fcntl
import json
import os
import plistlib
import re
import resource
import shutil
import time
from contextlib import contextmanager
from datetime import date, datetime
from pathlib import Path
from typing import Callable

import duckdb

from src import config

KEEP = 4
ROOM = 1.05                 # free space needed on the backup disk, as a multiple of the database
# Latest close older than this many days on a run day. A run that refreshed prices (the weekly,
# and the daily that publishes the vault) must see a recent close: 4 days allows a long weekend.
# A daily that did not (no vault) may see the previous week's last close: 7 days on a Friday,
# 8 after a Friday market holiday.
STALE_RUN_DAYS = {"weekly": 4, "daily": 8}
REFRESHED_STALE_DAYS = 4
PRICE_STEPS = (["ingest", "prices"], ["ingest", "all"])
# A refresh that leaves more than this share of the companies it covers with no close for the expected
# session gets a warning. A normal night adds a close for all but about 20 of 4,180 (halted, acquired);
# 2026-12-17 left out 2,412 of 4,177.
PRICE_GAP = 0.01
DRIFT = 0.01                # a table that shrinks by more than this in one run gets a warning
LEDGERS = ("loaded_filings", "form4_filings", "filing_sections")   # never shrink: any drop is a warning
BACKUP_NAME = re.compile(r"^edgar-\d{4}-\d{2}-\d{2}\.duckdb$")
PART_NAME = re.compile(r"^\.edgar-\d{4}-\d{2}-\d{2}\.duckdb\.part$")
TABLES = ("xbrl_facts", "loaded_filings", "companies", "tickers", "prices", "splits", "dividends",
          "price_status", "form4_transactions", "form4_filings", "form4_index", "filing_sections", "person")
SCHEDULE = {"weekly": {"Weekday": 6, "Hour": 7, "Minute": 0},                  # Saturday 07:00
            "daily": [{"Weekday": d, "Hour": 21, "Minute": 0} for d in range(1, 6)],   # Mon-Fri 21:00
            # M13 step 6: after the daily; does nothing except on a forward month-end. Every day,
            # since a calendar month-end can fall on a weekend (Codex C1).
            "forward": {"Hour": 22, "Minute": 30}}                                     # daily 22:30


def _gb(n: float) -> str:
    return f"{n / 1e9:.1f} GB"


def _db_config() -> dict:
    return {"memory_limit": config.DB_MEMORY_LIMIT, "threads": config.DB_THREADS}


def _remove(paths: list[Path]) -> tuple[list[str], list[str]]:
    """Delete each path, best effort: (names removed, errors). One file that will not go does
    not stop the others, and never stops the run."""
    removed, errors = [], []
    for p in paths:
        try:
            p.unlink()
            removed.append(p.name)
        except OSError as e:
            errors.append(f"could not delete {p.name}: {e.strerror or e}")
    return removed, errors


def prune(dest: Path, keep: int = KEEP) -> tuple[list[str], list[str]]:
    """Delete all but the newest `keep` backups: (names removed, errors). Only names matching
    BACKUP_NAME are touched."""
    ours = sorted(p.name for p in dest.iterdir() if p.is_file() and BACKUP_NAME.match(p.name))
    return _remove([dest / name for name in (ours[:-keep] if keep > 0 else ours)])


def backup(db_path: Path, dest: Path | None, today: date, keep: int = KEEP,
           other_disk_only: bool = True) -> dict:
    """Copy the database to dest/edgar-<today>.duckdb, check the copy, then keep the last `keep`.
    status: ok | skipped (not configured, folder missing, same disk, no room) | failed.
    Never raises: a drive that fails or disappears at any point is a `failed` result the run
    records. Old backups are pruned only after the new copy is checked and in place; clean-up
    problems (a file that will not delete) leave the backup ok and are reported in `warning`."""
    t0 = time.monotonic()
    notes: list[str] = []

    def out(status: str, message: str, **kw) -> dict:
        return {"status": status, "message": message, "path": None, "bytes": 0, "removed": [],
                "warning": "; ".join(notes) or None, "seconds": round(time.monotonic() - t0, 1), **kw}

    if dest is None:
        return out("skipped", "EOQ_BACKUP_DIR not set")
    dest, db_path = Path(dest), Path(db_path)
    if not dest.is_dir():
        return out("skipped", f"backup folder not found: {dest} (drive unplugged?)")
    target = dest / f"edgar-{today}.duckdb"
    part = dest / f".{target.name}.part"
    try:
        if other_disk_only and os.stat(dest).st_dev == os.stat(db_path).st_dev:
            return out("skipped", f"{dest} is on the same disk as the database")
        notes += _remove([p for p in dest.iterdir() if PART_NAME.match(p.name)])[1]   # cut-short copies
        size, free = db_path.stat().st_size, shutil.disk_usage(dest)[2]
        if free < size * ROOM:
            return out("skipped", f"not enough room on {dest}: need {_gb(size * ROOM)}, {_gb(free)} free")
        # The open connection holds DuckDB's file lock, so no other process can write during the copy.
        with duckdb.connect(str(db_path), config=_db_config()) as con:
            con.execute("CHECKPOINT")
            expected = con.execute("SELECT count(*) FROM loaded_filings").fetchall()[0][0]
            shutil.copyfile(db_path, part)
            with open(part, "rb+") as f:
                os.fsync(f.fileno())
        with duckdb.connect(str(part), read_only=True, config=_db_config()) as copy:
            got = copy.execute("SELECT count(*) FROM loaded_filings").fetchall()[0][0]
        if got != expected:
            raise OSError(f"copy has {got} loaded filings, database {expected}")
        os.replace(part, target)
        size_copied = target.stat().st_size
    except Exception as e:
        try:
            part.unlink(missing_ok=True)
        except OSError:
            pass                  # the drive may be gone; the next backup removes the .part
        return out("failed", f"{type(e).__name__}: {e}")
    try:
        removed, errors = prune(dest, keep)
    except OSError as e:
        removed, errors = [], [f"could not list {dest} to remove old backups: {e.strerror or e}"]
    notes += errors
    return out("ok", f"{_gb(size)} copied to {target}", path=str(target), bytes=size_copied, removed=removed)


OPEN_FILES = 4096


def raise_open_files(target: int = OPEN_FILES) -> int:
    """Lift the soft open-file limit to `target` (within the hard limit; never lower it) and
    return it. launchd starts jobs at 256, and yfinance's threads each keep a SQLite cache
    connection open: out of handles, its cache fails with "unable to open database file"."""
    soft, hard = resource.getrlimit(resource.RLIMIT_NOFILE)
    want = target if hard == resource.RLIM_INFINITY else min(target, hard)
    if soft != resource.RLIM_INFINITY and soft < want:
        resource.setrlimit(resource.RLIMIT_NOFILE, (want, hard))
    return resource.getrlimit(resource.RLIMIT_NOFILE)[0]


class RunLocked(RuntimeError):
    pass


def _try_lock(f, kind: int) -> bool:
    try:
        fcntl.flock(f, kind | fcntl.LOCK_NB)
        return True
    except BlockingIOError:
        return False


@contextmanager
def run_lock(path: Path, wait: float = 0, read: bool = False):
    """An exclusive lock for the length of a run. The OS frees it if the process dies. A held lock
    is tried again every second for up to `wait` seconds, then refused (RunLocked). `read` is for a
    read (src/reader.py): it holds the lock alone too, since one process at a time may open the database
    (Codex C4, #150), but never waits, and none starts while a run waits. The waiting run holds a second lock
    (`.next`) that every read must find free, so one read after another cannot use up the run's wait (C1)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a") as f, open(path.with_name(path.name + ".next"), "a") as queue:
        end = time.monotonic() + wait
        if read:
            got = _try_lock(queue, fcntl.LOCK_SH) and _try_lock(f, fcntl.LOCK_EX)
        else:
            queued = False
            while not (got := _try_lock(f, fcntl.LOCK_EX)) and time.monotonic() < end:
                queued = queued or _try_lock(queue, fcntl.LOCK_EX)
                time.sleep(min(1.0 if queued else 0.05, max(0.0, end - time.monotonic())))
        fcntl.flock(queue, fcntl.LOCK_UN)
        if not got:
            raise RunLocked(f"another run holds {path}" + (f" after waiting {wait:.0f} s" if wait else ""))
        yield


def table_counts(con: duckdb.DuckDBPyConnection) -> dict:
    return {t: con.execute(f"SELECT count(*) FROM {t}").fetchall()[0][0] for t in TABLES}


def _shrank(table: str, before: int, now: int) -> bool:
    """Ledgers only grow. Other tables are snapshots (SEC's ticker list, refreshed price windows,
    replaced filings) that lose a few rows normally; only a drop beyond DRIFT is a warning."""
    return now < before and (table in LEDGERS or now < before * (1 - DRIFT))


def _refreshed_prices(steps: list[dict]) -> bool:
    return any(s["status"] == "ok" and s["name"].split()[:2] in PRICE_STEPS for s in steps)


def closes(con, today: date) -> tuple[dict | None, list[str]]:
    """The companies a price refresh covers (prices.universe: company and primary ticker) that have a
    stored close, and how many have a usable close (prices.USABLE) under that ticker for the expected
    session (calendar.last_session); and the tickers of those that do not. None without any such company.
    `backup`, when there are any: how many of the closes came from backup_close, not Yahoo."""
    from src.db.calendar import last_session
    from src.ingestion.prices import BACKUP_SOURCE, USABLE, universe
    session, targets = last_session(today), universe(con)
    rows = con.execute(
        f"SELECT u.ticker, bool_or(p.price_date = $d AND p.ticker = u.ticker AND {USABLE}) AS fresh, "
        "bool_or(p.price_date = $d AND p.ticker = u.ticker AND p.source = $backup) AS backup "
        "FROM (SELECT unnest($ciks) AS cik, unnest($tickers) AS ticker) u JOIN prices p ON p.cik = u.cik "
        "GROUP BY u.cik, u.ticker ORDER BY u.ticker",
        {"d": session, "backup": BACKUP_SOURCE, "ciks": [c for c, _, _ in targets], "tickers": [t for _, t, _ in targets]}).fetchall()
    missing = [t for t, fresh, _ in rows if not fresh]
    n, backup = len(rows), sum(b for *_, b in rows)
    return ({"session": str(session), "companies": n, "fresh": n - len(missing), "missing": len(missing),
             **({"backup": backup} if backup else {})} if n else None), missing


def price_coverage(con, today: date) -> dict | None:
    """The counts of `closes`. A provider can answer for every company and leave that session out for
    most of them; the step is then ok and the newest close in the table looks current (2026-12-17).
    run_steps calls it right after the price step: a later step (facts-daily) can add companies the
    refresh never asked for."""
    return closes(con, today)[0]


def thin(cover: dict) -> bool:
    """More than PRICE_GAP of the companies have no close for the session."""
    return cover["missing"] > cover["companies"] * PRICE_GAP


def _coverage(steps: list[dict]) -> dict | None:
    return next((s["price_coverage"] for s in steps if s.get("price_coverage")), None)


def _coverage_text(c: dict) -> str:
    from src.ingestion.prices import BACKUP_SOURCE
    if "error" in c:
        return f"not measured, {c['error']}"
    return (f"{c['fresh']:,} of {c['companies']:,} companies have a close for the {c['session']} session, "
            f"{c['missing']:,} missing" + (f", {c['backup']:,} of them from the backup ({BACKUP_SOURCE})" if c.get("backup") else ""))


def facts_daily_warnings(con, today: date, started: datetime | None) -> list[str]:
    """M12 item 11: what the daily facts step left undone, and replacements a bulk was refused."""
    from src.ingestion.facts_daily import NOT_YET
    w = []
    failed, waiting, deferred = con.execute(
        f"SELECT count(*) FILTER (WHERE attempts > 0 AND last_error <> '{NOT_YET}'), "
        f"count(*) FILTER (WHERE last_error = '{NOT_YET}'), count(*) FILTER (WHERE attempts = 0) "
        "FROM facts_pending").fetchall()[0]
    if failed:
        w.append(f"facts-daily: {failed:,} accession(s) failed to load (request or payload; retried next run)")
    if waiting:
        w.append(f"facts-daily: {waiting:,} accession(s) not in companyfacts yet (retried next run)")
    if deferred:
        w.append(f"facts-daily: {deferred:,} accession(s) deferred, never requested (budget or SEC refusals; "
                 "retried next run)")
    days = [str(d) for (d,) in con.execute("SELECT day FROM facts_index_days WHERE status = 'error' AND day < ? "
                                           "ORDER BY day", [today]).fetchall()]
    if days:
        w.append(f"facts-daily: daily index not available for {', '.join(days)} (read again next run)")
    if started is not None:
        r = con.execute("SELECT count(*) FROM facts_refused WHERE seen_at >= ?", [started]).fetchall()[0][0]
        if r:
            w.append(f"companyfacts: {r:,} replacement(s) refused: the archive is not later than the daily "
                     "load (facts_refused)")
    return w


def _warnings(con, today: date, counts: dict, before: dict, steps: list[dict], throttled: int,
              dropped: int, backup: dict | None, job: str = "weekly", started: datetime | None = None) -> list[str]:
    w = [f"{s['name']} failed: {s['message']}" for s in steps if s["status"] == "failed"]
    w += facts_daily_warnings(con, today, started)
    w += [f"{t} fell from {before[t]:,} to {n:,}" for t, n in counts.items()
          if t in before and _shrank(t, before[t], n)]
    failed_f4 = con.execute("SELECT count(*) FROM form4_filings WHERE status = 'failed'").fetchall()[0][0]
    if failed_f4:
        w.append(f"{failed_f4:,} Form 4 filings failed (retried next run)")
    if started is not None:
        # M10: related-party instances this run tried and could not read. An `error` row is
        # rewritten on every retry, so its fetched_at says it failed again in this run.
        bad = [a for (a,) in con.execute(
            "SELECT accn FROM filing_sections WHERE section = 'fn_related_party' AND status = 'error' "
            "AND fetched_at >= ? ORDER BY accn", [started]).fetchall()]
        if bad:
            w.append(f"{len(bad):,} related-party XBRL instances could not be read (retried next run): "
                     + ", ".join(bad[:5]) + (", ..." if len(bad) > 5 else ""))
        # M11 2b: cover-share instances this run tried and could not read (checked_at is rewritten
        # on every retry, like fetched_at above).
        bad = [a for (a,) in con.execute(
            "SELECT accn FROM quarantine_checks WHERE family = 'm11_cover' AND status = 'error' "
            "AND checked_at >= ? ORDER BY accn", [started]).fetchall()]
        if bad:
            w.append(f"{len(bad):,} M11 cover-share instances could not be read (retried next run): "
                     + ", ".join(bad[:5]) + (", ..." if len(bad) > 5 else ""))
        # M11 2c: balance-sheet filings this run tried and could not read.
        bad = [a for (a,) in con.execute(
            "SELECT accn FROM quarantine_checks WHERE family = 'm11_balance_sheet' AND status = 'error' "
            "AND checked_at >= ? ORDER BY accn", [started]).fetchall()]
        if bad:
            w.append(f"{len(bad):,} M11 balance-sheet filings could not be read (retried next run): "
                     + ", ".join(bad[:5]) + (", ..." if len(bad) > 5 else ""))
    failed_px = con.execute("SELECT count(*) FROM price_status WHERE status = 'error'").fetchall()[0][0]
    if failed_px:
        w.append(f"{failed_px:,} companies failed their price refresh")
    latest = con.execute("SELECT max(price_date) FROM prices").fetchall()[0][0]
    if latest is None:
        w.append("no prices in the database")
    elif (today - latest).days > (REFRESHED_STALE_DAYS if _refreshed_prices(steps) else STALE_RUN_DAYS[job]):
        w.append(f"latest price is {latest} ({(today - latest).days} days old)")
    cover = _coverage(steps)
    if cover and ("error" in cover or thin(cover)):
        w.append(f"price coverage: {_coverage_text(cover)}")
    if throttled:
        w.append(f"SEC throttled {throttled} requests (backed off and retried)")
    if dropped:
        w.append(f"SEC dropped {dropped} connections or answered 500/502/504 (retried)")
    if backup and backup["status"] != "ok":
        w.append(f"backup {backup['status']}: {backup['message']}")
    if backup and backup.get("warning"):
        w.append(f"backup cleanup: {backup['warning']}")
    return w


def run_steps(con: duckdb.DuckDBPyConnection, job: str, steps: list[tuple[str, Callable[[], object]]],
              today: date, throttled: Callable[[], int] = lambda: 0, backup: dict | None = None,
              dropped: Callable[[], int] = lambda: 0) -> dict:
    """Run steps in order; after a failure the rest are 'not run'. Logs the run and returns it
    with its health warnings. A step that calls sys.exit is a failure, not the end of the run."""
    started, results, failed = datetime.now(), [], False
    for name, fn in steps:
        if failed:
            results.append({"name": name, "status": "not run", "seconds": 0, "message": None})
            continue
        t0 = time.monotonic()
        try:
            fn()
            status, message = "ok", None
        except (Exception, SystemExit) as e:
            failed, status = True, "failed"
            message = (str(e.code) if isinstance(e, SystemExit) else f"{type(e).__name__}: {e}")[:500]
        results.append({"name": name, "status": status, "seconds": round(time.monotonic() - t0, 1),
                        "message": message})
        if _refreshed_prices(results[-1:]):
            # A diagnostic: if it cannot be taken, Health says so and the run goes on (review C1).
            try:
                results[-1]["price_coverage"] = price_coverage(con, today)
            except Exception as e:
                results[-1]["price_coverage"] = {"error": " ".join(f"{type(e).__name__}: {e}".split())[:500]}
    counts = table_counts(con)
    prev = con.execute("SELECT counts FROM run_log ORDER BY started DESC LIMIT 1").fetchall()
    before = json.loads(prev[0][0]) if prev else {}
    n_throttled = throttled()
    warnings = _warnings(con, today, counts, before, results, n_throttled, dropped(), backup, job, started)
    r = {"job": job, "started": started, "finished": datetime.now(), "status": "failed" if failed else "ok",
         "steps": results, "counts": counts, "before": before, "throttled": n_throttled, "backup": backup,
         "warnings": warnings}
    con.execute("INSERT INTO run_log VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                [started, r["finished"], job, r["status"], json.dumps(results), json.dumps(counts), n_throttled,
                 json.dumps(backup) if backup else None, json.dumps(warnings)])
    return r


def render_health(r: dict) -> str:
    lines = [f"# Health: {r['job']} run of {r['started']:%Y-%m-%d %H:%M}", "",
             f"Status: **{r['status']}**, {(r['finished'] - r['started']).total_seconds():,.0f} s.", "",
             "## Warnings", ""]
    lines += [f"- {w}" for w in r["warnings"]] or ["None."]
    lines += ["", "## Steps", "", "| Step | Status | Seconds | Message |", "|---|---|---|---|"]
    lines += [f"| {s['name']} | {s['status']} | {s['seconds']} | {(s['message'] or '').replace('|', '/')} |"
              for s in r["steps"]]
    if cover := _coverage(r["steps"]):
        lines += ["", "## Price coverage", "", _coverage_text(cover) + ("" if "error" in cover else ", right after the price step.")]
    if r["backup"]:
        b = r["backup"]
        lines += ["", "## Backup", "", f"{b['status']}: {b['message']}"
                  + (f". Removed: {', '.join(b['removed'])}" if b.get("removed") else "")
                  + (f". Clean-up: {b['warning']}" if b.get("warning") else "")]
    lines += ["", "## Row counts", "", "| Table | Before | Now | Change |", "|---|---|---|---|"]
    for t, n in r["counts"].items():
        b = r["before"].get(t)
        lines.append(f"| {t} | {'-' if b is None else f'{b:,}'} | {n:,} | {'-' if b is None else f'{n - b:+,}'} |")
    return "\n".join(lines) + "\n"


def write_schedule(out_dir: Path, repo: Path, uv: str) -> list[Path]:
    """launchd agents for `run weekly`, `run daily` and `run forward` (written here; installing is up
    to you).
    caffeinate keeps the Mac awake while a run lasts; a run missed while asleep starts on wake."""
    out_dir.mkdir(parents=True, exist_ok=True)
    paths = []
    for job in SCHEDULE:
        label = f"com.edgar-obsidian-quant.{job}"
        log = str(repo / "data" / "logs" / f"{job}.log")
        plist = {"Label": label, "WorkingDirectory": str(repo),
                 "ProgramArguments": ["/usr/bin/caffeinate", "-i", uv, "run", "--env-file", ".env",
                                      "python", "-m", "src.cli", "run", job],
                 "StartCalendarInterval": SCHEDULE[job], "StandardOutPath": log, "StandardErrorPath": log,
                 # Unbuffered: a run that is killed or crashes still leaves its log up to that point.
                 "EnvironmentVariables": {"PYTHONUNBUFFERED": "1"}}
        p = out_dir / f"{label}.plist"
        p.write_bytes(plistlib.dumps(plist))
        paths.append(p)
    return paths
