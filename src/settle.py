"""Quarantine helper: for each quarantined company, the number to read by hand and the filing that should have it.

Where one number is all that is missing, `settle` turns the screen's own limits around: the debt, or the market cap,
with which the company would still pass. It reads the screen's rows and changes nothing in them.
"""
from __future__ import annotations

import math

from src.db.queries.fundamentals import MIN_MCAP, MIN_SHARES
from src.screen import Filters

DEBT = ("missing_debt", "stale_debt", "debt_sources_disagree", "debt_scope_unproved")
SHARES = ("missing_shares", "stale_shares", "one_class_shares", "implausible_shares", "multi_class_unverified", "share_jump")
CASH_FLOW = "operating cash flow and spending on property and software: cash flow statement"
READ = {
    **dict.fromkeys(("missing_cash", "stale_cash"), "cash and short-term investments: balance sheet"),
    **dict.fromkeys(DEBT, "total debt: balance sheet and debt note"),
    "stale_balance_sheet": "a newer balance sheet",
    "stale_nci": "noncontrolling interest: balance sheet",
    **dict.fromkeys(("missing_ebit", "mixed_ebit_tags"), "operating income, last 12 months: income statement"),
    **dict.fromkeys(("missing_fcf", "fcf_period_mismatch", "mixed_fcf_tags", "capex_scope_unclear"), CASH_FLOW),
    "stale_financials": "newer income and cash flow statements",
    **dict.fromkeys(SHARES, "shares of every class: cover page and equity note"),
}


def settle(r: dict, f: Filters) -> dict | None:
    """The values of the one missing number with which `r` has an EV above zero and passes the EV/EBIT and net debt limits:
    total debt, or for shares the market cap of all classes together. `low_in` and `high_in` say whether the limit itself
    passes, as it does in the screen. None when more than one number is in doubt. `fails`: no value passes."""
    issues = set(r["issues"])
    debt = issues <= set(DEBT)
    known = ("ebit_ttm", "cash_like", "nci", "nci_redeemable", "mcap" if debt else "debt", "close_raw")
    if not (debt or issues <= set(SHARES)) or None in (f.max_ev_ebit, f.max_net_debt_to_mcap, *(r[k] for k in known)):
        return None
    part = r["mcap" if debt else "debt"]
    above = r["cash_like"] - r["nci"] - r["nci_redeemable"] - part          # EV is zero here
    under = above + f.max_ev_ebit * r["ebit_ttm"]                           # EV/EBIT is at its limit here
    if debt:
        lows, highs = [(0.0, True)], [(f.max_net_debt_to_mcap * part + r["cash_like"], True)]
    else:
        net_debt = max(part - r["cash_like"], 0.0)
        least = net_debt / f.max_net_debt_to_mcap if f.max_net_debt_to_mcap else (float("inf") if net_debt else 0.0)
        lows, highs = [(float(MIN_MCAP), True), (least, True)], []
    low, low_in = max([*lows, (above, False)], key=lambda x: (x[0], not x[1]))      # on a tie the stricter one counts
    high, high_in = min([*highs, (under, False)])
    return {"kind": "debt" if debt else "shares", "low": low, "low_in": low_in, "high": high, "high_in": high_in,
            "fails": low > high or (low == high and not (low_in and high_in))}


def _cents(limit: float, passes: bool, up: bool) -> tuple[int, bool]:
    """A limit in whole cents, and whether that amount passes. A limit between two cents becomes the nearest cent that
    passes, so every amount in cents falls on the same side as in `settle`."""
    cents = round(limit * 100)
    if abs(cents / 100 - limit) > max(1e-6, abs(limit) * 4e-15):       # more than the noise of a float
        cents, passes = math.ceil(limit * 100) if up else math.floor(limit * 100), True
    return cents, passes


def _usd(cents: int) -> str:
    return f"${cents // 100:,}" + (f".{cents % 100:02d}" if cents % 100 else "")


def _passes(s: dict, close: float) -> str:
    """The limits of `settle` in words, and for shares the screen's own least count, which no market cap settles.
    The whole shares inside the range are counted from the limits and the price as shown. A stored close is a rounded
    float (37.92 is 37.91999816894531), so the price shown has at most four decimals."""
    (least, low_in), (most, high_in) = _cents(s["low"], s["low_in"], up=True), _cents(s["high"], s["high_in"], up=False)
    low, high = _usd(least), _usd(most)
    top = f"{'at most' if high_in else 'under'} {high}"
    if s["kind"] == "debt":
        return top if s["low"] == 0 and s["low_in"] else f"{f'{low} or more' if low_in else f'over {low}'} and {top}"
    price = max(round(close * 10_000), 1)                                                  # in hundredths of a cent, as the limits below
    n = max(-(-least * 100 // price) if low_in else least * 100 // price + 1, MIN_SHARES)
    m = most * 100 // price if high_in else (most * 100 - 1) // price
    shown = f"{price // 10_000:,}." + f"{price % 10_000:04d}"[:2] + f"{price % 10_000:04d}"[2:].rstrip("0")
    return (f"a market cap {f'of {low} or more' if low_in else f'over {low}'} and {top}, all classes together, and at least "
            f"{MIN_SHARES:,} shares; {f'that is {n:,} to {m:,} shares' if n <= m else 'no such count fits'} if every class is worth "
            f"${shown}")


def _url(r: dict) -> str:
    """The SEC's page for the newest filing the screen read: its menu has the cover, statements and notes."""
    filings = [(s["period_end"], s["accns"][-1]) for s in r["sources"] or [] if s["accns"] and s["period_end"]]
    if not filings:
        return f"https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&CIK={r['cik']:010d}&owner=exclude&count=40"
    return f"https://www.sec.gov/cgi-bin/viewer?action=view&cik={r['cik']}&accession_number={max(filings)[1]}&xbrl_type=v"


def _on_file(r: dict, kind: str) -> list[tuple]:
    """(tag or None, value, date) already stored for the number in doubt."""
    if kind == "shares":
        whole = [(None, r["shares_adj"], r["shares_period_end"])] if r["shares_adj"] is not None else []
        return whole + [(c["member"].split(":")[-1].removesuffix("Member"), c["shares"], c["dei_date"])
                        for c in r["cover_classes"] or []]
    return ([(None, r["debt"], r["debt_period_end"])] if r["debt"] is not None else []) + [
        (c["tag"], c["value"], c["period_end"]) for k in r["issue_checks"] or [] for c in k["candidates"] or []]


def helper(rows: list[dict], f: Filters) -> dict[str, list[dict]]:
    """Every quarantined row of a screen in one group: `one` number settles it, it `fails` whatever that number is,
    `several` are missing, or the stored SEC data lacks the basis (`no_annual`: no annual figures; `foreign`: annual
    reports only)."""
    out: dict[str, list[dict]] = {"one": [], "fails": [], "several": [], "no_annual": [], "foreign": []}
    for r in (r for r in rows if r["status"] == "quarantine"):
        x = {"ticker": r["ticker"], "cik": r["cik"], "url": _url(r)}
        if "foreign_filer" in r["issues"]:
            out["foreign"].append(x)
        elif any(k["reason"] == "no_annual_in_stored_facts" for k in r["issue_checks"] or []):
            out["no_annual"].append(x)
        elif s := settle(r, f):
            out["fails" if s["fails"] else "one"].append(
                {**x, **s, "passes": None if s["fails"] else _passes(s, r["close_raw"]), "on_file": _on_file(r, s["kind"])})
        else:
            out["several"].append({**x, "read": list(dict.fromkeys(READ[i] for i in r["issues"] if i in READ)),
                                   "other": [i for i in r["issues"] if i not in READ]})
    return {k: sorted(v, key=lambda x: x["ticker"]) for k, v in out.items()}
