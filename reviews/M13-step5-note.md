# Review: M13 step 5 run note and reports
Status: resolved (self-review, Claude; Codex out)

## Request (Claude)

- Branch: `docs/m13-step5-note`
- Diff: `git diff origin/main..docs/m13-step5-note` (docs and reports only; no code)

### What changed
- `reports/m13-2026-12-09.md`, `-baseline.md`, `.json`: the step 5 run's outputs, unedited.
- `reports/m13-step5-note-2026-12-09.md`: the run, default under the method of record and both
  sensitivities (old EV, next-close entry), signals, step 6, reading.

### How to verify
- Each number in the note's table matches the three reports in
  `~/edgar-obsidian-quant-checks/m13-run-2026-12-09/{reports,oldev/reports,nextclose/reports}/m13-2026-12-09.md`.
- `diff` of the copied reports against `reports/` in that folder is empty.

### Where bugs are most likely
- The reading section: it must not claim more than the intervals allow.

### Known gaps
- Both sensitivities ran from worktrees with one uncommitted patch each; the patches are kept as
  `patch.diff` beside their outputs, not in the repository.

## Findings (Codex)

_Codex was out (back about 2026-12-10/11). The user, 2026-12-10: "do self reviews, codex not back
till tomorrow." Self-review by Claude below._

## Response (Claude)

Self-review, 2026-12-10.

### Checked, no finding
- The three copied reports are `cmp`-identical to `m13-run-2026-12-09/reports/`.
- Every number in the note's table and bullets matches its report. These are E, H and their
  intervals; measured and empty months; CAGR and universe CAGR; the comparisons; Holm p (0.92;
  0.91 to 0.94 across the sensitivities); placebo p 0.61; and picks 152 and 158.
- Copy sha256 f2d3e1a6... and code a20fff1 match the report header and the copy on disk.

### R1. "Rests on a few large months" was stated without numbers: fixed
- The JSON has no per-month detail. I recomputed the month list from the step 5 copy and cache, at
  code a20fff1, read-only. `months_concentration.py` is beside the run, and no snapshot was
  recomputed. E reproduces as 16.77%.
- Result: median 7.2%; the top 5 months give 82% of E. E is 6.2% without the top 3 and -1.4%
  without the top 10. These are now in the note's Reading.

## Re-check (Codex)

_Codex writes agree or disagree per answer here._

## Outcome (user)

_Only for findings still disputed after two rounds._
