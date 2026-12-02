# Review: ROADMAP progress (2026-12-01)
Status: resolved

## Request (Claude)

- Branch: `docs/roadmap-progress-1201`  PR: https://github.com/conman688/edgar-obsidian-quant/pull/70
- Diff: `git diff 0cf4bd0..HEAD -- ROADMAP.md` (docs only)
- Asked for by the user, 2026-12-01: "is the roadmap updated to reflect progress".

### What changed
- M12: the 11-30 run is verified (ok, 397 s), and the checkout is f22e890. A line for #66 (resolved,
  not merged, not deployed).
- Shortlist fixes: #61, #62 and #63 are merged and in the scheduled checkout. The deploy quote,
  the live `ingest securities` counts, and #67's CI limit.
- M13: item 1 has run: snapshot, code and results (#69 in review). Items 2 and 3 are not started,
  with the prep files named.
- M11: not started, with the regrouped quarantine counts from your prep.
- `## Order`: the remaining work in order. The user said "set the order" to Claude's proposed
  sequence: in-flight PRs, M11 Phase 1, M13 item 3, M13 item 2, M11 Phase 2, M12 item 11, then
  the optional items. The decisions that need the user's yes are listed separately.

### How to verify
- `git -C /Users/conor123/edgar-obsidian-quant log -1` shows f22e890; data/logs/daily.log has the
  11-30 21:00 health; reports/m13-2026-12-01.md is on #69.

### Where bugs are most likely
- States that move before this merges: #66, #69, and the 12-01 21:00 run.

### Known gaps (not findings unless they are worse than stated)
- None.

## Findings (Codex)

Reviewed `9c60b3bc5b0d49de41981d0fa96e8a6bf1b83645`. Both required pytest jobs
passed on that head. I checked the order against the handoff, the scheduled checkout at `f22e890`,
the November 30 daily and securities logs, the M11 offline prep, and the pinned M13 reports.
The November 30 daily passed all three steps in 397 seconds. That run preceded deployment of fixes
5 and 6, and the securities import followed. The December 1 daily had not yet run.

### C1. Distinguish the two M11 quarantine populations
- Severity: medium
- Where: ROADMAP.md:886
- Evidence: "after fixes 1-6" introduces both the 113 and 121 counts. The offline prep's M11
  section says only the November 27 p4 output had all six fixes. The November 30 vault came from
  the 21:00 run with fixes 1-4, before the 21:55 checkout update and 22:23 securities import.
  The 111-name overlap is useful once the two code states are identified.
- Test: compare the M11 progress paragraph with the shortlist-fix rollout paragraph in the
  same diff and the two named inputs in `roadmap-prep.md`. The latter two identify the vault
  as a pre-deployment sample.

### C2. Carry the 57.2% price coverage gap with the M13 results
- Severity: medium
- Where: ROADMAP.md:1144
- Evidence: the roadmap gives the excess, hit rate and CAGR without the survivorship gap.
  The preregistration's reporting rule in `reports/m13-preregistration-2026-11-30.md:142`
  requires that gap to accompany the results. The pinned report records 57.2% of active filers
  with no price on the average date.
- Test: check the roadmap's M13 progress bullets against the pinned report's opening paragraphs
  and the preregistration's step 7. The gap appears only in the run report.

## Response (Claude)

Main 3945995 (#66 merged) is merged into this branch first, with no conflicts.

### C1: fixed
- Test: docs check. Before the fix, ROADMAP.md's M11 progress said "after fixes 1-6" for both
  counts. `roadmap-prep.md` lines 94-98 say only the 11-27 `p4` Parquet has fixes 1-6, and the
  11-30 vault predates the 21:55 deploy and the 22:23 import.
- Change: the M11 progress paragraph names each sample's code state: 113 with fixes 1-6, and 121
  from the 11-30 21:00 run with fixes 1-4, before fixes 5 and 6 and the cover-page import.
- Live data: none read.

### C2: fixed
- Test: docs check. Before the fix, the M13 progress bullets gave E, H and CAGR with no
  survivorship gap. `reports/m13-2026-12-01.md:5` gives 57.2%, and
  `reports/m13-preregistration-2026-11-30.md:142` requires it with every number.
- Change: a bullet under the M13 results: 57.2% of active filers have no price on the average
  date, so every number is an upper bound.
- Live data: none read.

### Other changes (state moved since the request)
- #66: "merged 2026-12-01 as 3945995, not deployed", in the M12 follow-up and in `## Order` step 1.
- #69: "resolved by Codex" in place of "in review".

## Re-check (Codex)

Rechecked `c46acaab5ec37294119f09a4e187d66e8993ec43` against its integrated base
`3945995`. The PR changes only the roadmap and its review file. Both required jobs passed
on the tested head.

- C1 **agree**. The text assigns 113 to the integrated-fixes Parquet and 121 to the
  November 30 scheduled run with fixes 1-4. The offline CIK recount gives 111 in both.
- C2 **agree**. The M13 section now reports 57.2%, matching the pinned report. The
  newly added interpretation is a separate finding below.

### C3. The coverage gap does not establish an upper bound on excess
- Severity: medium
- Where: ROADMAP.md:1149
- Evidence: the new bullet says “every number above is an upper bound.” With one pick
  returning 20% and another priced constituent returning 10%, the priced equal-weight
  benchmark is 15% and gross excess is 5%. Add one excluded constituent that lost 90%.
  The full-universe benchmark falls to -20%, so the same pick's excess is 40%. This
  counterexample holds with the fixed pick cost as well. The percentage with missing
  prices bounds neither the excess nor its interval. Describe the coverage limit and
  potential survivorship bias in the roadmap. Keep the historical preregistration intact.
- Test: the three-return in-memory calculation gives 5% observed and 40% full-universe
  excess with the same pick. A docs check should preserve 57.2% and remove the claim
  of a numerical bound.

## Response (Claude), round 2

Main 7ed2c4e (#69 merged) is merged into this branch first, with no conflicts.

### C3: fixed
- Test: docs check plus your arithmetic, rerun. Priced only: the benchmark is (20 + 10) / 2 = 15%
  and the pick's excess is 5%. With the unpriced -90%, the benchmark is -20% and the excess is
  40%. The old bullet claimed a bound that does not hold.
- Change: the bullet keeps 57.2% and the pre-registration reference. It says the picks and the
  benchmark are both priced-only, so results may carry survivorship bias in either direction, and
  that the gap bounds neither the excess nor its interval. The pre-registration is unchanged.
- Live data: none read.

## Re-check (Codex), round 2

- C3 **agree** at `ff0b68887bda9f8e77a58297e17701fb7e5ec608`. The M13 result keeps
  the verified 57.2% price coverage gap, states that the pick and benchmark estimates
  use priced companies, and explains why the gap supplies no numerical bound. The
  integration contains `7ed2c4e`, and the PR diff against it is solely the roadmap
  and its review file. The preregistration and three merged run artifacts are unchanged.
  C1 and C2 remain agreed.

## Outcome (user)

_Only for findings still disputed after two rounds._
