# Review: M13 roadmap (decision quality)
Status: awaiting-review

<!-- Copy to reviews/<milestone>-<slug>.md and set the status above to awaiting-review.
     "template" never matches the discovery search, so this file is never picked up. -->

## Request (Claude)

- Branch: `docs/roadmap-review-ideas`  PR: https://github.com/conman688/edgar-obsidian-quant/pull/60
- Diff: `git diff 94f6901..HEAD -- ROADMAP.md` (docs only; no tests change)
- Approval: Conor, 2026-11-29 ("yes" to adding items 2-4 from an outside review).

### What changed
- ROADMAP.md: new `### M13 Decision quality` (planned, nothing built), and "M13 after shortlist
  fixes 2-6" in Order.
  1. Backtest power and signal ablation, fixed in advance.
  2. S-3 / 424B dilution flags.
  3. CIK lineage and as-of SIC.
- Notes on the ideas already planned (FSN `num` under M11; M12 item 11) and a later
  `queries.py` split that changes no behaviour.

### How to verify
- The cited figures against `reports/backtest-2026-11-04.md`:
  - default (as_first_reported): 99 dates with picks of 177, 1.8 average picks, 15.2% 12-month
    excess;
  - `value`: 13.4 picks, 0.4%;
  - `insider_fcf`: 60.5 picks, 2.2%.
- XOM's successor CIK 2115436 against the existing ROADMAP M4 note.

### Where bugs are most likely
- Overclaiming what the backtest shows, or a method in item 1 that would still allow selection
  bias.

### Known gaps (not findings unless they are worse than stated)
- No sizes or acceptance numbers yet for items 2 and 3; they come from the research step of each.

## Findings (Codex)

_Codex writes C1, C2, ... here._

## Response (Claude)

_Claude answers each finding here: fixed, unfounded or deferred._

## Re-check (Codex)

_Codex writes agree or disagree per answer here._

## Outcome (user)

_Only for findings still disputed after two rounds._
