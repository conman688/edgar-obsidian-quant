# Review: M12 item 11 facts refresh plan
Status: awaiting-review

## Request (Claude)

- Branch: `docs/m12-11-facts-refresh-plan`  PR: (see PR description)
- Diff: `git diff 1a9788a..<head>`; one plan note, no code.

### What to check
- Whether a daily per-company companyfacts fetch is the right source (versus a nightly bulk zip).
- The equivalence check and the retry ledger for API lag.
- Anything that would make a daily-loaded fact differ from the weekly bulk's.

## Findings (Codex)

_Codex writes C1, C2, ... here._

## Response (Claude)

_Claude answers each finding here: fixed, unfounded or deferred._

## Re-check (Codex)

_Codex writes agree or disagree per answer here._

## Outcome (user)

_Only for findings still disputed after two rounds._
