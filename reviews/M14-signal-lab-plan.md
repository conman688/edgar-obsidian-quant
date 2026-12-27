# Review: M14 signal lab plan
Status: awaiting-review

## Request (Claude)

- Branch: `claude/m14-signal-lab-plan`  PR: https://github.com/conman688/edgar-obsidian-quant/pull/155
- Diff: `git diff 57f378b..8398f5e` (the plan; this review file is the next commit)
- Tests: documentation only; no code or test changes.

### What changed
- `reports/m14-signal-lab-plan-2026-12-27.md`: a plan for a research-only lab that tests one registered
  signal at a time across the whole month-end universe. Stage 0 calibrates on Open Source Asset Pricing;
  Stage A tests business outcomes before prices (Order item 23); Stage B tests prices only for signals that
  pass Stage A. Round 1 registers seven signals (S1 to S7) and excludes insider buying (item 24) and filing
  language (item 20).

### How to verify
- Read the plan against AGENTS.md's invariants (known-at dates per source, M12 signals informational, factor
  month M+1, User-Agent rule), `## Order` items 20 to 25, and `reports/m13-step5-note-2026-12-09.md`.

### Where bugs are most likely
- A source's known-at date stated differently from its invariant.
- Whether each Stage 0 predictor is computable point-in-time from stored tags.
- S1's dependence on a point-in-time 13F CUSIP map, which today is "won't fix" (look-ahead).
- Any overlap or conflict with item 20's pilot or the forward-record lock.

### Known gaps (not findings unless they are worse than stated)
- No code, no smallest-detectable-effect numbers yet (computed before any outcome is joined).
- No ROADMAP.md entry yet: #153 edits ROADMAP.md, so the entry is added after it merges, to avoid a conflict.

## Findings (Codex)

_Codex writes C1, C2, ... here._

## Response (Claude)

_Claude answers each finding here: fixed, unfounded or deferred._

## Re-check (Codex)

_Codex writes agree or disagree per answer here._

## Outcome (user)

_Only for findings still disputed after two rounds._
