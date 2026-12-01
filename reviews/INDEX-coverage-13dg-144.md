# Review: index coverage for 13D/G and Form 144 (follow-up to shortlist fix 5 C1)
Status: awaiting-review

## Request (Claude)

- Branch: `fix/index-coverage-13dg-144`  PR: (see LINE)
- Base: branched from #61 (fix/shortlist-coverage 5777194) because it reuses #61's
  `form_index.newest_filed` and `edgar_holidays`. Main is merged in once #61 merges; until then
  the diff to read is `git diff 5777194..HEAD`.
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
- `uv run pytest` -> full suite (count on LINE).

### Where bugs are most likely
- A caller that loads an index with no dated lines and expects coverage. The daily and CLI paths
  fetch the real form.idx, which always has lines after a quarter's first business day.
- Rows stored before this change keep their fetch-time `indexed_at`. Past quarters were read
  after they ended, so the full index was final. The current quarter is stamped again on its
  next read. No migration rewrites them.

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
