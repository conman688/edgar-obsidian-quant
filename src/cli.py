"""Command line entry point.

    uv run --env-file .env python -m src.cli ingest all
    uv run python -m src.cli ingest facts --zip data/raw/companyfacts.zip
    uv run python -m src.cli facts AAPL revenue --as-of 2024-06-30
    uv run python -m src.cli stats
    uv run python -m src.cli screen --as-of 2026-10-30
    uv run python -m src.cli backtest --start 2012-01-31
    uv run --env-file .env python -m src.cli fetch-text --as-of 2026-11-03
    uv run --env-file .env python -m src.cli sync-vault --as-of 2026-11-03
    uv run --env-file .env python -m src.cli journal DINO
    uv run --env-file .env python -m src.cli run weekly        # backup, ingest, screen, text, sync
    uv run --env-file .env python -m src.cli schedule          # launchd files for run weekly / daily
"""
from __future__ import annotations

import argparse
import contextlib
import csv
import email.utils
import functools
import io
import json
import shutil
import sys
import time
from datetime import date, datetime, timedelta, timezone
from datetime import time as clock_time
from pathlib import Path
from typing import Callable

import duckdb

from src import backtest, config, ops, reader
from src.db.pit import concept_sql
from src.db.schema import connect
from src.ingestion import (companyfacts, events_8k, factors, form4_sources, form13f, form144, form_index,
                           going_concern, macro, prices, reference, sched13, short_interest)
from src.ingestion.sec import SecClient, sha256_file
from src.ingestion import cover_shares, daily_index, debt_zero, nt8k_index
from src.ingestion.filing_text import RunCache, fetch_sections
from src.ingestion.related_party import fetch_related_party
from src.journal import REVIEW_DAYS
from src.obsidian.sync import sync_vault, vault_ciks, write_journal
from src.obsidian.writer import upsert_note
from src.screen import Filters, screen, write_parquet


@functools.cache
def _client() -> SecClient:
    """One client per process: one rate limit, and one throttle count for the health report."""
    return SecClient(config.sec_user_agent())


def _db(con=None):
    return connect(str(config.DB_PATH)) if con is None else con


def _read(con=None):
    """The connection a run passes on, or the live database opened for reading only."""
    return reader.reading() if con is None else contextlib.nullcontext(con)


def _fetch_zip(url: str, name: str, local: str | None,
               is_loaded: Callable[[str | None], bool]) -> tuple[Path | None, str | None, bool]:
    """Return (path, sha256, delete_after). path is None only when this version is fully loaded.

    A 304 says the file is unchanged, not that it was loaded: a crashed or filtered
    run also leaves the validators behind. So a 304 skips only when the ledger agrees.
    """
    if local:
        p = Path(local)
        return p, sha256_file(p), False
    client, dest = _client(), config.RAW_DIR / name
    meta = client.download(url, dest)
    if not meta["changed"]:
        if is_loaded(meta.get("sha256")):
            print(f"{name}: not modified since last run")
            return None, meta.get("sha256"), False
        if dest.exists() and sha256_file(dest) == meta.get("sha256"):
            print(f"{name}: not modified; finishing load from local copy")
            return dest, meta["sha256"], True
        print(f"{name}: not modified but never fully loaded; downloading again")
        meta = client.download(url, dest, force=True)
    print(f"{name}: downloaded {meta['bytes'] / 1e6:,.0f} MB")
    return Path(meta["path"]), meta["sha256"], True


def _finish(path: Path, delete: bool, keep_raw: bool) -> None:
    # Disk is tight; only validators in *.meta.json are needed for the next conditional GET.
    if delete and not keep_raw:
        path.unlink(missing_ok=True)


def ingest_facts(con, args) -> None:
    path, sha, delete = _fetch_zip(config.COMPANYFACTS_ZIP_URL, "companyfacts.zip", args.zip,
                                   lambda sha: companyfacts.is_loaded(con, sha))
    if path is None:
        return
    ciks = set(args.cik) if args.cik else None

    def progress(s: companyfacts.LoadStats) -> None:
        print(f"  {s.files:,} companies, {s.facts_inserted:,} facts inserted", flush=True)

    stats = companyfacts.load_zip(con, path, sha, ciks, progress=progress, instant=_zip_instant(args.zip, sha))
    if stats.refused:
        print(f"companyfacts: {stats.refused:,} replacements refused: this archive is not later than the "
              "daily load they would replace (facts_refused)")
    if stats.skipped:
        print("companyfacts: this version is already loaded")
    else:
        print(f"companyfacts: {stats.files:,} companies, {stats.facts_seen:,} facts read, "
              f"{stats.facts_inserted:,} inserted in {stats.seconds:,.0f}s"
              f"{f'; {stats.filings_changed:,} known filings changed and were replaced' if stats.filings_changed else ''}")
    # A --cik load is partial: keep the zip so the full load needs no second download.
    _finish(path, delete and not ciks, args.keep_raw)


def _zip_instant(local: str | None, sha: str):
    """The downloaded companyfacts.zip's Last-Modified as naive UTC, from its metadata sidecar and only
    for this exact version (M12 item 11); None for a local --zip or a version without one."""
    if local:
        return None
    from datetime import timezone
    from src.ingestion.sec import _cached_meta
    meta = _cached_meta(config.RAW_DIR / "companyfacts.zip.meta.json")
    if meta.get("sha256") != sha or not meta.get("last_modified"):
        return None
    try:
        return email.utils.parsedate_to_datetime(meta["last_modified"]).astimezone(timezone.utc).replace(tzinfo=None)
    except (TypeError, ValueError):
        return None


def ingest_facts_daily(con, args) -> None:
    """M12 item 11: the day's periodic filers from the companyfacts API (src/ingestion/facts_daily.py).
    Never fails the run: what it cannot do now stays pending and is a health warning."""
    from src.ingestion import facts_daily
    try:
        r = facts_daily.run(con, _client(), date.today())
    except (Exception, SystemExit) as e:                         # noqa: BLE001 - see docstring
        print(f"facts-daily: not completed ({type(e).__name__}: {e}); pending work stays for the next run")
        return
    d, f = r["discover"], r["fetch"]
    print(f"facts-daily: {d.get('read', 0)} index days read, {d.get('error', 0)} not available; "
          f"{f.get('attempted', 0)} companies requested, {f.get('loaded', 0)} filings loaded, "
          f"{f.get('pending', 0)} still pending" + (f", stopped: {f['stopped']}" if f.get("stopped") else ""))


def ingest_companies(con, args) -> None:
    path, sha, delete = _fetch_zip(config.SUBMISSIONS_ZIP_URL, "submissions.zip", args.zip,
                                   lambda sha: reference.is_loaded(con, sha))
    if path is None:
        return
    n = reference.load_companies_zip(con, path, sha)
    print(f"companies: {n:,} profiles loaded" if n else "companies: this version is already loaded")
    n = events_8k.load_8k_zip(con, path, sha)
    print(f"8-K: {n:,} new filings stored" if n else "8-K: no new filings in this version")
    n = events_8k.load_nt_zip(con, path, sha, _published(path, sha))
    print(f"NT 10-K/10-Q: {n:,} new notices stored" if n else "NT 10-K/10-Q: no new notices in this version")
    n = events_8k.load_offering_zip(con, path, sha)
    print(f"S-3/424B: {n:,} new filings stored" if n else "S-3/424B: no new filings in this version")
    _finish(path, delete, args.keep_raw)


def _published(path: Path, sha: str) -> datetime | None:
    """SEC's Last-Modified for exactly these bytes, from the download's `.meta.json` beside the zip
    or the standard one (review M12-B9 C2, re-check C3)."""
    return events_8k.provenance((path.with_name(path.name + ".meta.json"),
                                 config.RAW_DIR / "submissions.zip.meta.json"), sha)


def ingest_tickers(con, args) -> None:
    n = reference.load_tickers(con, _client().get(config.TICKERS_URL), date.today())
    print(f"tickers: {n:,}")


# Minutes the strict price refresh waits before each time it asks again for closes the provider left
# out. The daily starts at 21:00; the third and fourth tries fall after midnight in New York.
PRICE_RETRY_WAITS = (10, 20, 30, 30)
# Local time at which the retries stop, whatever they are doing. `run forward` waits for the daily's lock
# until 23:30, and facts-daily and sync-vault still follow (185 s at most in December's runs).
PRICE_RETRY_UNTIL = clock_time(23, 0)


def _retry_missing_closes(con, today: date, before: dict) -> None:
    """Ask again, the same night, for the companies with no close for the expected session, while more
    than ops.PRICE_GAP lack one (2026-12-22: 4,116 of 4,166 had none, with 0 errors). The first refresh
    stands on its own, so nothing here fails the step or takes stored data away (prices.Retry; `before`
    is prices.stored as it was before that refresh), and Health counts what is still missing."""
    from src.db.calendar import last_session, session_over
    session, until = last_session(today), datetime.combine(today, PRICE_RETRY_UNTIL).timestamp()
    if not session_over(session, datetime.fromtimestamp(time.time(), timezone.utc)):
        return                                  # a late start: those closes do not exist yet
    for n, minutes in enumerate(PRICE_RETRY_WAITS, 1):
        try:
            cover, missing = ops.closes(con, today)
        except Exception as e:                  # run_steps names it in Health
            print(f"prices: no retry, coverage not measured ({type(e).__name__}: {e})", flush=True)
            return
        if cover is None or not ops.thin(cover):
            return
        if time.time() + minutes * 60 >= until:
            print(f"prices: {ops._coverage_text(cover)}; no time for another retry before "
                  f"{PRICE_RETRY_UNTIL:%H:%M}", flush=True)
            return
        print(f"prices: {ops._coverage_text(cover)}; retry {n} of {len(PRICE_RETRY_WAITS)} in {minutes} min", flush=True)
        time.sleep(minutes * 60)
        try:
            s = prices.load(con, tickers=missing, stop_after_failed_batches=prices.OUTAGE_BATCHES,
                            retry=prices.Retry(session, until, before))
            print(f"prices: retry {n}: {s.priced:,} of {s.companies:,} companies stored, {s.set_aside:,} answers "
                  f"not complete, {s.errors:,} errors, {s.not_attempted:,} not attempted in {s.seconds:,.0f}s", flush=True)
        except Exception as e:
            print(f"prices: retry {n} failed: {type(e).__name__}: {e}", flush=True)


def ingest_prices(con, args) -> None:
    exchanges = prices.EXCHANGES + (("OTC",) if args.include_otc else ())

    def progress(s: prices.PriceStats) -> None:
        print(f"  {s.priced + s.no_data + s.errors:,}/{s.companies:,} companies, "
              f"{s.price_rows:,} rows", flush=True)

    # Strict (the publishing daily): a provider outage ends the step after a few failed batches
    # instead of backing off through every batch while the run holds the lock.
    before = prices.stored(con) if args.strict and not args.ticker else None    # for the retries
    s = prices.load(con, exchanges, args.ticker, progress=progress,
                    stop_after_failed_batches=prices.OUTAGE_BATCHES if args.strict else None)
    print(f"prices: {s.priced:,} of {s.companies:,} companies priced, {s.price_rows:,} rows, "
          f"{s.splits:,} splits, {s.no_data:,} with no data, {s.errors:,} errors"
          + (f", {s.not_attempted:,} not attempted after {prices.OUTAGE_BATCHES} failed batches in a row"
             if s.not_attempted else "") + f" in {s.seconds:,.0f}s")
    if (s.errors or s.not_attempted) and args.strict:
        # Failed companies keep their stored closes (price_status 'error'), skipped ones their
        # status too; all are retried next run. Failing the step stops the daily before it
        # publishes a mix of old and new closes.
        sys.exit(f"{s.errors:,} companies failed their price refresh, {s.not_attempted:,} not attempted "
                 "(retried next run)")
    if before is not None:
        _retry_missing_closes(con, date.today(), before)


def _quarter_index(client, quarter: str) -> str:
    """The quarter's form.idx, read from form.gz as sent and proved whole (Content-Length, the gzip
    trailer, every line parsing and dated in the quarter), or nt8k_index.BadIndex (a ValueError).
    form.idx read with content decoding checks no trailer, and it is sorted by form: a body cut
    short would read the later forms as a known 0."""
    raw, headers = nt8k_index.fetch(client, quarter)
    return nt8k_index.verified_text(quarter, raw, headers)


def ingest_form4(con, args) -> None:
    """Bulk data sets for quarters SEC has published, per-filing XML for the rest."""
    today = date.today()
    since = args.since or form4_sources.quarter_of(date(today.year - 2, today.month, 1))
    wanted = form4_sources.quarters(since, form4_sources.quarter_of(today))
    client = _client()
    published = form4_sources.published_quarters(client.get(form4_sources.DATASETS_PAGE).decode("utf-8", "replace"))
    for q in wanted:
        if q in published:
            path, sha, delete = _fetch_zip(published[q], f"{q}_form345.zip", None,
                                           lambda sha, q=q: form4_sources.dataset_loaded(con, q, sha))
            if path is None:
                continue
            n = form4_sources.load_dataset(con, path, q, sha, config.RAW_DIR / "form345")
            print(f"form4 {q}: data set, {n or 0:,} rows")
            _finish(path, delete, args.keep_raw)
        else:
            text = _quarter_index(client, q)
            print(f"form4 {q}: index, {form4_sources.load_index(con, q, text):,} Form 4 lines")

    def progress(s: form4_sources.FetchStats) -> None:
        print(f"  {s.done + s.skipped + s.failed:,}/{s.pending:,} filings, {s.rows:,} rows", flush=True)

    s = form4_sources.fetch_filings(con, client.get, args.xml_limit, progress=progress)
    print(f"form4 xml: {s.done:,} filings loaded, {s.skipped:,} without XML, {s.failed:,} failed, "
          f"{s.rows:,} rows in {s.seconds:,.0f}s")
    if s.failed and args.strict:
        # The failed rows are committed in the ledger and retried next run; failing the step
        # stops the daily before it publishes a dashboard missing them.
        sys.exit(f"{s.failed:,} Form 4 filings failed (retried next run)")


def ingest_short_interest(con, args) -> None:
    """FINRA short interest (M12-A3). A FINRA failure warns and is retried next run: it never
    stops the weekly refresh, and the strict daily does not run this step."""
    s = short_interest.load(con, short_interest.FinraClient())
    print(f"short interest: {s.files:,} files, {s.rows:,} rows"
          + (f"; {s.failed:,} failed (retried next run): {s.errors[0]}" if s.failed else ""))


def ingest_macro(con, args) -> None:
    """FRED/ALFRED series and Cboe volatility indexes (M12-A4). A failure, a missing FRED key
    included, warns and is retried next run: it never stops the weekly refresh, and the strict
    daily does not run it."""
    try:
        s = macro.load_fred(con, macro.FredClient())
        print(f"macro: FRED {s.rows:,} rows" + (f"; {', '.join(s.failed)} failed (retried next run): {s.errors[0]}"
                                                if s.failed else ""))
    except macro.FredError as e:
        print(f"macro: FRED failed (retried next run): {e}")
    c = macro.load_cboe(con, macro.CboeClient())
    print(f"macro: Cboe {c.rows:,} rows" + (f"; {', '.join(c.failed)} failed (retried next run): {c.errors[0]}"
                                            if c.failed else ""))


def ingest_securities(con, args) -> None:
    """The cover page of each priced, non-financial company's latest 10-K or 10-Q: which security
    each listed symbol is (shortlist fix 6b). Manual: not part of `ingest all` or any schedule."""
    from src.ingestion import securities
    ciks = [c for (c,) in con.execute("""SELECT ps.cik FROM price_status ps JOIN companies c USING (cik)
                                          WHERE NOT c.is_financial AND NOT c.is_shell ORDER BY 1""").fetchall()]
    if args.limit:
        ciks = ciks[:args.limit]
    got = securities.fetch(con, _client(), ciks, date.today())
    print("securities: " + ", ".join(f"{k} {v:,}" for k, v in sorted(got.items())))


def ingest_13f(con, args) -> None:
    """13F holdings per quarter (M12-B6): fails-to-deliver files for the CUSIP map, then each
    data-set zip not loaded yet. Manual: not part of `ingest all` or any schedule."""
    s = form13f.load(con, form13f.Form13fClient(), config.DATA_DIR / "13f")
    print(f"13f: {s.ftd_files:,} FTD files, {s.windows:,} windows, {s.cusip_rows:,} CUSIP-symbol pairs"
          + (f"; {s.failed:,} failed (retried next run): {s.errors[0]}" if s.failed else ""))


def _ingest_indexed(con, args, mod, label: str, first: str) -> None:
    """Index each quarter from --since (default `first`) not read yet, plus the recent ones (they
    still grow), then fetch every listed filing naming a priced company (form_index). A quarter
    whose body is refused keeps its earlier lines; the others and the fetch go on, and the run
    fails at the end (SEC served 2012q2-q4 header only on 2026-12-05)."""
    today = date.today()
    current = form4_sources.quarter_of(today)
    recent = set(form4_sources.quarters(form4_sources.quarter_of(today - timedelta(days=95)), current))
    have = mod.indexed_quarters(con)
    client, failed = _client(), []
    for q in form4_sources.quarters(args.since or first, args.until or current):
        if q in have and q not in recent:
            continue
        source = "index"
        try:
            try:
                n = mod.load_index(con, q, _quarter_index(client, q))
            except form_index.EmptyIndex:          # SEC's quarterly file is header only
                source = "daily index"
                n = mod.load_index(con, q, daily_index.rebuild(client, q, datetime.now()).text)
        except ValueError as e:
            failed.append(q)
            print(f"{label} {q}: FAILED, earlier lines kept: {e}"[:400], flush=True)
            continue
        print(f"{label} {q}: {source}, {n:,} lines")

    def progress(s: form_index.FetchStats) -> None:
        print(f"  {s.done + s.skipped + s.failed:,}/{s.pending:,} filings", flush=True)

    s = mod.fetch_filings(con, client.get, args.limit, progress=progress)
    print(f"{label}: {s.done:,} filings loaded, {s.skipped:,} skipped, {s.failed:,} failed in {s.seconds:,.0f}s")
    if failed:
        raise RuntimeError(f"{label}: {len(failed)} quarters failed: {', '.join(failed)}")


def ingest_13dg(con, args) -> None:
    """Schedule 13D/13G stakes (M12-B7). Manual: not part of `ingest all` or any schedule."""
    _ingest_indexed(con, args, sched13, "13dg", "2001q1")


def ingest_144(con, args) -> None:
    """Form 144 notices (M12-B8), XML era from 2023q2. Manual: not part of `ingest all` or any
    schedule."""
    _ingest_indexed(con, args, form144, "144", form144.FIRST_QUARTER)


def ingest_nt8k_index(con, args) -> None:
    """M13 step 5's evidence: each quarter's form.gz from --since (default 2011q1) to --until,
    except quarters already read through their end (plan reports/m13-nt8k-plan-2026-12-04.md).
    A body not proved whole changes nothing, and the quarter's earlier evidence stays. Manual: not
    part of `ingest all` or any schedule; the live run needs Conor's explicit yes (plan, step 4)."""
    _ingest_index(con, args, nt8k_index.NT8K, "nt8k-index", "NT and 8-K")


def ingest_exit_index(con, args) -> None:
    """M13 item 9's exit dates: Forms 25 and 15 from each quarter's form.gz, read as nt8k-index reads
    (plan reports/m13-survivorship-plan-2026-12-08.md). Manual; the live run needs the user's yes."""
    _ingest_index(con, args, nt8k_index.EXITS, "exit-index", "Form 25 and 15")


def ingest_listing_index(con, args) -> None:
    """Survivorship re-check C8: Form 8-A12B (exchange registration) from each quarter's form.gz, read
    as exit-index reads. A run needs 1993q1 on (`--since 1993q1`). Manual; the live run needs the user's yes."""
    _ingest_index(con, args, nt8k_index.LISTINGS, "listing-index", "Form 8-A12B")


def _ingest_index(con, args, spec, name: str, what: str) -> None:
    """One form.idx read per quarter not read through; a header-only quarter is rebuilt from the
    daily index. Failures are reported after the other quarters are read."""
    current = form4_sources.quarter_of(date.today())
    done = nt8k_index.read_through(con, spec)
    client, failed = _client(), []
    for q in form4_sources.quarters(args.since or nt8k_index.FIRST_QUARTER, args.until or current):
        if q in done:
            continue
        fetched = datetime.now()
        try:
            raw, headers = nt8k_index.fetch(client, q)
            try:
                n = nt8k_index.load_quarter(con, q, raw, headers, fetched, spec)
                source = f"{len(raw):,} bytes"
            except nt8k_index.EmptyQuarter:            # SEC's quarterly file is header only
                rebuilt = daily_index.rebuild(client, q, fetched)
                n = nt8k_index.load_rebuilt(con, q, rebuilt, fetched, spec)
                source = f"form.gz header only; rebuilt from {rebuilt.files} daily-index files ({rebuilt.nbytes:,} bytes)"
        except Exception as e:                     # noqa: BLE001 - reported; the other quarters go on
            failed.append(q)
            print(f"{name} {q}: FAILED, earlier evidence kept: {e!r}"[:400], flush=True)
            continue
        print(f"{name} {q}: {n:,} {what} lines, {source}", flush=True)
    if failed:
        raise RuntimeError(f"{name}: {len(failed)} quarters failed: {', '.join(failed)}")


def ingest_fsn(con, args) -> None:
    """Going-concern doubt in 10-Ks (M12 item 10) from SEC's Financial Statement and Notes zips:
    each zip not loaded yet, and the newest two again. The first run reads about 28 GB (half an
    hour); later runs one new monthly zip. Manual: not part of `ingest all` or any schedule."""
    s = going_concern.ingest(con, _client(), config.RAW_DIR / "fsn", limit=args.limit, keep_raw=args.keep_raw)
    print(f"fsn: {s.loaded:,} zips loaded, {s.skipped:,} already loaded, {s.tenk:,} new 10-Ks")


INGEST_JOBS = {"tickers": [ingest_tickers], "companies": [ingest_companies], "facts": [ingest_facts],
               "facts-daily": [ingest_facts_daily],
               "prices": [ingest_prices], "form4": [ingest_form4], "short-interest": [ingest_short_interest],
               "macro": [ingest_macro], "13f": [ingest_13f], "13dg": [ingest_13dg], "144": [ingest_144], "nt8k-index": [ingest_nt8k_index], "exit-index": [ingest_exit_index], "listing-index": [ingest_listing_index], "securities": [ingest_securities], "fsn": [ingest_fsn],
               "all": [ingest_tickers, ingest_companies, ingest_facts, ingest_prices, ingest_form4,
                       ingest_short_interest, ingest_macro]}


def cmd_ingest(args, con=None) -> None:
    config.DATA_DIR.mkdir(parents=True, exist_ok=True)
    con = _db(con)
    jobs = INGEST_JOBS[args.what]
    if args.zip and args.what == "all":
        sys.exit("--zip works with a single source, not 'all'")
    for job in jobs:
        job(con, args)


def _resolve_cik(con, ident: str) -> int:
    if ident.isdigit():
        return int(ident)
    row = next(iter(con.execute("SELECT cik FROM tickers WHERE ticker = ?", [ident.upper()]).fetchall()), None)
    if row is None:
        sys.exit(f"unknown ticker {ident}; run 'ingest tickers' first or pass a CIK")
    return row[0]


def cmd_facts(args, con=None) -> None:
    with _read(con) as con:
        cik = _resolve_cik(con, args.ident)
        rows = con.sql(
            f"SELECT period_kind, period_start, period_end, value, tag, form, filed, accn "
            f"FROM ({concept_sql(args.policy)}) WHERE cik = $cik "
            f"ORDER BY period_end DESC, period_kind LIMIT $limit",
            params={"as_of": args.as_of, "concept": args.concept, "cik": cik, "limit": args.limit},
        ).fetchall()
    if not rows:
        print("no facts")
    for kind, start, end, value, tag, form, filed, accn in rows:
        print(f"{kind:<10} {start} {end} {value:>20,.0f}  {form:<7} filed {filed}  {tag}  {accn}")


def cmd_query(args) -> None:
    """One SQL question to the live database, answered as CSV (src/reader.py)."""
    if args.tables == bool(args.sql):
        sys.exit("give one SQL statement, or --tables")
    if args.sql and "filing_sections" in args.sql.lower():
        sys.exit("filing_sections is held back: 10-K text filed from 2021 to 2025 is kept unread for the "
                 "filing-language test. Risk Factors changes are in the company's note.")
    sql = args.sql or ("SELECT table_name || ': ' || string_agg(column_name || ' ' || data_type, ', ' ORDER BY column_index) "
                       "FROM duckdb_columns() WHERE NOT internal GROUP BY table_name ORDER BY table_name")
    with _read() as con:
        try:
            cur = con.execute(sql)
            names, rows = [c[0] for c in cur.description or []], cur.fetchmany(args.limit + 1)
        except duckdb.InterruptException:
            raise
        except duckdb.Error as e:
            sys.exit(f"query refused: {e}")
    if args.tables:
        print("\n".join(r[0] for r in rows))
        return
    out = io.StringIO()
    csv.writer(out, lineterminator="\n").writerows([names, *rows[:args.limit]])
    print(out.getvalue() + (f"... more rows; showing {args.limit} (--limit)\n" if len(rows) > args.limit else ""), end="")


def cmd_stats(args, con=None) -> None:
    with _read(con) as con:
        found = [(label, con.execute(sql).fetchall()[0][0]) for label, sql in STATS]
    for label, value in found:
        print(f"{label:<28} {value}")
    if config.DB_PATH.exists():
        print(f"{'db size':<28} {config.DB_PATH.stat().st_size / 1e9:.2f} GB")


STATS = [
    ("facts", "SELECT count(*) FROM xbrl_facts"),
    ("companies with facts", "SELECT count(DISTINCT cik) FROM xbrl_facts"),
    ("filings", "SELECT count(*) FROM loaded_filings"),
    ("latest filed", "SELECT max(filed) FROM xbrl_facts"),
    ("tickers", "SELECT count(*) FROM tickers"),
    ("company profiles", "SELECT count(*) FROM companies"),
    ("financials (SIC 6000-6799)", "SELECT count(*) FROM companies WHERE is_financial"),
    ("price rows", "SELECT count(*) FROM prices"),
    ("companies priced", "SELECT count(*) FROM price_status WHERE status = 'ok'"),
    ("tickers with no price data", "SELECT count(*) FROM price_status WHERE status = 'no_data'"),
    ("latest price", "SELECT max(price_date) FROM prices"),
    ("splits", "SELECT count(*) FROM splits"),
    ("form 4 rows", "SELECT count(*) FROM form4_transactions"),
    ("form 4 filings (data set / xml)", """SELECT count(*) FILTER (WHERE source LIKE 'dataset:%') || ' / '
                                           || count(*) FILTER (WHERE source = 'xml') FROM form4_filings
                                           WHERE status = 'done'"""),
    ("form 4 filings pending or failed", """SELECT (SELECT count(DISTINCT accn) FROM form4_index
                                                    WHERE filer_cik IN (SELECT cik FROM price_status))
                                            - (SELECT count(*) FROM form4_filings f WHERE f.status IN ('done', 'skipped')
                                               AND f.accn IN (SELECT accn FROM form4_index))"""),
    ("latest form 4 filed", "SELECT max(filed) FROM form4_transactions"),
    # Survivorship gap: filers with a 10-K since 2012 but no current ticker are
    # mostly delisted, and free price sources drop their history.
    ("10-K filers with no ticker", """SELECT count(DISTINCT cik) FROM xbrl_facts
                                      WHERE form = '10-K' AND filed >= DATE '2012-01-01'
                                        AND cik NOT IN (SELECT cik FROM tickers)"""),
    # Group count, not row count, sets memory: ~1M filings is cheap, 100M fact tuples is not.
    ("filings missing from ledger", """SELECT count(*) FROM (SELECT DISTINCT cik, accn FROM xbrl_facts) f
                                       ANTI JOIN loaded_filings l USING (cik, accn)"""),
]


def _num(v, fmt: str) -> str:
    return "-" if v is None else format(v, fmt)


def _usd(v) -> str:
    if v is None:
        return "-"
    return f"{v / 1e9:,.1f}B" if abs(v) >= 1e9 else f"{v / 1e6:,.1f}M" if abs(v) >= 1e6 else f"{v / 1e3:,.0f}k"


def cmd_screen(args, con=None) -> None:
    filters = Filters(min_drawdown=args.min_drawdown, max_ev_ebit=args.max_ev_ebit,
                      max_net_debt_to_mcap=args.max_net_debt, insider_window_days=args.insider_days)
    t0 = time.perf_counter()
    with _read(con) as con:
        table = screen(con, args.as_of, filters, args.policy).to_arrow_table()
    seconds = time.perf_counter() - t0
    path = write_parquet(table, args.as_of, filters, Path(args.out), args.policy)
    rows = table.to_pylist()
    by = {k: [r for r in rows if r["status"] == k] for k in ("shortlist", "quarantine", "fail")}

    print(f"Screen as of {args.as_of} ({args.policy}): {len(rows):,} companies, "
          f"{len(by['shortlist'])} shortlisted, {len(by['quarantine'])} quarantined, "
          f"{len(by['fail']):,} failed, in {seconds:.1f}s")
    dd = f"drawdown > {filters.min_drawdown:.0%}" if filters.min_drawdown is not None else "no drawdown rule"
    print(f"Filters: {dd}, FCF > 0, EV/EBIT < {filters.max_ev_ebit:g}, "
          f"net debt <= {filters.max_net_debt_to_mcap:.0%} of mcap, insider buying in {filters.insider_window_days} days\n")
    head = f"{'#':>3} {'ticker':<7} {'name':<26} {'EV/EBIT':>7} {'drawdn':>6} {'FCF yld':>7} {'netcash':>7} {'mcap':>7} {'buyers':>6} {'bought':>7}  flags"
    print("SHORTLIST\n" + head)
    for r in by["shortlist"]:
        print(f"{r['rank']:>3} {r['ticker']:<7} {(r['name'] or '')[:26]:<26} {_num(r['ev_ebit'], '7.1f')} "
              f"{_num(r['drawdown_52w'], '6.0%')} {_num(r['fcf_yield'], '7.0%')} {_num(r['net_cash_to_mcap'], '7.0%')} "
              f"{_usd(r['mcap']):>7} {r['n_insiders']:>6} {_usd(r['insider_buy_90d_usd']):>7}  {','.join(r['flags'])}")
        if args.trace:
            for src in r["sources"]:
                print(f"      {src['item']:<14} {src['period_end']}  {src['tag']}  {' '.join(src['accns'])}")
            print(f"      {'form 4':<14} {' '.join(r['form4_accns'])}")
    q = by["quarantine"]
    print(f"\nQUARANTINE (not ranked: data missing or suspect; {len(q)} names, showing {min(len(q), args.limit)})")
    print(f"    {'ticker':<7} {'name':<26} {'EV/EBIT':>7} {'drawdn':>6} {'bought':>7}  issues")
    for r in q[:args.limit]:
        print(f"    {r['ticker']:<7} {(r['name'] or '')[:26]:<26} {_num(r['ev_ebit'], '7.1f')} "
              f"{_num(r['drawdown_52w'], '6.0%')} {_usd(r['insider_buy_90d_usd']):>7}  {','.join(r['issues'] + r['flags'])}")
        for c in r["issue_checks"] or []:          # M11 Phase 1: why, from stored facts
            print(f"      {c['issue']}: {c['reason']}  {c['detail']}")
            for x in c["candidates"] or []:
                print(f"        {x['kind']:<9} {x['tag']}  {_usd(x['value'])}  {x['accn']}  {x['period_end']}")
    print(f"\nwrote {path}")


def cmd_backtest(args, con=None) -> None:
    con = _db(con)
    t0 = time.perf_counter()

    def progress(policy: str, d: date, computed: bool) -> None:
        if computed:
            print(f"  {policy} {d}: snapshot ({time.perf_counter() - t0:,.0f}s)", flush=True)

    snap = Path(args.factors) if args.factors else factors.latest(config.DATA_DIR / "factors")
    snap = factors.load(snap) if snap else None
    print(f"factor snapshot: {snap.path if snap else 'none (run fetch-factors for the attribution section)'}")
    md, _ = backtest.run(con, args.start, args.end, Path(args.cache), args.cost_bps,
                         leak_check=not args.no_leak_check, progress=progress, factors=snap, sic=args.sic,
                         lineage=args.lineage)
    path, note = backtest.write_report(md, date.today(), Path(args.reports), config.VAULT_DIR)
    print(md)
    print(f"wrote {path}" + (f" and {note}" if note else " (EOQ_VAULT_DIR not set: no vault note)"))
    print(f"total {time.perf_counter() - t0:,.0f}s")


def _m13_copy(args) -> tuple[Path, str]:
    """The copy to read and its sha256, after refusing the live file by path or by inode (a hard
    link, Codex C7), before anything reads it."""
    import hashlib
    import os
    if not Path(args.live).is_file():
        sys.exit(f"--live {args.live} does not exist: name the live database file")
    db = Path(args.db).resolve()
    for live in {Path(args.live), Path(config.DB_PATH)}:
        if live.exists() and (db == live.resolve() or os.path.samefile(db, live)):
            sys.exit(f"{args.db} is the live database ({live}); m13 reads only the pre-registered copy")
    h = hashlib.sha256()
    with open(db, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 24), b""):
            h.update(chunk)
    return db, h.hexdigest()


def _commit() -> str:
    import subprocess
    return subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()


def cmd_m13(args) -> None:
    """M13 item 1 on the pre-registered read-only copy (never the live file, never written): the
    baseline (all variants, both policies), then steps 4 and 5. Writes reports/m13-<date>-baseline.md,
    reports/m13-<date>.md and .json; the snapshot cache sits beside the copy unless --cache is given."""
    from src import m13
    db, digest = _m13_copy(args)
    con = m13.open_read_only(str(db))
    out = m13.run_all(con, args.start, args.end, Path(args.cache or db.parent / "m13-cache"), args.cost_bps)
    meta = {"run_date": date.today().isoformat(), "db": db.name, "db_sha256": digest, "commit": _commit()}
    rep = Path(args.reports)
    rep.mkdir(parents=True, exist_ok=True)
    (rep / f"m13-{meta['run_date']}-baseline.md").write_text(out["baseline"]["md"])
    report = rep / f"m13-{meta['run_date']}.md"
    report.write_text(m13.render(out["m13"], meta))
    (rep / f"m13-{meta['run_date']}.json").write_text(m13.to_json({"meta": meta, "result": out["m13"]}))
    print(f"wrote {report}")


def cmd_m13_survivorship(args) -> None:
    """M13 item 9 (plan reports/m13-survivorship-plan-2026-12-08.md) on a read-only copy, never the
    live file: <out>/survivorship.json and .md, with the copy's sha256 and the commit."""
    import json

    from src import m13, survivorship
    db, digest = _m13_copy(args)
    con = m13.open_read_only(str(db))
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    t0 = time.perf_counter()
    res = survivorship.run(con, args.start, args.end, Path(args.cache or db.parent / "m13-cache"), args.cost_bps)
    meta = {"run_date": date.today().isoformat(), "db": db.name, "db_sha256": digest, "commit": _commit(),
            "argv": sys.argv[1:], "seconds": round(time.perf_counter() - t0)}
    (out / "survivorship.json").write_text(json.dumps({"meta": meta, "result": res}, indent=1, default=str))
    (out / "survivorship.md").write_text(survivorship.render(res, meta))
    print(f"wrote {out / 'survivorship.md'} in {meta['seconds']:,}s")


def cmd_m13_replay(args) -> None:
    """M13 item 3 replay (reports/m13-3-replay-note-2026-12-03.md) on a read-only copy, never the
    live file: <out>/replay.json, with the copy's sha256, the commit and the invocation."""
    import json

    from src import m13, m13_replay
    db, digest = _m13_copy(args)
    con = m13.open_read_only(str(db))
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    t0 = time.perf_counter()
    res = m13_replay.replay(con, args.start, args.end, Path(args.cache or out / "cache"), args.strict_start)
    meta = {"run_date": date.today().isoformat(), "db": str(db), "db_sha256": digest, "commit": _commit(),
            "argv": sys.argv[1:], "seconds": round(time.perf_counter() - t0)}
    tmp = out / ".tmp-replay.json"
    tmp.write_text(json.dumps(m13_replay.to_jsonable({"meta": meta, "result": res}), indent=1, default=str))
    tmp.replace(out / "replay.json")
    print(f"wrote {out / 'replay.json'} in {meta['seconds']:,}s")


def cmd_m13_forward(args) -> None:
    """Step 6 for one month-end, by hand, from a read-only copy of that date: reports/forward/<date>.json
    and its <date>-benchmark.json, each written once."""
    from src import m13
    problem = m13.forward_date_problem(args.as_of, m13.today())
    if problem:
        sys.exit(f"not recorded: {problem}")
    # An existing record is refused before anything is written (Codex C1, #140): a benchmark from
    # this copy must never sit beside a record from another one. A benchmark without its record
    # (a run stopped between the two) is still finished below.
    done = Path(args.reports) / "forward" / f"{args.as_of}.json"
    if done.exists():
        sys.exit(f"not recorded: {done} already exists; a month-end is recorded once")
    db, digest = _m13_copy(args)
    con = m13.open_read_only(str(db))
    problem = _forward_prices_problem(con, args.as_of)
    if problem:
        sys.exit(f"not recorded: {problem}")
    rec = m13.forward(con, args.as_of, [s for s in (args.helped or "").split(",") if s],
                      commit=_commit(), db_sha256=digest)

    def on_the_day() -> None:
        """Checked again as each file is about to appear: a run that crossed midnight records nothing more."""
        problem = m13.forward_date_problem(args.as_of, m13.today())
        if problem:
            sys.exit(f"not recorded: {problem}")

    # The benchmark first: a run stopped between the two leaves no record, so the next start from the
    # same copy, still on the day, finishes it, keeping the identical benchmark (m13.write_benchmark).
    bench = m13.forward_benchmark(con, rec)
    print(f"wrote {m13.write_benchmark(bench, Path(args.reports), before_publish=on_the_day)}")
    print(f"wrote {m13.write_forward(rec, Path(args.reports), before_publish=on_the_day)}")


def _calibration_attempt(reports: Path, rerun: str | None, today: date) -> Path:
    """The report file this attempt may write, or a refusal. The reports on disk are the count."""
    earlier = sorted(reports.glob("m14-calibration-*.md"))
    if len(earlier) > 1:
        sys.exit(f"not run: {earlier[-1]} was the one corrected rerun; the plan ends Stage 0 here")
    if earlier and not rerun:
        sys.exit(f"not run: {earlier[0]} exists. The plan allows one corrected rerun, for a reviewed coding defect: "
                 "name its test and review with --rerun")
    if rerun and not earlier:
        sys.exit("not run: --rerun given, but there is no earlier calibration report")
    return reports / f"m14-calibration-{today.isoformat()}{'-rerun' if rerun else ''}.md"


def cmd_lab_calibrate(args) -> None:
    """M14 Stage 0 (reports/m14-signal-lab-plan-2026-12-27.md): the lab's two predictors against the pinned
    reference file, on a read-only copy, never the live file: <reports>/m14-calibration-<date>.md.

    The plan allows one run and, for a coding defect shown by a new failing test and reviewed, one
    corrected rerun. An attempt is spent when its report file is created, just before the comparison, so a
    second start or a run that breaks off cannot get another one (Codex C5). Keep the files.

    The run lock is held from the count to the report (Codex C4): no scheduled run starts meanwhile. The
    copy is hashed before, because the daily waits for the lock only READ_WAIT seconds."""
    import tempfile

    from src import lab, m13
    reports = Path(args.reports)
    db, digest = _m13_copy(args)
    meta = {"run_date": date.today().isoformat(), "db": db.name, "db_sha256": digest, "commit": _commit(),
            "reference": Path(args.reference).name, "rerun": args.rerun}
    try:
        with ops.run_lock(Path(args.live).parent / ".run.lock"):
            out = _calibration_attempt(reports, args.rerun, date.today())
            try:
                ref = lab.read_reference(args.reference)
            except (lab.LabError, OSError) as e:
                sys.exit(f"not run: {e}")
            # Spill files go to a folder of their own, never beside the sealed copy.
            with tempfile.TemporaryDirectory() as tmp, contextlib.closing(m13.open_read_only(str(db))) as con:
                con.execute("SET temp_directory = ?", [tmp])
                con.execute("SET max_temp_directory_size = ?", [config.DB_TEMP_MAX])
                reports.mkdir(parents=True, exist_ok=True)
                try:
                    f = open(out, "x")
                except FileExistsError:
                    sys.exit(f"not run: another start has just taken {out}")
                with f:
                    f.write(f"# M14 Stage 0 calibration, {meta['run_date']}: NOT FINISHED\n\nStarted, and broken off "
                            f"before a result. It counts as an attempt.\n\nCopy `{db.name}`, sha256 `{digest}`. "
                            f"Code `{meta['commit']}`.\n")
                result = lab.calibrate(con, ref)
            out.write_text(lab.render(result, meta))
    except ops.RunLocked as e:
        sys.exit(f"not run: {e}; try again when it is done")
    print(f"wrote {out}: {'PASS' if result['pass'] else 'FAIL'}")


def cmd_fetch_factors(args, con=None) -> None:
    """Factor returns for the backtest's attribution section (M12-A5). Touches no database."""
    root, today = Path(args.dir), date.today()
    kept = (root / today.isoformat() / "manifest.json").exists()
    snap = factors.load(factors.fetch(factors.FactorClient(), root, today))
    print(f"factors: snapshot {snap.path}" + (" (kept: already fetched today)" if kept else ""))
    for name, f in snap.files.items():
        print(f"  {name}: {f['months']:,} months, {f['first_month']} to {f['newest_month']}, sha256 {f['sha256'][:12]}")


def cmd_fetch_text(args, con=None) -> None:
    vault = Path(args.vault) if args.vault else config.VAULT_DIR
    con = _db(con)
    rows = screen(con, args.as_of).to_arrow_table().to_pylist()
    ciks = args.cik or vault_ciks(con, vault, args.as_of, rows=rows)
    # M11 2b: quarantined no_cover_count names only (C6). One run cache for their filings, so an
    # instance M10 already read is not fetched again (C5).
    targets = [t for t in cover_shares.targets(rows) if not args.cik or t[0] in args.cik]   # --cik: only those (C5)
    # M11 2c: quarantined missing or stale debt (none_found, tag_candidates), on the same run cache.
    dz_targets = [t for t in debt_zero.targets(con, rows, args.as_of) if not args.cik or t[0] in args.cik]
    cache = RunCache(_client(), {f"https://www.sec.gov/Archives/edgar/data/{c}/{a.replace('-', '')}/"
                                 for c, a, *_ in targets + dz_targets})
    t0 = time.perf_counter()
    got = fetch_sections(con, _client(), ciks, args.as_of)
    print(f"10-K risk factors for {len(ciks)} companies as of {args.as_of}: "
          f"{got['ok']} found, {got['not_found']} not found, in {time.perf_counter() - t0:.0f}s")
    t0 = time.perf_counter()
    rp = fetch_related_party(con, cache, ciks, args.as_of)
    print(f"10-K related-party notes: {rp['ok']} found, {rp['not_found']} not tagged, {rp['ambiguous']} ambiguous, "
          f"{rp['error']} could not be read (retried next run), in {time.perf_counter() - t0:.0f}s")
    t0 = time.perf_counter()
    cv = cover_shares.fetch_cover(con, cache, targets)
    print(f"M11 cover shares per class for {len(targets)} quarantined filings: {cv['ok']} with class counts, "
          f"{cv['not_found']} with none, {cv['error']} could not be read (retried next run), "
          f"in {time.perf_counter() - t0:.0f}s")
    t0 = time.perf_counter()
    dzr = debt_zero.fetch_debt_zero(con, cache, dz_targets)
    print(f"M11 debt confirmed zero for {len(dz_targets)} quarantined filings: {dzr['ok']} proved, "
          f"{dzr['not_found']} not proved, {dzr['error']} could not be read (retried next run), "
          f"in {time.perf_counter() - t0:.0f}s")


def cmd_sync_vault(args, con=None) -> None:
    vault = Path(args.vault) if args.vault else config.VAULT_DIR
    if vault is None:
        sys.exit("set EOQ_VAULT_DIR in .env or pass --vault")
    con = _db(con)
    t0 = time.perf_counter()
    s = sync_vault(con, vault, args.as_of)
    folders = sorted(set(s.written) | set(s.unchanged))
    print(f"vault {vault} as of {args.as_of}: {sum(s.written.values()):,} files written, "
          f"{sum(s.unchanged.values()):,} unchanged in {time.perf_counter() - t0:.1f}s")
    for f in folders:
        print(f"  {f:<12} {s.written[f]:>5} written {s.unchanged[f]:>6} unchanged")


def cmd_journal(args, con=None) -> None:
    vault = Path(args.vault) if args.vault else config.VAULT_DIR
    if vault is None:
        sys.exit("set EOQ_VAULT_DIR in .env or pass --vault")
    con = _db(con)
    try:
        path = write_journal(con, vault, args.ticker, args.as_of, args.review_days)
    except LookupError as e:
        sys.exit(str(e))
    except FileExistsError as e:
        sys.exit(f"{e} already exists; a journal note is never overwritten (pass another --as-of)")
    print(f"wrote {path}; review due {args.as_of + timedelta(days=args.review_days)}")


# Weekly (Saturday) is the full refresh: tickers, companies, facts, prices, Form 4, the screen
# Parquet and 10-K text. Daily (weekdays) imports Form 4 and the day's closes, then syncs the
# vault, which recomputes the screen on them and the stored fundamentals. A failed step leaves
# the rest not run, and --strict fails an import if any filing or company failed, so the daily
# publishes only after both imports are complete.
RUN_STEPS = {"weekly": [["ingest", "all"], ["screen"], ["fetch-text"], ["sync-vault"]],
             "daily": [["ingest", "form4", "--strict"], ["ingest", "prices", "--strict"], ["ingest", "facts-daily"],
                       ["sync-vault"]]}


# M13 step 6 on a schedule: `run forward` (every day at 22:30, after the daily) records a forward
# month-end from a copy of that day. Records go where `m13-forward` writes them by hand.
FORWARD_REPORTS = "reports"
# How long `run forward` (22:30) waits for a run that holds the lock, such as a daily still running:
# a month-end not recorded on the day is lost, and the wait still leaves the copy and record to 23:30.
FORWARD_LOCK_WAIT = 60 * 60
# How long the weekly and daily wait for the lock: longer than any read of the database (reader.LIMIT), so a
# question asked at 20:59 delays the daily and never costs its night.
READ_WAIT = 120


def _forward_not_ready(con, today: date) -> str | None:
    """Why the database cannot record `today`'s month-end, or None. The month-end's market session
    (calendar.last_session: a weekend or holiday month-end reads the session before, Codex C1) needs
    its daily run, the last one since then, finished ok, and closes dated that session (C3): an ok
    daily is no proof of the closes, and a later-dated close is no proof of that session's. Nor is one
    close proof of the rest: more than ops.PRICE_GAP of the companies the price refresh covers without
    that session's close, or coverage that cannot be measured, is not ready (2026-12-17: 2,412 of 4,177
    missing; each would be stale_price and out of the screen in a record written once)."""
    from src.db.calendar import last_session
    session = last_session(today)
    st = con.execute("SELECT status FROM run_log WHERE job = 'daily' AND CAST(started AS DATE) BETWEEN ? AND ? "
                     "ORDER BY started DESC LIMIT 1", [session, today]).fetchall()
    if not st or st[0][0] != "ok":
        return (f"the daily run for the {session} session {'is ' + st[0][0] if st else 'has not run'}; "
                "the record needs that session's closes")
    return _forward_prices_problem(con, today)


def _forward_prices_problem(con, today: date) -> str | None:
    """Why the database lacks `today`'s session closes, or None: the price half of _forward_not_ready,
    also run by `m13-forward` on the copy it is given, so a copy the schedule refuses is never
    published by hand (Codex C1, #138). The daily log check stays with the schedule."""
    from src.db.calendar import last_session
    session = last_session(today)
    if not con.execute("SELECT count(*) FROM prices WHERE price_date = ?", [session]).fetchone()[0]:
        newest = con.execute("SELECT max(price_date) FROM prices").fetchone()[0]
        return f"no close dated the {session} session (newest close {newest})"
    cover = ops.price_coverage(con, today)
    if cover is None:
        return f"price coverage for the {session} session cannot be checked: no company the price refresh covers"
    if ops.thin(cover):
        return f"price coverage: {ops._coverage_text(cover)} (more than {ops.PRICE_GAP:.0%})"
    return None


def _forward_copy(today: date) -> Path:
    """Today's read-only copy of the live file, taken under the run lock so no run is mid-write.
    It is copied to a .part file, checked, and only then renamed into place: a copy at the final
    path is always complete, so a record that failed after it can be finished from it the same day
    (Codex C2). The live file is opened read-only with the project's caps (C4) and held open until
    the copy is taken."""
    import os
    import duckdb
    copy = config.DATA_DIR / "m13-forward" / f"edgar-{today}.duckdb"
    part = copy.with_name(f".{copy.name}.part")
    caps = {"memory_limit": config.DB_MEMORY_LIMIT, "threads": config.DB_THREADS}
    try:
        with ops.run_lock(config.DATA_DIR / ".run.lock", wait=FORWARD_LOCK_WAIT):
            if copy.exists():                                     # taken earlier today: check it again
                with duckdb.connect(str(copy), read_only=True, config=caps) as con:
                    problem = _forward_not_ready(con, today)
                if problem:
                    sys.exit(f"not recorded: the copy taken earlier today is not ready: {problem}")
                return copy
            part.unlink(missing_ok=True)                          # a copy cut short earlier
            wal = Path(str(config.DB_PATH) + ".wal")
            if wal.exists():
                sys.exit(f"not recorded: {wal} exists; the file alone is not the database")
            try:
                # Held across the check and the copy: the run lock binds only scheduled commands, and
                # DuckDB's file lock keeps every other writer out while this read-only connection is
                # open (Codex follow-up), so the copy is the state that was checked.
                with duckdb.connect(str(config.DB_PATH), read_only=True, config=caps) as con:   # never writes live
                    problem = _forward_not_ready(con, today)
                    if problem:
                        sys.exit(f"not recorded: {problem}")
                    if wal.exists():                      # written before the connection took its lock
                        sys.exit(f"not recorded: {wal} exists; the file alone is not the database")
                    copy.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copyfile(config.DB_PATH, part)
                    with open(part, "rb+") as f:
                        os.fsync(f.fileno())
                with duckdb.connect(str(part), read_only=True, config=caps) as con:
                    problem = _forward_not_ready(con, today)
                if problem:
                    raise RuntimeError(f"the copy differs from the live file: {problem}")
                os.chmod(part, 0o444)
                os.replace(part, copy)
            finally:
                part.unlink(missing_ok=True)
    except ops.RunLocked as e:
        sys.exit(f"not started: {e}")
    return copy


def _run_forward() -> None:
    """On a forward month-end (m13.forward_date_problem: from 2026-12-31, on the day) whose session
    is ready (_forward_not_ready): record from today's copy exactly as `m13-forward` does. Any other
    day does nothing. The record is written once: an existing one is kept as it is."""
    import argparse
    from src import m13
    today = m13.today()
    problem = m13.forward_date_problem(today, today)
    if problem:
        print(f"no forward record today: {problem}")
        return
    done = Path(FORWARD_REPORTS) / "forward" / f"{today}.json"
    if done.exists():
        sys.exit(f"not recorded: {done} already exists; a month-end is recorded once")
    copy = _forward_copy(today)
    try:
        cmd_m13_forward(argparse.Namespace(db=str(copy), live=str(config.DB_PATH), as_of=today, helped="",
                                           reports=FORWARD_REPORTS))
    except FileExistsError:                                    # another start wrote it meanwhile
        sys.exit(f"not recorded: {done} already exists; a month-end is recorded once")


def cmd_run(args) -> None:
    """A scheduled run: lock, backup (weekly), the job's steps on one connection, health report."""
    if args.job == "forward":
        return _run_forward()
    today = date.today()
    ops.raise_open_files()
    try:
        with ops.run_lock(config.DATA_DIR / ".run.lock", wait=READ_WAIT):
            b = None
            if args.job == "weekly":
                b = ops.backup(config.DB_PATH, Path(args.backup_dir) if args.backup_dir else config.BACKUP_DIR, today)
                print(f"backup {b['status']}: {b['message']}", flush=True)
            parser = build_parser()
            argvs = RUN_STEPS[args.job]
            if args.job == "daily" and config.VAULT_DIR is None:
                # Nothing to publish: the daily as it was before it published, the Form 4 import
                # alone (no price fetch, no --strict), which warns on failed filings and retries
                # them next run.
                argvs = [[x for x in a if x != "--strict"] for a in argvs
                         if a != ["sync-vault"] and a[:2] not in (["ingest", "prices"], ["ingest", "facts-daily"])]
            # Closed before the lock is released: its last writes sit in a .wal until then, and a waiting
            # `run forward` refuses a file with one (Codex C1, #143).
            with contextlib.closing(connect(str(config.DB_PATH))) as con:
                steps = [(" ".join(a), functools.partial(_step, parser, a, con)) for a in argvs]
                r = ops.run_steps(con, args.job, steps, today, backup=b,
                                  throttled=lambda: _client().throttled if _client.cache_info().currsize else 0,
                                  dropped=lambda: _client().dropped if _client.cache_info().currsize else 0)
    except ops.RunLocked as e:
        sys.exit(f"not started: {e}")
    report = ops.render_health(r)
    print(report)
    if config.VAULT_DIR:
        upsert_note(config.VAULT_DIR / "Reports" / "Health.md",
                    {"type": "health", "job": r["job"], "status": r["status"], "started": r["started"],
                     "warnings": len(r["warnings"])}, report)
    if r["status"] != "ok":
        sys.exit(1)


def _step(parser: argparse.ArgumentParser, argv: list[str], con) -> None:
    print(f"== {' '.join(argv)}", flush=True)
    args = parser.parse_args(argv)
    args.func(args, con)


def cmd_backup(args) -> None:
    dest = Path(args.dest) if args.dest else config.BACKUP_DIR
    try:
        with ops.run_lock(config.DATA_DIR / ".run.lock"):
            b = ops.backup(config.DB_PATH, dest, date.today())
    except ops.RunLocked as e:
        sys.exit(f"not started: {e}")
    print(f"backup {b['status']}: {b['message']} ({b['seconds']} s)"
          + (f"; removed {', '.join(b['removed'])}" if b["removed"] else "")
          + (f"; clean-up: {b['warning']}" if b["warning"] else ""))
    if b["status"] == "failed":
        sys.exit(1)


def cmd_schedule(args) -> None:
    repo = Path(__file__).resolve().parent.parent
    uv = shutil.which("uv")
    if uv is None:
        sys.exit("uv not found on PATH")
    (repo / "data" / "logs").mkdir(parents=True, exist_ok=True)
    for p in ops.write_schedule(Path(args.out), repo, uv):
        print(f"wrote {p}")
    print("\nNothing is installed yet. To install (runs as you, while you are logged in):\n"
          f"  cp {args.out}/com.edgar-obsidian-quant.*.plist ~/Library/LaunchAgents/\n"
          "  launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/com.edgar-obsidian-quant.weekly.plist\n"
          "  launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/com.edgar-obsidian-quant.daily.plist\n"
          "  launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/com.edgar-obsidian-quant.forward.plist\n"
          "To remove: launchctl bootout gui/$(id -u)/com.edgar-obsidian-quant.weekly (and .daily, .forward).")


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="edgar-obsidian-quant")
    sub = ap.add_subparsers(dest="cmd", required=True)

    ing = sub.add_parser("ingest", help="download and load SEC data")
    ing.add_argument("what", choices=["tickers", "companies", "facts", "facts-daily", "prices", "form4", "short-interest", "macro", "13f", "13dg", "144", "nt8k-index", "exit-index", "listing-index", "fsn", "securities", "all"])
    ing.add_argument("--zip", help="use an already-downloaded zip instead of fetching")
    ing.add_argument("--cik", type=int, action="append", help="load only these CIKs (repeatable)")
    ing.add_argument("--keep-raw", action="store_true", help="keep downloaded zips after loading")
    ing.add_argument("--ticker", action="append", help="prices: only these tickers (repeatable)")
    ing.add_argument("--include-otc", action="store_true", help="prices: also OTC-traded companies")
    ing.add_argument("--since", help="form4: first quarter to load, e.g. 2024q4 (default: 2 years back); "
                                     "13dg: first quarter to index (default 2001q1); 144: (default 2023q2); nt8k-index, exit-index, listing-index: (default 2011q1; listing-index needs 1993q1)")
    ing.add_argument("--until", help="13dg, 144, nt8k-index, exit-index, listing-index: last quarter to index (default: the current one)")
    ing.add_argument("--limit", type=int, help="13dg, 144: fetch at most this many filings; fsn: load at most this many zips")
    ing.add_argument("--xml-limit", type=int, help="form4: fetch at most this many filings as XML")
    ing.add_argument("--strict", action="store_true",
                     help="form4, prices: exit 1 if any filing or company failed (retried next run); "
                          "prices also asks again, until 23:00 at the latest, for closes the provider left out")
    ing.set_defaults(func=cmd_ingest)

    f = sub.add_parser("facts", help="show point-in-time facts for one company")
    f.add_argument("ident", help="ticker or CIK")
    f.add_argument("concept", help="concept from concept_map, e.g. revenue, diluted_shares")
    f.add_argument("--as-of", type=date.fromisoformat, default=date.today())
    f.add_argument("--policy", choices=["as_last_known", "as_first_reported"], default="as_last_known")
    f.add_argument("--limit", type=int, default=12)
    f.set_defaults(func=cmd_facts)

    sc = sub.add_parser("screen", help="rank cheap, out-of-favour companies with insider buying")
    sc.add_argument("--as-of", type=date.fromisoformat, default=date.today())
    sc.add_argument("--policy", choices=["as_last_known", "as_first_reported"], default="as_last_known")
    d = Filters()
    sc.add_argument("--min-drawdown", type=float, default=d.min_drawdown, help="fraction below 52-week high (default: off)")
    sc.add_argument("--max-ev-ebit", type=float, default=d.max_ev_ebit)
    sc.add_argument("--max-net-debt", type=float, default=d.max_net_debt_to_mcap, help="net debt / market cap")
    sc.add_argument("--insider-days", type=int, default=d.insider_window_days)
    sc.add_argument("--out", default=str(config.DATA_DIR / "screens"), help="folder for the dated Parquet snapshot")
    sc.add_argument("--trace", action="store_true", help="print the filings behind each shortlisted number")
    sc.add_argument("--limit", type=int, default=30, help="quarantined names to print")
    sc.set_defaults(func=cmd_screen)

    b = sub.add_parser("backtest", help="monthly point-in-time backtest of the screen and its variants")
    b.add_argument("--start", type=date.fromisoformat, default=date(2012, 1, 31))
    b.add_argument("--end", type=date.fromisoformat, default=date.today())
    b.add_argument("--cost-bps", type=float, default=50, help="one-way trading cost")
    b.add_argument("--cache", default=str(config.DATA_DIR / "backtest"), help="snapshot cache folder")
    b.add_argument("--reports", default="reports")
    b.add_argument("--no-leak-check", action="store_true", help="skip the look-ahead control run")
    b.add_argument("--factors", help="factor snapshot folder (default: the newest under data/factors)")
    b.add_argument("--sic", choices=("today", "as_of", "as_filed"), default="today",
                   help="financial exclusion by today's SIC, or by the FSN SIC known each month: as_of dates "
                        "each reading by its zip, as_filed by its filing (M13 item 3)")
    b.add_argument("--lineage", action="store_true",
                   help="read predecessors' facts through reviewed issuer lineage edges (M13 item 3)")
    b.set_defaults(func=cmd_backtest)

    mm = sub.add_parser("m13", help="M13 item 1: baseline, power and signal ablation on a read-only copy (pre-registered)")
    mm.add_argument("--db", required=True, help="the read-only copy, named in the report by its sha256")
    mm.add_argument("--live", required=True, help="the live database file, refused by path and by inode")
    mm.add_argument("--start", type=date.fromisoformat, default=date(2012, 1, 31))
    mm.add_argument("--end", type=date.fromisoformat, default=date(2026, 10, 31))
    mm.add_argument("--cost-bps", type=float, default=50, help="one-way trading cost")
    mm.add_argument("--cache", help="snapshot cache folder (default: m13-cache beside the copy)")
    mm.add_argument("--reports", default="reports")
    mm.set_defaults(func=cmd_m13)

    ms = sub.add_parser("m13-survivorship", help="M13 item 9: the survivorship correction on a read-only copy")
    ms.add_argument("--db", required=True, help="the read-only copy, named in the output by its sha256")
    ms.add_argument("--live", required=True, help="the live database file, refused by path and by inode")
    ms.add_argument("--out", required=True, help="output folder for survivorship.json and .md")
    ms.add_argument("--start", type=date.fromisoformat, default=date(2012, 1, 31))
    ms.add_argument("--end", type=date.fromisoformat, default=date(2026, 10, 31))
    ms.add_argument("--cost-bps", type=float, default=50, help="one-way trading cost")
    ms.add_argument("--cache", help="snapshot cache folder (default: m13-cache beside the copy, step 5's)")
    ms.set_defaults(func=cmd_m13_survivorship)

    from src import m13_replay
    mr = sub.add_parser("m13-replay", help="M13 item 3: the SIC and lineage replay on a read-only copy (replay note)")
    mr.add_argument("--db", required=True, help="the read-only copy, named in the output by its sha256")
    mr.add_argument("--live", required=True, help="the live database file, refused by path and by inode")
    mr.add_argument("--out", required=True, help="output folder for replay.json")
    mr.add_argument("--start", type=date.fromisoformat, default=m13_replay.START)
    mr.add_argument("--end", type=date.fromisoformat, default=m13_replay.END)
    mr.add_argument("--strict-start", type=date.fromisoformat, default=m13_replay.STRICT_START,
                    help="first month-end of the common window (the strict as_of SIC modes are scored from it)")
    mr.add_argument("--cache", help="snapshot cache folder (default: <out>/cache)")
    mr.set_defaults(func=cmd_m13_replay)

    mf = sub.add_parser("m13-forward", help="M13 step 6: write reports/forward/<date>.json once, from a read-only copy")
    mf.add_argument("--db", required=True)
    mf.add_argument("--live", required=True)
    mf.add_argument("--as-of", type=date.fromisoformat, required=True)
    mf.add_argument("--helped", help="signals that helped in step 5, comma-separated (none: no candidate)")
    mf.add_argument("--reports", default="reports")
    mf.set_defaults(func=cmd_m13_forward)

    lb = sub.add_parser("lab", help="M14: the signal lab, a research tool outside the screen")
    lc = lb.add_subparsers(dest="lab", required=True).add_parser(
        "calibrate", help="Stage 0: two known predictors against the pinned reference file, on a read-only copy")
    lc.add_argument("--db", required=True, help="the read-only copy, named in the report by its sha256")
    lc.add_argument("--live", required=True, help="the live database file, refused by path and by inode")
    lc.add_argument("--reference", required=True, help="PredictorAltPorts_QuintilesEW.parquet, checked against its pin")
    lc.add_argument("--rerun", help="the one corrected rerun: the new failing test and its review")
    lc.add_argument("--reports", default="reports")
    lc.set_defaults(func=cmd_lab_calibrate)

    ff = sub.add_parser("fetch-factors", help="download French, q5 and AQR factor returns as a dated snapshot "
                                              "for the backtest's attribution (no database)")
    ff.add_argument("--dir", default=str(config.DATA_DIR / "factors"), help="snapshot root folder")
    ff.set_defaults(func=cmd_fetch_factors)

    ft = sub.add_parser("fetch-text", help="fetch Item 1A and the related-party note of the latest two 10-Ks "
                                           "of the vault's companies")
    ft.add_argument("--as-of", type=date.fromisoformat, default=date.today())
    ft.add_argument("--vault", help="vault folder (default: EOQ_VAULT_DIR); its companies are included")
    ft.add_argument("--cik", type=int, action="append", help="only these CIKs (repeatable)")
    ft.set_defaults(func=cmd_fetch_text)

    v = sub.add_parser("sync-vault", help="write the screen into the Obsidian vault")
    v.add_argument("--as-of", type=date.fromisoformat, default=date.today())
    v.add_argument("--vault", help="vault folder (default: EOQ_VAULT_DIR)")
    v.set_defaults(func=cmd_sync_vault)

    j = sub.add_parser("journal", help="start a decision journal note with today's screen metrics frozen in it")
    j.add_argument("ticker")
    j.add_argument("--as-of", type=date.fromisoformat, default=date.today(), help="decision date (default: today)")
    j.add_argument("--review-days", type=int, default=REVIEW_DAYS, help="days until the review")
    j.add_argument("--vault", help="vault folder (default: EOQ_VAULT_DIR)")
    j.set_defaults(func=cmd_journal)

    q = sub.add_parser("query", help="one read-only SQL question to the live database, answered as CSV")
    q.add_argument("sql", nargs="?", help="one SQL statement (DuckDB)")
    q.add_argument("--tables", action="store_true", help="list the tables and their columns")
    q.add_argument("--limit", type=int, default=200, help="most rows to print")
    q.set_defaults(func=cmd_query)

    st = sub.add_parser("stats", help="row counts and health checks")
    st.set_defaults(func=cmd_stats)

    r = sub.add_parser("run", help="scheduled job: weekly (backup, ingest all, screen, fetch-text, sync-vault), "
                                   "daily (Form 4) or forward (M13 step 6 on a forward month-end)")
    r.add_argument("job", choices=sorted([*RUN_STEPS, "forward"]))
    r.add_argument("--backup-dir", help="backup folder (default: EOQ_BACKUP_DIR)")
    r.set_defaults(func=cmd_run)

    bk = sub.add_parser("backup", help="copy the database to the backup folder; keep the last 4")
    bk.add_argument("--dest", help="backup folder (default: EOQ_BACKUP_DIR)")
    bk.set_defaults(func=cmd_backup)

    sch = sub.add_parser("schedule", help="write launchd files for run weekly / run daily (does not install)")
    sch.add_argument("--out", default=str(config.DATA_DIR / "launchd"))
    sch.set_defaults(func=cmd_schedule)
    return ap


def main(argv: list[str] | None = None) -> None:
    args = build_parser().parse_args(argv)
    args.func(args)


if __name__ == "__main__":
    main()
