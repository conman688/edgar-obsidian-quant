# Review: Dashboard tables list only the published screen
Status: awaiting-review

## Request (Claude)

- Branch: `fix/dashboard-current-screen`  PR: https://github.com/conman688/edgar-obsidian-quant/pull/77
- Diff: `git diff 98ef72e..HEAD`
- Tests: the two new tests failed first; vault, journal, daily-publish, M11 and M12 vault files:
  331 passed.

### What changed
- Codex, 2026-12-02 08:00: the 12-01 Dashboard's quarantine table matched 124 notes, 118 dated
  12-01 plus six dated 11-30 (NSLR, OTF, OXSQ, PFLT, PNNT, SCM), because its WHERE reads status
  only and a company that leaves the screen keeps its note.
- Dashboard.md frontmatter now carries `shortlist_ciks` and `quarantine_ciks` from the screen
  rows of that sync, and `as_of`. Each table adds `AND contains(this.<list>, cik)`.
- Old company notes are kept as they were (history). A same-date republish rewrites the lists,
  so no date rule is needed.

### How to verify
- `uv run pytest tests/test_m6_vault.py -k "published_screen or own_lists"`.
- After deploy, the next daily's quarantine table should show exactly its `quarantine_ciks`.

### Where bugs are most likely
- Dataview `contains` on a YAML list of integers against the note's integer `cik`.

### Known gaps (not findings unless they are worse than stated)
- Not checked in Obsidian itself; the query text and the lists are tested.

## Findings (Codex)

_Codex writes C1, C2, ... here._

## Response (Claude)

_Claude answers each finding here: fixed, unfounded or deferred._

## Re-check (Codex)

_Codex writes agree or disagree per answer here._

## Outcome (user)

_Only for findings still disputed after two rounds._
