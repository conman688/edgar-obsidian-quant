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

from src import nt8k_check, sectors
from src.backtest import VARIANTS
from src.db.queries import EVENT_ITEMS, STAKE_RECENT_DAYS, index_known_sql
from src.ingestion.macro import forward_macro
from src.screen import informational_sql, rank_sql

BLOCK, DRAWS, SEED, ALPHA = 12, 10_000, 20261130, 0.05
SIGNALS = ("going_concern", "late_filing", "8k_red_flag", "cluster_sell", "new_13d", "low_insider_stake")
# low_insider_stake (reports/m13-stake-plan-2026-12-06.md): the largest officer or director stake
# below this share of shares outstanding is positive. Fixed by the plan, never tuned.
LOW_STAKE = 0.10
RED_FLAG_ITEMS = ("4.01", "4.02", "2.06", "3.01")
RED_FLAGS = tuple(EVENT_ITEMS[i][0] for i in RED_FLAG_ITEMS)
MIN_KNOWN_SHARE, MIN_POSITIVE_PICKS = 0.75, 5
# The pre-registered calendar: rebalance month-ends from START; mature (12 months passed) through
# MATURE_THROUGH, every month kept in place whatever the snapshot holds (Codex C1).
START, MATURE_THROUGH = date(2012, 1, 31), date(2025, 10, 31)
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
    if n < BLOCK:
        raise ValueError(f"{n} mature months: the block bootstrap needs at least {BLOCK}")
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


def mature_picks(months: list[dict]) -> list[dict]:
    return [p for m in months if m["mature"] for p in m["picks"]]


def entry_sensitivity(record: list[dict], next_close: list[dict], draws: int = DRAWS, seed: int = SEED, *,
                      common: tuple[list[dict], list[dict]] | None = None, coverage: dict | None = None) -> dict:
    """ROADMAP M13 item 10 fix 7, a sensitivity in the step 5 report, never the method of record:
    the default with every pick and the benchmark bought at the first close after the as_of close
    (`next_close`) instead of at it (`record`). The two month lists must hold the same picks; only
    returns differ. E and H use step 4's statistics and resamples.

    The unpaired change also moves with coverage: a benchmark member or a pick whose next close
    falls outside its window has no return under next_close (review C1). So the result reports
    that coverage (`coverage`, from entry_coverage; months measured under each rule), and a paired
    estimate on common support (`common`: both month lists rebuilt from common_support_sql, only
    the returns known under both rules), where only the entry price differs."""
    keys = lambda ms: [(m["as_of"], [p["cik"] for p in m["picks"]]) for m in ms]
    assert keys(record) == keys(next_close), "entry timing changed the picks"
    base = analyse(next_close, (), draws=draws, seed=seed)["baseline"]
    n = sum(m["mature"] for m in record)
    rec_stats, rec_states = observations(record)
    rec = estimate(rec_stats, range(n))
    pairs = [(a["return_net"], b["return_net"]) for m, x in zip(record, next_close) if m["mature"]
             for a, b in zip(m["picks"], x["picks"])]
    out = {**base,
           "E_change": None if base["E"] is None or rec is None else base["E"] - rec[0],
           "H_change": None if base["H"] is None or rec is None else base["H"] - rec[1],
           "same_picks": True,
           "picks_return_changed": sum(a != b and (a is None or b is None or abs(a - b) > 1e-12) for a, b in pairs),
           "picks_unknown_only_next": sum(a is not None and b is None for a, b in pairs),
           "months_measured_record": rec_states["measured"], "months_measured_next": base["states"]["measured"],
           "coverage": coverage}
    if common is not None:
        assert keys(common[0]) == keys(record) == keys(common[1]), "common support changed the picks"
        (rs, rst), (ns, _) = observations(common[0]), observations(common[1])
        r, x = estimate(rs, range(n)), estimate(ns, range(n))
        out["paired"] = {"months_measured": rst["measured"],
                         "E_record": r and r[0], "E_next": x and x[0], "H_record": r and r[1], "H_next": x and x[1],
                         "E_change": None if r is None or x is None else x[0] - r[0],
                         "H_change": None if r is None or x is None else x[1] - r[1]}
    return out


def common_support_sql(panel: str, other: str) -> str:
    """Review C1: `panel`'s rows with each forward return kept only where `other` (the same rows
    under the other entry rule) knows it too. Status and rank do not read returns, so the picks stay."""
    from src.backtest import HORIZONS
    keep = ", ".join(f"CASE WHEN o.ret_{h}m IS NOT NULL THEN p.ret_{h}m END AS ret_{h}m" for h in HORIZONS)
    return f"SELECT p.* REPLACE ({keep}) FROM {panel} p LEFT JOIN {other} o USING (cik, as_of)"


def entry_coverage(con: duckdb.DuckDBPyConnection, record: str, next_close: str, mature_through: date,
                   horizon: int = 12) -> dict:
    """Review C1: benchmark rows (every ranked row, as months_from_ranked) with a known return under
    each entry rule over the mature months, and how many are known under one rule only."""
    ret = f"ret_{horizon}m"
    a, b, only_a, only_b = con.execute(f"""
        SELECT count(r.x), count(n.x), count_if(r.x IS NOT NULL AND n.x IS NULL), count_if(r.x IS NULL AND n.x IS NOT NULL)
        FROM (SELECT cik, as_of, {ret} AS x FROM {record}) r
        FULL JOIN (SELECT cik, as_of, {ret} AS x FROM {next_close}) n USING (cik, as_of)
        WHERE as_of <= ?""", [mature_through]).fetchone()
    return {"horizon_months": horizon, "benchmark_returns_record": a, "benchmark_returns_next": b,
            "known_only_record": only_a, "known_only_next": only_b}


def eligibility(months: list[dict], signal: str, source_ok: bool, reason: str = "") -> tuple[bool, str]:
    """Step 5's gate, fixed before any return is read, counted over default's picks (one per pick
    and month, Codex C4): the source known on every month (source_ok, from coverage evidence), at
    least 75% of picks with the label known, and at least 5 positive picks."""
    if not source_ok:
        return False, reason or "source coverage not proved"
    picks = mature_picks(months)
    if not picks:
        return False, "no picks"
    known = sum(p["signals"].get(signal) is not None for p in picks)
    pos = sum(p["signals"].get(signal) is True for p in picks)
    msg = f"{known} of {len(picks)} picks known ({known / len(picks):.0%}), {pos} positive picks"
    ok = known / len(picks) >= MIN_KNOWN_SHARE and pos >= MIN_POSITIVE_PICKS
    return ok, msg + ("" if ok else " (needs 75% known and 5 positive)")


def placebo_share(picks: list[dict], family: tuple[str, ...]) -> float | None:
    """The placebo's drop rate: the median positive share among the tested signals (Codex C5).
    None without a tested signal or a pick."""
    from statistics import median
    if not family or not picks:
        return None
    return median(sum(p["signals"].get(s) is True for p in picks) / len(picks) for s in family)


def placebo(cik: int, as_of: date, share: float) -> bool:
    """A fixed hash of (cik, as_of): True for about `share` of picks, reported beside the family
    and outside Holm (step 5)."""
    h = int.from_bytes(hashlib.sha256(f"m13-placebo:{cik}:{as_of.isoformat()}".encode()).digest()[:8], "big")
    return h / 2 ** 64 < share


# ---- the panel ----------------------------------------------------------------------------

def routine_known_sql(as_of: date, window_days: int = 90) -> str:
    """Form 4 coverage for cluster_sell (pre-run note 2026-12-01): the sales window (txn_date >
    as_of - window_days) and the routine history it is matched against, the same calendar months
    in the 3 prior years: from the first day of the window's first month 3 years back, to
    as_of - 1 (Codex C6: the Jan 1 bound of insider_sells_sql loads more than it needs)."""
    first = as_of - timedelta(days=window_days - 1)
    since = date(first.year - 3, first.month, 1)
    lookback = ((as_of - timedelta(days=1)) - since).days
    return index_known_sql("form4", lookback, end_lag_days=1, missing_in_window=True)


def stake_known_sql() -> str:
    """Form 4 coverage for low_insider_stake (stake plan 2026-12-06): complete from as_of - 731
    days through as_of - 1, the window `insider_stake_sql` reads, with no indexed filing of a
    priced company left unloaded in it."""
    return index_known_sql("form4", STAKE_RECENT_DAYS, end_lag_days=1, missing_in_window=True)


def low_stake_label(stake: float | None, note: str | None, known: bool) -> bool | None:
    """Positive below LOW_STAKE, negative from LOW_STAKE to 100%; unknown with Form 4 not complete
    for the window, no holder, or any note (share_class, untrusted_shares, above_100pct)."""
    if not known or stake is None or note is not None:
        return None
    return stake < LOW_STAKE


def labels(con: duckdb.DuckDBPyConnection, ranked: str, as_of: date, insider_window_days: int = 90,
           index: "nt8k_check.IndexCheck | None" = None, use_index: bool = True) -> dict:
    """{cik: {signal: True | False | None}} for `ranked`'s shortlist on as_of. None is unknown.
    late_filing and 8k_red_flag take step 5's per-pick index check (src/nt8k_check.py; `index`,
    or read from con). With no quarter read, or use_index False (step 6: the index feeds only
    step 5), they carry the positive label alone (True or None)."""
    rows = con.execute(f"""
        WITH i AS ({informational_sql(f"SELECT * FROM {ranked} WHERE as_of = $as_of AND status = 'shortlist'",
                                      insider_window_days, checks=False)})
        SELECT cik, signals, going_concern, holders_13d IS NOT NULL AS has_13d,
               ({routine_known_sql(as_of, insider_window_days)}) AS cluster_known,
               top_insider_stake, top_insider_stake_note, ({stake_known_sql()}) AS stake_known
        FROM i""", {"as_of": as_of}).fetchall()
    out = {}
    for cik, sig, gc, has_13d, cluster_known, stake, stake_note, stake_known in rows:
        sig = set(sig or [])
        out[cik] = {
            "going_concern": gc,
            "late_filing": True if "late_filing" in sig else None,
            "8k_red_flag": True if sig & set(RED_FLAGS) else None,
            "cluster_sell": ("cluster_sell" in sig) if cluster_known else None,
            "new_13d": None,          # unproved on this head (Codex C10; see source_coverage)
            "low_insider_stake": low_stake_label(stake, stake_note, stake_known),
        }
    if not use_index:
        return out
    index = index if index is not None else nt8k_check.load(con)
    if index is not None:
        flags = {c: {"late_filing": out[c]["late_filing"] is True, "8k_red_flag": out[c]["8k_red_flag"] is True}
                 for c in out}
        for c, lab in index.labels(con, sorted(out), as_of, flags).items():
            out[c].update(lab)
    return out


def months_from_ranked(con: duckdb.DuckDBPyConnection, ranked: str, picks_labels: dict, cost_bps: float = 50,
                       calendar: list[date] | None = None, mature_through: date = MATURE_THROUGH,
                       horizon: int = 12) -> list[dict]:
    """The oracle's month list on the fixed calendar (Codex C1): every calendar month in place,
    mature when on or before mature_through, whatever the snapshot holds. The benchmark is every
    row with a known return (evaluate()'s u); picks are the shortlist, net of cost on entry and
    exit. A month with no row has no pick (empty when mature)."""
    ret = f"ret_{horizon}m"
    rows = {a: (u, picks) for a, u, picks in con.execute(f"""
        SELECT as_of, avg(CAST({ret} AS DOUBLE)) AS u,
               list({{'cik': cik, 'r': CAST({ret} AS DOUBLE)}} ORDER BY cik) FILTER (WHERE status = 'shortlist') AS picks
        FROM {ranked} GROUP BY as_of""").fetchall()}
    cost = 2 * cost_bps / 1e4
    cal = calendar if calendar is not None else sorted(rows)
    out = []
    for a in cal:
        u, picks = rows.get(a, (None, None))
        out.append({"as_of": a.isoformat(), "mature": a <= mature_through, "benchmark": u,
                    "picks": [{"cik": p["cik"], "return_net": None if p["r"] is None else p["r"] - cost,
                               "signals": picks_labels.get((a, p["cik"]), {})} for p in (picks or [])]})
    return out


def _publish_once(p: "Path", text: str, before_publish=None) -> None:
    """Write p whole or not at all, never replacing an existing file (Codex C6, C8): staged in a
    hidden file beside it and fsynced, then hard-linked into place, which fails if p exists, even
    one another writer finished meanwhile. The staging file is removed either way. `before_publish`
    is called last before the link, and stops it by raising."""
    import os
    import tempfile
    p.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=f".{p.name}.", suffix=".part", dir=p.parent)
    os.close(fd)
    try:
        with open(tmp, "w") as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        if before_publish is not None:
            before_publish()
        os.link(tmp, p)                                    # FileExistsError: a file is there
        dfd = os.open(p.parent, os.O_RDONLY)
        try:
            os.fsync(dfd)
        finally:
            os.close(dfd)
    finally:
        os.unlink(tmp)


def write_forward(record: dict, reports_dir, *, before_publish=None) -> "Path":
    """reports/forward/<as_of>.json, written once: an existing record is never replaced (Codex C8)."""
    from pathlib import Path
    p = Path(reports_dir) / "forward" / f"{record['as_of']}.json"
    _publish_once(p, to_json(record), before_publish)
    return p


def write_benchmark(bench: dict, reports_dir, *, before_publish=None) -> "Path":
    """reports/forward/<as_of>-benchmark.json, written once, before the record (forward criteria,
    "Retention"). A file already there is kept when it is identical (a run that stopped before its
    record, restarted from the same copy) and refused when it differs: membership is never rebuilt."""
    from pathlib import Path
    p = Path(reports_dir) / "forward" / f"{bench['as_of']}-benchmark.json"
    text = to_json(bench)
    try:
        _publish_once(p, text, before_publish)
    except FileExistsError:
        if p.read_text() != text:
            raise RuntimeError(f"{p} exists and differs from this copy's benchmark; it is never replaced")
    return p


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


def summarise_coverage(dates: list[date], flags: list[bool]) -> dict:
    """Known on every month or not; the first month known; and every month unknown after it
    (Codex C6: the first date, with its gaps, not the start of the last unbroken run)."""
    first = next((i for i, f in enumerate(flags) if f), None)
    return {"all": all(flags), "first": dates[first].isoformat() if first is not None else None,
            "gaps": [d.isoformat() for d, f in zip(dates[first:], flags[first:]) if not f] if first is not None else []}


NEW_13D_UNPROVED = ("this run's code checks 13D coverage for the as_of quarter only, not the 3-year stake window "
                    "(#66 is not in it): unproved, not tested (Codex C10)")
INDEX_UNPROVED = ("no dated, verifiable comparison with EDGAR's full-index form.idx (per quarter and per "
                  "pick) exists yet: unproved, not tested")


def source_coverage(con: duckdb.DuckDBPyConnection, dates: list[date],
                    index: "nt8k_check.IndexCheck | None" = None) -> dict:
    """Per signal: known on every date or not, the first date known and the gaps after it.
    late_filing and 8k_red_flag are known by step 5's index check (src/nt8k_check.py), read from
    the database, never from a flag (Codex C3); with no quarter read they stay unproved."""
    from src.db.queries import going_concern_coverage_sql
    known: dict[str, list[bool]] = {"going_concern": [], "cluster_sell": [], "low_insider_stake": []}
    for d in dates:
        p = {"as_of": d}
        known["going_concern"].append(bool(con.execute(f"SELECT fsn_through IS NOT NULL FROM ({going_concern_coverage_sql()})", p).fetchall()[0][0]))
        known["cluster_sell"].append(bool(con.execute(f"SELECT {routine_known_sql(d)}", p).fetchall()[0][0]))
        known["low_insider_stake"].append(bool(con.execute(f"SELECT {stake_known_sql()}", p).fetchall()[0][0]))
    index = index if index is not None else nt8k_check.load(con)
    for s in nt8k_check.SOURCES:
        if index is not None:
            known[s] = [index.month_known(s, d) for d in dates]
    out = {}
    for s in SIGNALS:
        if s in nt8k_check.SOURCES and index is None:
            out[s] = {"all": False, "first": None, "gaps": [], "reason": INDEX_UNPROVED}
            continue
        if s == "new_13d":
            out[s] = {"all": False, "first": None, "gaps": [], "reason": NEW_13D_UNPROVED}
            continue
        c = summarise_coverage(dates, known[s])
        c["reason"] = "" if c["all"] else (f"source not known on every month: first known {c['first']}, "
                                           f"{len(c['gaps'])} unknown months after it" if c["first"] else
                                           "source never known")
        out[s] = c
    return out


def run(con: duckdb.DuckDBPyConnection, start: date, end: date, cache_dir, cost_bps: float = 50,
        draws: int = DRAWS, mature_through: date = MATURE_THROUGH) -> dict:
    """Steps 4 and 5 on one read-only copy, on the fixed calendar month_ends(start, end)."""
    from pathlib import Path

    from src.backtest import month_ends, panel_sql, snapshots
    dates = month_ends(start, end)
    cache = Path(cache_dir)
    snapshots(con, dates, "as_first_reported", cache)
    files = [str(cache / "as_first_reported" / f"metrics-{d.isoformat()}.parquet") for d in dates]
    con.execute(f"CREATE OR REPLACE TEMP TABLE m13_snap AS SELECT * FROM read_parquet({files})")
    con.execute(f"CREATE OR REPLACE TEMP TABLE m13_panel AS {panel_sql('m13_snap')}")
    con.execute(f"CREATE OR REPLACE TEMP TABLE m13_panel_next AS {panel_sql('m13_snap', 'next_close')}")
    for name in ("default",) + COMPARISONS:
        con.execute(f"CREATE OR REPLACE TEMP TABLE m13_rk_{name} AS {rank_sql(VARIANTS[name], 'm13_panel')}")
    con.execute(f"CREATE OR REPLACE TEMP TABLE m13_rk_default_next AS {rank_sql(VARIANTS['default'], 'm13_panel_next')}")
    for name, panel, other in (("record", "m13_panel", "m13_panel_next"), ("next", "m13_panel_next", "m13_panel")):
        con.execute(f"CREATE OR REPLACE TEMP TABLE m13_panel_common_{name} AS {common_support_sql(panel, other)}")
        con.execute(f"CREATE OR REPLACE TEMP TABLE m13_rk_common_{name} AS "
                    f"{rank_sql(VARIANTS['default'], f'm13_panel_common_{name}')}")
    index = nt8k_check.load(con)
    pick_labels = {(d, c): lab for d in dates for c, lab in labels(con, "m13_rk_default", d, index=index).items()}
    months = months_from_ranked(con, "m13_rk_default", pick_labels, cost_bps, dates, mature_through)
    coverage = source_coverage(con, dates, index=index)
    gate = {s: eligibility(months, s, coverage[s]["all"], coverage[s]["reason"]) for s in SIGNALS}
    family = tuple(s for s in SIGNALS if gate[s][0])
    share = placebo_share(mature_picks(months), family)
    if share:
        for m in months:
            for p in m["picks"]:
                p["signals"]["placebo"] = placebo(p["cik"], date.fromisoformat(m["as_of"]), share)
    main = analyse(months, family, draws=draws)
    plac = analyse(months, ("placebo",), draws=draws)["ablations"]["placebo"] if share else None
    comps = {n: analyse(months_from_ranked(con, f"m13_rk_{n}", {}, cost_bps, dates, mature_through), (),
                        draws=draws)["baseline"] for n in COMPARISONS}
    ms = lambda rk: months_from_ranked(con, rk, {}, cost_bps, dates, mature_through)   # noqa: E731
    nxt = entry_sensitivity(months, ms("m13_rk_default_next"), draws=draws,
                            common=(ms("m13_rk_common_record"), ms("m13_rk_common_next")),
                            coverage=entry_coverage(con, "m13_rk_default", "m13_rk_default_next", mature_through))
    return {"dates": [dates[0].isoformat(), dates[-1].isoformat()], "mature_through": mature_through.isoformat(),
            "cost_bps": cost_bps, "provenance": provenance(con), "coverage": coverage,
            "eligibility": {s: {"eligible": ok, "why": why} for s, (ok, why) in gate.items()},
            "family": list(family), "placebo_share": share,
            "placebo_absent": None if share else ("no signal was tested" if not family else
                                                  "the tested signals are positive on no pick"),
            "placebo": plac, "default": main, "comparisons": comps, "entry_next_close": nxt,
            "sectors": sectors.sector_counts(con, months),      # descriptive only (item 16)
            "helped": [s for s in family if main["ablations"][s]["helps"]],
            "nt8k_index": index.report() if index is not None else None}


def run_all(con: duckdb.DuckDBPyConnection, start: date, end: date, cache_dir, cost_bps: float = 50,
            draws: int = DRAWS, mature_through: date = MATURE_THROUGH) -> dict:
    """The pre-registered sequence on one copy (Codex C2): step 2's baseline first (all five
    variants, both policies, backtest.run), then steps 4 and 5. The M13 result carries the
    baseline's survivorship gap and default's monthly strategy."""
    from pathlib import Path

    from src import backtest
    md, data = backtest.run(con, start, end, Path(cache_dir), cost_bps, leak_check=True)
    result = run(con, start, end, cache_dir, cost_bps, draws, mature_through)
    result["survivorship_gap"] = data["meta"]["survivorship_gap"]
    result["monthly"] = data["results"]["default"]["as_first_reported"]["monthly"]
    return {"baseline": {"md": md, "results": data["results"], "meta": data["meta"]}, "m13": result}


FORWARD_FROM = date(2026, 12, 31)


def today() -> date:
    return date.today()


def forward_date_problem(as_of: date, on: date) -> str | None:
    """Step 6 records the live screen of a month-end from 2026-12-31, on that day, before any
    return is known (Codex C9). None when as_of qualifies."""
    from src.backtest import month_ends
    if as_of < FORWARD_FROM:
        return f"{as_of} is before the forward hold-out ({FORWARD_FROM})"
    if month_ends(as_of, as_of) != [as_of]:
        return f"{as_of} is not a month-end"
    if as_of != on:
        return f"a month-end is recorded on the day ({as_of}); today is {on}"
    return None


def forward(con: duckdb.DuckDBPyConnection, as_of: date, helped: list[str], *, commit: str,
            db_sha256: str) -> dict:
    """Step 6 for one month-end, by hand: the live screen's lists (as_last_known, no backtest price
    floor, Codex C9) of default and value, from a read-only copy of that day, with provenance.
    Scheduling it is Conor's call."""
    from src.screen import metrics_sql
    metrics = f"({metrics_sql(90, 'as_last_known')})"
    for name in ("default", "value"):
        con.execute(f"CREATE OR REPLACE TEMP TABLE m13f_{name} AS {rank_sql(VARIANTS[name], metrics)}", {"as_of": as_of})
    lab = labels(con, "m13f_default", as_of, use_index=False)
    picks = [c for (c,) in con.execute("SELECT cik FROM m13f_default WHERE as_of = ? AND status = 'shortlist' "
                                       "ORDER BY rank, cik", [as_of]).fetchall()]
    rec = forward_record(picks, lab, helped, top_n(con, "m13f_value", as_of), as_of=as_of, commit=commit,
                         db_sha256=db_sha256)
    rec["provenance"] = provenance(con)
    rec["macro"] = forward_macro(con, as_of)                # descriptive only: picks and order never read it
    return rec


def forward_benchmark(con: duckdb.DuckDBPyConnection, record: dict) -> dict:
    """The slot's benchmark membership and entries, frozen from the same copy as `record`
    (reports/m13-forward-criteria-2026-12-20.md): every row of the record's screen (m13f_default,
    left by forward() on this connection; any status) with a close of at least MIN_PRICE on or
    before the slot date. The entry is that close (entry "close", step 4)."""
    from src.db.queries import MIN_PRICE
    as_of = date.fromisoformat(record["as_of"])
    rows = con.execute(f"""
        SELECT cik, ticker, price_date, close_raw, status FROM m13f_default
        WHERE as_of = ? AND close_raw >= {MIN_PRICE} AND price_date <= ? ORDER BY cik""", [as_of, as_of]).fetchall()
    members = [{"cik": c, "ticker": t, "entry_date": d.isoformat(), "entry_close": float(px), "status": st}
               for c, t, d, px, st in rows]
    return {"as_of": record["as_of"], "commit": record["commit"], "db_sha256": record["db_sha256"],
            "screen": record["filters"]["default"], "entry": "close", "min_price": MIN_PRICE,
            "n": len(members), "members": members}


def render(result: dict, meta: dict) -> str:
    """The report: every variant and signal tried, with its numbers or why it was not tested."""
    pct = lambda x: "n/a" if x is None else f"{x:.1%}"
    b = result["default"]["baseline"]
    pv = result["provenance"]
    gap, mo = result.get("survivorship_gap"), result.get("monthly")
    lines = [f"# M13 item 1: power and ablation ({meta['run_date']})", "",
             f"Plan: reports/m13-preregistration-2026-11-30.md and reports/m13-prerun-note-2026-12-01.md. "
             f"Code {meta['commit']}; data {meta['db']} (sha256 {meta['db_sha256']}), read-only. "
             f"Policy as_first_reported, 12-month horizon, {result['cost_bps']:g} bps one way, "
             f"rebalance months {result['dates'][0]} to {result['dates'][1]}, mature through {result['mature_through']}.", "",
             f"Survivorship gap: {pct(gap)} of active filers have no price on the average date "
             "(the backtest cannot see them). The picks and the benchmark both lack them, so the bias can go "
             "either way and the gap bounds no number here (M13 item 9: reports/m13-survivorship-2026-12-19.md).", "",
             f"Copy provenance: migrations {pv['migrations'][-3:]} (last three), Form 4 quarters "
             f"{pv['form4_quarters']['first']} to {pv['form4_quarters']['last']}, cover reads {pv['security_reads']}, "
             f"newest close {pv['max_price_date']}.", "",
             "## Step 4: default", "",
             "| | E (mean 12m excess) | 95% interval | H (hit rate) | 95% interval |", "|---|---|---|---|---|",
             f"| default | {pct(b['E'])} | {pct(b['E_ci95'][0])} to {pct(b['E_ci95'][1])} | {pct(b['H'])} | "
             f"{pct(b['H_ci95'][0])} to {pct(b['H_ci95'][1])} |"]
    for n, c in result["comparisons"].items():
        lines.append(f"| {n} (comparison) | {pct(c['E'])} | {pct(c['E_ci95'][0])} to {pct(c['E_ci95'][1])} | "
                     f"{pct(c['H'])} | {pct(c['H_ci95'][0])} to {pct(c['H_ci95'][1])} |")
    nx = result.get("entry_next_close")
    if nx:
        pp = lambda x: "n/a" if x is None else f"{x * 100:+.2f} pp"
        lines += ["", f"Entry at the next close (sensitivity, fix 7; not the method of record): E {pct(nx['E'])} "
                  f"({pct(nx['E_ci95'][0])} to {pct(nx['E_ci95'][1])}), {pp(nx['E_change'])}; H {pct(nx['H'])} "
                  f"({pct(nx['H_ci95'][0])} to {pct(nx['H_ci95'][1])}), {pp(nx['H_change'])}. Same picks; "
                  f"{nx['picks_return_changed']} mature picks' returns change, {nx['picks_unknown_only_next']} become "
                  f"unknown (no close after as_of inside the window); {nx['months_measured_next']} months measured "
                  f"against {nx['months_measured_record']}. "
                  "EDGAR dates filings accepted up to 22:00 ET as that day, so the as_of close can come before "
                  "a filing the screen read."]
        cov = nx.get("coverage")
        if cov:
            lines.append(f"Coverage ({cov['horizon_months']}m, mature months): benchmark returns known "
                         f"{cov['benchmark_returns_record']} at the as_of close, {cov['benchmark_returns_next']} at the "
                         f"next close ({cov['known_only_record']} only at the as_of close, {cov['known_only_next']} only "
                         "at the next). The unpaired change above includes that coverage change.")
        pr = nx.get("paired")
        if pr:
            lines.append(f"Paired, on common support (returns known under both rules; only the entry price differs): "
                         f"E {pct(pr['E_record'])} to {pct(pr['E_next'])}, {pp(pr['E_change'])}; H {pct(pr['H_record'])} "
                         f"to {pct(pr['H_next'])}, {pp(pr['H_change'])}; {pr['months_measured']} months measured.")
    s = b["states"]
    lines += ["", f"Months: {s['measured']} measured, {s['empty']} empty, {s['unmeasured']} unmeasured, "
              f"{s['immature']} immature. Resamples without a measured month: {b['dropped']} of "
              f"{result['default']['settings']['draws']}. The measured months are not independent observations.", ""]
    lines += ["Monthly strategy (default, as_first_reported; one-month holding, cash in an empty month, no interval): "
              + ("not computed" if not mo else
                 f"CAGR {pct(mo.get('cagr'))} against the universe's {pct(mo.get('universe_cagr'))}, "
                 f"{mo.get('months_with_picks')} of {mo.get('months')} months with picks, "
                 f"{mo.get('months_unmeasured')} unmeasured."), ""]
    lines += ["## Step 5: signals", "", "| Signal | Tested | Coverage | Why | D | Bonferroni lower | p | Holm p | Helps |",
              "|---|---|---|---|---|---|---|---|---|"]
    for sig in SIGNALS:
        e, c = result["eligibility"][sig], result["coverage"][sig]
        cov = "every month" if c["all"] else (f"first {c['first']}, {len(c['gaps'])} gaps" if c["first"] else "none")
        a = result["default"]["ablations"].get(sig)
        if a:
            lines.append(f"| {sig} | yes | {cov} | {e['why']} | {pct(a['D'])} | {pct(a['bonferroni_lower'])} | "
                         f"{a['p']:.4f} | {a['holm_p']:.4f} | {'yes' if a['helps'] else 'no'} |")
        else:
            lines.append(f"| {sig} | no | {cov} | {e['why']} | | | | | |")
    p = result["placebo"]
    lines += ["", "Placebo (outside the family): " + (f"not run: {result['placebo_absent']}" if p is None else
              f"share {result['placebo_share']:.1%}, D {pct(p['D'])}, p {p['p']:.4f}"), "",
              "## Step 6", "", "Followed forward: default; top-5 by EV/EBIT for breadth; "
              + (f"candidate = default minus {', '.join(result['helped'])}." if result["helped"] else "no candidate (no signal helped).")]
    if result.get("sectors"):
        lines += ["", *sectors.render(result["sectors"])]
    return "\n".join(lines) + "\n"
