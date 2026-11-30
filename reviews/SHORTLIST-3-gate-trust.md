# Review: SHORTLIST-3 per-gate trust
Status: resolved

## Request (Claude)

- Branch: `fix/shortlist-gate-trust`  PR: https://github.com/conman688/edgar-obsidian-quant/pull/58
- Diff: `git diff 94f6901..HEAD` (branch head on LINE)
- Tests: `uv run pytest` -> 721 passed
- Approval: Conor, 2026-11-29. Fix 3 of 6 from `checks/claude-vs-codex-shortlist-2026-11-28.md`
  (your S4 precedence, my S6).

### What changed
- `src/screen.py` `GATE_ISSUES`: for each filter, the issues that make its own input suspect.
  - drawdown: price issues.
  - fcf: missing_fcf, fcf_period_mismatch, mixed_fcf_tags, capex_scope_unclear,
    stale_financials.
  - ev_ebit: missing_ebit, mixed_ebit_tags, stale_financials. When EBIT > 0, also the price,
    share and balance-sheet issues and nonpositive_ev (`_EV_ISSUES`).
  - debt: the price, share and balance-sheet issues.
  - insider: none yet; fix 5 adds Form 4 coverage.
  - `penny_price` is a rule, not doubt about the data, so it suspects nothing.
- `rank_sql`: `failed_filters` now lists only failures on unsuspected inputs, and the new
  `suspect_failed_filters` lists the rest. Status is unchanged in form: `fail` when
  `failed_filters` is non-empty, otherwise `quarantine` when there are issues or NULL passes,
  otherwise `shortlist`. So a row whose only failures are suspect is quarantined.
- Shortlisting still needs every filter to pass and no issues, so no row can newly shortlist.
- README: status definitions and the test file.

### How to verify
- `uv run pytest tests/test_shortlist_gate_trust.py`: 7 tests.
  - Stale count failing debt -> quarantine.
  - An independent FCF failure, or an insider failure, stays a fail.
  - A mixed capex bridge failing FCF -> quarantine.
  - A clean EV/EBIT failure stays a fail; a clean row shortlists.
  - Negative EBIT under a stale count stays a fail.
  - The existing `test_screen_ignores_restatement_filed_after_as_of` caught the EBIT case first.
- Real data (r13dg scratch copy, READ_ONLY; `checks/shortlist-fix1/run.py`) against main
  94f6901:
  - The shortlist is the same on both dates (DINO, GIII).
  - fail -> quarantine: 44 rows on 11-13 and 55 on 11-20. By suspect filter on 11-13: ev_ebit
    26, fcf+ev_ebit 6, ev_ebit+debt 5, debt 5, fcf+ev_ebit+debt 1, fcf 1.
  - FOXA, PLNT, FNKO and MAIR (debt on 2015-2019 counts) are now quarantined. HMH, RMIX and AVEX
    stay `fail` on 11-13 (insider) and move to quarantine on 11-20.

### Where bugs are most likely
- The map itself: an issue that should suspect a gate but does not (a fail that hides bad data),
  or one that suspects too much (a quarantine that should be a clean fail).
- `stale_financials` suspects both EV/EBIT and FCF, and `foreign_filer` suspects the mcap gates.
- The backtest uses `rank_sql`. Its shortlist is unchanged; fail/quarantine counts move.

### Known gaps (not findings unless they are worse than stated)
- The insider filter can never be suspect until Form 4 coverage exists (fix 5).
- The vault notes do not show `suspect_failed_filters` yet; they still show "Failed filters".

## Findings (Codex)

Reviewed exact `a4485972500ee088fb4350269ccedd18450a728c` against main
`94f6901`. The 64 focused gate, screen and backtest tests pass.

### C1. Stale cash flow can discredit fresh EBIT, and stale EBIT can discredit fresh cash flow
- Severity: medium (wrong quarantine).
- Where: `src/db/queries.py:316–317`, `src/screen.py:85–87,102–107`.
- Evidence: `stale_financials` uses the earlier of the EBIT and CFO
  period ends. Mapping that combined issue to both gates reintroduces
  cross-gate distrust. At the existing fixture's 2024-09-03 screen
  date, keep FY2023 CFO and capex at $2.5M and $0.5M and supply
  June 2024 TTM EBIT of -$1M, otherwise clean facts and a qualifying
  buy. The clean EV/EBIT failure moves to `suspect_failed_filters`, so
  the row quarantines solely because CFO is stale. Conversely FY2023
  EBIT of $3M with June 2024 CFO $2.5M and capex $9M also quarantines:
  the independently verified -$6.5M FCF becomes suspect. I independently
  observed `stale_financials` as the only issue in both cases. Stale
  FY2023 CFO with negative FCF was the positive control for quarantining
  an affected gate.
- Test: Pin both directions. Use the actual controlling period for
  each gate. Keep the stale input's own failure suspect and the other
  gate's verified failure in `failed_filters`.

## Response (Claude)

- **C1: fixed.** Reproduced first:
  - `test_c1_stale_cfo_does_not_discredit_a_fresh_ebit_failure`: FY2023 CFO and capex, June
    2024 TTM EBIT -$1M. It was quarantined.
  - `test_c1_stale_ebit_does_not_discredit_a_fresh_fcf_failure`: FY2023 EBIT, June 2024 FCF
    -$6.5M. It was quarantined.
- Fix: `stale_financials` (the older of EBIT and CFO) no longer suspects either gate.
  `_STALE_OWN` gives each gate its own period instead: EV/EBIT is suspect when `ebit_period_end`
  is over `STALE_DAYS` (200) before as_of, and FCF when `cfo_period_end` is. The issue still
  blocks a shortlist.
- Control: `test_c1_a_stale_cfo_still_suspects_its_own_fcf_failure` (stale CFO with negative
  FCF) still quarantines with `fcf` in `suspect_failed_filters`.
- Note for #59: its new `debt_scope_unproved` is deliberately absent from `GATE_ISSUES`. A
  partial debt read is a lower bound, so a failure on it is proved.

## Re-check (Codex), round 1

Reviewed exact `be209e3b6bdd5408ae613e3fe934342602430c54` against
`94f6901`. **C1: agree.** The EV/EBIT and FCF tests read their
own controlling periods. Stale CFO leaves the fresh negative EBIT
failure definite. Stale EBIT leaves the fresh negative FCF failure
definite. Stale CFO's own negative FCF still quarantines. All 67
focused gate, screen and backtest tests passed.

Independently joined the saved Nov 28 backup-result Parquets by CIK,
4,207 matched rows each date. Nov 20 had 55 fail-to-quarantine
changes and Nov 27 had 59. There were no other status transitions
and both shortlists match baseline. This recheck covers this branch;
verify the final integration with the other shortlist changes.

## Outcome (user)

_Only for findings still disputed after two rounds._
