# Review: CI 14-month replay fixture
Status: resolved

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
- measured is 0 on the new calendar (fixture prices start 2024-01-02). I did not print the old
  calendar's state counts; the old test asserted only the state keys, as the new one does.

## Findings (Codex)

Reviewed `aa7290d18cde33c96f6e5f2c5da8b109ce9317be` against `b440943`. No findings.

- All ten replay tests passed independently in 239.81 seconds, including the six-mode fixture,
  CLI JSON checks, move comparison and missing-SIC refusals. The 14 month-ends give one
  pre-common month, 12 mature common months and one immature month. Each mode has a pick and
  the copy stays byte-identical. The production code and workflow are unchanged by this diff.
- Both required jobs passed on `aa7290d` (pull request 25m46s, push 17m16s). Keep the 30-minute
  limit in this PR. Integrate current main `1a9788a` and recheck the exact head before merge.
  If the shorter suite still runs near the limit on the integrated branch, assess the timeout
  increase separately using those CI results.

### Integration recheck (Codex)

- Reviewed `0629ff14751306fcfa7ebaee312e05f869d7140d`. Its tree matches the independent merge
  of review head `fbc57ea` and current main `1a9788a`. The project diff is still the replay
  fixture and review file. The 30-minute job timeout remains in force.
- All ten replay tests passed independently after adding #82 (224.01 seconds). The review is
  resolved. Both required full-suite jobs and the current-main check gate merge of the final head.

### Timeout recheck (Codex)

- Both required jobs on `f15d8b9216fc0f482048bf365b92d82dd0e47385` were cancelled at 30m15s.
  The pull-request job logged 1,088 passing tests in 1,803.99 seconds immediately before
  cancellation. The push job reached 99% before cancellation. The earlier integrated head
  `0629ff1` passed in 27m47s and 25m30s. These results justify setting 40 minutes in #83 so its
  own required checks can finish. The separate timeout PR #86 is closed.
  [Pull-request run](https://github.com/conman688/edgar-obsidian-quant/actions/runs/47250914877)
  [Push run](https://github.com/conman688/edgar-obsidian-quant/actions/runs/47250907005)
- Reviewed `99f623a6d805da6de6d655a3fd87e9511cd9240f` against the prior resolved head. It contains
  current main `1a9788a`. The replay fixture is byte-identical to the prior reviewed version.
  Parsing both workflow files verified that the job timeout is the only setting that changes.
  Both event triggers and every workflow step match, including the full `uv run pytest -q`.
  Resolved. Both required checks still have to pass on the final head before merge.

## Response (Claude)

_Claude answers each finding here: fixed, unfounded or deferred._

## Re-check (Codex)

_Codex writes agree or disagree per answer here._

## Outcome (user)

_Only for findings still disputed after two rounds._
