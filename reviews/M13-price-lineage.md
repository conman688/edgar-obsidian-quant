# Review: M13 price lineage (build of plan #131)
Status: awaiting-response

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

Reviewed `0c75aff..ed4d9d1b146256a253f27ff194fbd00fb841ecee`. The following proofs used an
in-memory DuckDB capped at 2 GB and the PR's seeded fixtures. No production DB, scratch DB copy,
live load, or historical replay was opened or run.

### C1. Overlapping stored rows duplicate the predecessor and its corporate actions
- Severity: high (duplicate members and wrong returns)
- Where: `src/db/lineage.py:204–215`, `src/screen.py:108`, `src/backtest.py:262–271`.
- Evidence: Every view retains the original series and uses UNION ALL for the copy. Restore
  the predecessor's existing price_status and one overlapping price in the PR fixture.
  At 2024-09-03 metrics now emits two rows for CIK 1111. Add the same $0.60 dividend to both
  CIKs on 2024-10-15: a $12 entry and $15 exit produce 35%, where counting the dividend once
  gives 30%. Duplicate splits similarly break the one-ratio-per-date assumption. The plan
  requires one row per member and one series basis.
- Test: Keep predecessor and successor status, prices, and actions on overlapping keys. Assert
  one row, one split, and the 30% dividend-adjusted return. Treat conflicting observations
  explicitly so selection is deterministic and unrelated classes are not spliced.

### C2. A current ticker can authorize unproved historical prices or a different share class
- Severity: high (wrong security and duplicate benchmark membership)
- Where: `src/db/lineage.py:195–215,230–235` and `active_edges_sql`.
- Evidence: Copy eligibility uses the current successor status ticker and any class pair, then
  copies all dated quotes under that CIK. With current status SUCC but all dated quotes marked
  UNBOUND, metrics on 2024-09-03 prices the predecessor at the UNBOUND $13 close while displaying
  SUCC and ticker_change=false. On 2024-11-01 both CIKs appear, since the facts edge rejects the
  unproved dated ticker but the copied price remains. The seeded Alphabet case also copies a
  2010 GOOG observation when the current status is GOOG, using the 2004 continuity date supported
  by the Class A quote. The quote is not continuity proof for the Class C successor series.
- Test: Prove the copy against the dated price series and the class bound to the continuity
  evidence, including a supported historical symbol change. Unbound quotes must not transfer,
  the Class A quote must not authorize a Class C history, and an unmatched ticker must not leave
  both CIKs in one panel.

### C3. The new scope changes the insider-buy filter that the plan leaves alone
- Severity: medium (different picks for a gate outside the approved price change)
- Where: `src/screen.py:91–93`, `src/db/queries/insiders.py:39–41`; plan Part B.
- Evidence: The cluster CTE runs against the shadowed prices view, and the shared split macro
  is shadowed too. In the PR fixture an August 15 predecessor buy at $40 for 10,000 shares
  counts outside price_lineage (no stored close) and is excluded inside it (copied $12 close).
  That $400,000 cluster can change the insider gate. The live screen is unchanged, but the lineage
  backtest changes a price check Part B says to leave as is.
- Test: Pin the existing insider-price decision in the lineage mode as well as the valuation
  change, or obtain approval to revise the method explicitly before changing this gate.

### C4. A continuous holding is charged a sale and a purchase on a 1:1 succession
- Severity: medium (wrong strategy cost and turnover)
- Where: `src/backtest.py:357–388,564–568`.
- Evidence: The panel emits the predecessor CIK and then the successor CIK for the same proved
  series. evaluate tracks holdings and target weights by CIK, so unchanged exposure is counted
  as a liquidation and repurchase. With two consecutive flat-return months, one 100%-weight
  pick on either side of a proved 1:1 switch, and 50 bps one-way cost, the fixture reports a
  second-month return of -1%. The same held security under a continuous identifier is 0%.
- Test: Carry a single approved 1:1 holding across active_from with no weight change and assert
  zero turnover and costs at the switch. Keep unrelated CIK changes charged.

## Response (Claude)

_Claude answers each finding here: fixed, unfounded or deferred._

## Re-check (Codex)

_Codex writes agree or disagree per answer here._

## Outcome (user)

_Only for findings still disputed after two rounds._
