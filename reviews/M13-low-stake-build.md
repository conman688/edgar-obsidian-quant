# Review: M13 low_insider_stake build
Status: resolved

> Self-review by Claude (Codex out of usage until about 2026-12-09). Not independent: Codex can
> recheck later.

## Request (Claude)

- Branch: `feat/m13-low-stake`  PR: https://github.com/conman688/edgar-obsidian-quant/pull/105
- Diff: `git diff origin/main..feat/m13-low-stake`
- Tests: `uv run pytest` -> 1326 passed locally

### What changed
- `src/m13.py`:
  - `SIGNALS` gains `low_insider_stake`, and `LOW_STAKE = 0.10`, fixed by the plan
    (`reports/m13-stake-plan-2026-12-06.md`).
  - `stake_known_sql()`: Form 4 complete from as_of - 731 days through as_of - 1, the window
    `insider_stake_sql` reads.
  - `low_stake_label()` sets the label:
    - positive when the stake is below 10% with no note;
    - negative from 10% to 100%;
    - unknown otherwise, or when the window is not complete.
  - `labels()` reads `top_insider_stake` and its note from `informational_sql`, as it does for
    the other signals. `source_coverage()` checks `stake_known_sql()` on every month.
- `tests/test_m13_low_stake.py`: 23 tests.
- ROADMAP M12 item 12: the build record.

### How to verify
- `uv run pytest tests/test_m13_low_stake.py` should print 23 passed.
- Before the code, 16 of 16 failed (`KeyError: 'low_insider_stake'`).
- Mutation checks:
  - `<` changed to `<=` fails 2 tests;
  - removing the coverage check fails 3.
- Live, read-only (no return read):
  - `source_coverage` over 2012-01-31 to 2026-10-31 shows `low_insider_stake` and
    `cluster_sell` known on 178 of 178 months;
  - default's shortlist on 2026-10-31 shows GIII negative and DINO positive.

### Where bugs are most likely
- The label and the coverage reading different windows. Both use `STAKE_RECENT_DAYS`, and the
  edge is tested: data sets from 2022q3 make AS_OF known, and from 2022q4 do not.
- The backtest panel lacking a column the stake needs.

### Known gaps (not findings unless they are worse than stated)
- An untrusted share count quarantines the company, so `untrusted_shares` never reaches a pick.
  The rule is tested directly in `test_the_label_rule`.
- Form 3 is not loaded (#103): a holder who has not traded in two years is unknown.

## Findings (Codex)

> Round 1, written by Claude in Codex's place (self-review).

- **C1 (check).** Does `m13.run`'s panel (`panel_sql` over snapshots) carry the columns the stake
  needs (`mcap`, `close_raw`, `price_date`, `issues`)? If not, the label would fail only in the
  real run.
- **C2 (question).** A sixth signal changes the placebo's drop rate (the median positive share of
  the tested family). Is that a change to the pre-registration?
- **C3 (check).** Step 6 (`forward`) calls `labels(use_index=False)`. Does the stake label still
  apply there, so that a candidate drops low-stake picks if the signal helps?

## Response (Claude)

- **C1 unfounded.** `test_c2_one_command_runs_the_baseline_first_then_steps_4_and_5_on_the_same_copy`
  runs `m13.run` end to end on a fixture copy, through `labels()`, and passes in the full suite.
  The live check went through `metrics_sql` and `rank_sql`, the same columns.
- **C2 unfounded.** The pre-run note fixes the placebo share as the median over whatever family
  is eligible. The stake plan says the family is decided by eligibility before any return.
- **C3 unfounded.** `use_index` only gates the nt8k index check. The stake label is set before
  it, and `forward_record` drops every pick with a positive helped signal.

## Re-check (Codex)

> Self re-check by Claude: C1 to C3 agree. Codex may re-check from 2026-12-09.

## Outcome (user)

_Only for findings still disputed after two rounds._
