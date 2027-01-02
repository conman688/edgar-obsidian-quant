"""Backtest harness: does the screen pick stocks that beat the market they were picked from?

Monthly rebalance. On each month end the screen's inputs are snapshotted point-in-time
(as_first_reported: the numbers as first printed, filed <= that date) and cached as
Parquet, so filter variants are compared without re-running the screen. Forward 1, 3, 6
and 12-month total returns (split-adjusted, dividends added, not reinvested) are measured
against the equal-weight average of every company the screen looked at that month.

Known biases, reported rather than hidden:
- Survivorship: prices exist only for companies listed today, so the universe and picks
  miss names that later delisted. `survivorship_gap` says how many filers are missing.
- A stock whose prices stop inside a window exits at its last close (`exit_gaps`).
- Tickers are today's snapshot. SIC codes (financial exclusion) are today's too, unless
  `sic="as_of"` (M13 item 3): then each month reads the FSN assignment known by then, excludes
  unknowns from picks and universe alike, and reports the cohort's SIC coverage.
  `sic="as_filed"` (item 3c) is the same with each reading dated by its filing, not its zip.

The leak check reruns everything with numbers visible from their period end instead of
their filing date. That version must score better; if it does not, the harness cannot
tell look-ahead from skill.
"""
from __future__ import annotations

import bisect
import hashlib
import json
import math
from dataclasses import asdict, replace
from datetime import date, timedelta
from pathlib import Path
from typing import Callable

import duckdb
import pyarrow.parquet as pq

from src import attribution
from src.db.pit import Policy
from src.db.queries import MIN_PRICE, PRICE_BREAK
from src.obsidian.writer import atomic_write, upsert_note
from src.ingestion.factors import Snapshot
from src.screen import FINANCIAL_SIC, SHELL_SIC, Filters, SicMode, metrics_sql, rank_sql
from src.db.queries import sic_as_of_sql, sic_readings_sql
from src.db.lineage import ACTIVE_FROM_SQL, active_edges_sql, base_table, holding_sql, lineage_ticker_sql, lineage_scope, membership_sql

HORIZONS = (1, 3, 6, 12)
EXIT_GAP_DAYS = 10          # last close this far before the exit date: stopped trading
SNAPSHOT_DROP = ("sources", "buyers", "form4_accns")   # traceability lives in the live screen

VARIANTS: dict[str, Filters] = {
    "default": Filters(),                                   # value + insider buying
    "drawdown_50": Filters(min_drawdown=0.50),              # the M4 default
    "loose": Filters(min_drawdown=0.30, max_ev_ebit=10.0),
    "value": Filters(require_insider=False),
    "insider_fcf": Filters(max_ev_ebit=None, max_net_debt_to_mcap=None),
}
LEAK_VARIANT = "value"      # enough picks per month to measure; the default has 0-1


def month_ends(start: date, end: date) -> list[date]:
    out, y, m = [], start.year, start.month
    while True:
        nxt = date(y + (m == 12), m % 12 + 1, 1)
        d = nxt - timedelta(days=1)
        if d > end:
            return out
        if d >= start:
            out.append(d)
        y, m = nxt.year, nxt.month


# ---- snapshots --------------------------------------------------------------------

# Content hashes, not row counts: a corrected price or a replaced filing with the same number
# of rows must still invalidate (review C1). Each dated table is hashed once per run, grouped
# by the day its rows become visible; a date's hash is the XOR of every day up to it. XOR of
# per-row hashes is order-free and streams, so nothing counts distinct rows of the facts table.
_DATED_INPUTS = {
    "facts": ("xbrl_facts", "{key}", "cik, taxonomy, tag, unit, period_start, period_end, period_days, "
              "period_kind, fy, fp, form, accn, filed, value"),
    "form4": ("form4_transactions", "filed", "accn, line_no, is_derivative, is_holding, issuer_cik, owner_cik, "
              "owner_name, is_director, is_officer, officer_title, filed, txn_date, security_title, txn_code, "
              "acq_disp, shares, price, shares_owned_following, ownership_form, nature_of_ownership, "
              "is_10b5_1, footnotes, form_type, period_of_report"),
    # The ticker too: the cover match uses the priced symbol (shortlist fix 6b, Codex C2).
    "prices": ("prices", "price_date", "cik, price_date, close_raw, ticker"),
    # Cover reads with their pairs, dated by the filing (shortlist fix 6b, Codex C2).
    "security": ("(SELECT r.cik, r.accn, r.filed, r.status, c.symbol, c.kind FROM security_reads r "
                 "LEFT JOIN security_covers c USING (cik, accn))", "filed",
                 "cik, accn, filed, status, symbol, kind"),
    # M11 2d reviewed company-specific totals, dated by their filing like any fact.
    "extension_facts": ("extension_facts", "{key}", "cik, taxonomy, namespace, tag, unit, period_start, period_end, "
                        "period_days, period_kind, fy, fp, form, accn, filed, value"),
    # Held source price actions (review C2): the screen's held_source_action issue reads those with
    # an ex-date in the past year, so each counts from its ex-date. held_at is bookkeeping, not read.
    "price_actions_held": ("price_actions_held", "ex_date", "cik, kind, ex_date, value, ticker, source"),
    # M11 2b cover reads with their class facts, dated by the filing: a read (or a re-read under a
    # new parser) moves every snapshot from that filing date on.
    "cover_shares": ("(SELECT q.cik, q.accn, q.filed, q.parser, q.status, s.fact, s.member, s.shares, s.symbol, "
                     "s.dei_date FROM quarantine_checks q LEFT JOIN cover_shares s USING (cik, accn) "
                     "WHERE q.family = 'm11_cover')", "filed",
                     "cik, accn, filed, parser, status, fact, member, shares, symbol, dei_date"),
    # M11 2c debt-zero reads with their proofs, dated by the filing (P2-2).
    "debt_zero": ("(SELECT q.cik, q.accn, q.filed, q.parser, q.status, z.bs_date, z.method, z.rows_json "
                  "FROM quarantine_checks q LEFT JOIN debt_zero z USING (cik, accn) "
                  "WHERE q.family = 'm11_balance_sheet')", "filed",
                  "cik, accn, filed, parser, status, bs_date, method, rows_json"),
    # Form 4 coverage inputs (shortlist fix 5): what was indexed, what was read, and when each quarter
    # was read (dated by quarter start: a read changes coverage from that quarter on).
    # Each indexed accession with its read status, dated by the index's own filed date: a status
    # counts through the index entry, and form4_filings.filed may be NULL (a failed fetch).
    "form4_index": ("(SELECT i.quarter, i.accn, i.filer_cik, i.filed, f.status FROM form4_index i "
                    "LEFT JOIN form4_filings f USING (accn))",
                    "filed", "quarter, accn, filer_cik, filed, status"),
    "form4_quarters": ("form4_quarters",
                       "make_date(CAST(left(quarter, 4) AS INTEGER), 3 * CAST(right(quarter, 1) AS INTEGER) - 2, 1)",
                       "quarter, source, indexed_at"),
}
# SIC readings (M13 item 3), dated by the day each is public: an input only with sic="as_of" or "as_filed".
_SIC_INPUT = ("filing_sic", "known_at", "adsh, cik, sic, form, filed, sha256, published_at, known_at")


def _sic_input(sic: SicMode) -> tuple[str, str, str]:
    """The SIC readings as a dated input, by the day each counts from in that mode (as_of: known_at)."""
    if sic == "as_of":
        return _SIC_INPUT
    return (f"({sic_readings_sql(sic)})", "known_from", _SIC_INPUT[2] + ", known_from")
# Lineage edges with their class pairs (M13 item 3, C3), dated by the day each takes effect: an input
# only with lineage=True. Adding, correcting or removing an edge moves months from that day on.
_LINEAGE_INPUT = ("(SELECT l.*, c.predecessor_class, c.successor_class, c.symbol, "
                  f"coalesce({ACTIVE_FROM_SQL}, l.effective, DATE '1900-01-01') AS active_from "
                  "FROM issuer_lineage l LEFT JOIN issuer_lineage_classes c USING (predecessor_cik, successor_cik))",
                  "active_from", "predecessor_cik, successor_cik, effective, succession_accn, succession_form, "
                  "succession_filed, succession_locator, succession_quote, cover_accn, cover_filed, cover_locator, "
                  "cover_quote, share_ratio, predecessor_class, successor_class, symbol")
_STATIC_INPUTS = {
    "splits": ("splits", "cik, ex_date, ratio"),
    "concept_map": ("concept_map", "concept, taxonomy, tag, unit, priority"),
    "companies": ("companies", "cik, name, sic, is_financial, is_shell"),   # sic: fix 6's no-SIC rule
    "price_status": ("price_status", "cik, ticker, status"),
    "market_holidays": ("market_holidays", "day"),
    "edgar_holidays": ("edgar_holidays", "day"),
}


def _input_hashes(con: duckdb.DuckDBPyConnection, policy: Policy,
                  sic: SicMode = "today", lineage: bool = False) -> Callable[[date], list[int]]:
    """Returns a function giving, for a date, the hash of every input visible by then. Facts
    become visible on their filing date, or their period end for the leaky policy. With
    sic="as_of" the SIC readings are a dated input too, from the day each is public."""
    key = "period_end" if policy == "leaky_period_end" else "filed"
    prefix: dict[str, tuple[list[date], list[int]]] = {}
    dated = {**_DATED_INPUTS, **({"sic": _sic_input(sic)} if sic != "today" else {}),
             **({"lineage": _LINEAGE_INPUT} if lineage else {})}
    static_inputs = dict(_STATIC_INPUTS)
    if lineage:
        # Review C5: the insider gate reads the stored closes and splits (lineage_stored_*), which
        # the scoped views hide behind the copy: they are inputs of a lineage snapshot too.
        dated["stored_prices"] = (base_table(con, "prices"), "price_date", _DATED_INPUTS["prices"][2])
        static_inputs["stored_splits"] = (base_table(con, "splits"), _STATIC_INPUTS["splits"][1])
    for name, (table, day, cols) in dated.items():
        day = day.format(key=key)
        # hash(hash(...)): DuckDB's multi-column hash is linear in each column, so one identical
        # change on an even number of rows cancelled under bit_xor; mixing once more stops that.
        rows = con.execute(f"SELECT {day} AS d, bit_xor(hash(hash({cols}))) FROM {table} GROUP BY 1 ORDER BY 1").fetchall()
        days, acc, x = [], [], 0
        for d, h in rows:
            x ^= int(h)
            days.append(d)
            acc.append(x)
        prefix[name] = (days, acc)
    static = [int(con.execute(f"SELECT coalesce(bit_xor(hash(hash({cols}))), 0) FROM {table}").fetchall()[0][0])
              for table, cols in static_inputs.values()]
    # The SQL calls macros by name (split_factor, form4_effective); their bodies are inputs too
    # (review C5). Read from the connection, so a redefinition by any path is seen.
    macros = con.execute("""SELECT coalesce(bit_xor(hash(hash(function_name, parameters::VARCHAR, macro_definition))), 0)
                            FROM duckdb_functions()
                            WHERE function_type IN ('macro', 'table_macro') AND NOT internal""").fetchall()
    static.append(int(macros[0][0]))

    def at(d: date) -> list[int]:
        out = []
        for days, acc in prefix.values():
            i = bisect.bisect_right(days, d)
            out.append(acc[i - 1] if i else 0)
        return out + static
    return at


def _fingerprint(sql: str, hashes: list[int]) -> str:
    return hashlib.sha256(json.dumps([sql, hashes]).encode()).hexdigest()[:24]


def _snapshot_dir(cache_dir: Path, policy: Policy, sic: SicMode, lineage: bool = False) -> Path:
    """One folder per policy and mode (as-of SIC, lineage), so no mode overwrites another."""
    return cache_dir / (policy + (f"-sic_{sic}" if sic != "today" else "") + ("-lineage" if lineage else ""))


def snapshots(con: duckdb.DuckDBPyConnection, dates: list[date], policy: Policy, cache_dir: Path,
              insider_window_days: int = 90, progress: Callable[[date, bool], None] | None = None,
              sic: SicMode = "today", lineage: bool = False) -> int:
    """Write metrics-<date>.parquet per date under the policy's folder. Returns how many were
    (re)computed; a snapshot whose fingerprint still matches is kept."""
    out = _snapshot_dir(cache_dir, policy, sic, lineage)
    out.mkdir(parents=True, exist_ok=True)
    with lineage_scope(con, lineage):     # hashes too: the copied rows are inputs (price lineage)
        return _snapshots(con, dates, policy, out, insider_window_days, progress, sic, lineage)


def _snapshots(con, dates, policy, out, insider_window_days, progress, sic, lineage) -> int:
    sql = metrics_sql(insider_window_days, policy, sic, lineage)
    hashes_at = _input_hashes(con, policy, sic, lineage)
    computed = 0
    for d in dates:
        path = out / f"metrics-{d.isoformat()}.parquet"
        fp = _fingerprint(sql, hashes_at(d))
        fresh = path.exists() and (pq.read_schema(path).metadata or {}).get(b"fingerprint") == fp.encode()
        if not fresh:
            table = con.sql(sql, params={"as_of": d}).to_arrow_table()
            table = table.drop_columns([c for c in SNAPSHOT_DROP if c in table.column_names])
            table = table.replace_schema_metadata({b"fingerprint": fp.encode(), b"policy": policy.encode()})
            tmp = path.with_name(f".tmp-{path.name}")
            pq.write_table(table, tmp)
            tmp.replace(path)
            computed += 1
        if progress:
            progress(d, not fresh)
    return computed


# ---- forward returns --------------------------------------------------------------

ENTRIES = ("close", "next_close")


def _breaks(series_ticker: str) -> str:
    """The CTEs adj and pb: every date on which a company's price series breaks."""
    return f"""    adj AS (SELECT cik, price_date, ticker, {series_ticker} AS series, close_raw / split_factor(cik, price_date) AS a
            FROM prices p),
    pb AS (
        -- A 10x jump, or a change of ticker (possibly another security: review
        -- PRICES-ticker-change C1), breaks the series: no return across it.
        SELECT cik, price_date AS d FROM (
            SELECT cik, price_date, a, ticker, series, lag(a) OVER w AS prev, lag(ticker) OVER w AS prev_ticker,
                   lag(series) OVER w AS prev_series
            FROM adj WINDOW w AS (PARTITION BY cik ORDER BY price_date)
        ) WHERE a >= {PRICE_BREAK} * prev OR (ticker <> prev_ticker AND series <> prev_series)
        UNION ALL
        SELECT cik, ex_date FROM price_actions_held      -- unresolved source action (review C2)
    ),
"""


def breaks_sql() -> str:
    """(cik, d): the dates returns_sql lets no return cross, one row per break."""
    return f"WITH {_breaks('ticker').rstrip().removesuffix(',')} SELECT cik, d FROM pb"


def returns_sql(source: str, entry: str = "close", lineage: bool = False, sessions: str | None = None) -> str:
    """source rows (cik, as_of, price_date, close_raw, ...) plus ret_<h>m and exit_gap_<h>m.

    Total return on today's share basis: price / split_factor, plus split-adjusted dividends
    with ex-date after entry and on or before exit. NULL when the exit date is after the last
    price in the database (the future). A stock that stops trading exits at its last close.
    A window that contains a price break (see PRICE_BREAK) has no return: price_break_<h>m.

    entry "close" (the method of record) buys at the row's close (the latest on or before as_of).
    "next_close" (M13 item 10 fix 7, a sensitivity only) buys at the first close after it, since
    EDGAR dates a filing accepted up to 22:00 ET as that day: no return when that close is after
    the window's month-end. The price-break window starts after the row's close either way, so
    both rules leave the same windows unknown and the comparison isolates entry timing.

    lineage (inside price_lineage): a change between two symbols a continuity quote proves for
    the series on their dates is not a break (review C6); any other ticker change still is.

    sessions (the M14 lab): a table (month, session) naming each month-end's last session. The exit is then
    the latest close on or before that session, known once the feed has reached it. Without it the exit date
    is the calendar month-end. A month-end not in the table has no return.
    """
    if entry not in ENTRIES:
        raise ValueError(f"entry must be one of {ENTRIES}, not {entry!r}")
    nxt = entry == "next_close"
    series_ticker = lineage_ticker_sql("p") if lineage else "ticker"
    known = "m = {h} AND target <= last.d"
    target = "last_day((s.as_of + to_months(h.m))::DATE)"
    if sessions:
        target = f"(SELECT session FROM {sessions} WHERE month = {target})"
    cols = ",\n".join(
        f"max(CASE WHEN {known.format(h=h)} AND NOT broke THEN ret END) AS ret_{h}m, "
        f"bool_or(CASE WHEN {known.format(h=h)} THEN gap END) AS exit_gap_{h}m, "
        f"bool_or(CASE WHEN {known.format(h=h)} THEN broke END) AS price_break_{h}m" for h in HORIZONS)
    return f"""
    WITH s AS (SELECT * FROM {source}),
    last AS (SELECT max(price_date) AS d FROM prices),
    legs AS (
        SELECT s.cik, s.as_of, {"n.price_date" if nxt else "s.price_date"} AS entry_date, {"n.close_raw" if nxt else "s.close_raw"} AS entry_raw, h.m,
               -- Month end h months on: for month-end rebalances the 1m exit is the next
               -- rebalance date (April 30 + 1 month is May 31, not May 30; review C2).
               {target} AS target{", s.price_date AS base_date" if nxt else ""}
        FROM s{" ASOF LEFT JOIN prices n ON n.cik = s.cik AND n.price_date > s.price_date" if nxt else ""} CROSS JOIN (SELECT unnest({list(HORIZONS)}) AS m) h
        WHERE s.close_raw IS NOT NULL
    ),
    ex AS (
        SELECT l.*, p.price_date AS exit_date, p.close_raw AS exit_raw
        FROM legs l ASOF LEFT JOIN prices p ON p.cik = l.cik AND p.price_date <= l.target
    ),
{_breaks(series_ticker)}    cd AS (
        SELECT cik, ex_date,
               sum(amount_raw / split_factor(cik, ex_date)) OVER (PARTITION BY cik ORDER BY ex_date) AS cum
        FROM dividends
    ),
    r AS (
        SELECT ex.cik, ex.as_of, ex.m, ex.target,
               {"CASE WHEN ex.entry_date <= ex.target THEN " if nxt else ""}(ex.exit_raw / split_factor(ex.cik, ex.exit_date) + coalesce(c2.cum, 0) - coalesce(c1.cum, 0))
                   / (ex.entry_raw / split_factor(ex.cik, ex.entry_date)) - 1{" END" if nxt else ""} AS ret,
               ex.exit_date < ex.target - INTERVAL {EXIT_GAP_DAYS} DAY AS gap,
               EXISTS (SELECT 1 FROM pb WHERE pb.cik = ex.cik AND pb.d > ex.{"base_date" if nxt else "entry_date"}
                                            AND pb.d <= ex.exit_date) AS broke
        FROM ex
        ASOF LEFT JOIN cd c1 ON c1.cik = ex.cik AND c1.ex_date <= ex.entry_date
        ASOF LEFT JOIN cd c2 ON c2.cik = ex.cik AND c2.ex_date <= ex.exit_date
    ),
    w AS (SELECT cik, as_of, {cols} FROM r CROSS JOIN last GROUP BY cik, as_of)
    SELECT s.*, w.* EXCLUDE (cik, as_of) FROM s LEFT JOIN w USING (cik, as_of)
    """


def panel_sql(source: str, entry: str = "close", lineage: bool = False) -> str:
    """Investable rows of source (close of at least MIN_PRICE on the date) with forward returns.
    Picks and the benchmark universe both come from it. `entry`, `lineage`: see returns_sql; the
    rows, and so the picks, do not depend on `entry`."""
    return returns_sql(f"(SELECT * FROM {source} WHERE close_raw >= {MIN_PRICE})", entry, lineage)


# ---- statistics -------------------------------------------------------------------

def _max_drawdown(curve: list[float]) -> float:
    peak, dd = 1.0, 0.0
    for v in curve:
        peak = max(peak, v)
        dd = max(dd, 1 - v / peak)
    return dd


def _cagr(curve: list[float]) -> float | None:
    return curve[-1] ** (12 / len(curve)) - 1 if curve and curve[-1] > 0 else None


def evaluate(con: duckdb.DuckDBPyConnection, ranked: str, cost_bps: float = 50) -> dict:
    """Statistics for ranked rows (as_of, cik, status, ret_<h>m, ...). cost_bps is one-way:
    each pick pays it on entry and exit; the monthly strategy pays it on what it trades."""
    one_way = cost_bps / 1e4
    cols = set(con.sql(f"SELECT * FROM {ranked} LIMIT 0").columns)
    horizons, halves = {}, {}
    for h in HORIZONS:
        ret = f"ret_{h}m"
        gap = f"count(*) FILTER (WHERE exit_gap_{h}m)" if f"exit_gap_{h}m" in cols else "0"
        brk = f"count(*) FILTER (WHERE price_break_{h}m)" if f"price_break_{h}m" in cols else "0"
        broke = f"coalesce(price_break_{h}m, FALSE)" if f"price_break_{h}m" in cols else "FALSE"
        # Each date with picks is measured (universe and every pick known), unmeasured (realized
        # but a pick's return is unknown, e.g. a price break) or future (exit after the last
        # price). Unmeasured dates are counted and left out: averaging the known picks would
        # reweight the shortlist in hindsight (review C6), and they must not vanish (C8).
        rows = con.execute(f"""
            WITH u AS (SELECT as_of, avg({ret}) AS u FROM {ranked} WHERE {ret} IS NOT NULL GROUP BY as_of),
            p AS (SELECT r.as_of, r.{ret} - {2 * one_way} AS ret, u.u, {broke} AS broke
                  FROM {ranked} r LEFT JOIN u USING (as_of) WHERE r.status = 'shortlist'),
            d AS (SELECT as_of, avg(ret) AS pr, any_value(u) AS u, count(*) AS n,
                         count(*) FILTER (WHERE ret > u) AS hits, bool_or(ret IS NULL) AS has_null,
                         bool_or(broke) AS broke
                  FROM p GROUP BY as_of)
            SELECT as_of, pr, u, n, hits,
                   CASE WHEN u IS NOT NULL AND NOT has_null THEN 'measured'
                        WHEN u IS NOT NULL OR broke THEN 'unmeasured' ELSE 'future' END
            FROM d ORDER BY as_of
        """).fetchall()
        unmeasured = sum(1 for r in rows if r[5] == "unmeasured")
        rows = [r for r in rows if r[5] == "measured"]
        n_gaps, n_breaks = con.execute(f"SELECT {gap}, {brk} FROM {ranked} WHERE status = 'shortlist'").fetchall()[0]
        picks = sum(r[3] for r in rows)
        horizons[h] = {
            "dates": len(rows), "picks": picks,
            "pick_return": sum(r[1] for r in rows) / len(rows) if rows else None,
            "universe_return": sum(r[2] for r in rows) / len(rows) if rows else None,
            "excess": sum(r[1] - r[2] for r in rows) / len(rows) if rows else None,
            "hit_rate": sum(r[4] for r in rows) / picks if picks else None,
            "exit_gaps": n_gaps, "price_breaks": n_breaks, "unmeasured_dates": unmeasured,
        }
        ex = [r[1] - r[2] for r in rows]
        mid = len(ex) // 2
        first, second = (sum(ex[:mid]) / mid if mid else None), (sum(ex[mid:]) / (len(ex) - mid) if ex else None)
        halves[h] = {"split_date": rows[mid][0] if rows else None, "first": first, "second": second,
                     "one_half_only": None if first is None or second is None else (first > 0) != (second > 0)}

    # Monthly strategy: hold the shortlist one month, equal weight, cash when it is empty.
    # A realized month in which any holding's return is unknown makes the strategy's path
    # unknown from there: its CAGR, drawdown and turnover are reported as unknown rather than
    # stitched across the gap (review C7). The universe curve keeps every month it can measure.
    broke = "coalesce(price_break_1m, FALSE)" if "price_break_1m" in cols else "FALSE"
    # A lineage panel names one holding across a proved 1:1 succession (holding_cik, review C4).
    key = "holding_cik" if "holding_cik" in cols else "cik"
    months = con.execute(f"""
        SELECT as_of, avg(ret_1m) AS u,
               list({{'cik': {key}, 'r': ret_1m}} ORDER BY {key}) FILTER (WHERE status = 'shortlist') AS picks,
               coalesce(bool_or({broke}) FILTER (WHERE status = 'shortlist'), FALSE) AS broke
        FROM {ranked} GROUP BY as_of ORDER BY as_of
    """).fetchall()
    unmeasured = with_picks = 0
    curve, ucurve, turns, series = [], [], [], []
    held: dict = {"cash": 1.0}      # weights at the end of the last month, after each holding's return
    v = uv = 1.0
    for as_of, u, picks, broke_m in months:
        picks = picks or []         # no shortlist this month: the FILTER list is NULL
        if u is None and not broke_m:
            continue                # the future: nothing realized yet
        if u is not None:
            uv *= 1 + u
            ucurve.append(uv)
        with_picks += bool(picks)
        if u is None or any(p["r"] is None for p in picks):
            unmeasured += 1         # `held` is stale from here: the series stops (Codex 11-26)
            continue
        target = {p["cik"]: 1 / len(picks) for p in picks} if picks else {"cash": 1.0}
        delta = {k: abs(target.get(k, 0) - held.get(k, 0)) for k in set(target) | set(held)}
        turns.append(sum(delta.values()) / 2)
        # Only stock legs pay: moving from cash into one stock is one purchase (review C3).
        cost = sum(dw for k, dw in delta.items() if k != "cash") * one_way
        pr = sum(p["r"] for p in picks) / len(picks) if picks else 0.0
        v *= 1 + pr - cost
        curve.append(v)
        if not unmeasured:
            series.append({"as_of": as_of, "strategy": pr - cost, "universe": u, "picks": len(picks)})
        # Weights drift with returns; the next rebalance trades back from there (review C4).
        grown = {p["cik"]: target[p["cik"]] * (1 + p["r"]) for p in picks}
        total = sum(grown.values())
        held = {k: g / total for k, g in grown.items()} if picks and total > 0 else {"cash": 1.0}
    complete = unmeasured == 0 and bool(curve)
    monthly = {"months": len(ucurve), "months_with_picks": with_picks, "months_unmeasured": unmeasured,
               "cagr": _cagr(curve) if complete else None, "universe_cagr": _cagr(ucurve),
               "turnover": sum(turns) / len(turns) if complete and turns else None,
               "max_drawdown": _max_drawdown(curve) if complete else None,
               "universe_max_drawdown": _max_drawdown(ucurve) if ucurve else None}
    # series: each measured month's after-cost strategy return (0 less costs in a cash month) and
    # universe return, for factor attribution (M12-A5). It ends at the first unmeasured month: the
    # weights after it, and so the next month's cost, are unknown.
    return {"horizons": horizons, "monthly": monthly, "halves": halves, "series": series}


def survivorship_gap(con: duckdb.DuckDBPyConnection, dates: list[date]) -> float | None:
    """Average share of active non-financial filers (a 10-K or 10-Q in the last 15 months)
    with no price on the date. Free price feeds drop delisted names, so this is the part of
    the past the backtest cannot see."""
    row = con.execute("""
        WITH d AS (SELECT unnest($dates::DATE[]) AS as_of),
        filings AS (SELECT DISTINCT cik, filed FROM xbrl_facts WHERE form IN ('10-K', '10-Q')),
        active AS (
            SELECT DISTINCT d.as_of, f.cik FROM d JOIN filings f
              ON f.filed <= d.as_of AND f.filed > d.as_of - INTERVAL 456 DAY
            JOIN companies c ON c.cik = f.cik AND NOT c.is_financial AND NOT c.is_shell
        ),
        g AS (
            SELECT a.as_of, avg(CASE WHEN ps.first_date <= a.as_of AND ps.last_date >= a.as_of THEN 0 ELSE 1 END) AS gap
            FROM active a LEFT JOIN price_status ps ON ps.cik = a.cik AND ps.status = 'ok'
            GROUP BY a.as_of
        )
        SELECT avg(gap) FROM g
    """, {"dates": dates}).fetchall()
    return row[0][0]


def sic_coverage(con: duckdb.DuckDBPyConnection, dates: list[date], lineage: bool = False,
                 sic: SicMode = "as_of") -> list[dict]:
    """Per date, the investable priced cohort before the SIC filter, split by the SIC known then
    (M13 item 3): unknown, known non-financial, known financial or shell. The cohort is the panel's
    (review C1): each company's latest close by the date, as metrics_sql's px, in companies and
    price_status, with the close at least MIN_PRICE. With lineage, without the predecessors of
    edges in force, as metrics_sql drops them (3b review C3)."""
    drop = (f"\n                  AND px.cik NOT IN (SELECT predecessor_cik FROM ({active_edges_sql()}))"
            f"\n                  AND {membership_sql('px')}" if lineage else "")
    with lineage_scope(con, lineage):
        return _sic_coverage(con, dates, sic, drop)


def _sic_coverage(con, dates, sic, drop) -> list[dict]:
    out = []
    for d in dates:
        priced, unknown, nonfin, excluded = con.execute(f"""
            WITH px AS (SELECT cik, close_raw FROM prices WHERE price_date <= $as_of
                        QUALIFY row_number() OVER (PARTITION BY cik ORDER BY price_date DESC) = 1),
            p AS (SELECT px.cik FROM px JOIN companies USING (cik) JOIN price_status USING (cik)
                  WHERE px.close_raw >= {MIN_PRICE}{drop}),
            s AS ({sic_as_of_sql(sic)})
            SELECT count(*), count(*) FILTER (WHERE s.sic IS NULL),
                   count(*) FILTER (WHERE s.sic IS NOT NULL AND NOT s.sic BETWEEN {FINANCIAL_SIC[0]} AND {FINANCIAL_SIC[1]}
                                    AND s.sic <> {SHELL_SIC}),
                   count(*) FILTER (WHERE s.sic BETWEEN {FINANCIAL_SIC[0]} AND {FINANCIAL_SIC[1]} OR s.sic = {SHELL_SIC})
            FROM p LEFT JOIN s USING (cik)""", {"as_of": d}).fetchall()[0]
        out.append({"as_of": d, "priced": priced, "unknown": unknown, "known_nonfinancial": nonfin,
                    "known_excluded": excluded, "unknown_share": unknown / priced if priced else None})
    return out


# ---- report -----------------------------------------------------------------------

def _pct(v, digits: int = 1) -> str:
    return "-" if v is None or (isinstance(v, float) and math.isnan(v)) else f"{v * 100:.{digits}f}%"


def render_report(results: dict[str, dict[str, dict]], meta: dict) -> str:
    """results[variant][policy] = evaluate(...)."""
    lines = [f"# Backtest {meta['run_date']}", "",
             f"Monthly rebalance {meta['start']} to {meta['end']}, numbers as first reported and known by each "
             f"date. Returns are total returns (dividends added), equal weight, against the equal-weight "
             f"universe the screen saw. Costs: {meta['cost_bps']:g} bps each way.", ""]
    lines += ["## Excess return over the universe", "",
              "| variant | policy | dates with picks | avg picks | " + " | ".join(f"{h}m excess" for h in HORIZONS)
              + " | 3m hit rate | 12m hit rate |",
              "|---|---|---|---|" + "---|" * len(HORIZONS) + "---|---|"]
    for name, by_policy in results.items():
        for policy, s in by_policy.items():
            h = s["horizons"]
            avg = h[1]["picks"] / h[1]["dates"] if h[1]["dates"] else 0
            lines.append(f"| {name} | {policy} | {h[1]['dates']} | {avg:.1f} | "
                         + " | ".join(_pct(h[k]["excess"]) for k in HORIZONS)
                         + f" | {_pct(h[3]['hit_rate'], 0)} | {_pct(h[12]['hit_rate'], 0)} |")
    lines += ["", "## Monthly strategy (hold the shortlist one month, cash when empty)", "",
              "| variant | policy | months | with picks | CAGR | universe CAGR | max drawdown | universe max DD | turnover |",
              "|---|---|---|---|---|---|---|---|---|"]
    for name, by_policy in results.items():
        for policy, s in by_policy.items():
            m = s["monthly"]
            lines.append(f"| {name} | {policy} | {m['months']} | {m['months_with_picks']} | {_pct(m['cagr'])} | "
                         f"{_pct(m['universe_cagr'])} | {_pct(m['max_drawdown'])} | {_pct(m['universe_max_drawdown'])} | "
                         f"{_pct(m['turnover'], 0)} |")
    lines += ["", "## Halves (3m and 12m excess; a screen that works in one half only is flagged)", "",
              "| variant | policy | split | 3m first | 3m second | 12m first | 12m second | flag |",
              "|---|---|---|---|---|---|---|---|"]
    for name, by_policy in results.items():
        for policy, s in by_policy.items():
            a, b = s["halves"][3], s["halves"][12]
            flag = "one half only" if a["one_half_only"] or b["one_half_only"] else ""
            lines.append(f"| {name} | {policy} | {a['split_date'] or '-'} | {_pct(a['first'])} | {_pct(a['second'])} | "
                         f"{_pct(b['first'])} | {_pct(b['second'])} | {flag} |")
    if "factors" in meta:
        lines += [""] + attribution.render(meta["factors"], meta.get("attribution"))[:-1]
    leak = meta.get("leak_check")
    lines += ["", "## Checks", ""]
    if leak:
        lines.append(f"- Leak check ({leak['variant']}, 3m excess): real {_pct(leak['real'])}, leaky "
                     f"{_pct(leak['leaky'])}. {'PASS: the harness rewards look-ahead, so it can detect it.' if leak['passed'] else 'FAIL: the leaky version did not score better; results cannot be told apart from look-ahead.'}")
    lines.append(f"- Survivorship gap: {_pct(meta.get('survivorship_gap'))} of active non-financial filers "
                 "had no price on an average date (mostly later delisted). The picks and the benchmark both lack "
                 "them, so the bias can go either way; the gap bounds no result (M13 item 9).")
    exit_gaps = {n: s["horizons"][3]["exit_gaps"] for n, by in results.items() for p, s in by.items()
                 if p == "as_first_reported"}
    lines.append(f"- Picks that stopped trading inside the 3m window (exit at last close): {exit_gaps}.")
    breaks = {n: s["horizons"][3]["price_breaks"] for n, by in results.items() for p, s in by.items()
              if p == "as_first_reported"}
    lines.append(f"- Picks left out of the 3m figures because the price series broke (10x in a day, or a ticker change): {breaks}.")
    lines.append(f"- Universe and picks: names with a close of at least ${MIN_PRICE:g} on the rebalance date.")
    cov = meta.get("sic_coverage")
    if cov:
        shares = [c["unknown_share"] for c in cov if c["unknown_share"] is not None]
        lines.append(f"- SIC as of each date (M13 item 3): unknown for {_pct(sum(shares) / len(shares) if shares else None)} "
                     "of the investable priced cohort on an average date, left out of picks and universe alike (an "
                     "eligibility rule; its effect can go either way). Separate from the survivorship gap. Per month "
                     "(unknown of priced; known non-financial; known financial or shell):")
        lines += [f"  - {c['as_of']}: {c['unknown']} of {c['priced']} unknown ({_pct(c['unknown_share'])}); "
                  f"{c['known_nonfinancial']}; {c['known_excluded']}" for c in cov]
    else:
        lines.append("- SIC codes are today's (financial and shell exclusion), for every month.")
    if meta.get("lineage"):
        lines.append("- Issuer lineage (M13 item 3): a successor reads its predecessor's facts, and the predecessor "
                     "leaves the universe, from each reviewed edge's activation date (src/db/lineage.py). Before "
                     "it, the successor's prices (today's ticker map) have no facts: a coverage limit, not filled.")
    unmeasured = {n: (s["horizons"][3]["unmeasured_dates"], s["monthly"]["months_unmeasured"])
                  for n, by in results.items() for p, s in by.items() if p == "as_first_reported"}
    lines.append(f"- Dates left out because a pick's return was unknown (3m dates, 1m strategy months): {unmeasured}.")
    lines += ["", "## Variants", ""]
    for name, f in meta.get("variants", {}).items():
        lines.append(f"- `{name}`: {json.dumps(asdict(f), sort_keys=True)}")
    return "\n".join(lines) + "\n"


def write_report(md: str, run_date: date, reports_dir: Path, vault_dir: Path | None) -> tuple[Path, Path | None]:
    name = f"backtest-{run_date.isoformat()}"
    path = reports_dir / f"{name}.md"
    atomic_write(path, md)
    note = None
    if vault_dir:
        note = vault_dir / "Reports" / f"{name}.md"
        upsert_note(note, {"type": "backtest", "run_date": run_date.isoformat(),
                           "report": f"reports/{name}.md", "tags": ["backtest"]}, md)
    return path, note


def run(con: duckdb.DuckDBPyConnection, start: date, end: date, cache_dir: Path, cost_bps: float = 50,
        leak_check: bool = True, progress: Callable[[str, date, bool], None] | None = None,
        factors: Snapshot | None = None, sic: SicMode = "today", lineage: bool = False) -> tuple[str, dict]:
    if sic != "today" and not con.execute("SELECT 1 FROM filing_sic LIMIT 1").fetchall():
        raise RuntimeError(f"sic={sic} needs SIC readings in filing_sic (ingest fsn at parser 2); none are loaded")
    dates = month_ends(start, end)
    policies: list[Policy] = ["as_first_reported"] + (["leaky_period_end"] if leak_check else [])
    results: dict[str, dict[str, dict]] = {}
    for policy in policies:
        snapshots(con, dates, policy, cache_dir,
                  progress=(lambda d, c, p=policy: progress(p, d, c)) if progress else None, sic=sic, lineage=lineage)
        files = [str(_snapshot_dir(cache_dir, policy, sic, lineage) / f"metrics-{d.isoformat()}.parquet") for d in dates]
        con.execute(f"CREATE OR REPLACE TEMP TABLE bt_snap AS SELECT * FROM read_parquet({files})")
        with lineage_scope(con, lineage):      # forward returns read the copied series (price lineage)
            panel = holding_sql(f"({panel_sql('bt_snap', lineage=True)})") if lineage else panel_sql('bt_snap')
            con.execute(f"CREATE OR REPLACE TEMP TABLE bt_panel AS {panel}")
        for name, f in VARIANTS.items():
            con.execute(f"CREATE OR REPLACE TEMP TABLE bt_ranked AS {rank_sql(f, 'bt_panel')}")
            results.setdefault(name, {})[policy] = evaluate(con, "bt_ranked", cost_bps)
    leak = None
    if leak_check:
        real = results[LEAK_VARIANT]["as_first_reported"]["horizons"][3]["excess"]
        leaky = results[LEAK_VARIANT]["leaky_period_end"]["horizons"][3]["excess"]
        leak = {"variant": LEAK_VARIANT, "real": real, "leaky": leaky,
                "passed": real is not None and leaky is not None and leaky > real}
    attr = ({name: attribution.attribute(by["as_first_reported"]["series"], factors)
             for name, by in results.items()} if factors else None)
    meta = {"run_date": date.today(), "start": dates[0], "end": dates[-1], "cost_bps": cost_bps,
            "survivorship_gap": survivorship_gap(con, dates), "leak_check": leak, "variants": VARIANTS,
            "sic": sic, "sic_coverage": sic_coverage(con, dates, lineage, sic) if sic != "today" else None, "lineage": lineage,
            "factors": factors, "attribution": attr}
    return render_report(results, meta), {"results": results, "meta": meta}
