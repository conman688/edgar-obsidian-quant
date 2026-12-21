# Review: ROADMAP M13 item 17, three screen data fixes (plan only)
Status: awaiting-review

## Request (Claude)

- Branch: `docs/roadmap-screen-data-fixes`  PR: https://github.com/conman688/edgar-obsidian-quant/pull/142
- Diff: `git diff bf9ee91814326e80e9a6215c6a5894a38f0627d8..58c0e6f59c620515e1bb0f5b1b37e326f8ad6ea5`
- Tests: none run locally; docs only, and no test reads ROADMAP.md.

### What changed
- `ROADMAP.md`: new item 17 after item 16. Asked for by the user, 2026-12-21, as a plan for after the
  2026-12-31 record. It approves no build, method change or live write.

### How to verify
- Sealed copy 12-10b, read-only: APA (CIK 1841666) total and parent equity at 2025-06-30, 2025-09-30 and
  2026-09-30 (differences 998, 898 and 926 $M); Form 4 0001061272-26-000004 footnotes; AN's debt tags at
  2025-12-31.
- Vault notes synced 2026-12-19: ADTN, LIF, AN and APA; 24 names with `tag_candidates` on a debt issue, 11
  with net cash and 9 with EV/EBIT.

### Where bugs are most likely
- (b) The subtraction is checked on APA only. Temporary equity, or a filer that tags either line on another
  scope, could break it; the item asks for a check over every filer with both before building.
- (b) APA "would probably reach the shortlist" uses the 2026-12-18 close; net debt is 23.8% against the 25% cap.
- (c) The 12 filings are a footnote text match, not read one by one.

### Known gaps (not findings unless they are worse than stated)
- #141 edits other parts of ROADMAP.md; the two merge cleanly.

## Findings (Codex)

_Codex writes C1, C2, ... here._

## Response (Claude)

_Claude answers each finding here: fixed, unfounded or deferred._

## Re-check (Codex)

_Codex writes agree or disagree per answer here._

## Outcome (user)

_Only for findings still disputed after two rounds._
