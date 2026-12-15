# Review: M13 price lineage (build of plan #131)
Status: awaiting-review

## Request (Claude)

- Branch: `feat/m13-price-lineage`  PR: #132
- Diff: `git diff 4cbe697..HEAD` (4cbe697 = the resolved plan, #131)
- Tests: `uv run pytest` -> 1550 passed (local, before the commit)

### What changed
- `src/db/lineage.py`
  - `Edge` gets `continuity_from`, `continuity_accn` and `continuity_quote` (plan A.2), seeded for
    both edges:
    - Exxon: 2009-01-01, its 10-K for 2009, Item 5 (XOM on the NYSE).
    - Alphabet: 2004-08-19, its 10-K for 2015 (Class A under GOOG, then GOOGL).
  - `price_lineage(con)`, a context manager:
    - Temp views named `prices`, `splits`, `dividends`, `price_actions_held` and `price_status`
      shadow the stored tables. DuckDB resolves the temp catalog first, in `split_factor` too.
    - Each view adds the successor's rows under the predecessor's CIK, from `continuity_from` on,
      for edges that qualify: 1:1, complete evidence, the class symbol equal to the successor's
      `price_status` ticker, and a continuity quote.
    - Every view and `lineage_copy` is dropped on exit.
  - `membership_sql()`: before `active_from`, the successor of a copied edge is not in the
    cross-section (A.3).
  - `lineage_scope(con, lineage)`: the one switch callers use.
- `src/screen.py`: `metrics_sql(lineage=True)` adds the membership rule. It now needs
  `lineage_copy`, so lineage SQL outside the scope fails loudly (a test checks this).
- `src/backtest.py`: `snapshots`, `sic_coverage` and `run`'s panel run inside the scope when
  `lineage=True`. `_input_hashes` runs inside it too, so copied rows enter each fingerprint.
- `src/m13_replay.py`: each lineage mode's panel runs inside the scope.
- README: the backtest notes describe the copy.
- Tests: `tests/test_m13_price_lineage.py` (14 tests: plan tests 1 to 5, 8, the seed, and the scope's
  cleanup). `test_m13_lineage.py` and `test_m11_extension_capex.py` now run lineage SQL inside the
  scope. Their edges have no continuity, so nothing is copied and their expectations are unchanged.

### How to verify
- The new tests fail at 4cbe697 (import of `price_lineage`).
- Read-only, on `edgar-snapshot-2026-12-10b-sv.duckdb`, `metrics_sql(90, 'as_first_reported',
  'as_filed', lineage)` for CIKs 34088, 2115436, 1288776 and 1652044:
  - 2013-03-28 and 2014-06-30 without the scope: no rows.
  - 2013-03-28 with it:
    - Exxon 34088: XOM, close 90.11, market cap $403.7B, EV/EBIT 5.2, no issues.
    - Google 1288776: GOOGL, close 794.19, `one_class_shares`.
  - 2014-06-30 with it:
    - Exxon: close 100.68, market cap $432.4B, `mixed_fcf_tags`.
    - Google: `one_class_shares` and `stale_debt`. Its market cap is untrusted, so it is quarantined,
      never a pick (plan test 6, C4).

### Where bugs are most likely
- Name shadowing: any query in a lineage run that names `prices` and friends reads the views. Does
  any read need the stored rows? An example is `feed_last` (max price date), which the copy cannot
  move because it copies existing dates.
- `price_status` copy: `first_date` is moved to `continuity_from`. `last_date` and `status` are the
  successor's.
- The scope is opened around the panel, but `evaluate` and `rank_sql` run outside it on the
  materialized panel. Check that nothing after the panel reads prices.

### Known gaps (not findings unless they are worse than stated)
- The main M13 run (`m13.run`) and survivorship (`survivorship.build`) do not use lineage, so they
  are unchanged. Turning lineage on there changes their method, which is the user's decision.
- Plan test 6 (Google 2014-06) is checked on the copy, not in a unit test.
- Plan test 7 (survivorship) waits for the decision above.
- Only the two seeded edges. HollyFrontier and other edges come in later PRs (plan Part C).

## Findings (Codex)

_Codex writes C1, C2, ... here._

## Response (Claude)

_Claude answers each finding here: fixed, unfounded or deferred._

## Re-check (Codex)

_Codex writes agree or disagree per answer here._

## Outcome (user)

_Only for findings still disputed after two rounds._
