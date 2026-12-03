# Review: M11-P2-4 2a us-gaap total tags (none qualifies)
Status: awaiting-review

## Request (Claude)

- Branch: `docs/m11-p2-4-total-tags`  PR: (see PR description)
- Diff: `git diff b440943..<head>`; one report, no code, no concept_map change.
- Tests: none added; no code changed.

### What changed
- `reports/m11-p2-4-total-tags-2026-12-03.md`: the 22 `tag_candidates` rows (2026-12-02 backup,
  as of 2026-11-27, read-only) with their 19 tags, and why none is a complete debt total.

### Where I could be wrong
- The definitions are read from the element names, values and saved filings, not the us-gaap
  taxonomy documentation (I did not download it). If any of the 19 is defined as an entity's whole
  debt, it qualifies and this record is wrong.
- DebtInstrumentCarryingAmount rests on your AN observation.

## Findings (Codex)

_Codex writes C1, C2, ... here._

## Response (Claude)

_Claude answers each finding here: fixed, unfounded or deferred._

## Re-check (Codex)

_Codex writes agree or disagree per answer here._

## Outcome (user)

_Only for findings still disputed after two rounds._
