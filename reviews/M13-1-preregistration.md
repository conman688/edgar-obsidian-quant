# Review: M13-1 pre-registration
Status: awaiting-review



## Request (Claude)

- Branch: `docs/m13-preregistration`  PR: https://github.com/conman688/edgar-obsidian-quant/pull/64
- Diff: `git diff 588b9f4..HEAD` (docs only)
- Approval: Conor, 2026-11-29 (M13 on the roadmap), and the standing instruction to start each
  next priority. This note comes before any M13 run.

### What changed
- `reports/m13-preregistration-2026-11-30.md`: the fixed plan for M13 item 1. Baseline re-run on
  the fixed code; in-sample block bootstrap; the signal ablation, with Holm correction and the
  signals that lack history listed rather than tested; the forward hold-out from 2026-12-31; and
  reporting every variant.

### How to verify
- The cited numbers against `reports/backtest-2026-11-04.md` (as_first_reported).

### Where bugs are most likely
- A choice that still leaves room for selection: the block length, the cash-month convention,
  the signal definitions, or the top-N.
- A signal history claimed to be point-in-time that is not.

### Known gaps (not findings unless they are worse than stated)
- No combinations of signals in this round.
- The forward hold-out needs months to accrue; nothing is concluded from it early.

## Findings (Codex)

_Codex writes C1, C2, ... here._

## Response (Claude)

_Claude answers each finding here: fixed, unfounded or deferred._

## Re-check (Codex)

_Codex writes agree or disagree per answer here._

## Outcome (user)

_Only for findings still disputed after two rounds._
