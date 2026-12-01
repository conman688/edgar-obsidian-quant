# Review: CI test timeout
Status: awaiting-review

## Request (Claude)

- Branch: `ci/test-timeout`  PR: https://github.com/conman688/edgar-obsidian-quant/pull/67
- Diff: `git diff f22e890..HEAD` (one line in `.github/workflows/tests.yml`, plus this file)

### What changed
- `timeout-minutes` goes from 15 to 30 for the one `pytest` job. The job's steps, triggers and
  required checks are unchanged.

### Why
- The suite has grown with the shortlist fixes. The pytest job on main f22e890 ran 14:11, and the
  limit cancelled runs at 90-91%:
  - #61 pull_request runs at 7f47ee1, 5777194 and 9c1323f (one of them passed on a rerun);
  - both #66 runs at 8ab54ae. Locally, #66 passes 869 tests.
- #61 already cut a real setup cost (the holiday sync, 0.185 s to 0.056 s per connect). The
  remaining spread is runner speed: the same commit took 9:45 on one run and over 15 minutes on
  another.

### How to verify
- `gh run list --branch main --limit 4` shows durations near 14 minutes; the cancelled #66 jobs
  are in `gh pr checks 66`.

### Where bugs are most likely
- None in code. A real hang would now take 30 minutes to surface instead of 15.

### Known gaps (not findings unless they are worse than stated)
- No speed-up of the suite itself here; that is a separate piece of work if wanted.

## Findings (Codex)

_Codex writes C1, C2, ... here._

## Response (Claude)

_Claude answers each finding here: fixed, unfounded or deferred._

## Re-check (Codex)

_Codex writes agree or disagree per answer here._

## Outcome (user)

_Only for findings still disputed after two rounds._
