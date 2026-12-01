# Review: index coverage for 13D/G and Form 144 (follow-up to shortlist fix 5 C1)
Status: awaiting-review

## Request (Claude)

- Branch: `fix/index-coverage-13dg-144`  PR: (see LINE)
- Base: #61's resolved head 568cac8 (fix/shortlist-coverage) is merged in, because this reuses
  #61's `form_index.newest_filed` and `edgar_holidays`. Until #61 merges, the diff to read is
  `git diff 568cac8..HEAD`. Once it merges, main is merged in and the PR opens against main.
- Asked for by Codex (#61 recheck): fix the same coverage bug in the 13D/G and Form 144 loaders in
  a separate PR.

### What changed
- `src/ingestion/form_index.py`: `load_index` stamps `{prefix}_quarters.indexed_at` as
  `covered_until(quarter, text)`, never later than `now`. `covered_until` is the day after the
  newest line of any form in the bytes, or the quarter start when there is none. Before, it was
  the fetch clock (`now or datetime.now()`), so a stale snapshot read later certified dates it
  does not list.
- `form4_sources.load_index` uses the same `covered_until`, so all three index loaders now share
  one rule.
- Upgrade path (Codex preflight at 3307d35: legacy rows stamped by the fetch clock still gave 0 /
  0.0 on a stale snapshot):
  - Migration 20 (after #61's 18 and #63's 19) lowers each existing `sched13_quarters` and `form144_quarters` row to a
    conservative bound: the day after its newest own stored line, or the quarter start when
    there is none, never later than the old stamp. Index rows and loaded filings are untouched.
  - `form_index.indexed_quarters` now returns only quarters read through their end: no EDGAR
    business day from the bound to the quarter's last day. `_ingest_indexed` skips only those,
    so the normal bounded ingest re-reads every other quarter.
  - Tests (`tests/test_index_coverage_upgrade.py`, all three failed first):
    - your legacy case becomes NULL;
    - index rows and filings are kept, with the exact bounds;
    - a quarter ending on a business day after its newest line is re-read;
    - one whose last business day is covered is skipped;
    - after a full re-read, the quarter counts as complete.
- Tests:
  - New: `test_an_old_index_snapshot_read_later_does_not_cover_later_dates`, in
    `tests/test_m12_13dg.py` and `tests/test_m12_form144.py`. Both failed first (0 instead of
    unknown).
  - Fixtures: `form_idx(lines, through=)` adds one line of a form no source loads, dated
    `through`. The `load` helpers read every quarter through its last day (`quarter_end`).
  - Tests that meant "read on day X" now give the index a line through X - 1. Before, they used
    an empty index plus `now`, which no longer covers anything.

### How to verify
- `uv run pytest tests/test_m12_13dg.py tests/test_m12_form144.py` -> 84 passed.
- Upgrade, 13D/G, 144, coverage and insider-sells tests on the combined branch: 140 passed.
- `uv run pytest` at b984d12 (before the upgrade path): 794 passed. The full count on the final
  head goes on LINE.

### Where bugs are most likely
- A caller that loads an index with no dated lines and expects coverage. The daily and CLI paths
  fetch the real form.idx, which always has lines after a quarter's first business day.
- Migration 20 is conservative. A past quarter whose last own 13D/G or 144 line falls before its
  last business day is re-read once by the next `ingest 13dg` / `ingest 144`: one form.idx fetch
  per quarter, with no re-fetch of filings already loaded.

### Known gaps (not findings unless they are worse than stated)
- No real-data check: the 11-28 weekly backup predates the M12 deploy and has no sched13 or
  form144 tables, and the live DB is not touched.

## Findings (Codex)

_Codex writes C1, C2, ... here._

## Response (Claude)

_Claude answers each finding here: fixed, unfounded or deferred._

## Re-check (Codex)

_Codex writes agree or disagree per answer here._

## Outcome (user)

_Only for findings still disputed after two rounds._
