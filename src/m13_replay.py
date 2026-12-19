"""M13 item 3 replay (reports/m13-3-replay-note-2026-12-03.md and its amendment), on one read-only copy.

Six modes, each on all five backtest variants, each with its own snapshot folder:

- `today`: today's SIC, no lineage (the M13 baseline's rules on this copy);
- `sic_as_of`, `sic_as_of+lineage`: SIC dated by its zip's publication (strict). No reading is
  public before 2020-12-22, so these are scored only on the common window from `strict_start`;
  earlier months are unmeasurable (no SIC known), never empty;
- `sic_as_filed`, `sic_as_filed+lineage`: SIC dated by its filing (item 3c);
- `lineage`: today's SIC with reviewed issuer lineage.

`sic_as_filed+lineage` is the point-in-time mode (PRIMARY), fixed before any return is read.
Every mode except the strict ones is scored on the full calendar and on the common window; mode
effects are compared only within one copy. The statistics are src/m13.py's (block bootstrap,
mature months, measured / empty / unmeasured / immature)."""
from __future__ import annotations

from datetime import date
from pathlib import Path

import duckdb

from src import backtest, m13
from src.db.lineage import ACTIVE_FROM_SQL, lineage_scope
from src.db.queries import sic_as_of_sql
from src.screen import rank_sql

MODES = {"today": ("today", False), "sic_as_of": ("as_of", False), "sic_as_filed": ("as_filed", False),
         "lineage": ("today", True), "sic_as_of+lineage": ("as_of", True), "sic_as_filed+lineage": ("as_filed", True)}
PRIMARY = "sic_as_filed+lineage"
STRICT = "as_of"
POLICY = "as_first_reported"
START, END, STRICT_START = date(2012, 1, 31), date(2026, 10, 31), date(2020, 12, 31)
PORCH = 1784535


def check_coverage(coverage: dict[str, list[dict]], strict_start: date) -> None:
    """Refuse a copy whose SIC input cannot support the note (review C3). Strict (zip-dated) SIC:
    no SIC may be known before the common window, or dropping those months would hide data; and
    every priced month in the window must know some SIC. Filing-dated SIC: every priced month of
    the calendar must know some SIC. A priced month with none would score as an empty strategy
    month when it is unmeasurable."""
    for key, rows in coverage.items():
        strict = key.split("+")[0] == STRICT
        for r in rows:
            known = r["priced"] - r["unknown"]
            if strict and r["as_of"] < strict_start and known > 0:
                raise ValueError(f"{key}: SIC is known on {r['as_of']}, before the common window; "
                                 "the note's window is wrong for this copy")
            if (not strict or r["as_of"] >= strict_start) and r["priced"] and not known:
                raise ValueError(f"{key}: no SIC is known on {r['as_of']} for {r['priced']} priced companies; "
                                 "the copy's SIC input is incomplete")


def pick_moves(base: dict, here: dict, since: date | None = None) -> dict:
    """Per month, the (cik, ticker) picks a mode adds to or removes from the `today` mode. With
    since, only months on or after it: a strict mode cannot evaluate earlier months (review C2)."""
    out = {}
    for a in sorted(set(base) | set(here)):
        if since is not None and a < since:
            continue
        b, h = {tuple(x) for x in base.get(a, [])}, {tuple(x) for x in here.get(a, [])}
        if b != h:
            out[a] = {"added": sorted(h - b), "removed": sorted(b - h)}
    return out


def to_jsonable(o):
    """Dates as ISO strings, in keys too (review C1): json's default= reaches values only."""
    if isinstance(o, dict):
        return {(k.isoformat() if isinstance(k, date) else k): to_jsonable(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [to_jsonable(v) for v in o]
    if isinstance(o, date):
        return o.isoformat()
    return o


def edges(con: duckdb.DuckDBPyConnection) -> list[dict]:
    """Each lineage edge with the day it can first apply (before the class and quote checks)."""
    cols = ("predecessor_cik", "successor_cik", "effective", "succession_filed", "cover_filed", "active_from")
    rows = con.execute(f"""SELECT predecessor_cik, successor_cik, effective, succession_filed, cover_filed,
                                  {ACTIVE_FROM_SQL} FROM issuer_lineage l ORDER BY 1, 2""").fetchall()
    return [dict(zip(cols, r)) for r in rows]


def replay(con: duckdb.DuckDBPyConnection, start: date = START, end: date = END, cache_dir: Path | str = "cache",
           strict_start: date = STRICT_START, cost_bps: float = 50, draws: int = m13.DRAWS,
           mature_through: date = m13.MATURE_THROUGH) -> dict:
    if not con.execute("SELECT 1 FROM filing_sic LIMIT 1").fetchall():
        raise ValueError("the copy has no SIC readings in filing_sic: take it after ingest fsn")
    cache_dir = Path(cache_dir)
    dates = backtest.month_ends(start, end)
    common = [d for d in dates if d >= strict_start]
    res = {"dates": [dates[0], dates[-1]], "common": [common[0], common[-1]], "policy": POLICY,
           "mature_through": mature_through, "cost_bps": cost_bps, "draws": draws, "primary": PRIMARY,
           "provenance": m13.provenance(con),
           "fsn": {"fsn_files": con.execute("SELECT count(*) FROM fsn_files").fetchall()[0][0],
                   "fsn_sic_files": con.execute("SELECT count(*) FROM fsn_sic_files").fetchall()[0][0],
                   "filing_sic": dict(zip(("rows", "ciks", "first_known_at", "last_known_at", "first_filed"),
                                          con.execute("SELECT count(*), count(DISTINCT cik), min(known_at), "
                                                      "max(known_at), min(filed) FROM filing_sic").fetchall()[0]))},
           # Measured with today's tickers and classification over the full calendar: an upward
           # bias risk on every number, not a guaranteed bound.
           "survivorship_gap": backtest.survivorship_gap(con, dates),
           "edges": edges(con),
           "sic_coverage": {f"{s}{'+lineage' if lin else ''}": backtest.sic_coverage(con, dates, lin, s)
                            for s in ("as_of", "as_filed") for lin in (False, True)},
           "porch_sic": {s: {d: (con.execute(f"SELECT sic FROM ({sic_as_of_sql(s)}) WHERE cik = {PORCH}",
                                             {"as_of": d}).fetchall() or [[None]])[0][0] for d in dates}
                         for s in ("as_of", "as_filed")},
           "modes": {}, "picks": {}, "moves": {}, "porch": {}}
    check_coverage(res["sic_coverage"], strict_start)

    for mode, (sic, lineage) in MODES.items():
        backtest.snapshots(con, dates, POLICY, cache_dir, sic=sic, lineage=lineage)
        files = [str(backtest._snapshot_dir(cache_dir, POLICY, sic, lineage) / f"metrics-{d.isoformat()}.parquet")
                 for d in dates]
        con.execute(f"CREATE OR REPLACE TEMP TABLE r_snap AS SELECT * FROM read_parquet({files})")
        with lineage_scope(con, lineage):      # forward returns read the copied series (price lineage)
            con.execute(f"CREATE OR REPLACE TEMP TABLE r_panel AS {backtest.panel_sql('r_snap', lineage=lineage)}")
        res["modes"][mode], res["picks"][mode] = {}, {}
        for v, flt in backtest.VARIANTS.items():
            con.execute(f"CREATE OR REPLACE TEMP TABLE r_rank AS {rank_sql(flt, 'r_panel')}")
            months = m13.months_from_ranked(con, "r_rank", {}, cost_bps, dates, mature_through)
            on_common = [m for m in months if date.fromisoformat(m["as_of"]) >= strict_start]
            strict = sic == STRICT
            res["modes"][mode][v] = {
                "full": None if strict else m13.analyse(months, (), draws)["baseline"],
                "common": m13.analyse(on_common, (), draws)["baseline"],
                "unmeasurable_before_common": len(months) - len(on_common) if strict else 0}
            res["picks"][mode][v] = {a: [[int(c), t] for c, t in p] for a, p in con.execute(
                "SELECT as_of, list([cik::VARCHAR, ticker] ORDER BY cik) FROM r_rank WHERE status = 'shortlist' "
                "GROUP BY 1 ORDER BY 1").fetchall()}
            if v == "default":       # Porch's default status per month; no row: not in the panel
                res["porch"][mode] = dict(con.execute(
                    f"SELECT as_of, status FROM r_rank WHERE cik = {PORCH} ORDER BY 1").fetchall())

    for mode, (sic, _) in MODES.items():
        if mode != "today":
            since = strict_start if sic == STRICT else None
            res["moves"][mode] = {v: pick_moves(res["picks"]["today"][v], res["picks"][mode][v], since)
                                  for v in backtest.VARIANTS}
    return res
