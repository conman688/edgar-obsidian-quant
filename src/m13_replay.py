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
from src.db.lineage import ACTIVE_FROM_SQL
from src.db.queries import sic_as_of_sql
from src.screen import rank_sql

MODES = {"today": ("today", False), "sic_as_of": ("as_of", False), "sic_as_filed": ("as_filed", False),
         "lineage": ("today", True), "sic_as_of+lineage": ("as_of", True), "sic_as_filed+lineage": ("as_filed", True)}
PRIMARY = "sic_as_filed+lineage"
STRICT = "as_of"
POLICY = "as_first_reported"
START, END, STRICT_START = date(2012, 1, 31), date(2026, 10, 31), date(2020, 12, 31)
PORCH = 1784535


def _check_strict_window(coverage: list[dict], strict_start: date) -> None:
    """The window is fixed in the note. Refuse a copy where the strict mode knows a SIC earlier:
    those months would be measurable and dropping them would hide data."""
    early = [r["as_of"] for r in coverage if r["as_of"] < strict_start and r["priced"] - r["unknown"] > 0]
    if early:
        raise ValueError(f"strict SIC is known before the common window ({early[0]}); the note's window is wrong for this copy")


def edges(con: duckdb.DuckDBPyConnection) -> list[dict]:
    """Each lineage edge with the day it can first apply (before the class and quote checks)."""
    cols = ("predecessor_cik", "successor_cik", "effective", "succession_filed", "cover_filed", "active_from")
    rows = con.execute(f"""SELECT predecessor_cik, successor_cik, effective, succession_filed, cover_filed,
                                  {ACTIVE_FROM_SQL} FROM issuer_lineage l ORDER BY 1, 2""").fetchall()
    return [dict(zip(cols, r)) for r in rows]


def replay(con: duckdb.DuckDBPyConnection, start: date = START, end: date = END, cache_dir: Path | str = "cache",
           strict_start: date = STRICT_START, cost_bps: float = 50, draws: int = m13.DRAWS,
           mature_through: date = m13.MATURE_THROUGH) -> dict:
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
    for key in ("as_of", "as_of+lineage"):
        _check_strict_window(res["sic_coverage"][key], strict_start)

    for mode, (sic, lineage) in MODES.items():
        backtest.snapshots(con, dates, POLICY, cache_dir, sic=sic, lineage=lineage)
        files = [str(backtest._snapshot_dir(cache_dir, POLICY, sic, lineage) / f"metrics-{d.isoformat()}.parquet")
                 for d in dates]
        con.execute(f"CREATE OR REPLACE TEMP TABLE r_snap AS SELECT * FROM read_parquet({files})")
        con.execute(f"CREATE OR REPLACE TEMP TABLE r_panel AS {backtest.panel_sql('r_snap')}")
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

    for mode in MODES:
        if mode == "today":
            continue
        res["moves"][mode] = {}
        for v in backtest.VARIANTS:
            base, here = res["picks"]["today"][v], res["picks"][mode][v]
            moves = {}
            for a in sorted(set(base) | set(here)):
                b, h = {tuple(x) for x in base.get(a, [])}, {tuple(x) for x in here.get(a, [])}
                if b != h:
                    moves[a] = {"added": sorted(h - b), "removed": sorted(b - h)}
            res["moves"][mode][v] = moves
    return res
