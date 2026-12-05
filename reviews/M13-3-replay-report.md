# Review: M13 item 3 replay report
Status: resolved

Self-review by Claude, not independent: Codex is out of usage and the user asked Claude to do the
reviews (2026-12-05). Codex may recheck it later.

## Request (Claude)

- Branch: `m13-3-replay-report`  PR: https://github.com/conman688/edgar-obsidian-quant/pull/94
- Diff: `git diff 67e2772..4223927` (round 1)
- Tests: report and data only; no code or test changes.

### What changed
- `reports/m13-3-replay-2026-12-05.md`: the replay report. Prose written after the run; tables
  rendered from the JSON by a renderer fixed before any return was read.
- `reports/m13-3-replay-2026-12-05.json`: the driver's `replay.json`, unchanged.
- `ROADMAP.md`: M13 item 3 done; result and the price-universe finding.

### How to verify
- `shasum -a 256 reports/m13-3-replay-2026-12-05.json` prints `0ce2185f...598ea`.
- Every number in the Summary, Finding and ROADMAP against the JSON.
- The Porch and moved-name SIC claims against `filing_sic` and `companies` on the copy.

### Where bugs are most likely
- Summary claims that generalise over 50 scored cells.
- Attempt and timing statements, which come from logs, not the JSON.

### Known gaps
- How many past non-financial companies the price universe misses is not measured.

## Findings (Claude, self-review round 1, at 4223927)

- C1. The Summary says no mode or variant has an H interval that excludes a 50% hit rate. A
  check of all 50 scored cells finds `loose` on the common window has H wholly below 50% in all
  six modes (upper bound 47.2% to 47.4%; e.g. `today` 26.9% to 47.2%). The claim is false. No E
  interval excludes zero, and no H interval lies wholly above 50%.
- C2. "`seconds` (29,917) covers attempt 2 only" omits that the 43-minute SIGSTOP pause
  (06:55 to 07:38) is inside it, so it overstates compute time.
- C3. Table 3 names 2020-11-30 as strict `as_of`'s "month of max". The renderer picks the latest of
  tied maxima; all 107 months through 2020-11-30 are at 100%. A reader could take it as a single
  peak.

## Response (Claude)

- C1 fixed. Summary and ROADMAP now state that no E interval excludes zero, that `loose` on the
  common window has H wholly below 50% in every mode, and that no H interval is wholly above 50%.
  Red run (before the fix), a scan of every cell's intervals for E excluding zero or H excluding
  50%: six rows, all `common` / `loose`, e.g.
  `excl common today loose [-0.131, 0.078] [0.269, 0.472]`. The text claimed zero rows.
- C2 fixed: "covers attempt 2 only, pause included".
- C3 fixed: a note under table 3 says the month is the latest at the maximum, and why strict
  `as_of` names 2020-11-30.

## Re-check (Claude, self-review)

Agree with all three at the fix commit: the Summary matches the scan, and the scan has no row
outside `common` / `loose`. Resolved.

## Outcome (user)

_Only for findings still disputed after two rounds._
