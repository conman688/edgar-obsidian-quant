"""M14 Stage 0: a research lab that measures one signal at a time across every eligible company
(plan reports/m14-signal-lab-plan-2026-12-27.md). It changes nothing in the screen, its ranks or the
forward record, and reads only a read-only copy of the database.

Dates, as the plan names them:
- Formation month F: the portfolio is formed at F's last trading close. Months are month-end dates.
- Input cutoff for F: the session before F's last one. Facts carry a filing date and no time, so a
  filing dated on F's last session first counts for F+1.
- Return month R = F+1: from F's last close to R's last close, dividends included.

Two predictors, sorted as the reference sorts them (Open Source Asset Pricing, code v2.1.0):
- the raw value times its Sign, then quintiles, then the long-short is quintile 5 less quintile 1;
- quintiles are set only in the update months and carried until the next update;
- each month's return is the equal-weighted return of the carried members that have one.

Build choices the plan leaves open are marked "Build:" and listed in the review file.
"""
from __future__ import annotations

import hashlib
import math
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path

import duckdb

from src import nt8k_check
from src.backtest import breaks_sql, month_ends, returns_sql
from src.db.calendar import last_session
from src.db.queries import MIN_PRICE, STALE_DAYS, sic_as_of_sql
from src.m13 import RED_FLAGS
from src.screen import _EV_ISSUES, _PRICE_AGE_ISSUES, GATE_ISSUES, MCAP_UNTRUSTED_ISSUES, informational_sql, metrics_sql
from src.survivorship import DELISTING_FORMS, DEREGISTRATION_FORMS

FRESH_SESSIONS = 5                          # plan: a close within 5 trading sessions before the month-end
SIGN = {"AssetGrowth": -1, "Mom12m": 1}     # SignalDoc.csv at v2.1.0
UPDATES = {"AssetGrowth": (6,), "Mom12m": (3, 6, 9, 12)}
QUINTILES = (1, 2, 3, 4, 5)

ANNUAL_FORMS = ("10-K", "10-K/A", "10-KT", "10-KT/A")
# Item 20 keeps 10-Ks filed 2021 to 2025 sealed: the lab never reads one, whatever month is asked for.
RESERVED_FROM = date(2021, 1, 1)
# Build: two year ends one year apart, as db/pit.py matches them (52 and 53-week years included).
YEAR_DAYS = (355, 375)
# A full year is at least this long (companyfacts.period_kind). So figures that ended fewer days before the
# filing cannot be a comparative column: the report's own year would not have ended yet (Codex C6).
OWN_DAYS = 340
# Build: the latest year end must be less than 18 month-ends old: a year that ended exactly 18 before the
# formation month is out. The reference gives a report 6 months to come out and then uses it for 12.
REPORT_MONTHS = 18
# A report's own period is the newest one these statement lines cover. Other lines can run past the year
# end (buybacks after it, for one), and under 28 days is no reporting period.
STATEMENT_TAGS = ("NetIncomeLoss", "ProfitLoss", "ComprehensiveIncomeNetOfTax", "OperatingIncomeLoss", "Revenues",
                  "IncomeLossFromContinuingOperations", "NetCashProvidedByUsedInOperatingActivities",
                  "NetCashProvidedByUsedInOperatingActivitiesContinuingOperations")

# Plan 0b: the return months compared. Mom12m runs to the reference file's last month.
RETURN_MONTHS: dict[str, tuple[date, date | None]] = {
    "AssetGrowth": (date(2012, 7, 31), date(2021, 6, 30)), "Mom12m": (date(2012, 4, 30), None)}

# Plan 0c, fixed before the download. The sha256 is the one the host published for the file and the one
# of the bytes received on 2027-01-01.
REFERENCE = {"dataset": "OpenSourceAP/CrossSection", "release": "Data-Release-2026.10",
             "path": "Portfolios/Full Sets Alt/PredictorAltPorts_QuintilesEW.parquet", "bytes": 13_717_986,
             "sha256": "23c6ef46efc8458491f250ae5c437426cee3ac5f6cc4645601c25b8ae6c263d8"}
LS_TOLERANCE = 0.01                         # percentage points, as the file states returns
MIN_MONTHS = {"AssetGrowth": 100, "Mom12m": 120}
MIN_CORRELATION = 0.7
MAX_MEAN_GAP = 0.0025                       # 0.25 percentage points a month
SLOPE = (0.5, 1.5)


class LabError(RuntimeError):
    """The calibration cannot run on these inputs. Nothing was compared."""


# ---- dates ----------------------------------------------------------------------------------

def shift(month: date, n: int) -> date:
    """The month-end n months after (before) a month-end."""
    k = month.year * 12 + month.month + n            # the month after the one wanted, counted from 0
    return date(k // 12, k % 12 + 1, 1) - timedelta(days=1)


def month_range(first: date, last: date) -> list[date]:
    return month_ends(first, last)


def _sessions_back(month: date, n: int) -> date:
    d = last_session(month)
    for _ in range(n):
        d = last_session(d - timedelta(days=1))
    return d


def cutoff(month: date) -> date:
    return _sessions_back(month, 1)


# ---- closes and returns ---------------------------------------------------------------------

def prepare(con: duckdb.DuckDBPyConnection, first: date, last: date) -> None:
    """Temp tables for the month-ends from first to last. A price row dated after a month's last session
    is never that month's price (Codex C2):
    lab_sessions: each month-end's last session, and the oldest one whose close is still fresh.
    lab_quotes: each company's latest close by that session, the one the portfolio is formed at. Build:
    it also decides who is eligible, as the plan defines the quote rule at the month-end; only filings
    stop at the cutoff, the session before. `series` counts the breaks in the company's prices up to that
    close, so two closes are proved to be of one security only when it is the same (Codex C7).
    lab_returns: a month's total return, known only between two fresh closes with no break in the
    series between them (backtest.returns_sql: a 10x jump, a change of ticker, a held source action).
    A company that stops trading has no return from then on: its last sale is never taken as one."""
    months = month_range(first, last)
    con.execute("""
        CREATE OR REPLACE TEMP TABLE lab_sessions AS
        SELECT unnest($months::DATE[]) AS month, unnest($sessions::DATE[]) AS session, unnest($oldest::DATE[]) AS oldest
    """, {"months": months, "sessions": [last_session(m) for m in months],
          "oldest": [_sessions_back(m, FRESH_SESSIONS) for m in months]})
    con.execute(f"CREATE OR REPLACE TEMP TABLE lab_breaks AS SELECT DISTINCT cik, d FROM ({breaks_sql()})")
    con.execute("""
        CREATE OR REPLACE TEMP TABLE lab_quotes AS
        WITH c AS (SELECT cik, min(price_date) AS first FROM prices GROUP BY cik),
        g AS (SELECT c.cik, m.* FROM c JOIN lab_sessions m ON c.first <= m.session),
        q AS (
            SELECT g.cik, g.month AS as_of, p.price_date, p.close_raw, p.price_date >= g.oldest AND p.close_raw > 0 AS fresh
            FROM g ASOF JOIN prices p ON p.cik = g.cik AND p.price_date <= g.session
        ),
        b AS (SELECT cik, d, count(*) OVER (PARTITION BY cik ORDER BY d) AS n FROM lab_breaks)
        SELECT q.*, coalesce(b.n, 0) AS series FROM q ASOF LEFT JOIN b ON b.cik = q.cik AND b.d <= q.price_date
    """)
    con.execute(f"""
        CREATE OR REPLACE TEMP TABLE lab_returns AS
        SELECT r.cik, q.as_of AS month, r.ret_1m AS ret
        FROM ({returns_sql("(SELECT cik, as_of, price_date, close_raw FROM lab_quotes WHERE fresh)", sessions="lab_sessions")}) r
        JOIN lab_quotes q ON q.cik = r.cik AND q.fresh AND q.as_of = last_day((r.as_of + INTERVAL 1 MONTH)::DATE)
        WHERE r.ret_1m IS NOT NULL
    """)


Returns = dict[date, dict[int, float]]


def returns(con: duckdb.DuckDBPyConnection) -> Returns:
    out: Returns = {}
    for month, cik, ret in con.execute("SELECT month, cik, ret FROM lab_returns ORDER BY month, cik").fetchall():
        out.setdefault(month, {})[cik] = ret
    return out


Series = dict[date, dict[int, int]]


def price_series(con: duckdb.DuckDBPyConnection) -> Series:
    """{month: {company: which of its price series the month's fresh close belongs to}} (lab_quotes)."""
    out: Series = {}
    for month, cik, n in con.execute("SELECT as_of, cik, series FROM lab_quotes WHERE fresh ORDER BY ALL").fetchall():
        out.setdefault(month, {})[cik] = n
    return out


def same_security(series: Series, a: date, b: date, cik: int) -> bool:
    """Both months have a fresh close and no break lies between them."""
    return series.get(a, {}).get(cik, -1) == series.get(b, {}).get(cik, -2)


# ---- the two predictors ---------------------------------------------------------------------

def momentum(rets: Returns, month: date) -> dict[int, float]:
    """Mom12m for formation `month`: the compounded return over months F-11 to F-1. F itself is
    skipped. Only with all 11 months priced (the reference counts a missing month as 0)."""
    window = [rets.get(shift(month, -k), {}) for k in range(11, 0, -1)]
    known = set(window[0]).intersection(*window[1:])
    return {c: math.prod(1 + w[c] for w in window) - 1 for c in sorted(known)}


def annual_reports(con: duckdb.DuckDBPyConnection) -> None:
    """Temp table lab_reports: every annual report filed before RESERVED_FROM, with its own period end `own`
    (STATEMENT_TAGS), whether a full year ends there, and the lowest and highest total assets it gives for
    that very date. Assets alone never say whose year a report is: a report may carry only last year's
    balance (Codex C1), or only last year's figures (C6). So `own` is NULL, not known, when that period
    ended OWN_DAYS or more before the filing, and for every transition report (10-KT), which has no full year.
    A truly late report is lost with them: nothing else in the database gives a 10-K's period.

    `own` is the newest period, except that a late 10-K may also name the quarter after its year (C8). Its full
    year is then its own if it gives no balance at the newer date, as a transition report would, and no annual
    report filed before it gave that year (a year has one first report; a later one is of a newer period)."""
    con.execute(f"""
        CREATE OR REPLACE TEMP TABLE lab_reports AS
        WITH x AS (
            SELECT cik, accn, form, filed, tag, unit, period_end, period_days, period_kind, value FROM xbrl_facts
            WHERE taxonomy = 'us-gaap' AND form IN {ANNUAL_FORMS} AND filed < $reserved
              AND period_end <= filed + INTERVAL 7 DAY                                 -- db/pit.py's guard
        ),
        n AS (
            SELECT cik, accn, any_value(form) AS form, min(filed) AS filed,
                   max(period_end) FILTER (WHERE tag IN {STATEMENT_TAGS} AND period_days >= 28) AS newest,
                   max(period_end) FILTER (WHERE tag IN {STATEMENT_TAGS} AND period_kind = 'annual') AS year
            FROM x GROUP BY cik, accn
        ),
        given AS (      -- when each full year was first given
            SELECT cik, period_end, min(filed) AS filed FROM x
            WHERE tag IN {STATEMENT_TAGS} AND period_kind = 'annual' GROUP BY cik, period_end
        ),
        balance AS (SELECT DISTINCT cik, accn, period_end FROM x WHERE period_days = 0),
        o AS (
            SELECT n.cik, n.accn, n.form, n.filed,
                   CASE WHEN b.accn IS NULL AND g.filed = n.filed THEN n.year ELSE n.newest END AS own
            FROM n LEFT JOIN given g ON g.cik = n.cik AND g.period_end = n.year
                   LEFT JOIN balance b ON b.cik = n.cik AND b.accn = n.accn AND b.period_end = n.newest
        ),
        r AS (
            SELECT cik, accn, form, filed,
                   CASE WHEN filed - own < {OWN_DAYS} AND form NOT LIKE '10-KT%' THEN own END AS own
            FROM o
        )
        SELECT r.cik, r.accn, r.form, r.filed, r.own, coalesce(bool_or(x.period_kind = 'annual'), FALSE) AS full_year,
               min(x.value) FILTER (WHERE x.tag = 'Assets' AND x.unit = 'USD' AND x.period_days = 0) AS lo,
               max(x.value) FILTER (WHERE x.tag = 'Assets' AND x.unit = 'USD' AND x.period_days = 0) AS hi
        FROM r LEFT JOIN x ON x.cik = r.cik AND x.accn = r.accn AND x.period_end = r.own
        GROUP BY ALL
    """, {"reserved": RESERVED_FROM})


def asset_growth(con: duckdb.DuckDBPyConnection, month: date) -> dict[int, float]:
    """AssetGrowth for formation `month`: total assets of the latest annual report over those of the
    annual report one year before it, less 1, both filed by the cutoff. Needs annual_reports().

    Each year's assets come from that year's own report. Of two reports for one year end the first filed
    counts. No signal when either gives no assets, or two values, for its own date; nor when a later
    report, other than an amendment, has no full year of its own or a period that cannot be told."""
    rows = con.execute(f"""
        WITH r AS (SELECT * FROM lab_reports WHERE filed <= $cutoff),
        y AS (SELECT * FROM r WHERE full_year AND own <= $cutoff
              QUALIFY row_number() OVER (PARTITION BY cik, own ORDER BY filed, accn) = 1),
        l AS (SELECT * FROM y QUALIFY row_number() OVER (PARTITION BY cik ORDER BY own DESC) = 1)
        SELECT l.cik, l.hi / p.hi - 1
        FROM l JOIN y p ON p.cik = l.cik AND l.own - p.own BETWEEN {YEAR_DAYS[0]} AND {YEAR_DAYS[1]}
        WHERE l.own > $oldest AND l.lo = l.hi AND p.lo = p.hi AND p.hi > 0
          AND NOT EXISTS (SELECT 1 FROM r u WHERE u.cik = l.cik AND NOT u.full_year AND u.form NOT LIKE '%/A'
                                              AND u.filed > l.filed AND (u.own IS NULL OR u.own > l.own))
        QUALIFY row_number() OVER (PARTITION BY l.cik ORDER BY abs(l.own - p.own - 365), p.own) = 1
        ORDER BY l.cik
    """, {"cutoff": cutoff(month), "oldest": shift(month, -REPORT_MONTHS)}).fetchall()
    return dict(rows)


def signed(name: str, raw: dict[int, float]) -> dict[int, float]:
    return {c: v * SIGN[name] for c, v in raw.items()}


# ---- sorting and portfolios -----------------------------------------------------------------

def cut_points(values: list[float]) -> list[float]:
    """The 20th, 40th, 60th and 80th percentiles by linear interpolation (R's default quantile, which
    the reference uses). Positions are whole-number arithmetic, so a cut that falls on a value is
    that value exactly."""
    s = sorted(values)
    out = []
    for k in (1, 2, 3, 4):
        i, rest = divmod((len(s) - 1) * k, 5)
        out.append(s[i] if rest == 0 else s[i] + (s[i + 1] - s[i]) * rest / 5)
    return out


def quintiles(signal: dict[int, float]) -> dict[int, int]:
    """Quintile per company, with the reference's rule for a value on a cut point: the lowest quintile
    takes it (<=), the middle ones do not (<), the rest go to the highest. Empty when the outer cut
    points are equal (no spread)."""
    if not signal:
        return {}
    b = cut_points(list(signal.values()))
    if not b[3] > b[0]:
        return {}
    return {c: 1 if v <= b[0] else next((q for q in (2, 3, 4) if v < b[q - 1]), 5)
            for c, v in sorted(signal.items())}


def eligible(con: duckdb.DuckDBPyConnection, month: date) -> set[int]:
    """The panel's quote rule, which alone decides eligibility: a fresh close of at least MIN_PRICE."""
    return {c for (c,) in con.execute("SELECT cik FROM lab_quotes WHERE as_of = ? AND fresh AND close_raw >= ?",
                                      [month, MIN_PRICE]).fetchall()}


def panel_counts(con: duckdb.DuckDBPyConnection, month: date, raw: dict[int, float]) -> dict[str, int]:
    """What formation `month` kept and dropped, for the report. Exit filings are flags only: a Form 25
    or 15 filed by the cutoff names no class and no effective date, so it excludes nothing."""
    priced, stale, under = con.execute("""
        SELECT count(*), count(*) FILTER (WHERE NOT fresh), count(*) FILTER (WHERE fresh AND close_raw < $min)
        FROM lab_quotes WHERE as_of = $month""", {"month": month, "min": MIN_PRICE}).fetchall()[0]
    ok = eligible(con, month)
    flagged = {name: {c for (c,) in con.execute(f"SELECT DISTINCT cik FROM exit_index WHERE form_type IN {forms} "
                                                "AND filed <= ?", [cutoff(month)]).fetchall()} & ok
               for name, forms in (("form_25", DELISTING_FORMS), ("form_15", DEREGISTRATION_FORMS))}
    ranked = len(ok & raw.keys())
    return {"priced": priced, "stale": stale, "under_min": under, "eligible": len(ok), "no_signal": len(ok) - ranked,
            "ranked": ranked, **{name: len(ciks) for name, ciks in flagged.items()}}


@dataclass
class Formed:
    assignments: dict[date, dict[int, int]] = field(default_factory=dict)   # update formation -> quintile per company
    counts: dict[date, dict[str, int]] = field(default_factory=dict)        # update formation -> panel_counts


def updates(name: str, first: date, last: date) -> list[date]:
    """The update formations behind return months first to last: each one whose quintiles are in use in
    some of them."""
    back = 12 // len(UPDATES[name])
    return [m for m in month_range(shift(first, -back), shift(last, -1)) if m.month in UPDATES[name]]


def form(con: duckdb.DuckDBPyConnection, name: str, rets: Returns, series: Series, first: date, last: date) -> Formed:
    """Quintiles at each update formation behind return months first to last. Momentum skips month F, so it
    counts only when F's close is still of the security it was measured on."""
    out = Formed()
    if name == "AssetGrowth":
        annual_reports(con)
    for f in updates(name, first, last):
        if name == "Mom12m":
            raw = {c: v for c, v in momentum(rets, f).items() if same_security(series, shift(f, -1), f, c)}
        else:
            raw = asset_growth(con, f)
        ok = eligible(con, f)
        out.assignments[f] = quintiles(signed(name, {c: v for c, v in raw.items() if c in ok}))
        out.counts[f] = panel_counts(con, f, raw)
    return out


@dataclass
class Row:
    month: date                                 # the return month
    weights: dict[int, dict[int, float]]        # quintile -> company -> weight
    long_short: float | None                    # quintile 5 less quintile 1; None without both


def portfolios(assignments: dict[date, dict[int, int]], rets: Returns, series: Series, first: date,
               last: date) -> list[Row]:
    """Each month's equal-weighted returns of the carried members. What a member holds is the security of its
    formation close: after a break it earns nothing more until the next update (Codex C7)."""
    out = []
    for m in month_range(first, last):
        formed = [f for f in assignments if f < m]
        month = rets.get(m, {})
        at = max(formed) if formed else None
        carried = {c: q for c, q in assignments.get(at, {}).items() if c in month and same_security(series, at, m, c)}
        members = {q: [c for c in sorted(carried) if carried[c] == q] for q in QUINTILES}
        mean = {q: math.fsum(month[c] for c in cs) / len(cs) for q, cs in members.items() if cs}
        out.append(Row(m, {q: {c: 1 / len(cs) for c in cs} for q, cs in members.items()},
                       mean[5] - mean[1] if 5 in mean and 1 in mean else None))
    return out


# ---- the reference --------------------------------------------------------------------------

def read_reference(path: str | Path, pin: dict | None = None) -> dict[str, dict[date, float]]:
    """{predictor: {return month: long-short return}} from the pinned file, as fractions. Refuses other
    bytes, a month without exactly one 01, 05 and LS row, and an LS that is not the file's own 05 less 01
    (the file's sorts are already signed, so that holds for both predictors)."""
    pin = REFERENCE if pin is None else pin
    raw = Path(path).read_bytes()
    if len(raw) != pin["bytes"]:
        raise LabError(f"{path}: {len(raw):,} bytes, not the pinned {pin['bytes']:,}")
    if hashlib.sha256(raw).hexdigest() != pin["sha256"]:
        raise LabError(f"{path}: its sha256 is not the pinned {pin['sha256']}")
    with duckdb.connect() as con:
        rows = con.execute("""SELECT signalname, last_day(date), port, ret FROM read_parquet(?)
                              WHERE signalname IN (SELECT unnest(?)) AND port IN ('01', '05', 'LS')
                              ORDER BY ALL""", [str(path), list(SIGN)]).fetchall()
    months: dict[tuple[str, date], dict[str, float]] = {}
    for name, month, port, ret in rows:
        ports = months.setdefault((name, month), {})
        if port in ports:
            raise LabError(f"{name} {month:%Y-%m}: port {port} appears twice")
        ports[port] = ret
    out: dict[str, dict[date, float]] = {name: {} for name in SIGN}
    for (name, month), ports in months.items():
        for port in ("01", "05", "LS"):
            if ports.get(port) is None:
                raise LabError(f"{name} {month:%Y-%m}: no return for port {port}")
        if abs(ports["LS"] - (ports["05"] - ports["01"])) > LS_TOLERANCE:
            raise LabError(f"{name} {month:%Y-%m}: LS {ports['LS']} is not 05 less 01 ({ports['05']} - {ports['01']})")
        out[name][month] = ports["LS"] / 100
    for name, got in out.items():
        if not got:
            raise LabError(f"no rows for {name}")
    return out


# ---- the comparison -------------------------------------------------------------------------

def compare(name: str, mine: dict[date, float | None], ref: dict[date, float]) -> dict:
    """The plan's five checks over the months both series have. All must hold."""
    asked = [m for m in sorted(mine) if m in ref]
    both = [m for m in asked if mine[m] is not None]
    x, y = [ref[m] for m in both], [mine[m] for m in both]
    n = len(both)
    mx, my = (math.fsum(x) / n, math.fsum(y) / n) if n else (None, None)
    corr = slope = None
    if n > 1:
        sxx = math.fsum((a - mx) ** 2 for a in x)
        syy = math.fsum((b - my) ** 2 for b in y)
        sxy = math.fsum((a - mx) * (b - my) for a, b in zip(x, y))
        if min(sxx, syy) > 1e-18:                   # a flat series: rounding noise, not variation
            corr, slope = sxy / math.sqrt(sxx * syy), sxy / sxx
    checks = {"months": n >= MIN_MONTHS[name],
              "correlation": corr is not None and corr >= MIN_CORRELATION,
              "mean": n > 0 and abs(my - mx) <= MAX_MEAN_GAP,
              "sign": n > 0 and my * mx > 0,
              "slope": slope is not None and SLOPE[0] <= slope <= SLOPE[1]}
    return {"months": n, "first": both[0] if both else None, "last": both[-1] if both else None,
            "missing_months": [m for m in asked if mine[m] is None], "lab_mean": my, "reference_mean": mx,
            "correlation": corr, "slope": slope, "checks": checks, "pass": all(checks.values())}


def calibrate(con: duckdb.DuckDBPyConnection, ref: dict[str, dict[date, float]]) -> dict:
    """Both predictors against the reference: {predictor: compare() and its formations' counts, "pass"}."""
    spans = {name: (first, last or max(ref[name])) for name, (first, last) in RETURN_MONTHS.items()}
    # Momentum for the first formation needs the close 12 months before it.
    start = min(updates(name, *span)[0] for name, span in spans.items())
    prepare(con, shift(start, -12), max(last for _, last in spans.values()))
    rets, series = returns(con), price_series(con)
    out: dict = {}
    for name, (first, last) in spans.items():
        formed = form(con, name, rets, series, first, last)
        mine = {r.month: r.long_short for r in portfolios(formed.assignments, rets, series, first, last)}
        out[name] = compare(name, mine, ref[name]) | {"formations": formed.counts}
    out["pass"] = all(out[name]["pass"] for name in spans)
    return out


def _num(v: float | None, digits: int = 2) -> str:
    return "-" if v is None else f"{v:.{digits}f}"


def render(result: dict, meta: dict) -> str:
    names = list(SIGN)
    verdict = lambda ok: "PASS" if ok else "FAIL"               # noqa: E731
    out = [f"# M14 Stage 0 calibration, {meta['run_date']}: {verdict(result['pass'])}", "",
           "Plan: `reports/m14-signal-lab-plan-2026-12-27.md`, section 0c. Tolerances, file, rows and months were fixed "
           "there before the download.", "",
           f"- Database copy: `{meta['db']}`, sha256 `{meta['db_sha256']}`, read-only. Code: `{meta['commit']}`.",
           f"- Reference: `{REFERENCE['dataset']}`, release `{REFERENCE['release']}`, `{REFERENCE['path']}`, "
           f"{REFERENCE['bytes']:,} bytes, sha256 `{REFERENCE['sha256']}`, read from `{meta['reference']}`.",
           "- The file's `LS` equals its own `05` less `01` in every month, within 0.01 percentage points."]
    if meta["rerun"]:
        out.append(f"- This is the one corrected rerun the plan allows, for: {meta['rerun']}")
    out += ["", "| check | needed | " + " | ".join(names) + " |", "|---|---|" + "---|" * len(names)]
    for key, label, needed, show in (
            ("months", "return months", lambda n: f"at least {MIN_MONTHS[n]}", lambda r: str(r["months"])),
            ("correlation", "correlation", lambda n: f"at least {MIN_CORRELATION}", lambda r: _num(r["correlation"], 3)),
            ("mean", "lab mean less reference mean, points a month", lambda n: "within 0.25",
             lambda r: "-" if r["lab_mean"] is None else
             f"{100 * r['lab_mean']:.3f} less {100 * r['reference_mean']:.3f}"),
            ("sign", "means of the same sign", lambda n: "yes", lambda r: "yes" if r["checks"]["sign"] else "no"),
            ("slope", "slope of lab on reference", lambda n: f"{SLOPE[0]} to {SLOPE[1]}", lambda r: _num(r["slope"], 3))):
        need = " / ".join(dict.fromkeys(needed(n) for n in names))
        out.append(f"| {label} | {need} | " + " | ".join(
            f"{show(result[n])}: {verdict(result[n]['checks'][key])}" for n in names) + " |")
    out += ["", "## Months", ""]
    for n in names:
        r = result[n]
        gone = ", ".join(f"{m:%Y-%m}" for m in r["missing_months"]) or "none"
        span = f"{r['first']:%Y-%m} to {r['last']:%Y-%m}" if r["first"] else "none"
        out.append(f"- {n}: return months {span}; months with no lab return: {gone}.")
    out += ["", "## Companies at each formation", "",
            "Priced: any close by the month-end. Stale: the last one is more than 5 sessions old. Only the quote rule "
            "(fresh, at least $1) decides eligibility. Form 25 and Form 15 are index-only flags on eligible companies "
            "and exclude nothing. SIC, EV/EBIT and filing-signal checks are not read here: neither predictor uses them, "
            "and after 2020 they would read reserved 10-Ks."]
    for n in names:
        out += ["", f"### {n}", "", "| formed | priced | stale | under $1 | eligible | no signal | ranked | Form 25 | Form 15 |",
                "|---|---|---|---|---|---|---|---|---|"]
        out += [f"| {m:%Y-%m} | {c['priced']} | {c['stale']} | {c['under_min']} | {c['eligible']} | {c['no_signal']} | "
                f"{c['ranked']} | {c['form_25']} | {c['form_15']} |" for m, c in result[n]["formations"].items()]
    out += ["", "## Known differences from the reference", "",
            "- Companies: the lab has those with stored prices, which leaves out most that were later delisted; the "
            "reference has every CRSP common share. This gap is not a survivorship measure and nothing about delisted "
            "firms is drawn from it.",
            "- Accounting dates: the lab uses a report from its filing date (a filing dated on the formation month's last "
            "session counts from the next month); the reference waits a fixed 6 months after the year end.",
            "- Annual reports: each year's assets come from that year's own first report, never from a later report's "
            "comparative column. Smaller companies began to file XBRL in 2011, so the first asset-growth formations hold "
            "few companies: compare ranked with eligible above. The tolerances are not adjusted for it.",
            f"- Age: the latest year end must be less than {REPORT_MONTHS} month-ends old; one exactly that old is out.",
            f"- Late reports: figures that ended {OWN_DAYS} days or more before the filing may be a newer report's "
            "comparative column, so that report's year is not known and gives no signal.",
            "- Transition periods: no signal until two full years with reports of their own.",
            "- Breaks: a change of ticker, a tenfold jump or an unresolved source action may be another security. A member "
            "earns nothing more after one until the next update, and momentum measured before one in the formation month "
            "gives no signal; the reference follows each security by its permanent number.",
            "- Month-ends: the quote rule and every return use the month's last session, the close the portfolio is formed "
            "at. Filings stop one session earlier.",
            "- Prices: stored closes, splits and ex-date dividends, against CRSP returns. The lab has no delisting return.",
            "- Missing months: the lab needs all 11 momentum months; the reference counts a missing one as 0.",
            "- Carried members: the lab drops a company with no signal at an update; the reference can keep its earlier "
            "quintile.", ""]
    return "\n".join(out)


# ---- the research panel (every later stage) -------------------------------------------------

SOURCES = ("late_filing", "8k_red_flag", "going_concern", "form144_pending")
_untrusted = lambda issues: [i for i in dict.fromkeys(issues) if i not in _PRICE_AGE_ISSUES]   # noqa: E731
# Each matching input with the issues that make it untrusted. Price age is the quote rule's alone.
INPUT_ISSUES = {"mcap_ok": _untrusted(MCAP_UNTRUSTED_ISSUES),
                "ev_ebit_ok": _untrusted(GATE_ISSUES["ev_ebit"] + _EV_ISSUES),
                "price_history_ok": _untrusted(GATE_ISSUES["drawdown"])}


def research_panel(con: duckdb.DuckDBPyConnection, month: date, *, unsealed: bool = False) -> list[dict]:
    """One row per company with a close by `month` (prepare() must cover it), each check on its own:
    - quote: ok, stale or under_min. This alone decides eligibility.
    - sic_known, mcap_ok, ev_ebit_ok, price_history_ok: whether a match may use that input.
    - each of SOURCES: True, False only where the source's coverage is proved, else None (unknown).
    Inputs are read as of the cutoff. New 13D stakes are left out until their window is proved (M13).

    Not used by calibrate. Its EV/EBIT reads the annual reports known at its month, so a month from 2021
    reads 10-Ks that item 20 keeps sealed: refused unless `unsealed`, which needs that plan's permission."""
    at = cutoff(month)
    if at >= RESERVED_FROM and not unsealed:
        raise LabError(f"{month:%Y-%m}: 10-Ks filed 2021 to 2025 are sealed (ROADMAP Order item 20)")
    # A table, not a subquery: informational_sql reads its rows many times over.
    con.execute(f"""
        CREATE OR REPLACE TEMP TABLE lab_panel AS
        SELECT q.cik, $as_of::DATE AS as_of, q.price_date, q.close_raw, q.fresh, 'panel' AS status,
               m.mcap, m.ev_ebit, m.ebit_period_end, m.issues, m.n_insiders
        FROM lab_quotes q LEFT JOIN ({metrics_sql(policy="as_first_reported")}) m USING (cik)
        WHERE q.as_of = DATE '{month}'""", {"as_of": at})
    ok = lambda col, value: f"({value} IS NOT NULL AND NOT list_has_any(i.issues, {INPUT_ISSUES[col]}))"   # noqa: E731
    rel = con.sql(f"""
        WITH i AS ({informational_sql("SELECT * FROM lab_panel", checks=False)})
        SELECT i.cik, CASE WHEN NOT i.fresh THEN 'stale' WHEN i.close_raw < {MIN_PRICE} THEN 'under_min' ELSE 'ok' END AS quote,
               s.sic IS NOT NULL AS sic_known,
               coalesce({ok("mcap_ok", "i.mcap")}, FALSE) AS mcap_ok,
               coalesce({ok("ev_ebit_ok", "i.ev_ebit")} AND i.ebit_period_end >= i.as_of - INTERVAL {STALE_DAYS} DAY, FALSE)
                   AS ev_ebit_ok,
               coalesce({ok("price_history_ok", "i.close_raw")}, FALSE) AS price_history_ok,
               i.going_concern,
               CASE WHEN i.form144_pending_notices IS NOT NULL THEN i.form144_pending_notices > 0 END AS form144_pending,
               i.signals
        FROM i LEFT JOIN ({sic_as_of_sql("as_filed")}) s USING (cik) ORDER BY i.cik
    """, params={"as_of": at})
    rows = [dict(zip(rel.columns, r)) for r in rel.fetchall()]
    signals = {r["cik"]: set(r.pop("signals") or ()) for r in rows}
    index = nt8k_check.load(con)
    flags = {c: {"late_filing": "late_filing" in s, "8k_red_flag": bool(s & set(RED_FLAGS))} for c, s in signals.items()}
    labels = index.labels(con, sorted(flags), at, flags) if index else {}
    for r in rows:
        r.update(labels.get(r["cik"], {"late_filing": None, "8k_red_flag": None}))
    return rows


def research_counts(rows: list[dict]) -> dict:
    """The monthly counts the plan asks for: dropped per check, and proved zeros apart from unknowns."""
    tally = lambda key, values: {name: sum(r[key] == v for r in rows) for name, v in values.items()}   # noqa: E731
    return {"quote": tally("quote", {q: q for q in ("ok", "stale", "under_min")}),
            "dropped": {k: sum(not r[k] for r in rows) for k in ("sic_known", *INPUT_ISSUES)},
            "sources": {s: tally(s, {"yes": True, "no": False, "unknown": None}) for s in SOURCES}}
