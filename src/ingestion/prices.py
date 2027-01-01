"""Daily prices, splits and dividends from Yahoo Finance (via yfinance).

Yahoo's Close, Volume and Dividends are split-adjusted back in time to today's
share basis. We store raw values, as printed on the day:

    close_raw  = close_adj  x F(d)        F(d) = product of split ratios with ex_date > d
    volume_raw = volume_adj / F(d)
    div_raw    = div_adj    x F(d)

A refresh only needs the splits inside its own window, because every split after
day d and up to today lies between d and today.

yfinance is unofficial and can break or rate-limit; everything Yahoo-specific
stays in this module and reply_close.py.
"""
from __future__ import annotations

import ast
import functools
import gc
import logging
import re
import threading
import time
import warnings
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Callable

import duckdb
import numpy as np
import pandas as pd
import pyarrow as pa

SOURCE = "yahoo"
HEADER_SOURCE = "yahoo_header"      # rows added by reply_close, until Yahoo sends the bar
HISTORY_START = date(2010, 1, 1)    # 52-week highs for a 2011+ backtest
REFRESH_OVERLAP = timedelta(days=7)  # re-read the last week to catch late corrections
EXCHANGES = ("NYSE", "Nasdaq")
OUTAGE_BATCHES = 3                   # strict daily: this many whole batches failing in a row = outage
USABLE = "isfinite(close_raw) AND close_raw > 0"    # a stored close that can be a price (Codex C4, #143)


@dataclass
class PriceStats:
    companies: int = 0
    priced: int = 0
    no_data: int = 0
    errors: int = 0
    price_rows: int = 0
    splits: int = 0
    seconds: float = 0.0
    not_attempted: int = 0           # companies skipped after stop_after_failed_batches, or out of time
    set_aside: int = 0               # retry answers not stored: they lacked something (Retry)
    missing: list[str] = field(default_factory=list)


@dataclass
class Retry:
    """A second ask, the same night, for companies whose refresh came back without a session's close.
    It can only add to that refresh. An answer is stored only if it has the session's close and every
    stored day, dividend and split of its window: a sparse one would replace the window with less and
    move last_date, and so the next window, back (Codex C3, #143). One close that cannot be a price
    (zero, negative, infinite) sets the whole answer aside (C4). And it ends at a time of day, whatever
    the provider does: other work waits for the run lock (C2)."""
    session: date
    until: float                     # time.time() from which nothing is asked or slept for, or its reply taken
    before: dict[int, set]           # `stored` before the night's first refresh, which may have removed some


class OutOfTime(Exception):
    """A retry reached Retry.until before the provider answered."""


def stored(con: duckdb.DuckDBPyConnection) -> dict[int, set[tuple[str, date]]]:
    """By company, the days with a stored usable close, dividend or split ('close', 'dividend', 'split') that
    a refresh tonight could replace. Two overlaps back: a first refresh can move last_date back by one.
    A header's close (HEADER_SOURCE) was never a bar, so an answer without it is not incomplete."""
    out: dict[int, set[tuple[str, date]]] = {}
    for cik, kind, day in con.execute(f"""
            SELECT x.cik, x.kind, x.day FROM (
                SELECT cik, 'close' AS kind, price_date AS day FROM prices WHERE {USABLE} AND source <> $header
                UNION ALL SELECT cik, 'dividend', ex_date FROM dividends WHERE source = $source
                UNION ALL SELECT cik, 'split', ex_date FROM splits WHERE source = $source) x
            JOIN price_status ps USING (cik) WHERE x.day >= ps.last_date - $days::INTEGER
            """, {"source": SOURCE, "header": HEADER_SOURCE, "days": 2 * REFRESH_OVERLAP.days}).fetchall():
        out.setdefault(cik, set()).add((kind, day))
    return out


def universe(con: duckdb.DuckDBPyConnection, exchanges: tuple[str, ...] = EXCHANGES,
             tickers: list[str] | None = None) -> list[tuple[int, str, date | None]]:
    """(cik, primary ticker, last stored price date) for operating companies with facts.

    Primary ticker = the company's first-listed ticker (SEC order puts the main common
    class first, e.g. GOOGL before GOOG) that trades on one of `exchanges`. Financials
    and shells are skipped: the screens exclude them. A changed primary ticker
    returns last_date None so the full history is fetched again.
    """
    where = "t.ticker IN (SELECT unnest($tickers))" if tickers else \
        "t.exchange IN (SELECT unnest($exchanges)) AND NOT c.is_financial AND NOT c.is_shell"
    rows = con.execute(f"""
        SELECT t.cik, t.ticker, CASE WHEN ps.ticker = t.ticker THEN ps.last_date END
        FROM tickers t
        JOIN companies c ON c.cik = t.cik
        LEFT JOIN price_status ps ON ps.cik = t.cik
        WHERE {where} AND t.cik IN (SELECT cik FROM loaded_filings)
        QUALIFY row_number() OVER (
            PARTITION BY t.cik ORDER BY coalesce(list_position(c.tickers, t.ticker), 999), t.ticker) = 1
        ORDER BY 3 NULLS FIRST, 2
    """, {"tickers": [x.upper() for x in tickers]} if tickers else {"exchanges": list(exchanges)}).fetchall()
    return rows


def action(kind: str, day: date, amount: float) -> tuple:
    """A split (its ratio) or a dividend (dollars a share as paid, like dividends.amount_raw), so that a reported one can
    be compared with a stored one."""
    return kind, day, round(amount, 6)


def reported(df: pd.DataFrame) -> set[tuple]:
    """The splits and dividends in one ticker's frame."""
    raw, ratios = to_raw(df)
    return {action("split", d.date(), float(r)) for d, r in ratios.items()} \
        | {action("dividend", d.date(), float(v)) for d, v in raw["dividend_raw"].items() if v > 0}


def to_raw(df: pd.DataFrame) -> tuple[pd.DataFrame, pd.Series]:
    """Undo Yahoo's split adjustment for one ticker.

    `df` is indexed by date with Close, Volume, Dividends and Stock Splits columns. A row may have
    no Close: yfinance (keepna=False) keeps a row whose quote is null when it carries a dividend or
    a split, and adds one for an event outside the price range. Splits and dividends are read from
    every row; close_raw is NaN where the source has no close, and callers store prices only where
    it is set.
    Returns (frame with close_raw, volume_raw, dividend_raw; split ratios by ex_date).
    """
    ratios = df["Stock Splits"].fillna(0.0)
    ratios = ratios[ratios > 0]
    factor = pd.Series(1.0, index=df.index)
    for ex_date, ratio in ratios.items():
        factor = factor.where(df.index >= ex_date, factor * ratio)
    out = pd.DataFrame({
        "close_raw": df["Close"] * factor,
        "volume_raw": df["Volume"] / factor,
        "dividend_raw": df["Dividends"].fillna(0.0) * factor,
    }, index=df.index)
    return out, ratios


TICKER_RETRIES = 3          # a ticker yfinance failed is fetched again this many times, alone
# yfinance's own words for "this ticker has no prices": not an error, nothing to retry.
_NO_DATA = ("possibly delisted", "no price data found", "no data found")
_FAILED = re.compile(r"\[([^\]]*)\]:\s*(.+)$")
_REFUSED = re.compile(r"\[[^\]]*\](?=:)")      # the tickers alone, whatever follows, also an error of several lines


class TickerError(Exception):
    """One ticker's download failed (yfinance logged an exception for it and returned no frame)."""


class _Failures(logging.Handler):
    """Collects the per-ticker errors yfinance.download logs (`['A', 'B']: <error>`) instead of
    raising: without them a failed ticker looks the same as a ticker with no prices. `refused`: every
    ticker named there, also those yfinance only says have no prices, which are no error."""

    def __init__(self):
        super().__init__(logging.ERROR)
        self.errors: dict[str, str] = {}
        self.refused: set[str] = set()

    def emit(self, record):
        if named := _REFUSED.search(record.getMessage()):
            try:
                self.refused |= {str(t).upper() for t in ast.literal_eval(named.group())}
            except (ValueError, SyntaxError):
                pass
        m = _FAILED.search(record.getMessage())
        if not m or any(h in m.group(2).lower() for h in _NO_DATA):
            return
        try:
            syms = ast.literal_eval(f"[{m.group(1)}]")
        except (ValueError, SyntaxError):
            return
        for t in syms:
            self.errors[str(t).upper()] = m.group(2).strip()


def _download(tickers: list[str], start: date, headers: dict | None = None) -> dict[str, pd.DataFrame | TickerError]:
    """Frames by ticker; a ticker whose download raised inside yfinance maps to a TickerError.
    `headers`: also collects the header of each reply there (reply_close.session), but for a ticker yfinance refused."""
    import yfinance as yf

    from src.ingestion import reply_close

    failures, log = _Failures(), logging.getLogger("yfinance")
    log.addHandler(failures)
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")   # yfinance trips pandas 3 deprecation warnings
            df = yf.download(tickers, start=start.isoformat(), auto_adjust=False, actions=True,
                             group_by="ticker", progress=False, threads=True, multi_level_index=True,
                             timeout=30, session=None if headers is None else reply_close.session(headers))
    finally:
        log.removeHandler(failures)
    out: dict[str, pd.DataFrame | TickerError] = {
        t: TickerError(failures.errors[t]) for t in tickers if t.upper() in failures.errors}
    for t in tickers if headers is not None else ():
        if t.upper() in failures.refused:
            headers.pop(t, None)    # a reply yfinance could not use proves no close either (Codex C5 and C6, #157)
    if df is None or df.empty:
        return out
    present = set(df.columns.get_level_values(0))
    for t in tickers:
        if t in present and t not in out:
            sub = df[t]
            if sub["Close"].notna().any():
                out[t] = sub
    return out


def _download_until(tickers: list[str], start: date, until: float | None,
                    headers: dict | None = None) -> dict[str, pd.DataFrame | TickerError]:
    """_download, given up at `until`: yfinance bounds each request, not the batch. Not asked from then
    on (a backoff can oversleep: the Mac slept), and a reply or an error that is not in by then is not
    taken. The thread left behind only finishes its requests; it holds no database connection, and what
    it still collects does not reach `headers`. The splits and dividends that came in time do, also when the
    batch runs out of time or fails: they can only keep a close out (Codex C3, #157)."""
    if headers is None:
        return _ask_until(_download, tickers, start, until)
    seen = type(headers)()
    try:
        frames = _ask_until(functools.partial(_download, headers=seen), tickers, start, until)
    finally:
        headers.note(seen)
    headers.update(seen)
    return frames


def _ask_until(ask: Callable, tickers: list[str], start: date, until: float | None) -> dict[str, pd.DataFrame | TickerError]:
    if until is None:
        return ask(tickers, start)
    if time.time() >= until:
        raise OutOfTime(f"no time to ask for {len(tickers)} tickers")
    out: dict = {}

    def work():
        try:
            out["frames"] = ask(tickers, start)
        except Exception as e:
            out["error"] = e
    t = threading.Thread(target=work, daemon=True)
    t.start()
    while t.is_alive() and (left := until - time.time()) > 0:
        t.join(min(1, left))        # short: the wall clock can jump
    if time.time() >= until:
        raise OutOfTime(f"no answer for {len(tickers)} tickers in time")
    if "error" in out:
        raise out["error"]
    return out["frames"]


def _download_with_retry(tickers: list[str], start: date, retries: int = 4,
                         until: float | None = None, headers: dict | None = None) -> dict[str, pd.DataFrame | TickerError]:
    """`headers`: see _download. `until`: Retry.until. OutOfTime if the first answer is not in by then; after it, the healthy
    frames are returned and a ticker still outstanding keeps the provider's own error."""
    late = lambda pause: until is not None and time.time() + pause >= until
    for attempt in range(retries):
        try:
            frames = _download_until(tickers, start, until, headers)
            break
        except OutOfTime:
            raise
        except Exception as e:
            if attempt == retries - 1:
                raise
            if late(30 * 2 ** attempt):
                raise OutOfTime(f"no time to ask again after {e!r}") from e
            time.sleep(30 * 2 ** attempt)   # Yahoo rate limits: back off hard
    else:
        return {}
    for attempt in range(TICKER_RETRIES):
        failed = [t for t, v in frames.items() if isinstance(v, TickerError)]
        if not failed or late(5 * 2 ** attempt):
            break
        gc.collect()        # yfinance leaves a cache connection open per finished thread
        time.sleep(5 * 2 ** attempt)
        try:
            again = _download_until(failed, start, until, headers)
        except OutOfTime:
            break
        except Exception as e:     # the retry failed as a whole: the healthy frames above stand
            again = {t: TickerError(repr(e)) for t in failed}
        for t in failed:           # the retry's answer replaces the old one, including "no data"
            if t in again:
                frames[t] = again[t]
            else:
                del frames[t]
    return frames


PRICE_SCHEMA = pa.schema([("cik", pa.int32()), ("ticker", pa.string()), ("price_date", pa.date32()),
                          ("close_raw", pa.float64()), ("volume_raw", pa.float64()), ("source", pa.string())])


def _store(con: duckdb.DuckDBPyConnection, batch: list[tuple[int, str, date]],
           frames: dict[str, pd.DataFrame], stats: PriceStats) -> None:
    """Replace each company's prices, splits and dividends inside its refresh window.

    Only companies that returned rows for their own window are replaced: an empty
    window (no trading that week, or a batch start earlier than the company's) must
    not delete what is stored. Yahoo's view of the window is authoritative, so a
    split or dividend it no longer reports is removed with the window.

    Source rows without a close (C5): their splits and dividends are stored like any other, and a
    close already stored for that day is kept, not deleted, since a null quote is not a correction.
    A window with rows but no close at all is left as stored, with its status and dates unchanged
    so the next run reads it again; the status message says how many actions were not stored.
    """
    now = datetime.now()
    prices: dict[str, list] = {f.name: [] for f in PRICE_SCHEMA}
    windows, keep, splits, divs, status, touched, tick = [], [], [], [], [], [], {}
    for cik, ticker, start in batch:
        refresh = start != HISTORY_START
        df = frames.get(ticker)
        raw, ratios = to_raw(df) if df is not None else (None, None)
        closed = raw[raw["close_raw"].notna()] if raw is not None else None
        if closed is None or closed.empty:
            if refresh and df is not None:
                if raw.empty:
                    touched.append(("no rows in refresh window", now, cik))  # keep status and dates
                else:
                    n = int((raw["dividend_raw"] > 0).sum()) + len(ratios)
                    touched.append((f"no closes in refresh window: stored data kept, "
                                    f"{n} source action(s) not stored", now, cik))
                continue
            reason = "no rows from source" if df is None else "no closes"
            status.append((cik, ticker, "no_data", None, None, reason, now))
            stats.no_data += 1
            stats.missing.append(ticker)
            continue
        days = [d.date() for d in closed.index]
        n = len(days)
        prices["cik"] += [cik] * n
        prices["ticker"] += [ticker] * n
        prices["price_date"] += days
        prices["close_raw"] += closed["close_raw"].tolist()
        prices["volume_raw"] += [None if pd.isna(v) else float(v) for v in closed["volume_raw"]]
        prices["source"] += [SOURCE] * n
        # A full fetch (first load, or a changed primary ticker) replaces only from the source's
        # first close: a renamed symbol's history can start at the rename, and an action-only
        # row before it proves no quote coverage (review C2), so the stored history before it
        # must not be deleted (MGPI -> CASK, 2026-11-07). A refresh window also stops at the
        # first row stored under this ticker, unless the source's quotes reach earlier, so another
        # ticker's rows inside the overlap week survive (review C1 edge).
        windows.append((cik, ticker, start, days[0], refresh))
        keep += [(cik, d.date()) for d in raw.index[raw["close_raw"].isna()]]
        splits += [(cik, d.date(), float(r), SOURCE) for d, r in ratios.items()]
        divs += [(cik, d.date(), float(v), SOURCE) for d, v in raw["dividend_raw"].items() if v > 0]
        tick[cik] = ticker
        status.append((cik, ticker, "ok", days[0], days[-1], None, now))
        stats.priced += 1
        stats.price_rows += n
        stats.splits += len(ratios)

    con.begin()
    try:
        if windows:
            cur = dict(con.execute(
                "SELECT cik, min(price_date) FROM prices WHERE list_contains(?, cik || ':' || ticker) GROUP BY cik",
                [[f"{c}:{t}" for c, t, _, _, r in windows if r]]).fetchall())
            cuts = [(c, max(s, min(cur.get(c, s), first)) if r else first) for c, t, s, first, r in windows]
            con.register("windows", pa.table({"cik": pa.array([c for c, _ in cuts], pa.int32()),
                                              "start": pa.array([d for _, d in cuts], pa.date32())}))
            # Source actions before the cut, where history is already stored, cannot be tied to
            # the old or the new security: held, not stored as the company's (review C2).
            cut = dict(cuts)
            before = {c for (c,) in con.execute("SELECT DISTINCT p.cik FROM prices p JOIN windows w USING (cik) "
                                                "WHERE p.price_date < w.start").fetchall()}
            unsure = lambda c, d: c in before and d < cut[c]
            held = [(c, "split", d, r, tick[c], s, now) for c, d, r, s in splits if unsure(c, d)] + \
                   [(c, "dividend", d, v, tick[c], s, now) for c, d, v, s in divs if unsure(c, d)]
            splits = [x for x in splits if not unsure(x[0], x[1])]
            divs = [x for x in divs if not unsure(x[0], x[1])]
            if held:
                con.executemany("INSERT INTO price_actions_held VALUES (?, ?, ?, ?, ?, ?, ?) ON CONFLICT DO NOTHING", held)
            con.register("keep", pa.table({"cik": pa.array([c for c, _ in keep], pa.int32()),
                                           "price_date": pa.array([d for _, d in keep], pa.date32())}))
            # One set-based delete per table and batch: a DELETE per company would rescan prices.
            # Days the source sent without a close keep their stored close.
            con.execute("""DELETE FROM prices USING windows w WHERE prices.cik = w.cik AND prices.price_date >= w.start
                           AND NOT EXISTS (SELECT 1 FROM keep k WHERE k.cik = prices.cik
                                           AND k.price_date = prices.price_date)""")
            con.unregister("keep")
            for table in ("splits", "dividends"):
                con.execute(f"""DELETE FROM {table} USING windows w WHERE {table}.cik = w.cik
                                AND {table}.ex_date >= w.start AND {table}.source = '{SOURCE}'""")
            con.unregister("windows")
            con.register("price_rows", pa.Table.from_pydict(prices, schema=PRICE_SCHEMA))
            con.execute("INSERT INTO prices SELECT * FROM price_rows")
            con.unregister("price_rows")
        if splits:
            con.executemany("INSERT INTO splits VALUES (?, ?, ?, ?)", splits)
        if divs:
            con.executemany("INSERT INTO dividends VALUES (?, ?, ?, ?)", divs)
        if status:
            # Keep the earliest first_date seen: a refresh window starts late.
            con.executemany("""
                INSERT INTO price_status VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT (cik) DO UPDATE SET ticker = excluded.ticker, status = excluded.status,
                    first_date = least(price_status.first_date, excluded.first_date),
                    last_date = coalesce(excluded.last_date, price_status.last_date),
                    message = excluded.message, fetched_at = excluded.fetched_at
            """, status)
        if touched:
            con.executemany("UPDATE price_status SET message = ?, fetched_at = ? WHERE cik = ?", touched)
        if windows and held:
            n_held: dict[int, int] = {}
            for c, *_ in held:
                n_held[c] = n_held.get(c, 0) + 1
            con.executemany("UPDATE price_status SET message = ? WHERE cik = ?",
                            [(f"{n} source action(s) before the first close held in price_actions_held: "
                              f"not tied to a security", c) for c, n in n_held.items()])
        con.commit()
    except BaseException:
        con.rollback()
        raise


def _mark_error(con: duckdb.DuckDBPyConnection, failed: list[tuple[int, str, Exception]]) -> None:
    """status says the last attempt failed; first/last_date keep the stored coverage."""
    con.executemany("""INSERT INTO price_status VALUES (?, ?, 'error', NULL, NULL, ?, ?)
                       ON CONFLICT (cik) DO UPDATE SET status = 'error',
                       message = excluded.message, fetched_at = excluded.fetched_at""",
                    [(cik, t, (str(e) if isinstance(e, TickerError) else repr(e))[:300], datetime.now())
                     for cik, t, e in failed])


def _lacking(need: set[tuple[str, date]], held: set[tuple[str, date]], df: pd.DataFrame | None,
             session: date) -> str | None:
    """Why a retry's answer is not to be stored, or None: a close in it cannot be a price, or it lacks the
    session's close or something of `need` (Retry). A day whose quote is null counts while its close is
    still stored (`held`): _store keeps that close."""
    if df is None or df.empty:
        return "no rows"
    raw, ratios = to_raw(df)
    quotes = raw["close_raw"].dropna()
    if len(bad := quotes[~(np.isfinite(quotes) & (quotes > 0))]):
        return f"the close of {bad.index[0].date()} is {bad.iloc[0]:g}"
    closed = {d.date() for d in quotes.index}
    if session not in closed:
        return f"no close for {session}"
    has = {("close", d) for d in closed} | {("split", d.date()) for d in ratios.index} \
        | {("dividend", d.date()) for d in raw.index[raw["dividend_raw"] > 0]} \
        | {x for x in held if x[0] == "close" and x[1] in {d.date() for d in raw.index}}
    gone = sorted(need - has, key=lambda x: x[::-1])
    return f"{len(gone)} stored item(s) missing, first the {gone[0][0]} of {gone[0][1]}" if gone else None


def load(con: duckdb.DuckDBPyConnection, exchanges: tuple[str, ...] = EXCHANGES,
         tickers: list[str] | None = None, batch_size: int = 50, pause_s: float = 1.0,
         progress: Callable[[PriceStats], None] | None = None,
         download: Callable[[list[str], date], dict[str, pd.DataFrame | TickerError]] = _download_with_retry,
         stop_after_failed_batches: int | None = None,
         retry: Retry | None = None,
         headers: dict | None = None,
         ) -> PriceStats:
    """Fetch new companies from HISTORY_START and refresh known ones from their last date.

    Each batch commits on its own, so an interrupted run resumes where it stopped.
    stop_after_failed_batches: after this many batches in a row whose whole download failed
    (after its retries: it raised, or returned an error for every ticker), skip the rest as not
    attempted; their stored prices and status stay as they are. Partial errors and "no data"
    answers do not count. None tries every batch.
    retry: what this second ask may store, and when it stops (Retry). An answer set aside leaves the
    company as it is but for its status message.
    headers: a reply_close.Headers, filled with the header of each company's reply and the splits and dividends
    in it, those of an answer that is not stored included. This does not read it.
    """
    t0, stats = time.monotonic(), PriceStats()
    todo = universe(con, exchanges, tickers)
    stats.companies = len(todo)
    failed_in_a_row = 0
    if headers is not None:
        download = functools.partial(download, headers=headers)
    if retry:
        download, held = functools.partial(download, until=retry.until), stored(con)
    for i in range(0, len(todo), batch_size):
        if stop_after_failed_batches and failed_in_a_row >= stop_after_failed_batches:
            stats.not_attempted = len(todo) - i
            break
        if retry and time.time() >= retry.until:
            stats.not_attempted = len(todo) - i
            break
        chunk = todo[i:i + batch_size]
        batch = [(cik, t, (last - REFRESH_OVERLAP) if last else HISTORY_START) for cik, t, last in chunk]
        start = min(s for _, _, s in batch)
        try:
            frames = download([t for _, t, _ in batch], start)
        except OutOfTime:
            stats.not_attempted = len(todo) - i
            break
        except Exception as e:
            stats.errors += len(batch)
            _mark_error(con, [(cik, t, e) for cik, t, _ in batch])
            failed_in_a_row += 1
            continue
        failed = {t: v for t, v in frames.items() if isinstance(v, TickerError)}
        # yfinance can also fail a whole batch by capturing an error for every ticker it was
        # asked for; that counts like a raised download. Partial errors and "no data" do not.
        failed_in_a_row = failed_in_a_row + 1 if all(t in failed for _, t, _ in batch) else 0
        if failed:
            _mark_error(con, [(cik, t, failed[t]) for cik, t, _ in batch if t in failed])
            stats.errors += len(failed)
            batch = [b for b in batch if b[1] not in failed]
        # A batch downloads from its earliest start; trim each company to its own window.
        frames = {t: df[df.index >= pd.Timestamp(s)] for t, df in frames.items() if t not in failed
                  for _, tk, s in batch if tk == t}
        if headers is not None:
            for t, df in frames.items():
                headers.report(t, reported(df))
        if retry:
            aside = {}
            for cik, t, s in batch:
                now = held.get(cik, set())
                need = {x for x in now | retry.before.get(cik, set()) if x[1] >= s}
                if why := _lacking(need, now, frames.get(t), retry.session):
                    aside[cik] = why
            if aside:
                con.executemany("UPDATE price_status SET message = ?, fetched_at = ? WHERE cik = ?",
                                [(f"retry answer not stored: {why}", datetime.now(), c) for c, why in aside.items()])
                stats.set_aside += len(aside)
                batch = [b for b in batch if b[0] not in aside]
        _store(con, batch, frames, stats)
        if progress:
            progress(stats)
        if pause_s and i + batch_size < len(todo):
            time.sleep(pause_s)
    stats.seconds = time.monotonic() - t0
    return stats
