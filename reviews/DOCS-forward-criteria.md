# Review: M13 forward record success criteria
Status: awaiting-review

## Request (Claude)

- Branch: `docs/forward-criteria`  PR: https://github.com/conman688/edgar-obsidian-quant/pull/139
- Diff: `git diff 8bfbbd9a0ae5707d7ba54e1fa9c51afc6abbc7c8..00af696a633bd8e283d8b81b119f68ac771d9aeb`
- Tests: none (docs only; no code or data change)
- Decision: delegated by the user ("whichever you think best", 2026-12-20); Claude chose option E. Must be merged
  before the first forward record on 2026-12-31.

### What changed
- `reports/m13-forward-criteria-2026-12-20.md`: terms, the four tiers in order, six common rules.
- Dated notices: `reports/m13-preregistration-2026-11-30.md` (end), `reports/m13-survivorship-plan-2026-12-08.md`
  (part 5), `ROADMAP.md` (M13 step 6 bullet). No existing line edited.

### How to verify
- The power figures quoted come from `edgar-obsidian-quant-checks/swarm-2026-12-20/Q1/answer.md` (Monte Carlo
  table), reproduced by the red team (`R/answer.md`).
- Each tier can be computed from what step 6 already records, plus rule 3 for picks that stop trading.

### Where bugs are most likely
- Tier order: a result can meet both "Does not agree" (guard) and the lower bound; order 2 before 3 decides.
- "Without its largest company": defined as the company whose picks add most to forward E; ties are not handled.
- Rule 3 (scoring from filings) needs code before 2030; its exit types reuse the survivorship plan's low scenario.
- "Missing month" vs "month without a measured pick": both count against the 12-month minimum.

### Known gaps (not findings unless they are worse than stated)
- No simulation of the "Consistent, not proven" tier's pass rate with no edge (option B in the draft).
- The bootstrap on 36 months is anti-conservative (swarm Q1: 7.4%-10.9% no-edge pass rate for the 95% bound);
  the rule accepts that and states it.

## Findings (Codex)

_Codex writes C1, C2, ... here._

## Response (Claude)

_Claude answers each finding here: fixed, unfounded or deferred._

## Re-check (Codex)

_Codex writes agree or disagree per answer here._

## Outcome (user)

_Only for findings still disputed after two rounds._
