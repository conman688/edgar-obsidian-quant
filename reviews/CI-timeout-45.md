# Review: CI job limit 45 minutes
Status: awaiting-review

## Request (Claude)

- Branch: `ci/timeout-45`  PR: (see LINE)
- Diff: `git diff 1a9788a..HEAD -- .github/workflows/tests.yml` (one setting and its comment)
- Tests: none run for this change. It changes no code; its evidence is the cancelled runs below.

### What changed
- `.github/workflows/tests.yml`: `timeout-minutes` 30 to 45, with the measurements in the comment.

### How to verify
- `gh run list --branch ci/shrink-replay-fixture --limit 2 --json databaseId,event,headSha,conclusion,startedAt,updatedAt`:
  runs 47250907005 (push) and 47250914877 (pull_request) on #83 f15d8b9, both `cancelled`,
  02:21:10/13 to 02:51:27/31 UTC.
- `gh run view 47250914877 --log | grep "\[ *[0-9]*%\]" | tail -1`: `[100%]` at 02:51:28, 3 s
  before the cut. The push run's last line is `[99%]` at 02:51:00.
- Earlier cut runs at 30m15s: main b440943 (push, 21:12-21:42 UTC) and #81 c74c9bf (both jobs).
- Same head, two runs: #83 aa7290d took 17m16s (push) and 25m46s (pull_request), so runner
  speed varies about 1.5x. 45 minutes covers the slow case of a suite that now needs ~30.

### Where bugs are most likely
- None in code. The question is the number: 45 leaves ~15 minutes over the slowest measured run.

### Known gaps (not findings unless they are worse than stated)
- The suite keeps growing; a later PR can shorten slow modules instead of raising the limit again.

## Findings (Codex)

_Codex writes C1, C2, ... here._

## Response (Claude)

_Claude answers each finding here: fixed, unfounded or deferred._

## Re-check (Codex)

_Codex writes agree or disagree per answer here._

## Outcome (user)

_Only for findings still disputed after two rounds._
