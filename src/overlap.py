"""Overlap check: do two or more of your holdings fall for the same reason? (SHORTLIST-QUESTIONS.md 6b)

The user types the tickers; nothing is stored and no broker is asked. Two holdings are linked by the same line of
business (the first three digits of the SIC code on file with the SEC) or by the same outside force (DRIVERS). No
price is read. For reading only: it is not part of the screen.
"""
from __future__ import annotations

import duckdb

# What a company's results lean on most, by SIC code: a hand-made list, so a judgement and not a measurement. A
# code can be under several. A company that buys a lot of a thing is listed with those that sell it: the price
# moves both, though not always the same way.
DRIVERS = {
    "Oil, gas and fuel prices": ((1220, 1221), (1311, 1389), (2860, 2870), (2911, 2990), (3533, 3533), (4210, 4213),
                                 (4400, 4412), (4512, 4522), (4610, 4610), (4922, 4932), (5171, 5172), (6792, 6792)),
    "Shipping and freight demand": ((3715, 3715), (3743, 3743), (4011, 4013), (4210, 4213), (4400, 4412), (4513, 4513),
                                    (4700, 4731)),
    "Car and truck sales": ((3011, 3011), (3711, 3716), (5010, 5013), (5500, 5531), (7510, 7510)),
    "House building and mortgage rates": ((1520, 1531), (1700, 1731), (2400, 2452), (2510, 2511), (3211, 3290), (3430, 3442),
                                          (3585, 3585), (3630, 3634), (5030, 5031), (5070, 5074), (5200, 5211), (5700, 5712),
                                          (6500, 6552)),
    "Shoppers' spending on things they can put off": (
        (2300, 2390), (2510, 2511), (3021, 3021), (3100, 3140), (3630, 3651), (3910, 3949), (5130, 5130), (5311, 5399),
        (5600, 5735), (5810, 5812), (5940, 5945), (5960, 5961), (7000, 7011), (7810, 7997)),
    "Farm and food prices": ((100, 900), (2000, 2090), (2870, 2870), (3523, 3523), (5140, 5159), (5400, 5411)),
    "Metal prices and mining": ((1000, 1090), (1400, 1400), (3310, 3390), (3532, 3532), (5050, 5051)),
    "The chip and electronics cycle": ((3559, 3559), (3570, 3579), (3661, 3679), (3825, 3827), (5045, 5045), (5063, 5065)),
    "Business spending on software and technology": ((3570, 3579), (3661, 3669), (7370, 7374), (8742, 8742)),
    "Drug approvals and what governments and insurers pay for care": (
        (2833, 2836), (3841, 3851), (4100, 4100), (5047, 5047), (5122, 5122), (5912, 5912), (6324, 6324), (8000, 8093)),
    "Defence budgets": ((3480, 3489), (3720, 3730), (3760, 3769), (3795, 3795), (3812, 3812)),
    "Interest rates and credit losses": ((6021, 6211), (6311, 6411), (6500, 6552), (6798, 6799)),
    "Power demand and regulated rates": ((3510, 3511), (3612, 3621), (4900, 4991)),
}


def _drivers(sic: int) -> list[str]:
    return [name for name, ranges in DRIVERS.items() if any(lo <= sic <= hi for lo, hi in ranges)]


def _industries(con: duckdb.DuckDBPyConnection, tickers: list[str]) -> dict[str, tuple[int, int | None, str]]:
    return {t: (cik, sic, what) for t, cik, sic, what in con.execute(
        "SELECT t.ticker, t.cik, c.sic, coalesce(c.sic_description, 'unnamed industry') FROM tickers t "
        "LEFT JOIN companies c USING (cik) WHERE list_contains($t, t.ticker) ORDER BY t.ticker", {"t": tickers}).fetchall()}


def overlaps(con: duckdb.DuckDBPyConnection, typed: list[str]) -> dict:
    """What links the holdings: `business` and `drivers` as (name, tickers), only where two or more companies
    share it. `alone`: looked up, and no link found; `uncovered` are those of them DRIVERS says nothing about."""
    tickers = sorted({x for t in typed if (x := t.strip(" ,;").upper().replace(".", "-"))})
    found = _industries(con, tickers)
    unknown = {t: "no industry on file, such as a fund" if t in found else "not a ticker the SEC lists"
               for t in tickers if t not in found or not found[t][1]}
    by_company: dict[int, list[str]] = {}
    for t in tickers:
        if t not in unknown:
            by_company.setdefault(found[t][0], []).append(t)
    held = {ts[0]: found[ts[0]] for ts in by_company.values()}          # one ticker speaks for the company
    lines: dict[int, list[str]] = {}
    for t, (_, sic, _) in held.items():
        lines.setdefault(sic // 10, []).append(t)
    business = [(" / ".join(sorted({held[t][2] for t in ts})), sorted(ts)) for ts in lines.values() if len(ts) > 1]
    drivers = [(name, ts) for name in DRIVERS
               if len(ts := sorted(t for t, (_, sic, _) in held.items() if name in _drivers(sic))) > 1]
    linked = {t for _, ts in business + drivers for t in ts}
    return {"business": sorted(business), "drivers": drivers, "alone": sorted(held.keys() - linked), "unknown": unknown,
            "uncovered": sorted(t for t in held.keys() - linked if not _drivers(held[t][1])),
            "same_company": [ts for ts in by_company.values() if len(ts) > 1],
            "industries": {t: (sic, what) for t, (_, sic, what) in sorted(held.items())}}


def render(o: dict) -> str:
    out = ["Same line of business:"] + ([f"- {name}: {', '.join(ts)}" for name, ts in o["business"]] or ["- none"])
    out += ["", "Depend on the same thing:"] + ([f"- {name}: {', '.join(ts)}" for name, ts in o["drivers"]] or ["- none"])
    rest = [f"- One company, two tickers: {', '.join(ts)}" for ts in o["same_company"]]
    for what, ts in (("No link found", [t for t in o["alone"] if t not in o["uncovered"]]),
                     ("No link found, but the list has nothing on this industry", o["uncovered"])):
        rest += [f"- {what}: {', '.join(ts)}"] if ts else []
    rest += [f"- Not checked: {t} ({why})" for t, why in o["unknown"].items()]
    out += ["", "The rest:", *rest] if rest else []
    out += ["", "Industry on file with the SEC:"] + [f"- {t}: {what} (SIC {sic:04d})" for t, (sic, what) in o["industries"].items()]
    return "\n".join(out + [
        "", "The links come from that industry code and a hand-made list of what each industry depends on. A code can be old or",
        "too broad. Holdings with no link here can still fall together; it does not mean they are independent."])
