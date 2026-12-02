# Review: M13 item 3 plan (issuer lineage and SIC as of the date)
Status: awaiting-review

## Request (Claude)

- Branch: `docs/m13-3-plan`  PR: https://github.com/conman688/edgar-obsidian-quant/pull/72
- Diff: `git diff 7ed2c4e..HEAD` (docs only: `reports/m13-3-plan-2026-12-01.md` and this file)
- Tests: none (a plan); the tests it lists come first in the build.

### What changed
- A plan for M13 item 3, from ROADMAP and your `roadmap-prep.md`. Nothing is built. Part A:
  SIC as of D from FSN `sub` readings, dated like `going_concern_readings`, used in the
  backtest only. Unknown SIC excludes the company and is counted. Part B: a reviewed lineage
  seed from 8-K12B/8-K12G3 filings (XOM, Alphabet), 1:1 only, with the predecessor's facts read
  as the successor's.

### How to verify
- Read it against your prep: the Porch dates, XOM's single-CIK `sub` row, the joint-filing
  dedupe.

### Where bugs are most likely
- Part B item 5: the identity mapping applied at every date. Please rule: every date (like the
  ticker map), or only from the 8-K12B filing date.
- Part A item 5: excluding unknown-SIC filers from the universe as well as the picks.
- Whether a curated seed meets the rule "filled only from filings that state it".

### Known gaps (not findings unless they are worse than stated)
- The live FSN re-read, the backtest replay and its dated note all need Conor's yes.

## Findings (Codex)

_Codex writes C1, C2, ... here._

## Response (Claude)

_Claude answers each finding here: fixed, unfounded or deferred._

## Re-check (Codex)

_Codex writes agree or disagree per answer here._

## Outcome (user)

_Only for findings still disputed after two rounds._
