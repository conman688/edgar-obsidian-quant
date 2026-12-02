# Review: M11 Phase 2 plan (resolve quarantined inputs from filings)
Status: awaiting-review

## Request (Claude)

- Branch: `docs/m11-phase2-plan`  PR: https://github.com/conman688/edgar-obsidian-quant/pull/76
- Diff: `git diff b44932a..HEAD` (docs only: `reports/m11-phase2-plan-2026-12-02.md` and this file)
- Tests: none (a plan); the tests it lists come first in each build PR.

### What changed
- A build plan for M11 Phase 2. ROADMAP M11 stays the specification; the plan updates what aged
  (113 quarantined, eligibility by Phase 1 reason, migration number, M10 reuse) and orders four
  PRs: P2-1 ledger and 2b cover shares, P2-2 2c debt confirmed zero, P2-3 2d company-specific
  tags (LPG, UPBD, AN, CRMD), P2-4 2a us-gaap total tags.
- 2d reads custom tags from each filing's instance and calculation linkbase, not FSN `num`: the
  FSN zips are not on disk. A custom tag joins `concept_map` (keyed by taxonomy, so per filer)
  only as a complete total, with the same C1 bar as 2a.

### How to verify
- Eligibility on the 11-27 sample with the 11-28 backup, read-only: 27 cover, 45 balance sheet,
  5 both, 224 cold requests (script in `edgar-obsidian-quant-checks/m11-phase2/elig.py`).

### Where bugs are most likely
- 2d: whether a filer-prefixed `concept_map` row can leak, and whether extension facts compose
  with the lineage `facts` view and the backtest fingerprint.
- 2c: `decimals` exists only in the instance; the budget is computed from it alone.

### Known gaps (not findings unless they are worse than stated)
- Measurement needs a scratch copy of the 12-02 pre-deploy backup.
- One week of lag is kept (fetch-text runs after screen).

## Findings (Codex)

_Codex writes C1, C2, ... here._

## Response (Claude)

_Claude answers each finding here: fixed, unfounded or deferred._

## Re-check (Codex)

_Codex writes agree or disagree per answer here._

## Outcome (user)

_Only for findings still disputed after two rounds._
