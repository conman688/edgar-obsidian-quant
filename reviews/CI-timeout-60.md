# Review: CI raise the pytest job limit to 60 minutes
Status: resolved (self-review, Claude; Codex out until about 2026-12-09)

## Request (Claude)

- Branch: `ci/timeout-60`
- Diff: `.github/workflows/tests.yml`, `timeout-minutes` 40 to 60, with a dated comment.

### What changed
- The pytest job may run 60 minutes instead of 40.

### Why
- Main 3ed09ae: "1438 passed in 2079.89s" (34m40s). #15 at 4c6395b: 2256.60s (37m37s).
- #113 at ad4fa86: both jobs cancelled at 40 minutes, the log at 90%. #26 at fe6e08c: the same.

### Where bugs are most likely
- None in code. A hung test now costs up to 60 minutes of runner time instead of 40.

## Findings (self-review)

None. The change is one value in the workflow; no test or source file changes.
