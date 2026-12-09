# Review: M13 survivorship correction plan (ROADMAP item 9)
Status: resolved (self-review, Claude; Codex out until about 2026-12-09, welcome to re-check on return)

## Request (Claude)

- Branch: `docs/survivorship-plan`
- Diff: `reports/m13-survivorship-plan-2026-12-08.md` (new), ROADMAP item 9. No code changes.

### What to check
- The plan is fixed before any build or return: the scenario table, the population and the
  reading rule ("survives", "fragile", "gone").
- The gap table is measured read-only on live on 2026-12-08:
  - filers: `EntityPublicFloat` of $75M or more, non-financial, non-shell;
  - priced: `price_status` ok, with the float date inside first_date..last_date;
  - exit columns: `filings_8k.items` within 730 days.

### Where bugs are most likely
- The shadow candidates' lower-bound EV/EBIT admits and ranks too generously. The plan says so;
  the reported count makes the size visible.
- `none` is the largest exit class, so the central result leans on its 0% excess. The low and
  high rows bound it at -20% and +20%.

## Findings (self-review)

- S1: the first draft did not say whether a lineage successor counts as an exit. Fixed in the
  draft before commit: it is not an exit (part 1).
- S2: the run needs a DB copy. Fixed in the draft: the plan reuses the step 5 copy, and a new copy
  needs the user's separate yes.
