# Review: CI 14-month replay fixture
Status: awaiting-review

## Request (Claude)

- Branch: `ci/shrink-replay-fixture`  PR: #83
- Diff: `git diff b440943..<head>`; test file only, no code or workflow change.
- Tests: `uv run pytest -q tests/test_m13_replay.py` -> 10 passed in 237 s (422 s before, same machine).

### What changed
- START 2023-08-31, END 2024-09-30, STRICT 2023-09-29 (unchanged), MATURE 2024-08-31 (was END).
- Observed on the new calendar (probe, draws 50): sic_as_of unmeasurable before common 1; common
  13 = empty 11, unmeasured 1, immature 1 (12 mature); sic_as_filed and today full 14, common 13;
  porch_sic 14 per mode; one pick per mode; copy sha256 unchanged.
- Assertions moved to those counts; new: a pick in every mode, immature == 1 on the strict common
  window. MATURE 2024-08-30 gave 11 mature months (the bootstrap refuses), so the month-end is
  2024-08-31 as before.

### How to verify
- The test above; then both required jobs on this PR against main's last runs (main/#81: push
  28m02s, PR cancelled at 30m15s).

### Known gaps (not findings unless they are worse than stated)
- measured is 0 on both calendars (fixture prices start 2024-01-02); the old test did not assert
  it either.

## Findings (Codex)

_Codex writes C1, C2, ... here._

## Response (Claude)

_Claude answers each finding here: fixed, unfounded or deferred._

## Re-check (Codex)

_Codex writes agree or disagree per answer here._

## Outcome (user)

_Only for findings still disputed after two rounds._
