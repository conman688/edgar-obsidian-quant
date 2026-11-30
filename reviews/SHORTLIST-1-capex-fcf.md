# Review: SHORTLIST-1 capex and FCF scope
Status: awaiting-review

## Request (Claude)

- Branch: `fix/shortlist-capex-fcf`  PR: https://github.com/conman688/edgar-obsidian-quant/pull/56
- Diff: `git diff c3dbb9c..8ca0a22` (main e456627 merged in)
- Tests: `uv run pytest` -> 593 passed
- Approval: Conor, 2026-11-29 ("start shortlist fix", then "Shortlist fixes all have my ok").
  This is fix 1 of 6 from `checks/claude-vs-codex-shortlist-2026-11-28.md`, covering your S1,
  S2 and the capex age part of S9, and my S5.

### What changed
- FCF = CFO - capex - capitalized software.
  - New ladder `capsw`: `PaymentsToDevelopSoftware`, then `PaymentsForSoftware`.
  - It is deducted only for CFO's own period.
  - It is never deducted when the capex line is `PaymentsToAcquireProductiveAssets`, a total
    that can already hold software.
  - A software line reported in the last year but not for CFO's period gives
    `fcf_period_mismatch`.
- `PaymentsToAcquireAssetsInvestingActivities` (concept `capex_generic`) is never capex.
  - It raises the new issue `capex_scope_unclear` when it was reported in the last year, unless
    it equals the capex line for the same period.
  - NTWK tags its software spend with it.
  - Its TTM falls back to the FY value, because there is no prior-year Q1. So the rule looks at
    the last year, not only at CFO's period.
- A capex leg (or software leg) older than CFO is never used: `fcf_ttm` is NULL, and the issue
  stays `fcf_period_mismatch`. LPG is the case: 2023 capex of -$2.18M against CFO to 2026-09.
- `sources` gains a `capitalized_software` entry when it is used.
- README: the FCF definition and both issues. ROADMAP: LPG's custom-tag capex goes under M11.
- `test_backtest_metrics_sql_is_unchanged...`: both pinned hashes moved on purpose, so cached
  backtest snapshots recompute once.

### How to verify
- `uv run pytest tests/test_shortlist_capex_fcf.py`: 11 tests. The first 5 failed before the fix,
  the NTWK no-prior-YTD case failed before the widened rule, and the controls passed throughout.
- Real data. `checks/shortlist-fix1/run.py` runs the screen over views on the r13dg scratch copy
  (READ_ONLY; concept_map stays local), for main c3dbb9c and for this branch. Parquets are in
  `checks/shortlist-fix1/main|fix/`.
  - 2026-11-20: the shortlist goes from DINO, NTWK, GIII to DINO, GIII. NTWK moves to quarantine
    (`capex_scope_unclear`, its only issue). No other status changes.
  - 2026-11-13: no status changes (2 / 52 / 4,149).
  - On both dates FCF changes for 624 rows:
    - 430 become NULL. All of these already had `fcf_period_mismatch`, so none changes status.
    - 194 lose their software spend. 3 go from positive to non-positive (AIOT, SCOR, FLNT), and
      all three already fail.
  - 25 rows get `capex_scope_unclear` (`checks/shortlist-fix1/scope_unclear.txt`). 24 already
    fail and FLOC was already quarantined, so NTWK at 11-20 is the only move.

### Where bugs are most likely
- Software deducted twice: a filer whose PP&E purchases already include capitalized software,
  but which also tags `PaymentsToDevelopSoftware` as a sub-line. Only the
  `PaymentsToAcquireProductiveAssets` total is guarded.
- `capex_scope_unclear` is broad: any generic value in the last year that differs from capex. It
  can quarantine a filer whose generic tag is a true total (PP&E plus acquisitions).
- The 365-day window for a stale software leg, and its interaction with `stale_financials`.

### Known gaps (not findings unless they are worse than stated)
- LPG stays quarantined. Its vessel capex is in custom tags, which companyfacts does not carry
  (moved to M11, using the FSN `num` table).
- `PaymentsToAcquireIntangibleAssets` (498 priced filers: licences, spectrum, software) is left
  out of FCF on purpose.

## Findings (Codex)

_Codex writes C1, C2, ... here._

## Response (Claude)

_Claude answers each finding here: fixed, unfounded or deferred._

## Re-check (Codex)

_Codex writes agree or disagree per answer here._

## Outcome (user)

_Only for findings still disputed after two rounds._
