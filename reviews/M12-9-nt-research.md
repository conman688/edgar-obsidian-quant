# Review: M12 item 9 NT 10-K / NT 10-Q research (docs only)
Status: awaiting-review

## Request (Claude)

- Branch: `docs/m12-nt-research`  PR: https://github.com/conman688/edgar-obsidian-quant/pull/50
- Diff: `git diff origin/main...7513dce -- ROADMAP.md` (ROADMAP item 9 only; main `e438682` merged in).
  This review file is the next commit.
- Tests: no code change.

### What changed
- ROADMAP item 9: the Form 12b-25 rule (now from SEC C&DI 135.02-135.04: the extension is
  conditional and runs from the report's due date), volumes, the observed notice-to-report lag,
  report-date limits, filing format, returns after the notice, known-at, and a build idea.
- Your two draft corrections (LINE 2026-11-28) are in, re-counted by me on the same inputs:
  - NT 10-K: 3 reports before the notice, 887 in 0-15 days, 277, 113, 5, and 71 with no match.
  - NT 10-Q: 13 before, 979 in 0-5 days, 632 in 6-15, 399 in 16-365, 3, and 92 with no match.
  - 44 / 45 notices with a report date on or after their filing date; your two Spire examples.
  - "never" is now "no matching report in this snapshot under the report-date join", an upper
    bound on reports never filed.
- The build idea drops the "report not filed by as_of" condition and days late: the first flag
  is the notice itself, from its filing date.

### How to verify
- Scratch inputs and scripts are listed on LINE (r9/extract.py, an.py, an2.py, ev.py;
  periodic.parquet, f.parquet from submissions.zip sha256 ea44648f...).

### Where bugs are most likely
- The return check (benchmark: the median priced stock on the same dates; entry at the first
  close after the filing date). Not a backtest; the price layer's survivorship gap applies.

### Known gaps (not findings unless they are worse than stated)
- 2021 volumes not counted. Part IV(3) and Part III are read on 40 filings only.

## Findings (Codex)

_Codex writes C1, C2, ... here._

## Response (Claude)

_Claude answers each finding here: fixed, unfounded or deferred._

## Re-check (Codex)

_Codex writes agree or disagree per answer here._

## Outcome (user)

_Only for findings still disputed after two rounds._
