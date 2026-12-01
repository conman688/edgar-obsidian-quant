"""M13 item 1: backtest power and signal ablation, as pre-registered
(reports/m13-preregistration-2026-11-30.md, with the dated pre-run note of 2026-12-01).

The statistics here are the plan's, checked number for number against Codex's independent oracle
(tests/fixtures/m13/bootstrap_expected.json):

- A month is measured (picks, and every pick's and the benchmark's 12-month return known), empty
  (no pick), unmeasured (a pick or the benchmark unknown) or immature (12 months not passed).
- E: the mean over measured months of (equal-weight net pick return - benchmark). H: picks
  beating the benchmark over all picks of measured months.
- The calendar is the mature months, each kept in place. A moving-block bootstrap draws
  ceil(n / 12) starts of 12-month blocks, uniform over the n - 11 starts, not circular, and cuts
  the joined blocks to n months (NumPy default_rng, seed 20261130, 10,000 draws). A resample
  with no measured month is dropped and counted.
- Ablation: D = E(default minus the signal) - E(default) on the same resamples; a resample
  where either side has no measured month is dropped. One-sided p = (1 + #{D* <= 0}) / (1 + valid).
  Holm at 0.05 across the eligible signals; a signal helps only if Holm rejects and D > 0.

Nothing here writes to the database: the panel comes from backtest snapshots (Parquet) and
temporary tables, so a read-only copy is enough.
"""
from __future__ import annotations

import hashlib
import json
from datetime import date, timedelta
from math import ceil
from statistics import mean

import duckdb
import numpy as np

from src.backtest import VARIANTS
from src.db.queries import EVENT_ITEMS, index_known_sql
from src.screen import informational_sql, rank_sql

BLOCK, DRAWS, SEED, ALPHA = 12, 10_000, 20261130, 0.05
SIGNALS = ("going_concern", "late_filing", "8k_red_flag", "cluster_sell", "new_13d")
RED_FLAG_ITEMS = ("4.01", "4.02", "2.06", "3.01")
RED_FLAGS = tuple(EVENT_ITEMS[i][0] for i in RED_FLAG_ITEMS)
MIN_KNOWN_SHARE, MIN_POSITIVE_MONTHS = 0.75, 5
TOP_N = 5


# ---- statistics (steps 4 and 5) -----------------------------------------------------------

def observations(months: list[dict], exclusion: str | None = None) -> tuple[dict, dict]:
    """Per measured month index: (excess, hits, picks); and the count of each state. With an
    exclusion, a pick whose label for it is True is dropped (unknown, None, is kept)."""
    counts = dict(measured=0, empty=0, unmeasured=0, immature=0)
    stats = {}
    for i, m in enumerate(months):
        picks = [p["return_net"] for p in m["picks"]
                 if exclusion is None or p["signals"].get(exclusion) is not True]
        bench = m["benchmark"]
        if not m["mature"]:
            counts["immature"] += 1
        elif not picks:
            counts["empty"] += 1
        elif bench is None or None in picks:
            counts["unmeasured"] += 1
        else:
            counts["measured"] += 1
            stats[i] = (mean(picks) - bench, sum(p > bench for p in picks), len(picks))
    return stats, counts


def estimate(stats: dict, indices) -> tuple[float, float] | None:
    measured = [stats[i] for i in indices if i in stats]
    if not measured:
        return None
    excess, hits, picks = zip(*measured)
    return mean(excess), sum(hits) / sum(picks)


def resamples(n: int, draws: int = DRAWS, seed: int = SEED, block: int = BLOCK) -> tuple[np.ndarray, list]:
    starts = np.random.default_rng(seed).integers(0, n - block + 1, size=(draws, ceil(n / block)))
    return starts, [[i for s in row for i in range(s, s + block)][:n] for row in starts.tolist()]


def analyse(months: list[dict], signals: tuple[str, ...], draws: int = DRAWS, seed: int = SEED) -> dict:
    """Step 4 for the baseline, step 5 for each signal in `signals` (the eligible family)."""
    n = sum(m["mature"] for m in months)
    stats, states = observations(months)
    base_point = estimate(stats, range(n))
    starts, idx = resamples(n, draws, seed)
    base = [estimate(stats, ix) for ix in idx]
    valid = [b for b in base if b is not None]
    ci = np.percentile(valid, [2.5, 97.5], axis=0).T.tolist() if valid else [[None, None], [None, None]]
    out = {"settings": {"block_months": BLOCK, "draws": draws, "seed": seed, "mature_months": n,
                        "start_indices_first_five": starts[:5].tolist()},
           "baseline": {"states": states, "E": base_point[0] if base_point else None,
                        "H": base_point[1] if base_point else None, "E_ci95": ci[0], "H_ci95": ci[1],
                        "valid": len(valid), "dropped": draws - len(valid)},
           "ablations": {}}
    for s in signals:
        vstats, vstates = observations(months, s)
        point = estimate(vstats, range(n))
        diff = []
        for ix, b in zip(idx, base):
            after = estimate(vstats, ix)
            if b is not None and after is not None:
                diff.append(after[0] - b[0])
        nonpos = sum(d <= 0 for d in diff)
        out["ablations"][s] = {
            "states": vstates, "E": point[0] if point else None, "H": point[1] if point else None,
            "D": (point[0] - base_point[0]) if point and base_point else None,
            "paired_valid": len(diff), "paired_dropped": draws - len(diff), "D_star_nonpositive": nonpos,
            "p": (1 + nonpos) / (1 + len(diff)),
            "bonferroni_lower": float(np.percentile(diff, 100 * ALPHA / len(signals))) if diff else None}
    holm(out["ablations"])
    return out


def holm(ablations: dict) -> None:
    """Holm's step-down adjusted p across the family, in place; `helps` needs D > 0 as well."""
    m, adj = len(ablations), 0.0
    for pos, (_, r) in enumerate(sorted(ablations.items(), key=lambda kv: kv[1]["p"])):
        adj = min(1.0, max(adj, (m - pos) * r["p"]))
        r["holm_p"] = adj
        r["helps"] = r["D"] is not None and r["D"] > 0 and adj <= ALPHA


def eligibility(months: list[dict], signal: str, source_ok: bool, reason: str = "") -> tuple[bool, str]:
    """Step 5's gate, fixed before any return is read: the source known on every month (source_ok,
    decided outside from coverage evidence), at least 75% of default's pick-months with every
    pick's label known, and at least 5 pick-months with a positive pick."""
    if not source_ok:
        return False, reason or "source coverage not proved"
    pm = [m for m in months if m["mature"] and m["picks"]]
    if not pm:
        return False, "no pick-months"
    known = sum(all(p["signals"].get(signal) is not None for p in m["picks"]) for m in pm) / len(pm)
    pos = sum(any(p["signals"].get(signal) is True for p in m["picks"]) for m in pm)
    if known < MIN_KNOWN_SHARE:
        return False, f"known on {known:.0%} of pick-months (< 75%)"
    if pos < MIN_POSITIVE_MONTHS:
        return False, f"positive on {pos} pick-months (< 5)"
    return True, f"known on {known:.0%} of pick-months, positive on {pos}"


def placebo(cik: int, as_of: date, share: float) -> bool:
    """A fixed hash of (cik, as_of): True for about `share` of picks, reported beside the family
    and outside Holm (step 5)."""
    h = int.from_bytes(hashlib.sha256(f"m13-placebo:{cik}:{as_of.isoformat()}".encode()).digest()[:8], "big")
    return h / 2 ** 64 < share


# ---- the panel ----------------------------------------------------------------------------

def routine_known_sql(as_of: date, window_days: int = 90) -> str:
    """Form 4 coverage for cluster_sell (pre-run note 2026-12-01): the sales window and the routine
    history behind it, from Jan 1 three years before the window's first year (insider_sells_sql)
    to as_of - 1."""
    since = date((as_of - timedelta(days=window_days)).year - 3, 1, 1)
    lookback = ((as_of - timedelta(days=1)) - since).days
    return index_known_sql("form4", lookback, end_lag_days=1, missing_in_window=True)


def labels(con: duckdb.DuckDBPyConnection, ranked: str, as_of: date, insider_window_days: int = 90) -> dict:
    """{cik: {signal: True | False | None}} for `ranked`'s shortlist on as_of. None is unknown.
    late_filing and 8k_red_flag are known only with index evidence (step 5's per-pick check), which
    the caller supplies; here they carry the positive label alone (True or None)."""
    rows = con.execute(f"""
        WITH i AS ({informational_sql(f"SELECT * FROM {ranked} WHERE as_of = $as_of AND status = 'shortlist'",
                                      insider_window_days)})
        SELECT cik, signals, going_concern, holders_13d IS NOT NULL AS has_13d,
               ({routine_known_sql(as_of, insider_window_days)}) AS cluster_known
        FROM i""", {"as_of": as_of}).fetchall()
    out = {}
    for cik, sig, gc, has_13d, cluster_known in rows:
        sig = set(sig or [])
        out[cik] = {
            "going_concern": gc,
            "late_filing": True if "late_filing" in sig else None,
            "8k_red_flag": True if sig & set(RED_FLAGS) else None,
            "cluster_sell": ("cluster_sell" in sig) if cluster_known else None,
            "new_13d": ("new_13d" in sig) if has_13d else None,
        }
    return out


def months_from_ranked(con: duckdb.DuckDBPyConnection, ranked: str, picks_labels: dict, cost_bps: float = 50,
                       horizon: int = 12) -> list[dict]:
    """The oracle's month list from a ranked panel (as_of, cik, status, ret_<h>m, price_break_<h>m):
    the benchmark is every row with a known return (evaluate()'s u); picks are the shortlist, net of
    cost on entry and exit. A month is mature once its return is realized or broken, as in evaluate()."""
    ret, brk = f"ret_{horizon}m", f"price_break_{horizon}m"
    cols = set(con.sql(f"SELECT * FROM {ranked} LIMIT 0").columns)
    broke = f"coalesce({brk}, FALSE)" if brk in cols else "FALSE"
    rows = con.execute(f"""
        SELECT as_of, avg(CAST({ret} AS DOUBLE)) AS u, bool_or({broke}) AS broke,
               list({{'cik': cik, 'r': CAST({ret} AS DOUBLE)}} ORDER BY cik) FILTER (WHERE status = 'shortlist') AS picks
        FROM {ranked} GROUP BY as_of ORDER BY as_of""").fetchall()
    cost = 2 * cost_bps / 1e4
    return [{"as_of": a.isoformat(), "mature": u is not None or bool(b), "benchmark": u,
             "picks": [{"cik": p["cik"], "return_net": None if p["r"] is None else p["r"] - cost,
                        "signals": picks_labels.get((a, p["cik"]), {})} for p in (picks or [])]}
            for a, u, b, picks in rows]


def top_n(con: duckdb.DuckDBPyConnection, ranked_value: str, as_of: date, n: int = TOP_N) -> list[int]:
    """Step 6's breadth list: the n lowest positive ev_ebit of the value shortlist, ties to the lower CIK."""
    return [c for (c,) in con.execute(f"""
        SELECT cik FROM {ranked_value} WHERE as_of = ? AND status = 'shortlist' AND ev_ebit > 0
        ORDER BY ev_ebit, cik LIMIT {int(n)}""", [as_of]).fetchall()]


def forward_record(default_picks: list[int], pick_labels: dict, helped: list[str], top: list[int], *,
                   as_of: date, commit: str, db_sha256: str) -> dict:
    """Step 6's record for one month-end, written before any return is known."""
    candidate = None if not helped else [c for c in default_picks
                                         if not any(pick_labels.get(c, {}).get(s) is True for s in helped)]
    return {"as_of": as_of.isoformat(), "commit": commit, "db_sha256": db_sha256,
            "filters": {"default": repr(VARIANTS["default"]), "value": repr(VARIANTS["value"])},
            "helped": helped, "default": default_picks, "candidate": candidate, "top5": top,
            "labels": {str(c): pick_labels.get(c, {}) for c in default_picks}}


def default_ranked_sql(panel: str) -> str:
    return rank_sql(VARIANTS["default"], panel)


def to_json(result: dict) -> str:
    return json.dumps(result, indent=2, sort_keys=True, default=str)


# ---- the run ------------------------------------------------------------------------------

COMPARISONS = ("value", "insider_fcf")


def open_read_only(path: str) -> duckdb.DuckDBPyConnection:
    """The pre-registered copy, read-only. Its saved macros and calendars must equal this code's:
    the snapshot SQL calls the macros by name and the coverage reads the calendars, and a read-only
    file cannot be re-synced (connect() would write)."""
    from src import config
    from src.db.schema import MIGRATIONS, connect
    con = duckdb.connect(path, read_only=True, config={"memory_limit": config.DB_MEMORY_LIMIT,
                                                        "threads": config.DB_THREADS})
    have = {v for (v,) in con.execute("SELECT version FROM schema_migrations").fetchall()}
    missing = sorted({v for v, _ in MIGRATIONS} - have)
    if missing:
        con.close()
        raise RuntimeError(f"{path}: migrations {missing} of this code are not applied; take the copy "
                           "from the database the deployed code has opened")
    ref = connect(":memory:")
    q_macros = ("SELECT function_name, macro_definition FROM duckdb_functions() "
                "WHERE function_type IN ('macro', 'table_macro') AND NOT internal ORDER BY 1, 2")
    for what, q in (("macros", q_macros), ("market_holidays", "SELECT day FROM market_holidays ORDER BY 1"),
                    ("edgar_holidays", "SELECT day FROM edgar_holidays ORDER BY 1")):
        if con.execute(q).fetchall() != ref.execute(q).fetchall():
            con.close()
            raise RuntimeError(f"{path}: its {what} differ from this code's; take the copy after this code is deployed")
    ref.close()
    return con


def provenance(con: duckdb.DuckDBPyConnection) -> dict:
    """What the copy holds, recorded in the report before scoring (Codex 2026-12-01): its schema,
    Form 4 coverage and loads, cover-page reads, and the newest close."""
    q = lambda sql: con.execute(sql).fetchall()
    return {
        "migrations": [v for (v,) in q("SELECT version FROM schema_migrations ORDER BY 1")],
        "form4_quarters": {"n": q("SELECT count(*) FROM form4_quarters")[0][0],
                           "by_source": dict(q("SELECT source, count(*) FROM form4_quarters GROUP BY 1 ORDER BY 1")),
                           "first": q("SELECT min(quarter) FROM form4_quarters")[0][0],
                           "last": q("SELECT max(quarter) FROM form4_quarters")[0][0]},
        "form4_filings_by_status": dict(q("SELECT status, count(*) FROM form4_filings GROUP BY 1 ORDER BY 1")),
        "security_reads": [list(r) for r in q("SELECT parser, status, count(*) FROM security_reads GROUP BY 1, 2 ORDER BY 1, 2")],
        "max_price_date": str(q("SELECT max(price_date) FROM prices")[0][0]),
    }


def source_coverage(con: duckdb.DuckDBPyConnection, dates: list[date], evidence: dict[str, bool]) -> dict:
    """Per signal: whether the source is known on every date, and from which date it is known to
    the end. late_filing and 8k_red_flag need index evidence (step 5's completeness check against
    form.idx), passed in `evidence`; absent, they are unproved (Codex, 2026-12-01)."""
    from src.db.queries import going_concern_coverage_sql, stakes_coverage_sql
    known: dict[str, list[bool]] = {s: [] for s in SIGNALS}
    for d in dates:
        p = {"as_of": d}
        known["going_concern"].append(con.execute(f"SELECT fsn_through IS NOT NULL FROM ({going_concern_coverage_sql()})", p).fetchall()[0][0])
        known["new_13d"].append(bool(con.execute(f"SELECT has_13d FROM ({stakes_coverage_sql()})", p).fetchall()[0][0]))
        known["cluster_sell"].append(bool(con.execute(f"SELECT {routine_known_sql(d)}", p).fetchall()[0][0]))
    out = {}
    for s in SIGNALS:
        if s in ("late_filing", "8k_red_flag"):
            ok = bool(evidence.get(s))
            out[s] = {"all": ok, "from": dates[0].isoformat() if ok else None,
                      "reason": "" if ok else "index evidence (form.idx completeness, per quarter and per pick) not supplied"}
            continue
        k = known[s]
        first = next((i for i in range(len(k)) if all(k[i:])), None)
        out[s] = {"all": all(k), "from": dates[first].isoformat() if first is not None else None,
                  "reason": "" if all(k) else f"source not known on every month (known from {dates[first] if first is not None else 'never'})"}
    return out


def run(con: duckdb.DuckDBPyConnection, start: date, end: date, cache_dir, cost_bps: float = 50,
        evidence: dict[str, bool] | None = None, draws: int = DRAWS) -> dict:
    """Steps 4 and 5 on one read-only copy. Returns everything the report shows."""
    from pathlib import Path
    from statistics import median

    from src.backtest import month_ends, panel_sql, snapshots
    dates = month_ends(start, end)
    cache = Path(cache_dir)
    snapshots(con, dates, "as_first_reported", cache)
    files = [str(cache / "as_first_reported" / f"metrics-{d.isoformat()}.parquet") for d in dates]
    con.execute(f"CREATE OR REPLACE TEMP TABLE m13_snap AS SELECT * FROM read_parquet({files})")
    con.execute(f"CREATE OR REPLACE TEMP TABLE m13_panel AS {panel_sql('m13_snap')}")
    for name in ("default",) + COMPARISONS:
        con.execute(f"CREATE OR REPLACE TEMP TABLE m13_rk_{name} AS {rank_sql(VARIANTS[name], 'm13_panel')}")
    pick_labels = {(d, c): lab for d in dates for c, lab in labels(con, "m13_rk_default", d).items()}
    months = months_from_ranked(con, "m13_rk_default", pick_labels, cost_bps)
    coverage = source_coverage(con, dates, evidence or {})
    gate = {s: eligibility(months, s, coverage[s]["all"], coverage[s]["reason"]) for s in SIGNALS}
    family = tuple(s for s in SIGNALS if gate[s][0])
    # The placebo drops about the median signal's share of picks (step 5), outside the family.
    picks = [p for m in months if m["mature"] for p in m["picks"]]
    shares = [sum(p["signals"].get(s) is True for p in picks) / len(picks) if picks else 0.0 for s in SIGNALS]
    share = median(shares)
    for m in months:
        for p in m["picks"]:
            p["signals"]["placebo"] = placebo(p["cik"], date.fromisoformat(m["as_of"]), share)
    main = analyse(months, family, draws=draws)
    plac = analyse(months, ("placebo",), draws=draws)["ablations"]["placebo"] if share > 0 else None
    comps = {n: analyse(months_from_ranked(con, f"m13_rk_{n}", {}, cost_bps), (), draws=draws)["baseline"]
             for n in COMPARISONS}
    return {"dates": [dates[0].isoformat(), dates[-1].isoformat()], "cost_bps": cost_bps,
            "provenance": provenance(con), "coverage": coverage,
            "eligibility": {s: {"eligible": ok, "why": why} for s, (ok, why) in gate.items()},
            "family": list(family), "placebo_share": share, "placebo": plac, "default": main,
            "comparisons": comps, "helped": [s for s in family if main["ablations"][s]["helps"]]}


def render(result: dict, meta: dict) -> str:
    """The report: every variant and signal tried, with its numbers or why it was not tested."""
    pct = lambda x: "n/a" if x is None else f"{x:.1%}"
    b = result["default"]["baseline"]
    lines = [f"# M13 item 1: power and ablation ({meta['run_date']})", "",
             f"Plan: reports/m13-preregistration-2026-11-30.md and reports/m13-prerun-note-2026-12-01.md. "
             f"Code {meta['commit']}; data {meta['db']} (sha256 {meta['db_sha256']}), read-only. "
             f"Policy as_first_reported, 12-month horizon, {result['cost_bps']:g} bps one way, "
             f"rebalance months {result['dates'][0]} to {result['dates'][1]}.", "",
             "Every number here is an upper bound: the universe has survivorship bias (see the backtest report's gap).", "",
             f"Copy provenance: migrations {result['provenance']['migrations'][-3:]} (last three), Form 4 quarters "
             f"{result['provenance']['form4_quarters']['first']} to {result['provenance']['form4_quarters']['last']}, "
             f"cover reads {result['provenance']['security_reads']}, newest close {result['provenance']['max_price_date']}.", "",
             "## Step 4: default", "",
             "| | E (mean 12m excess) | 95% interval | H (hit rate) | 95% interval |", "|---|---|---|---|---|",
             f"| default | {pct(b['E'])} | {pct(b['E_ci95'][0])} to {pct(b['E_ci95'][1])} | {pct(b['H'])} | "
             f"{pct(b['H_ci95'][0])} to {pct(b['H_ci95'][1])} |"]
    for n, c in result["comparisons"].items():
        lines.append(f"| {n} (comparison) | {pct(c['E'])} | {pct(c['E_ci95'][0])} to {pct(c['E_ci95'][1])} | "
                     f"{pct(c['H'])} | {pct(c['H_ci95'][0])} to {pct(c['H_ci95'][1])} |")
    s = b["states"]
    lines += ["", f"Months: {s['measured']} measured, {s['empty']} empty, {s['unmeasured']} unmeasured, "
              f"{s['immature']} immature. Resamples without a measured month: {b['dropped']} of "
              f"{result['default']['settings']['draws']}. The measured months are not independent observations.", "",
              "## Step 5: signals", "", "| Signal | Tested | Why | D | Bonferroni lower | p | Holm p | Helps |",
              "|---|---|---|---|---|---|---|---|"]
    for sig in SIGNALS:
        e = result["eligibility"][sig]
        a = result["default"]["ablations"].get(sig)
        if a:
            lines.append(f"| {sig} | yes | {e['why']} | {pct(a['D'])} | {pct(a['bonferroni_lower'])} | "
                         f"{a['p']:.4f} | {a['holm_p']:.4f} | {'yes' if a['helps'] else 'no'} |")
        else:
            lines.append(f"| {sig} | no | {e['why']} | | | | | |")
    p = result["placebo"]
    lines += ["", f"Placebo (outside the family, share {result['placebo_share']:.1%}): "
              + ("not run: no signal is positive on any pick" if p is None else
                 f"D {pct(p['D'])}, p {p['p']:.4f}"), "",
              "## Step 6", "", f"Followed forward: default; top-5 by EV/EBIT for breadth; "
              + (f"candidate = default minus {', '.join(result['helped'])}." if result["helped"] else "no candidate (no signal helped).")]
    return "\n".join(lines) + "\n"
