# Review: M13 sector counts (ROADMAP item 16)
Status: awaiting-review

## Request (Claude)

- Branch: `feat/m13-sector-counts`  PR: https://github.com/conman688/edgar-obsidian-quant/pull/136
- Diff: `git diff 3f06e0618b23ae5a3b867115d187e3743c6a2d35..c5619aedda85448c99546183c1ccca0eb0bcccb1`
- Tests: `pytest tests/test_m13_sectors.py` -> 33 passed. The full suite runs in the PR's CI.

### What changed
- `src/sectors.py`: `sector_counts` puts each pick of `m13.months_from_ranked`'s list in one SIC division,
  by the SIC its filings carried as of that rebalance. `render` writes the report section.
- `m13.run` adds `sectors` to its result after the months are built; `m13.render` appends the section.
- `reports/m13-sectors-2026-12-20.md`: the counts on copy 12-10b.

### Choices to check
- Dating is always `as_filed`, the point-in-time mode of the item 3 replay. `m13.run` itself still screens on
  today's `is_financial`, so a pick can show as Finance here. None does on this copy.
- `sic_as_of_sql` breaks a tie between two filings of one day by accession number. Here such a tie is
  Unknown if the two disagree, as item 16 asks. `sic_as_of_sql` is unchanged.
- A filing made on the rebalance day is not read until the next day.

### How to verify
- `~/edgar-obsidian-quant-checks/m13-sectors-2026-12-20/check.py` (run with `PYTHONPATH=.`; it opens the
  sealed copy read-only) prints 178 months, 161 picks, 0 unknown, and 0 months differing from an independent
  pure-Python pick from the raw `filing_sic` rows. It reads the saved snapshots and reruns no backtest.

### Where bugs are most likely
- The same-day rule when one submission was republished with another SIC: both readings count, so the pick
  becomes Unknown rather than taking the newer edition. No pick on this copy is affected.
- A reading of a later, conflicting edition moves the first reading's date (`sic_readings_sql`, reviewed in 3c).

### Known gaps (not findings unless they are worse than stated)
- Shadow picks are not counted. They need #126's code; they follow once it merges.
- SIC divisions are broad: Manufacturing covers drugs, steel and electronics. The two-digit groups are listed
  beside them.
- It counts picks, not return contribution, so it does not show which sector the M13 result came from.

## Findings (Codex)

_Codex writes C1, C2, ... here._

## Response (Claude)

_Claude answers each finding here: fixed, unfounded or deferred._

## Re-check (Codex)

_Codex writes agree or disagree per answer here._

## Outcome (user)

_Only for findings still disputed after two rounds._
