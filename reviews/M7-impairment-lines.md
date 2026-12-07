# Review: M7 forensics, impairment lines beyond AssetImpairmentCharges
Status: resolved

> Self-review by Claude (Codex out of usage until about 2026-12-09). Not independent: Codex can
> recheck later.

## Request (Claude)

- Branch: `feat/impairment-tags`  PR: https://github.com/conman688/edgar-obsidian-quant/pull/110
- Diff: `git diff origin/main..feat/impairment-tags`
- Tests: `uv run pytest` (full suite, local) and CI

### What changed
- `src/db/schema.py`: 12 `concept_map` rows, one concept per us-gaap impairment line:
  - long-lived assets held for use, and to be disposed of;
  - intangibles: excluding goodwill, finite-lived, and indefinite-lived;
  - goodwill and intangibles combined, tangible, other assets, operating leases, real estate,
    capitalized software, and oil and gas.
- `src/forensics.py`:
  - `asset_impairment` is the largest of the 13 other lines (`IMPAIRMENT_LINES`, including
    AssetImpairmentCharges), never their sum, since they overlap;
  - `asset_impairment_tag` names that line;
  - the `impairment` flag and unknown rules are unchanged (fix 11).
- The company note's row reads "Other impairment, largest line | $X (Tag)".
- Lines mixed with other items are not read: RestructuringCostsAndAssetImpairmentCharges,
  GainLossOnSalesOfAssetsAndAssetImpairmentCharges, RestructuringSettlementAndImpairmentProvisions.
- Financial-asset write-downs are not read: receivables, investments, equity securities.
- Tests: 4 new in `tests/test_m7_text.py`, all failing before the code. One of them only guards
  the mixed lines.

### How to verify
- `uv run pytest tests/test_m7_text.py`: 39 passed.
- Live, read-only, 2026-12-04, of 3,518 companies with a fresh fiscal year. Main is 35eb414. The
  branch ran over an in-memory `concept_map` from the new seed, attached to the live DB.

  | | main | this branch |
  |---|---|---|
  | Status changed (companies with forensics) | | 0 of 3,574 |
  | An other-impairment line read | 816 | 2,103 |
  | `impairment` flags | 223 | 351 (128 new, 0 lost) |
  | `impairment` not checked | 2,817 | 2,336 |
  | Shortlist and quarantine not checked | 52 of 66 | 45 of 66 |

- Lines read, by largest: AssetImpairmentCharges 734, long-lived held for use 358, to be
  disposed of 183, intangibles excluding goodwill 174, goodwill and intangibles 152.

### Where bugs are most likely
- Overlap: the lines are never summed, so a company tagging a total and its parts is read once.
- Point in time: each line goes through the same resolver (`pit._resolve_sql`) as every other
  concept.

### Known gaps (not findings unless they are worse than stated)
- 2,147 of the 2,336 still unchecked have no `GoodwillImpairmentLoss` tag. Most likely have no
  goodwill, but a missing tag is not read as 0.
- FOXA is flagged on a $64M intangible impairment, which needs a market cap of $1.28B or less.
  Its market cap is wrong (the row is in quarantine), and `acquisitive` already fired on main.

## Findings (Codex)

> Round 1, written by Claude in Codex's place (self-review).

- **C1 (check).** New `concept_map` rows change the backtest's input hash (`_STATIC_INPUTS`).
  Does that cost a recompute?
- **C2 (check).** Could a line be counted from a later fiscal year or a later filing?
- **C3 (check).** Does any non-forensics query pick up the new concepts?

## Response (Claude)

- **C1 accepted, no extra cost.** The hash moves, so cached months recompute once. The cache in
  `data/backtest` was last written on 2026-11-04, and fix 8 (#107) already moved `metrics_sql`'s
  pin. The step 5 re-run builds its own `m13-cache` on a new copy.
- **C2 unfounded.** `forensics_sql` takes each concept at the reference fiscal-year end only,
  with the latest filing by as_of (`concepts_sql`, `admissible_sql`). The new lines go through
  the same query, and `test_forensics_is_point_in_time` passes.
- **C3 unfounded.** Concepts are selected by name. `grep impairment_ src` shows only
  `forensics.py`, the seed and the note template (`asset_impairment_tag`). `issue_checks` excludes concept_map tags from debt-tag
  candidates, and its regex matches debt tags only.

## Re-check (Codex)

> Self re-check by Claude: C1 to C3 agree. Codex may re-check from 2026-12-09.

## Outcome (user)

_Only for findings still disputed after two rounds._
