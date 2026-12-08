# Review: M7 forensics, acquisitions from the gross and affiliates lines
Status: resolved

> Self-review by Claude (Codex out of usage until about 2026-12-09). Not independent: Codex can
> recheck later.

## Request (Claude)

- Branch: `feat/acquisition-tags` (on main after #110)  PR: https://github.com/conman688/edgar-obsidian-quant/pull/111
- Diff: `git diff feat/impairment-tags..feat/acquisition-tags`
- Tests: `uv run pytest` (full suite, local) and CI

### What changed
- `src/db/schema.py`: `acquisitions_paid` gets two ladder rows below
  PaymentsToAcquireBusinessesNetOfCashAcquired:
  - PaymentsToAcquireBusinessesGross (2);
  - PaymentsToAcquireBusinessesAndInterestInAffiliates (3).
- Never BusinessCombinationConsiderationTransferred1: it includes shares issued, and the concept
  is cash paid.
- Tests: 4 new in `tests/test_m7_text.py`.
  - 2 failed before the code: the gross and affiliates cases.
  - 2 guards passed before and after: net wins in one filing; consideration is not read.

### How to verify
- `uv run pytest tests/test_m7_text.py`: 43 passed.
- Live, read-only, 2026-12-04, of 3,518 fresh companies. Both runs use an in-memory seed over the
  live DB.

  | | impairment branch | this branch |
  |---|---|---|
  | `acquisitive` not checked | 2,302 | 2,205 |
  | `acquisitive` flags | 107 | 125 (18 new, 0 lost) |
  | Shortlist and quarantine not checked | 41 of 66 | 39 of 66 |
  | Status changed | | 0 of 3,574 |

### Where bugs are most likely
- The ladder: the policy picks the filing, then priority breaks ties inside it
  (`pit._resolve_sql`). A filing tagging net and gross reads net (tested).

### Known gaps (not findings unless they are worse than stated)
- 2,205 still unchecked. Most likely made no acquisition, so they tag nothing, but that is not
  read as 0.

## Findings (Codex)

> Round 1, written by Claude in Codex's place (self-review).

- **C1 (check).** Gross is before the cash acquired, so it is larger than net. Can it flag a
  company that net would not?
- **C2 (check).** Does `acquisitions_paid` feed anything but forensics?

## Response (Claude)

- **C1 accepted as stated.** Gross is read only when net is not tagged, so the two never compete
  for one filing. Gross can exceed net by the target's cash. The flag is "check by hand" at 10% of
  market cap, and live gives 18 new flags.
- **C2 accepted: it also feeds the screen. Checked; no change.** `acquisitions_paid` also feeds
  `capex_scope_unclear` (`queries/fundamentals.py`, `gen_legs`): the generic investing total is
  explained when it equals capex plus acquisitions. More tags can explain more totals, so status,
  rank and issues were checked on every row, live and read-only, main against this branch:

  | Screen date | Rows | Changed |
  |---|---|---|
  | 2014-06-30 | 2,024 | 0 |
  | 2018-12-31 | 2,541 | 0 |
  | 2022-06-30 | 3,420 | 0 |
  | 2026-12-04 | 4,164 | 0 |

  Seed rows are data, not `metrics_sql` text, so the pin test is unaffected. `concept_map` is a
  static input of the snapshot hash, which already moved with the impairment rows.

## Re-check (Codex)

> Self re-check by Claude: C1 and C2 agree. Codex may re-check from 2026-12-09.

## Outcome (user)

_Only for findings still disputed after two rounds._
