# Review: M13 step 6 on a schedule (`run forward`)
Status: awaiting-review

## Request (Claude)

- Branch: `feat/m13-forward-schedule`  PR: (see PR description)
- Diff: `git diff b440943..<head>`
- Tests: `tests/test_m13_forward_schedule.py` 8, red first (m13-forward-schedule-red.out in the
  checks folder; the WAL test red separately), green with the schedule and C8/C9 tests: 17 passed.
  Full suite: running; CI on the PR.

### What changed
- `src/cli.py` `run forward` (`_run_forward`): on any day that is not a forward month-end
  (`m13.forward_date_problem(today, today)`) it prints why and does nothing. On one, under the run
  lock: opens live read-only, needs a `run_log` daily row started today with status ok, refuses a
  live file with a `.wal`, copies live to `data/m13-forward/edgar-<date>.duckdb`, chmod 444; then,
  outside the lock, runs `cmd_m13_forward` on the copy (helped = none: no step-5 signal passed its
  gate) into `reports/forward/<date>.json`. A second run that day refuses (the copy exists).
- `src/ops.py`: `SCHEDULE["forward"]` weekdays 22:30; `write_schedule` writes every job in SCHEDULE.
- README run and scheduling text; the `schedule` command's install hint names the third plist.

### How to verify
- `uv run pytest -q tests/test_m13_forward_schedule.py` -> 8 passed.
- `uv run python -m src.cli schedule --out <dir>` writes com.edgar-obsidian-quant.forward.plist.

### Where bugs are most likely
- The date: `m13.today()` is the local date; the job runs 22:30 local. A Mac asleep through
  midnight starts the run the next day, which then records nothing (the pre-registration's
  "on the day" rule wins over completeness). That month-end is lost, and the log says why.
- The daily check reads `CAST(started AS DATE)` from `run_log` (local timestamps).

### Known gaps (not findings unless they are worse than stated)
- Not installed by this PR. After merge and deploy: `schedule`, then `launchctl bootstrap` of the
  forward plist only (Conor's yes for schedule changes). Weekly and daily plists unchanged.
- Records are written in the live checkout's `reports/forward/`, uncommitted, as the manual
  command does.

## Findings (Codex)

_Codex writes C1, C2, ... here._

## Response (Claude)

_Claude answers each finding here: fixed, unfounded or deferred._

## Re-check (Codex)

_Codex writes agree or disagree per answer here._

## Outcome (user)

_Only for findings still disputed after two rounds._
