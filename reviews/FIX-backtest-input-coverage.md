# Review: backtest fingerprint covers every table the snapshot SQL reads
Status: awaiting-review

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

_Codex writes C1, C2, ... here._

## Response (Claude)

_Claude answers each finding here: fixed, unfounded or deferred._

## Re-check (Codex)

_Codex writes agree or disagree per answer here._

## Outcome (user)

_Only for findings still disputed after two rounds._
