"""Sector mix of the M13 picks per month (ROADMAP item 16): a dated diagnostic, never an input.

A pick's sector is the SIC division of the SIC its filings carried as of the rebalance, dated by
filing (sic_resolved_sql, as_filed), never today's companies.sic. Each submission is resolved as of
the rebalance first; then the company's newest filing day decides. Nothing proved by then is
Unknown: no reading, an ambiguous submission on that day, or submissions of that day that
disagree, where only the accession order would choose (review C1).

Picks, order and returns never read this.
"""
from __future__ import annotations

from collections import Counter
from datetime import date

import duckdb

from src.db.queries import sic_resolved_sql

UNKNOWN, OTHER = "Unknown", "Nonclassifiable"
# The SIC manual's divisions A to J, by two-digit major group.
DIVISIONS = ((1, 9, "Agriculture, forestry and fishing"), (10, 14, "Mining"), (15, 17, "Construction"),
             (20, 39, "Manufacturing"), (40, 49, "Transportation, communications and utilities"),
             (50, 51, "Wholesale trade"), (52, 59, "Retail trade"), (60, 67, "Finance, insurance and real estate"),
             (70, 89, "Services"), (91, 97, "Public administration"))


def division(sic: int | None) -> str:
    if sic is None:
        return UNKNOWN
    return next((name for lo, hi, name in DIVISIONS if lo <= sic // 100 <= hi), OTHER)


def _sics(con: duckdb.DuckDBPyConnection, as_of: date, ciks: list[int]) -> dict[int, int | None]:
    return dict(con.execute(f"""
        WITH r AS (SELECT * FROM ({sic_resolved_sql('as_filed')}) WHERE list_contains($ciks, cik))
        SELECT cik, CASE WHEN bool_and(sic IS NOT NULL) AND count(DISTINCT sic) = 1 THEN any_value(sic) END
        FROM r WHERE filed = (SELECT max(filed) FROM r r2 WHERE r2.cik = r.cik) GROUP BY cik""",
                            {"as_of": as_of, "ciks": ciks}).fetchall())


def _ordered(counts: Counter) -> dict[str, int]:
    return dict(sorted(counts.items(), key=lambda kv: (-kv[1], kv[0])))


def sector_counts(con: duckdb.DuckDBPyConnection, months: list[dict]) -> dict:
    """Per month of m13.months_from_ranked's list, every pick in one sector, so each month and the
    totals add up to the picks. Mature or not: a sector needs no return."""
    out, totals, groups = [], Counter(), Counter()
    for m in months:
        ciks = [p["cik"] for p in m["picks"]]
        known = _sics(con, date.fromisoformat(m["as_of"]), ciks) if ciks else {}
        sics = [known.get(c) for c in ciks]
        here = Counter(division(s) for s in sics)
        out.append({"as_of": m["as_of"], "picks": len(ciks), "sectors": _ordered(here)})
        totals += here
        groups += Counter(f"{s // 100:02d}" for s in sics if s is not None)
    return {"picks": totals.total(), "unknown": totals[UNKNOWN], "totals": _ordered(totals),
            "major_groups": _ordered(groups), "months": out}


def render(s: dict) -> list[str]:
    """The report's lines: the mix over all months, then each month with a pick."""
    held = [m for m in s["months"] if m["picks"]]
    lines = ["## Picks by sector (diagnostic)", "",
             "SIC division as of each rebalance, by the filings' own SIC from the day after filing; Unknown where "
             "none is proved by then. Mature and immature months. Descriptive only: no pick, order or return reads "
             "it, and it does not show which sector the returns came from.", "",
             f"{s['picks']} picks in {len(held)} of {len(s['months'])} months; {s['unknown']} unknown.", "",
             "| Sector | Picks | Share | Months |", "|---|---|---|---|"]
    lines += [f"| {name} | {n} | {n / s['picks']:.1%} | {sum(name in m['sectors'] for m in held)} |"
              for name, n in s["totals"].items()]
    lines += ["", "Two-digit SIC groups (picks): "
              + (", ".join(f"{g} ({n})" for g, n in s["major_groups"].items()) or "none") + ".", "",
              "| Month | Picks | Mix |", "|---|---|---|"]
    return lines + [f"| {m['as_of']} | {m['picks']} | " + ", ".join(f"{k} {n}" for k, n in m["sectors"].items()) + " |"
                    for m in held]


def corrected_mix(con: duckdb.DuckDBPyConnection, plain: list[dict], corrected: list[dict],
                  shadow: set[tuple[str, int]]) -> dict:
    """Item 16 beside the survivorship correction (item 9): the mix of the uncorrected picks, of the
    corrected picks, and of the corrected picks that are shadow rows ((as_of, cik) in `shadow`).
    For lists supplied independently, corrected minus shadow need not be the uncorrected. The default
    (survivorship) keeps every shortlist row: a shadow row can change rank but drops no priced pick."""
    only = [{**m, "picks": [p for p in m["picks"] if (m["as_of"], p["cik"]) in shadow]} for m in corrected]
    return {"uncorrected": sector_counts(con, plain), "corrected": sector_counts(con, corrected),
            "shadow": sector_counts(con, only)}


def render_corrected(s: dict) -> list[str]:
    """The survivorship note's lines: one column per list, then each month with a shadow pick."""
    sh = s["shadow"]
    held = [m for m in sh["months"] if m["picks"]]
    names = sorted(set(s["uncorrected"]["totals"]) | set(s["corrected"]["totals"]),
                   key=lambda n: (-s["corrected"]["totals"].get(n, 0), n))
    lines = ["## Picks by sector, with the shadow picks (diagnostic)", "",
             "SIC division as of each rebalance, dated as in the M13 report's sector section. The corrected "
             "picks are the same in every scenario (only returns differ). The default shortlist has no cutoff: "
             "it adds every qualifying shadow row, which can change rank but drops no priced pick. Descriptive "
             "only: no pick, order or return reads it.", "",
             f"{sh['picks']} shadow picks in {len(held)} months; {sh['unknown']} unknown.", "",
             "| Sector | Uncorrected | Corrected | of which shadow |", "|---|---|---|---|"]
    lines += [f"| {n} | {s['uncorrected']['totals'].get(n, 0)} | {s['corrected']['totals'].get(n, 0)} | "
              f"{sh['totals'].get(n, 0)} |" for n in names]
    lines += [f"| Total | {s['uncorrected']['picks']} | {s['corrected']['picks']} | {sh['picks']} |", "",
              "| Month | Shadow picks | Mix |", "|---|---|---|"]
    return lines + [f"| {m['as_of']} | {m['picks']} | " + ", ".join(f"{k} {n}" for k, n in m["sectors"].items()) + " |"
                    for m in held]
