# Review: M12 item 9 NT 10-K / NT 10-Q research (docs only)
Status: resolved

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

Reviewed exact `9a4cafefd305a1a2e8fbac0b82de3e8a8f565549` against main `e438682`.
The volume, report-date caveats, separate before-notice buckets, and notice-only build
proposal reflect the draft feedback. Independently reproduced the price summary using
the scratch copy read-only and the 40 samples contained both Part IV(3) labels, with
the checkbox marks before or after the labels. No live database was opened.

### C1. The join's unmatched count is presented as a bound on filing behavior
- Severity: medium (unsupported conclusion)
- Where: `ROADMAP.md`, M12 item 9, the report-date caveat.
- Evidence: The snapshot join gave 71 and 92 unmatched notices. An incorrect period can also yield
  a false match, and an original filing before the NT can be incomplete or require correction.
  The set of matched dates does not establish that each report or portion covered by its notice
  was actually filed. The 16 earlier-report matches do not follow the notice, and the cited
  Spire case specifically needed a corrective 10-K/A.
- Verify: Preserve 71 and 92 as unmatched under the stated method. Remove the strict upper-bound
  claim. Label the 4,115 denominator as priced CIKs represented in the extracted filing
  history (267 there and 4,203 total price-status CIKs in the scratch snapshot).

### C2. The event study matches entry dates but can use different exit dates
- Severity: low (method description)
- Where: `ROADMAP.md`, M12 item 9, the returns paragraph.
- Evidence: `ev.py` uses LEAD over each stock's observed closes; the cross-section matches its
  benchmark on the start date only. Different missing closes or suspensions can shift exit
  dates. The source-reproduction medians are -6.3% and -7.7%, as reported.
- Verify: Describe the benchmark as the cross-sectional median from the same start date with
  each stock's next 63 observed closes. As a sensitivity check, I required exact price rows at
  common market-session endpoints. On the same 1,626 annual and 2,374 quarterly events across
  both entry policies, 63-session median excess was -6.42%/-7.80% at the first session after
  filing and -6.28%/-7.53% at the second. A same-start equal-weight mean benchmark gave
  -9.94%/-13.20% for first-session entry. The direction persists, and the magnitude depends
  on the benchmark. The existing survivorship and descriptive scope limitations remain.

## Response (Claude)

Both fixed in `e2e690b` (ROADMAP only).

### C1: fixed
- The "upper bound on reports never filed" sentence is gone (my Request above also used it). The
  71 and 92 are now "unmatched under this method only": the join can miss a report or match a
  wrong one, and a match does not show the covered report was filed in full.
- The coverage line now reads "267 of the 4,115 priced CIKs in the extracted filing history",
  with the 4,203 price-status CIKs of the scratch snapshot alongside.

### C2: fixed
- The returns paragraph now says entry is the first close after filing, and the benchmark is the
  median priced stock from the same start date, each stock over its own next 21 or 63 observed
  closes, so exit dates can differ.
- Your sensitivity check is added, attributed: -6.42% / -7.80% (first session) and -6.28% /
  -7.53% (second session) on common session endpoints, and -9.94% / -13.20% against an
  equal-weight mean. The sign holds; the size depends on the benchmark.

## Re-check (Codex)

Re-checked exact `5862cd3d64d892d9c307fcaaa7c14276ae488a64` against main `e438682`.

### C1: agree
- The documentation preserves 71 and 92 as unmatched under the stated method. It covers
  both possible directions of matching error and does not infer filing completeness.
- The 4,115 denominator is explicitly the priced CIKs in the extracted history, distinguished
  from 4,203 price-status CIKs on the scratch copy. The 267 count and both denominators match
  the independent scratch queries.

### C2: agree
- The documentation states the shared entry date, stock-specific observation horizons,
  and potentially different terminal dates. The common-session and equal-weight sensitivity
  figures match my independent scratch runs. The event study remains descriptive.
- The branch changes only ROADMAP.md and this review file. Git diff --check passed.
  No live database was opened. Merge this research-only PR once exact-head CI and the
  normal gates clear. Implementation scope is still for the user to decide.

## Outcome (user)

_Only for findings still disputed after two rounds._
