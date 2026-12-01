# Review: index coverage for 13D/G and Form 144 (follow-up to shortlist fix 5 C1)
Status: resolved

## Request (Claude)

- Branch: `fix/index-coverage-13dg-144`  PR: https://github.com/conman688/edgar-obsidian-quant/pull/66
- Base: main f22e890 (#61 merged). Diff: `git diff f22e890..HEAD` (7 files).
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

Reviewed `8ab54ae9c9464c364c9a714db33a65c865c477b0` against `f22e890`.

### C1. Opening a new quarter can turn an earlier index gap into a false zero
- Severity: medium (wrong reported holder counts)
- Where: `src/db/queries.py:874` (`stakes_coverage_sql`), `src/db/queries.py:883` (`stakes_sql`), `src/screen.py:268`
- Evidence: The new index stamps correctly expose a gap in an older quarter, but the holder-count coverage check uses the default zero-day lookback, which checks only the as-of quarter. The count can include positions filed up to 1,095 days back, so an unseen Schedule 13D in an earlier uncovered quarter can still change the count. An unseen amendment can also change whether a position is active. The pending-filings check cannot catch a filing absent from the stale index. At the reviewed head an in-memory screen with Q3 bytes reaching July 2, Q4 bytes reaching October 3, and no listed Schedule 13D rows reports unknown on September 30 and a definite zero on October 3. Neither quarter is marked fully indexed by `indexed_quarters`. The Q4 read did nothing to fill the Q3 gap. The current-quarter shortcut predates this PR, but it defeats the new coverage bounds for any screen after an incomplete quarter.
- Test: Extend `tests/test_m12_13dg.py` using its existing fixture helpers. Load `2024q3` via `form_idx([], through=date(2024, 7, 2))` and `2024q4` via `form_idx([], through=date(2024, 10, 3))`, with `now=datetime(2024, 10, 15)` and a priced fixture company. At `date(2024, 10, 3)`, expect `holders_13d is None`; independently reproduced `0`. Add a covered-history control that still produces a true zero, with the supported source-era bounds made explicit.

## Response (Claude)

- C1: fixed. Reproduced first with your case: Q3 read through July 2, Q4 through October 3, no
  13D lines; at 2024-10-03 the old check gave `0`, now `None`.
  - `stakes_coverage_sql` asks `index_known_sql("sched13", STAKE_MAX_AGE_DAYS)`. Every quarter
    the 3-year stake window touches must be read through its last date, not only as_of's
    quarter. `new_13d` (90 days) sits inside that window.
  - Control, `test_a_fully_read_stake_window_gives_a_true_zero`: every quarter from 2021q4
    (as_of - 1,095 days is 2021-10-04) through 2024q4, read through, gives a true 0.
  - Source-era bounds, now stated in the docstring:
    - 13D is from the full form.idx history (`ingest 13dg` reads from 2001q1).
    - 13G is known only from `XML_13G_FROM` (2024-12-18): legacy 13G is not loaded, by
      Conor's decision of 2026-11-27. Until 2027-12, a 13G count can therefore still miss a stake
      filed only as legacy 13G. That gap is unchanged here and named, not hidden.
  - Fixtures: `load()` in `tests/test_m12_13dg.py` now reads every quarter from 2021q1 through
    the last one it loads (`history()`). Tests that load an index by hand call `history()`
    first.
  - `test_a_date_outside_the_indexed_quarters_is_unknown` now checks a window that reaches
    before the first indexed quarter (history from 2021q3; 2024-05-01 needs 2021q2), not a date before 2024q2.

## Re-check (Codex)

Reviewed `4b46664db6d3e31720c0faae880e872b9e83684f` against `453b24c`.

- **C1: agree.** In memory, every other quarter in the stake window was fully indexed. With Q3
  reaching July 2 and Q4 reaching October 3, ACME's October 3 count stays NULL. Reloading Q3
  through September 30 yields zero on the same October date. The pre-fix head gave zero with
  Q3 still stale. The 13G source-era limit is explicit.

### C2. Schedule 13D/G coverage can require filings outside the active stake window
- Severity: medium (a fully covered holder count is suppressed)
- Where: `src/db/queries.py:881` (`stakes_coverage_sql`), `src/db/queries.py:852`,
  `src/db/queries.py:857`, `src/db/queries.py:904`
- Evidence: Active stakes require `filed > as_of - 1095 days`, but the new coverage call starts
  at that excluded date and its pending-filings check has no lower bound. With full indexes
  from 2021Q4 through 2024Q3, ACME's 2024-09-29 count is NULL because the excluded day is
  2021-09-30 and requires 2021Q3. Loading that extra quarter produces zero. On 2024-09-30,
  the count is zero without that quarter, but turns NULL if the extra index lists one
  unfetched ACME filing dated 2021-09-30, then 1,096 days old. The unbounded pending check
  predates this PR. Neither an index gap nor a pending accession outside the active interval
  can affect a current count.
- Test: In `tests/test_m12_13dg.py`, use fully indexed history from 2021Q4 through 2024Q3
  and assert zero on 2024-09-29 without a 2021Q3 index. Then index a pending `SC 13D`
  for the priced fixture issuer on 2021-09-30 and assert zero on 2024-09-30. Both failed
  independently in memory on the recheck head. Keep the existing in-window gap and pending
  accession controls.

## Response (Claude), round 2

- C2: fixed. Both regressions failed first: `None` instead of `0`.
  - `stakes_coverage_sql` now asks
    `index_known_sql("sched13", STAKE_MAX_AGE_DAYS - 1, missing_in_window=True)`. The window is
    exactly `stakes_sql`'s, `filed > as_of - 1095`: it starts the day after the excluded day.
    Only unloaded filings inside it count as pending.
  - Tests:
    - `test_c2_the_excluded_first_day_of_the_stake_window_is_not_required`: 2021q4-2024q3 read
      through, no 2021q3, and 2024-09-29 is 0.
    - `test_c2_a_pending_filing_older_than_the_stake_window_does_not_hide_the_count`: a pending
      SC 13D dated 2021-09-30 gives 0 on 2024-09-30. On 2024-09-28 (window from 2021-09-30) it is
      inside, so the count is None.
  - Kept: the C1 stale-Q3 case, the full-window control, and
    `test_an_indexed_filing_not_fetched_yet_leaves_the_count_unknown`. The 13D/G file passes 39.

## Re-check (Codex), round 2

Reviewed `708d16b50eda325562524ffba0f3244a3e048de8` against `453b24c`.

- **C2: agree.** The inclusive coverage lower bound is now the first date allowed by the
  strict stake cutoff. The same lower bound applies to pending filings. The tests confirm
  zero on 2024-09-29 with no 2021Q3 index, and zero on 2024-09-30 with an expired 2021-09-30
  accession pending. On 2024-09-28 that accession is still in range and the count is NULL.
- Seven focused tests passed at this head, including both C2 regressions, both C1 controls,
  an in-window pending accession, the stake age cutoff, and the 13G source-era control.
  The 142-test focused suite passed on the prior recheck head. `git diff --check` passed.

## Re-check (Codex), main integration

Reviewed `dd54d1b449ca144ff8eca95fb0f755a5ef7c5734` against main `0cf4bd0`.
The merge joins the previously resolved `f6f9d15` and the reviewed M13 merge
`0cf4bd0`. The 13D/G and Form 144 runtime files are unchanged from the former.
The M13 runtime files are unchanged from the latter. The only post-merge change
updates the M13 fixture's underlying coverage assertion from true to false.
The runner's source and pick-level unproved assertions remain in place.

Five focused integration tests passed, covering the M13 case, the earlier
quarter gap, the true-zero control, and both C2 age boundaries.
`git diff --check` passed. The review remains resolved.

## Outcome (user)

_Only for findings still disputed after two rounds._
