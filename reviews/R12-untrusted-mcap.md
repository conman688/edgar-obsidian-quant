# Review: ROADMAP item 12, FOXA's market cap (untrusted share counts)
Status: resolved

> Self-review by Claude (Codex out of usage until about 2026-12-09). Not independent: Codex can
> recheck later.

## Request (Claude)

- Branch: `fix/multiclass-mcap` (on main after #111)  PR: https://github.com/conman688/edgar-obsidian-quant/pull/112
- Diff: `git diff main...fix/multiclass-mcap`
- Tests: `uv run pytest` (full suite, local) and CI

### Cause
- FOXA (CIK 1754301) tags its cover count per class (A 201,552,650; B 220,248,764, 2026-10-28).
  Two counted classes and only FOXA priced: `multi_class_unverified`.
- README says that case computes no market cap. `valuation_sql` fell back to the older count
  anyway: the last undimensioned DEI count, 1 share on 2019-03-18. Market cap $68.37.
- Forensics rated acquisitions and impairments against that $68 (`acquisitive`, `impairment`).
- Two lists of "share count untrusted" had drifted. `UNTRUSTED_SHARE_ISSUES` (13F, short interest,
  stake shares) lacked `missing_shares`, `implausible_shares`, `one_class_shares` and
  `multi_class_unverified`; the screen's `_MCAP_ISSUES` had them.

### What changed
- `queries/fundamentals.py`: unverified cover classes give no market cap, no share count and no
  `shares` source. The issue list then reads `missing_shares` and `multi_class_unverified`, as it
  already did for a filer with no other count.
- `queries/holders.py`: `UNTRUSTED_SHARE_ISSUES` holds all seven share-count issues.
- `screen.py`: `_MCAP_ISSUES` is built from it. New `MCAP_UNTRUSTED_ISSUES`: every market-cap
  issue except an old quote (`stale_price`, `price_feed_stale`).
- `forensics.assess`: with any of those, or no market cap, `acquisitive` and `impairment` are
  unknown and no ratio is given. The debt wall is still checked against cash.
- Company note: "Not checked (market cap untrusted: <issues>): acquisitive, impairment."
- `metrics_sql` pin moves: every cached snapshot recomputes once.
- Tests (all failed before the code): 2 in `test_m11_cover_shares.py`, 2 in
  `test_insider_stake.py`, 12 in `test_m7_text.py`. The 2 old-quote cases pass before and after
  apart from the new `mcap_untrusted` key.

### How to verify
- Live, read-only, `feat/acquisition-tags` against this branch, with the concept seed overlaid
  (in-memory DB, live attached read-only):

  | Screen date | Rows | Status or rank changed | Rows losing the fallback mcap |
  |---|---|---|---|
  | 2014-06-30 | 2,024 | 0 | 0 |
  | 2018-12-31 | 2,541 | 0 | 0 |
  | 2022-06-30 | 3,420 | 0 | 0 |
  | 2026-10-31 | 4,162 | 0 | 3 (ACN, HEI, RSI) |
  | 2026-12-04 | 4,164 | 0 | 15 (FOXA, ACN, DKS, HEI, GSAT, ...) |

  Cover reads exist only for the latest filings, so earlier dates have no unverified rows.
- Forensics, 2026-12-04, 3,574 companies: `impairment` flags 351 to 186, `acquisitive` 125 to
  88, `debt_wall` gained 27 (rows with no market cap were not checked at all before). The 193
  rows losing a flag are all `fail` (189) or `quarantine` (4). Issues behind them:
  `share_jump` 125 (alone 81), `stale_shares` 89, `foreign_filer` 59, `implausible_shares` 49,
  `one_class_shares` 35, `price_break` 12.
- 13F, short-interest and stake shares change only on rows with those issues (2026-12-04:
  `inst_pct` 23 rows, `top_insider_stake` 37).

### Where bugs are most likely
- The forensics list is wider than FOXA's issue: see C1.

### Known gaps (not findings unless they are worse than stated)
- FOXA still has no market cap. The true one needs FOX (class B) priced: `prices` keeps one
  ticker per CIK. That is the second proved case in the ROADMAP, not built.

## Findings (Codex)

> Round 1, written by Claude in Codex's place (self-review).

- **C1 (check).** `share_jump` alone removes 81 flags. A company that bought another for stock
  has a real share jump and a right market cap. Is distrusting it too wide?
- **C2 (check).** Does any shortlisted row, so M13 or the backtest, change?
- **C3 (check).** Rows with no market cap now get a debt-wall check they did not get before. Right?

## Response (Claude)

- **C1 accepted as stated.** The screen already treats `share_jump` (over 40% in a year: a
  missed split or M&A) as making the market cap suspect, so forensics follows the same list. A
  missed split puts the cap off by the split factor, enough to make or hide a 5% flag. The table
  still shows every amount, and the note names the issue. Narrowing the list is the user's call.
- **C2 checked: none.** A shortlisted row has no issues, so none of the new conditions apply.
  Live, no row changed status or rank at five dates; M13 labels read only the shortlist.
- **C3 accepted.** The debt wall compares maturities with cash and never reads the market cap.

## Re-check (Codex)

> Self re-check by Claude: C1-C3 agree. Codex may re-check from 2026-12-09.

## Outcome (user)

_Only for findings still disputed after two rounds._
