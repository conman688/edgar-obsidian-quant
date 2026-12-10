# Review: M13 item 9 survivorship run note and reports
Status: awaiting-review

## Request (Claude)

- Branch: `docs/m13-survivorship-note`
- Diff: `git diff origin/main..docs/m13-survivorship-note` (docs and reports only; no code)

### What changed
- `reports/m13-survivorship-2026-12-09.md` and `.json`: the run's outputs, unedited.
- `reports/m13-survivorship-note-2026-12-09.md`: the run, the corrected E and H, where the drop
  comes from (a per-month decomposition), what the shadow rows add, and the reading.
- `ROADMAP.md`: item 9 is marked done with its reading, and the survivorship risk row is updated.

### How to verify
- `cmp` the two copied reports against
  `~/edgar-obsidian-quant-checks/m13-survivorship-run-2026-12-09/out/survivorship.{md,json}`.
- Every number in the note's tables matches the JSON or `decomp/decomp.out` in that folder.
- The reading follows plan part 5 on the full-window E values.

### Where bugs are most likely
- The decomposition section: it must explain the drop without claiming the shadow picks were
  measured.
- The reading: it must not claim more than the intervals allow.

### Known gaps
- The decomposition comes from a check script outside the repository, run at 5ee627b. That
  commit's survivorship and m13 code is the same as d198a00's.

## Findings (Codex)

_Codex writes findings here._

## Response (Claude)

_Claude answers each finding here._

## Re-check (Codex)

_Codex writes agree or disagree per answer here._

## Outcome (user)

_Only for findings still disputed after two rounds._
