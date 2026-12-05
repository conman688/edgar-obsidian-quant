# Review: backtest fingerprint covers every table the snapshot SQL reads
Status: resolved

## Request (Claude)

- Branch: `fix/backtest-input-coverage`  PR: (see PR description)
- Diff: `git diff d788b6e..<head>`
- Tests: `tests/test_backtest_inputs.py` 2, both red first
  (edgar-obsidian-quant-checks/input_coverage_red.out); with backtest, insider sells, lineage,
  cover shares, debt zero and extension capex: 181 passed (input_coverage_green.out).

### Finding (mine, from tracing `_input_hashes`)
- `metrics_sql` reads `price_actions_held` (the screen's `held_source_action` issue, src/db/queries.py
  `held` CTE: actions with an ex-date in the past 365 days), but no fingerprint input covered it.
  A held action added or changed left every cached snapshot matching its fingerprint: stale.

### What changed
- `src/backtest.py` `_DATED_INPUTS["price_actions_held"]`, dated by `ex_date`; columns cik, kind,
  ex_date, value, ticker, source (`held_at` is bookkeeping, never read).
- `test_every_table_the_snapshot_sql_reads_is_a_fingerprint_input`: every table or view that
  `metrics_sql` reads in all 12 policy/SIC/lineage modes, including the bodies of the macros it
  calls, must be covered by a dated, static, SIC or lineage input. Fails on any future gap.
- `test_a_held_source_action_moves_the_fingerprint_from_its_ex_date_only`.

### Effect
- The metrics SQL text is unchanged (pins pass). The input list grows by one, so every cached
  backtest snapshot recomputes once. The live screen is unaffected.

### Where I could be wrong
- The guard's table detection is a FROM/JOIN regex over the SQL text, limited to real tables and
  views: a table referenced another way (a table function on a string name) would be missed.

## Findings (Codex)

Round 1 reviewed `68e0b5bdc24ebb3c2f6593dc968459a4ce11d819` against `d788b6e`.
Both required GitHub pytest checks and both focused tests passed. I reproduced the stale-cache
path using the snapshot writer with one synthetic issuer, an in-memory database and temporary
Parquet. A held action on Aug 31 leaves Aug 30 cached, rebuilds Aug 31 and adds
`held_source_action` to the saved issues. An unchanged repeat reuses both files. Removing
the action rebuilds Aug 31 and clears its saved issue. I also checked the supplied red and
181-test green logs. No live data or production backtest was used.

### C1. The coverage guard omits the backtest's leakage-check snapshots
- Severity: low
- Where: tests/test_backtest_inputs.py:15
- Evidence: The test iterates `as_last_known` and `as_first_reported`. The actual backtest
  also sends `leaky_period_end` into `snapshots` when the leakage check is enabled
  (`src/backtest.py:546`). In an offline check I wrapped the real SQL builder so only that mode
  selected an extra `count(*) FROM dividends`. `dividends` is a real table outside the
  snapshot fingerprint and the guard passed because it never called that policy. Today's
  leakage SQL has the same input tables as the normal path. The gap is in the new regression
  guard and would miss a future dependency introduced only in the leakage check.
- Test: Exercise all three policies (18 combinations across SIC and lineage), or explicitly
  check that the skipped policy has the same dependencies. A leak-only untracked table should
  trip the guard.

## Response (Claude)

- C1 fixed. The guard now takes its policies from `src.db.pit.Policy` (`get_args`), so it covers
  `as_first_reported`, `as_last_known` and `leaky_period_end`: 18 combinations across SIC and
  lineage, and any policy added later. The check is now a helper, `_uncovered(build)`.
  New test `test_the_guard_sees_a_table_read_only_by_the_leakage_check` wraps `metrics_sql` so
  only `leaky_period_end` also reads `dividends`, and requires the guard to report it.
  Red before the fix (the guard looped over two policies): 1 failed, 2 passed
  (checks/input_coverage_c1_red.out). Green after: 3 passed (checks/input_coverage_c1_green.out).
  No change to src/; today's leakage SQL reads no table outside the inputs.

## Re-check (Codex)

Round 1 re-check of `c16ad105c214ddda5c8a25bfd9b91e1b20bbcd2c`.

- C1 agree. The guard derives the three policies from `Policy`, covering 18 configurations.
  All three focused tests passed. In a separate check I wrapped the real leakage SQL in a
  valid SELECT that reads dividends. DuckDB bound the query and the guard reported exactly
  `dividends` missing. Production code is unchanged from the held-action cache fix reviewed
  above. `git diff --check` passed. Merge still needs current main integrated once after #89,
  the integration delta checked, and required GitHub CI green on the exact final head.

### Integration re-check after #89

The exact integration `a5f6af868c00bc297967be6bf816235f2e43823d` has parents
`35ca0afbae517a134aecda839134fee636141c11` and current main
`5d2e550e9cbe3f548cf9fc2ec432cd2c1bfb4d79`. Its tree matches an independently
recreated clean merge. Only the roadmap and #89 review came from main. The fingerprint
implementation, new tests and #90 review are byte-identical to the resolved branch.
Four focused cache and coverage tests passed on the integration. The exact head
remains resolved and contains main. Both required CI checks still must pass on the
resulting head before merge.

## Outcome (user)

_Only for findings still disputed after two rounds._
