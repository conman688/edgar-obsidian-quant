"""Numbers for the shortlist questions (SHORTLIST-QUESTIONS.md 1a, 1c, 3a, 4a and 5a), for the company note.

What a normal year's profit makes of the price, whether half the profit still pays the interest, the lease and
pension debt the screen's debt leaves out, and a buyer's purchases of the last year against the holding. Facts
as known on the date, like the screen. For reading only: no filter, status or rank reads any of it.
"""
from __future__ import annotations

from datetime import date

import duckdb

from src.db.queries import STALE_DAYS
from src.db.pit import Policy, concepts_sql, ttm_flow_sql
from src.db.queries.insiders import buyer_stakes_sql
from src.forensics import STALE_FY_DAYS
from src.screen import GATE_ISSUES

YEARS = 10
VALUE_MULTIPLE = 8           # an assumption, the same for every company: value = 8 x EBIT, less net debt
SAME_YEAR_DAYS = 300         # two fiscal-year ends closer than this are one year (52/53-week years are dated twice)
BUYER_DAYS = 365
UNTRUSTED_EV = GATE_ISSUES["debt"] + ("stale_nci",)     # an EV built on any of these is not divided or valued
INTEREST = ("interest_expense", "interest_nonoperating", "interest_debt", "interest_and_debt", "interest_paid")
_LEASES = ("lease_total", "lease_current", "lease_noncurrent")


def _facts(con, ciks: list[int], as_of: date, policy: Policy) -> dict[int, dict[str, list[dict]]]:
    """Annual EBIT and the lease and pension balances, per company and concept, newest period first."""
    way = "DESC" if policy == "as_last_known" else "ASC"
    out: dict[int, dict[str, list[dict]]] = {c: {} for c in ciks}
    for cik, concept, end, value, tag, filed in con.execute(f"""
            SELECT cik, concept, period_end, value, tag, filed
            FROM ({concepts_sql(policy, ("ebit", "pension_liability", *_LEASES))})
            WHERE list_contains($ciks, cik) AND period_kind = CASE WHEN concept = 'ebit' THEN 'annual' ELSE 'instant' END
            ORDER BY cik, concept, period_end DESC, filed {way}, accn {way}""", {"as_of": as_of, "ciks": ciks}).fetchall():
        out[cik].setdefault(concept, []).append({"end": end, "value": value, "tag": tag, "filed": filed})
    return out


def _interest(con, ciks: list[int], as_of: date, policy: Policy) -> dict[int, tuple[float, date, bool]]:
    """Interest expense of the last 12 months and the date they end, from the one line with the newest 12
    months (ties: the order of INTEREST), and whether it is the cash paid, which stands in only when no expense
    line is known. A figure too old to set against today's profit is left out."""
    lines = ",\n".join(f"{c} AS ({ttm_flow_sql(policy, f'SELECT * FROM pit WHERE concept = {c!r}')})" for c in INTEREST)
    each = " UNION ALL ".join(f"SELECT cik, value, period_end, {i} AS line FROM {c}" for i, c in enumerate(INTEREST))
    return {cik: (value, end, paid) for cik, value, end, paid in con.execute(f"""
                WITH pit AS MATERIALIZED (SELECT * FROM ({concepts_sql(policy, INTEREST)}) WHERE list_contains($ciks, cik)),
                {lines}
                SELECT cik, value, period_end, line = {len(INTEREST) - 1} AS paid FROM ({each})
                WHERE period_end >= $as_of - INTERVAL {STALE_FY_DAYS} DAY
                QUALIFY row_number() OVER (PARTITION BY cik ORDER BY paid, period_end DESC, line) = 1""",
                {"as_of": as_of, "ciks": ciks}).fetchall()}


def fiscal_years(rows: list[dict], policy: Policy = "as_last_known") -> list[dict]:
    """One row per fiscal year, newest first, at most YEARS. `rows` come newest period first. When a year is
    dated twice, the filing the policy prefers wins."""
    out: list[dict] = []
    for r in rows:
        if out and (out[-1]["end"] - r["end"]).days < SAME_YEAR_DAYS:
            newer = r["filed"] > out[-1]["filed"]
            if newer == (policy == "as_last_known") and r["filed"] != out[-1]["filed"]:
                out[-1] = r
        else:
            out.append(r)
    return [y for y in out if (out[0]["end"] - y["end"]).days < (YEARS - 0.5) * 365.25]


def _average(years: list[dict], n: int) -> dict:
    """Mean EBIT of the last n fiscal years. A year that is not stored is left out, never replaced by an older
    one; `years` says how many were found."""
    vals = [y["value"] for y in years if (years[0]["end"] - y["end"]).days < (n - 0.5) * 365.25]
    return {"name": f"{n}-year average", "ebit": sum(vals) / len(vals), "years": len(vals), "of": n,
            "first": years[len(vals) - 1]["end"], "last": years[0]["end"]}


def _leases(facts: dict[str, list[dict]], as_of: date) -> tuple[float | None, date | None]:
    """The newest whole operating lease debt: the total, or its two parts from the same balance sheet. Many
    filers give the total only in the 10-K and one part in each 10-Q (AN), so the date can be older."""
    total, current, noncurrent = ({r["end"]: r["value"] for r in reversed(facts.get(c, []))} for c in _LEASES)
    both = {d: current[d] + noncurrent[d] for d in current.keys() & noncurrent.keys()}
    known = {d: v for d, v in {**both, **total}.items() if (as_of - d).days <= STALE_FY_DAYS}
    return (known[max(known)], max(known)) if known else (None, None)


def _numbers(row: dict, facts: dict[str, list[dict]], interest: tuple[float, date, bool] | None, buyers: list[dict],
             as_of: date, policy: Policy) -> dict:
    ttm, ev, mcap, close = row["ebit_ttm"], row["ev"], row["mcap"], row["close_raw"]
    untrusted = [i for i in row["issues"] or [] if i in UNTRUSTED_EV]
    priced = not untrusted and bool(ev and ev > 0 and mcap and close)
    years = fiscal_years(facts.get("ebit", []), policy)
    # The screen's own test of the last 12 months' EBIT: its issues and its own date, never the cash flow's.
    end = row["ebit_period_end"]
    doubt = [i for i in row["issues"] or [] if i in GATE_ISSUES["ev_ebit"]]
    if ttm is not None and (end is None or (as_of - end).days > STALE_DAYS):
        doubt.append(f"it ends {end}, over {STALE_DAYS} days ago" if end else "its date is not known")
    years_old = bool(years) and (as_of - years[0]["end"]).days > STALE_FY_DAYS
    bases = [{"name": "Last 12 months", "ebit": ttm, "year_end": end}]
    if years:
        bases += [_average(years, 5), _average(years, 10)]
        earlier = [y for y in years if end is None or y["end"] < end]
        if earlier:
            best = max(earlier, key=lambda y: (y["value"], y["end"]))
            bases.append({"name": "Best earlier year", "ebit": best["value"], "year_end": best["end"]})
    for b in bases:
        ok = priced and b["ebit"] is not None and b["ebit"] > 0 and not (doubt if b is bases[0] else years_old)
        b["ev_ebit"] = ev / b["ebit"] if ok else None
        # One year is not a normal year, so the last 12 months are priced and not valued. EV less market cap is
        # net debt with noncontrolling interest. Shareholders cannot lose more than everything.
        b["value"] = (max(0.0, (VALUE_MULTIPLE * b["ebit"] - (ev - mcap)) / (mcap / close))
                      if ok and b["name"] != "Last 12 months" else None)
        b["vs_price"] = b["value"] / close - 1 if b["value"] is not None else None
    five = bases[1]["ebit"] if years and not years_old else None
    usable = ttm if not doubt else None
    leases, leases_end = _leases(facts, as_of)
    pension = next((r for r in facts.get("pension_liability", []) if (as_of - r["end"]).days <= STALE_FY_DAYS), None)
    owed, owed_end, cash = interest or (None, None, False)
    return {"bases": bases, "years": years, "untrusted": untrusted, "ebit_doubt": doubt, "ebit_end": end, "years_old": years_old,
            "vs_five": usable / five if usable is not None and five is not None and five > 0 else None,
            "above": sum(usable > y["value"] for y in years) if usable is not None and not years_old else None,
            "pretax_years": [y["end"].year for y in years if y["tag"] != "OperatingIncomeLoss"],
            "interest": owed, "interest_end": owed_end, "interest_paid": cash,
            "half_cover": usable / 2 / owed if usable is not None and owed is not None and owed > 0 else None,
            "leases": leases, "leases_end": leases_end,
            "pension": pension and pension["value"], "pension_end": pension and pension["end"], "buyers": buyers,
            "multiple": VALUE_MULTIPLE}


def research(con: duckdb.DuckDBPyConnection, rows: list[dict], as_of: date,
             policy: Policy = "as_last_known") -> dict[int, dict]:
    """The numbers for each screen row in `rows`, by CIK."""
    ciks = sorted(r["cik"] for r in rows)
    facts, interest = _facts(con, ciks, as_of, policy), _interest(con, ciks, as_of, policy)
    buyers: dict[int, list[dict]] = {c: [] for c in ciks}
    for cik, owner, usd, shares, held, held_on in con.execute(buyer_stakes_sql(BUYER_DAYS), {"as_of": as_of, "ciks": ciks}).fetchall():
        buyers[cik].append({"owner_cik": owner, "usd": usd, "shares": shares, "held": held, "held_on": held_on,
                            "bought_to_held": shares / held if held else None})
    return {r["cik"]: _numbers(r, facts[r["cik"]], interest.get(r["cik"]), buyers[r["cik"]], as_of, policy) for r in rows}
