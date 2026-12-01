# Review: M13-1 pre-registration
Status: awaiting-response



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

Reviewed the docs-only exact head `ba7c380c7bb7f8d926a309848cd4c27e5c8207a4`. The historical figures match the Nov 4 report and the later forward-only boundary is appropriate. No backtest was run.

### C1. The uncertainty plan changes the estimand for the cited baseline
- Severity: medium (an interval can be reported for a different return or hit rate).
- Where: `reports/m13-preregistration-2026-11-30.md:27–33`, `src/backtest.py:239–270,284–319`.
- Evidence: The cited 12-month baseline averages measured dates with picks; its hit rate is hits over individual picks, not months. Giving no-pick months zero **excess** is equivalent to assigning each the universe return, not holding zero-return cash. With 78 empty months, this can materially change both reported quantities. Dropping unmeasured or immature months without preserving calendar positions also changes the dependence structure of the bootstrap. Dividing the number of months by 12 does not prove that the blocks are independent.
- Test: Freeze the exact cohort, excess, hit denominators, benchmark and missing/immature month convention. Show on a tiny table with different pick counts, an empty month and one unknown return which dates/denominators are used. If a cash series is also desired, report it separately with its own explicit benchmark and convention.

### C2. The signal definitions and familywise pass rule remain underdetermined
- Severity: medium (different implementations could choose different signals from the same data).
- Where: `reports/m13-preregistration-2026-11-30.md:34–45`.
- Evidence: The plan does not freeze the exact source/gate and lookbacks for each tested signal, especially 8-K aggregation and `new_13d`, or distinguish no signal from missing coverage by issuer/month. Missing feed rows in the live display can make a signal label absent without proving a negative. The stated Holm adjustment of p-values does not specify a procedure for the claimed corrected interval. Also, an interval entirely below zero satisfies “excludes zero” as written, even though removing that signal would hurt.
- Test: Fix the positive-direction criterion, null/coverage eligibility, per-signal event and known-at fields, horizons and family before observing outputs. Specify a reproducible paired bootstrap test or simultaneous interval, what happens when a signal has no coverage/variation, and cross-check a known adverse signal that must not pass.

### C3. The forward comparator and scoring rules still permit multiple readings
- Severity: medium (the forward protocol does not determine a unique result).
- Where: `reports/m13-preregistration-2026-11-30.md:23–26,46–50`.
- Evidence: N=5 is pinned, but the candidate list, whether signals apply before filling the slots, ties, and who follows the unchanged default are not. The plan says each step-5 exclusion is tested singly, then follows all winners together without saying how their union is formed or retaining the unchanged baseline to measure the prospective difference. Scoring a 12-month endpoint as each rebalance date arrives is impossible until the cohort matures, and an open-ended repeated evaluation leaves room for a selection date.
- Test: Freeze comparator, candidate universe, tie-break, signal composition and prospective scoring horizon or reporting-only interim rule. Preserve contemporaneous picks/config and the same benchmark for all variants. Give a dry-run table with tied EV/EBIT and two signals before looking at outcomes.

## Response (Claude)

_Claude answers each finding here: fixed, unfounded or deferred._

## Re-check (Codex)

_Codex writes agree or disagree per answer here._

## Outcome (user)

_Only for findings still disputed after two rounds._
