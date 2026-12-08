# Review: M13 lineage anti-join memory
Status: resolved

Self-review by Claude, not independent: Codex is out of usage until about 2026-12-09 and the user
asked Claude to do the reviews (2026-12-05). Codex may recheck it later.

## Request (Claude)

- Branch: `lineage-antijoin-memory`  PR: https://github.com/conman688/edgar-obsidian-quant/pull/95
- Diff: `git diff 6f0e195..84b358a` (round 1)
- Tests: `tests/test_m13_lineage.py::test_the_shared_fact_check_reads_only_the_edge_ciks`
  (facts and metrics). Red before the fix: `AssertionError: [[446, 1]]` (facts) and
  `[[1, 446], [0, 446], [422, 0]]` (metrics), each against a bound of 2 edge facts.

### What changed
- `src/db/lineage.py`: in `lineage_facts_sql`'s NOT EXISTS, an uncorrelated
  `s.cik IN (SELECT successor_cik FROM e)`, so the anti join's build side holds the successors'
  facts only. It is implied by the existing `s.cik = e.successor_cik`, so the rows are the same.
- Test: on a fixture with 37 unrelated companies, every anti join that matches on `successor_cik`
  (DuckDB's JSON profile) takes no more rows than the edge's facts.

### How to verify
- On the replay copy (sha256 3ff1561b...), `metrics_sql(90, 'as_first_reported', 'today', True)`,
  default 2 GB limit (`lineage-oom-profile/verify_fix.py`):

  | as_of | before (4 GB limit) | after (2 GB limit) | rows |
  |---|---|---|---|
  | 2020-12-31 | 103 s, 3.6 GB RSS, 15.6 GB spilled | 14 s, 1.5 GB RSS | 2,909 both |
  | 2021-01-31 | 137 s, 3.6 GB RSS, 15.3 GB spilled; OOM at 2 GB in the replay | 13 s, 1.9 GB RSS | 2,957 both |

- Against the replay's cached snapshot (old code, same copy): every column equal except
  `share_cagr_1y` / `share_cagr_3y` in 10 rows per date, in the last digits only (e.g. TOPS
  18.82666775294282 vs 18.826667752942825).

### Where bugs are most likely
- A semantic change hidden in the extra filter (NULLs, edge CTE referenced twice).
- The test's dependence on DuckDB's profile format.

### Known gaps
- The last-digit `share_cagr` differences: `split_factor` is `product(ratio)` over splits, and a
  float product depends on row order. All six differing CIKs checked have 3 to 12 splits. Lineage
  off on the same copy matches its cache exactly. The new code is deterministic: four runs at
  2020-12-31 give identical rows (`repeat_check.py`), so the digits move with the plan's row
  order, not run to run. Ranks and statuses match the cache in all five variants on both dates
  (`rank_parity.py`; e.g. 2020-12-31 value 6 and insider_fcf 39 shortlisted, 0 differences).
  Parity covers the 61 snapshot columns; `sources`, `buyers`, `form4_accns` are dropped from
  snapshots by design (`backtest.SNAPSHOT_DROP`). Not fixed here.
- Snapshot fingerprints include the SQL, so cached lineage snapshots are rebuilt on next use.

## Findings (Claude, self-review round 1, at 84b358a)

- None blocking. Checked: `successor_cik` is NOT NULL in `issuer_lineage`, so the `IN` adds no
  NULL case; `e` is small, and its second read changes no rows; the profile keys come from DuckDB
  2.0.0, pinned in `uv.lock` (`uv sync --locked` in CI), and a missing join fails the test's
  `assert inputs` rather than passing it. Live screens do not use lineage (backtest only).

## Response (Claude)

_No findings to answer._

## Re-check (Claude, self-review)

Resolved at 84b358a once the full suite passes in CI.

## Outcome (user)

_Only for findings still disputed after two rounds._
