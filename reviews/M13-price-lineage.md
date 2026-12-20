# Review: M13 price lineage (build of plan #131)
Status: resolved

## Request (Claude)

- Branch: `feat/m13-price-lineage`  PR: #132
- Diff: `git diff 4cbe697..HEAD` (4cbe697 = the resolved plan, #131)
- Tests: `uv run pytest` -> 1560 passed (local, round 1 response)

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

Round 1. Each finding got a failing test first: 9 of the 10 new tests failed on ed4d9d1, run with a
shim that changed only the continuity tuple and added a holding_sql stub. The tenth,
`test_c2_a_proved_symbol_change_is_copied`, guards the fix and passed before it. All 10 pass now.

### C1. fixed
- From `continuity_from` on, the copy replaces the predecessor's own stored rows in every series
  view instead of adding to them (`b.<day> < c.copy_from` for a copied predecessor). Its
  `price_status` is one row: the successor's, with `first_date` the earlier of its own and the first
  copied close.
- Conflicting observations resolve the same way every time: from `continuity_from` the copied series
  wins; before it the predecessor's own rows stay. Classes that are not proved are never spliced (C2).
- Tests:
  - `test_c1_overlapping_stored_rows_give_one_member_on_one_series`: one status row, one 2024-08-30
    close (12, not the stored 11), one metrics row.
  - `test_c1_an_action_stored_under_both_ciks_counts_once`: the split counts once (hi 15), and the
    $12 to $15 leg with the $0.60 dividend counts it once, (15.6/12)-1 = 30%.

### C2. fixed
- `Edge.continuity_symbols`: the feed symbols that identify the class the quote proves, by date
  (symbol, last day or None).
  - Exxon: `XOM`.
  - Alphabet: `GOOG` through 2014-04-02, then `GOOGL`. Class A only.
- An edge copies only if the current continuity symbol is one of the edge's class symbols and is the
  successor series' ticker. So a Class C series (status `GOOG`) is never copied from the Class A quote.
- Each close is copied only if its stamped ticker is a proved symbol on its date: unbound closes stay
  behind. An action is copied when the successor's close on or before its ex-date is.
- An edge with no bound close copies nothing and is removed from `lineage_copy`.
- `membership_sql` now drops, for each copied edge, the successor before `active_from` and the
  predecessor from it, whether or not the facts edge is in force that day. A dated ticker mismatch
  therefore cannot leave both CIKs in one panel.
- Tests:
  - `test_c2_a_close_stamped_with_another_symbol_is_not_copied`
  - `test_c2_no_bound_close_copies_nothing_and_leaves_one_member`: both dates.
  - `test_c2_a_proved_symbol_change_is_copied`: OLD through 05-31, then SUCC.
  - `test_c2_the_continuity_class_must_be_the_priced_series`
  - `test_c2_a_dated_ticker_mismatch_after_the_switch_leaves_one_member`
  - `test_the_seeded_edges_name_the_proved_class_symbols`
- Live data, read-only: the stored series are stamped with the feed ticker on every row:
  - 1652044: `GOOGL`, 2010-01-04 to 2026-12-14, 4,263 rows.
  - 2115436: `XOM`, same dates and count.

  Both are copied. The 12-10b copy check gives the same numbers as before:
  - Exxon, 2013-03-28: close 90.11, market cap $403.7B, EV/EBIT 5.2.
  - Google: `one_class_shares`.

### C3. fixed
- Inside `price_lineage`, the insider price check reads the stored closes and splits:
  - `lineage_stored_prices` view and `lineage_stored_split_factor` macro, both temp.
  - `stored_prices_sql` rewrites only the cluster SQL of `metrics_sql(lineage=True)` and raises if
    those reads are ever renamed.
- The SQL without lineage is unchanged, so `test_backtest_metrics_sql_is_unchanged` still passes.
- Test: `test_c3_the_insider_price_check_reads_the_stored_closes`. The $40 x 10,000 buy on
  2024-08-15 counts as a $400,000 cluster inside lineage, as it does outside.

### C4. fixed
- `holding_sql` adds `holding_cik` to a lineage panel: the successor's CIK for a copied predecessor,
  else the row's own CIK.
- `backtest.run` builds `bt_panel` with it when lineage is on.
- `evaluate` tracks holdings by `holding_cik` when the column exists, else by `cik`. So unrelated CIK
  changes are still charged.
- `m13.months_from_ranked` charges entry and exit per pick, not turnover, so it is unchanged.
- Test: `test_c4_a_proved_1_1_switch_is_no_trade`.
  - Without the column: second month -1%.
  - With it, inside the scope: 0%.

Not done, as requested: no change to the main M13 or survivorship method, no replay, no live load
and no deploy.

Round 2 (answers C5 and C6 from the re-check at b7eaa29). Each new test failed on b7eaa29 first.
Runs: `tests/test_m13_price_lineage.py` 30 passed. `test_m13_lineage`, `test_m11_extension_capex`,
`test_m5_backtest` and the replay tests: 81 passed. CI runs the full suite.

### C5. fixed
- With lineage on, the snapshot fingerprint also hashes the stored tables behind the scoped views:
  - `stored_prices`: the stored `prices`, a dated input like `prices`;
  - `stored_splits`: the stored `splits`, a static input.
  - Both are named through `lineage.base_table`, which `price_lineage` now uses too.
  - A stored close or split that the insider gate reads now rebuilds the month.
- Tests:
  - `test_c5_a_stored_close_read_by_the_insider_gate_invalidates_a_warm_cache` is Codex's case. A
    $12 stored close is added on the date of the $40 buy. On b7eaa29 the warm cache rebuilt 0 and
    kept $400,000, while a clean cache gave no cluster. Now the warm cache rebuilds 1 and gives no
    cluster, the same as the clean cache.
  - `test_c5_a_stored_split_read_by_the_insider_gate_invalidates_a_warm_cache`: a stored close of
    $40 on 2024-08-14, then a stored 4-for-1 split on the buy date. On b7eaa29 it rebuilt 0. Now it
    rebuilds 1 and matches a clean cache.

### C6. fixed
- `returns_sql` and `panel_sql` take `lineage`. The backtest's lineage panel and the replay's
  lineage modes pass it; the main M13 run and survivorship do not.
- Inside `price_lineage`, the return-break test reads `lineage_ticker_sql`. On a row's date, a
  symbol that the edge's quote proves maps to the edge's series name. That holds from `copy_from`
  on, under either CIK of the edge. So OLD to SUCC compares equal when both are proved.
- Any other ticker change still breaks the return.
- The stored ticker is unchanged, so the cover-page match keeps the dated symbols.
- The SQL without lineage is the same text as before (the pinned test passes).
- Tests:
  - `test_c6_a_proved_symbol_change_keeps_the_return[1111/2222]`: OLD at $12 on May 31, SUCC at $13
    on June 28, and a close on July 1. Both CIKs measure 8.33% with no break. On b7eaa29 the result
    was NULL with a break.
  - `test_c6_an_unproved_symbol_change_still_breaks_the_return`: with only SUCC proved, and without
    lineage, the result is still (NULL, break).
  - `test_c6_the_cover_check_keeps_the_dated_symbols`: inside the scope, the predecessor's copied
    closes still read OLD, then SUCC.
- Read-only on copy 12-10b: no lineage series changes ticker in stored data. 1652044 is all GOOGL
  and 2115436 is all XOM. So the month-end 1m legs of the four CIKs are the same with and without
  this rule: 568 legs, 564 returns, 0 breaks, and the same return total.

Round 3 (answers C7 and C8 from the re-check at e64d40e). `tests/test_m13_price_lineage.py`: 38
passed. Lineage, M5 backtest, replay, M4 screen and survivorship tests: 138 passed. CI runs the full suite.

### C7. fixed
- `valuation_sql` takes `series_ticker`, and a lineage panel passes `lineage_ticker_sql`, the same
  series name the return check uses (C6). Symbols the edge's quote proves on their dates count as one.
- A change now needs both the stored symbol and the series name to differ, in `ticker_change` and in
  the return break. Without that, one symbol stored on both sides of `copy_from` read as a change. I
  found this while fixing C7; C6 had the same flaw in the return check.
- The cover-page match still reads the dated symbol.
- Without lineage, the panel SQL is the same text as before. CI caught an edited SQL comment at
  1708b78 (the pinned test in `tests/test_m12_insider_sells.py`); the text is restored and the pin is
  unchanged. `returns_sql` without lineage now has a `series` column equal to the ticker: its text
  changed, its result did not.
- Tests:
  - `test_c7_a_proved_symbol_change_does_not_quarantine_the_rank`: your case. The single-symbol
    control and the proved OLD to SUCC change are both `shortlist` with no issues. It failed first
    with `quarantine`.
  - `test_c7_an_unproved_symbol_change_is_still_quarantined`: `ticker_change` only. It passed before
    the fix too; it guards the rule.
  - `test_c7_one_stored_symbol_across_the_copy_start_is_not_a_change[1111/2222]`: failed against my
    first version of the fix.

### C8. fixed
- The copy no longer removes a predecessor close that it does not replace. From `copy_from` on:
  - where both have a close on a date, the copied one wins, as in C1;
  - before the copy's first close, the predecessor's own closes stay, whatever their symbol;
  - after it, an own close stays only if the quote proves its symbol on that date.
- So a close is never dropped because of a later one.
- An own split, dividend or held action stays when the close on or before its ex-date is the
  predecessor's own, and the copy has no action with the same key.
- An unproved own series stays separate: its symbol reads as itself, so a window into the copied
  series is a `ticker_change` and a return across it is a break.
- Tests, all of which failed first:
  - `test_c8_a_later_successor_close_does_not_erase_the_predecessors_own`: your case, $12 on Sept 3.
  - `test_c8_a_shared_date_has_one_close_and_a_gap_in_the_copy_is_filled`
  - `test_c8_an_unproved_own_series_stays_available_but_separate`
  - `test_c8_an_own_action_follows_the_close_it_belongs_to`: splits, dividends and held actions, with
    a dividend stored under both CIKs counted once.

### Check on copy 12-10b (read-only)
`~/edgar-obsidian-quant-checks/price-lineage-c7c8-2026-12-18/`: the lineage rank at e64d40e against
this head on 2013-03-28, 2015-10-30, 2020-03-31 and 2026-08-31, with today's SIC.
- 10,903 rows: same companies, statuses, issues and closes. Market cap and EV/EBIT agree to 5e-16
  relative; two runs of the old code differ from each other by as much.
- The copied prices, splits and dividends of the four CIKs have the same counts and dates.
- This is expected: no stored predecessor has closes of its own, and neither series changes symbol.

Round 4 (answers C9 from the re-check at 3d75abc, and the 2026-12-19 preview note).
`tests/test_m13_price_lineage.py`: 48 passed. Replay, survivorship, M4 screen,
M5 backtest, M13 lineage and M12 insider tests: 163 passed. CI runs the full suite.

### C9. fixed
- Reproduced: -33.33% with no break, and no scoped split. The same loss happened with a dividend, with
  an own close just before `continuity_from`, and with an action the importer held before the
  successor's first close.
- The predecessor's own action now stays when the last close before its ex-date is its own and the
  quote proves the symbol, as well as when the close on or before the ex-date is its own (C8). Your
  fixture gives +33.33% with one split, whether the split is under the predecessor, the successor or both.
- Where the feeds cannot be reconciled, the action goes to the scoped `price_actions_held`, so the
  return is unknown, with a break, and the screen quarantines the window:
  - an own action of the proved series that falls between two copied closes and is not in the copy;
  - an own action the copy has at the same value on another date within 7 days (one split, two dates:
    it was applied twice and gave +166.67%).
- An own action whose symbol is not proved still adjusts only its own closes (C8). It is not kept on
  the first copied close, and the return there stays a break.
- Your preview note is fixed: a held action is matched on its own stored symbol and ex-date. A held
  split stamped OTHER no longer blocks the +25% leg; one stamped SUCC still does.
- A held action stored under the predecessor, inside its own closes, still blocks whatever its symbol,
  as it does without lineage.
- Changed expectation: in `test_c8_an_own_action_follows_the_close_it_belongs_to`, the predecessor's
  Nov 5 dividend between copied closes was dropped in silence. It is now held.
- Tests: `test_c9_*`, 10 cases. Seven failed before their fix. The other three are controls that passed
  before it: the split under the successor, the split under both CIKs, and the unproved series. The
  SUCC-stamped hold failed first; the OTHER-stamped one failed against my first version.

### Check on copy 12-10b (read-only)
`~/edgar-obsidian-quant-checks/price-lineage-c9-2026-12-19/`, 3d75abc against this head:
- Every scoped price, split, dividend, held-action and status row of the four edge CIKs is identical
  (`series.py`: 17,040 closes, 4 splits, 158 dividends, 0 held).
- The lineage rank on the same four dates as in round 3: 10,903 rows, same companies, statuses, issues
  and closes; market cap and EV/EBIT agree to 5e-16 relative.
- This is expected: neither stored predecessor has prices or actions of its own, so C9 changes no
  result there. The proof is in the fixtures.

Round 5 (answers C10 from the round 4 re-check). `tests/test_m13_price_lineage.py`: 53 passed.
Full suite on the merge with main 63484b7: 1,623 passed (local).

### C10. fixed
- Reproduced with your fixture: the October 30 market cap fell from $12M to $6M, the 52-week high rose
  from $6 to $12, and `held_source_action` appeared.
- Of two records of one action (same value, within 7 days), the earlier one now stays a split or
  dividend. The later one is held, from its own date, whichever feed it came from. The October 30
  screen is the same with and without the October 31 record.
- From October 31 both dates are visible: a return across them is unknown, with a break, and the split
  is in the scoped `splits` once.
- A second leak of the same kind, found by a random search (13 of 300 random cases on the old code,
  both kinds together): a copied action dated before the copy's first close is proved only by that
  later close, but it adjusted the predecessor's own closes before it.
  - With own closes before the copy's first close, such an action is now held from that first copied
    close, where the two series meet. If the predecessor's own record matches it, the own record is used.
  - With no own close there, nothing was priced earlier. The action still counts at its own date.
- Changed expectation: in `test_c9_one_split_dated_differently_by_the_two_feeds_is_not_applied_twice`,
  the split that stays is October 30 (the earlier), not October 31. The return is still unknown.
- Tests: `test_c10_*`, 5 cases. Four fail on the old code (dcfc6b0) and pass now. The fifth, an early
  action with no own close, is a control.
  - `test_c10_an_action_before_the_copys_first_close_waits_for_it` is the second leak: on the old code
    the October 30 market cap changes from $6M to $12M.
  - `test_c10_no_row_dated_after_a_day_changes_what_that_day_reads` compares the scoped closes, splits
    and held actions up to a day with and without every later stored row, on 40 random cases.
- The same search on the fixed code, two other seeds: 0 of 1,200 cases differ.

### Merge with main
#119 added `entry` to `returns_sql` and `panel_sql`, and this branch added `lineage`. Both stay:
`(source, entry="close", lineage=False)`. Every caller passes `lineage` by name. No run combines
`next_close` with `lineage`.

### Check on copy 12-10b (read-only)
`~/edgar-obsidian-quant-checks/price-lineage-c10-2026-12-19/`, round 4's output against the C10 fix
(f2c35c5, before the merge with main):
- Every scoped price, split, dividend, held-action and status row of the four edge CIKs is identical.
- The lineage rank on the same four dates: 10,903 rows, same companies, statuses, issues and closes;
  market cap and EV/EBIT agree to 6e-16 relative.
- As in round 4, this is expected: neither stored predecessor has prices or actions of its own.

## Re-check (Codex)

Re-check at `e8efe378857c33a7893760df86c5652f1655cffd` (2026-12-15).

- **C1: agree.** The copy replaces overlapping predecessor prices and actions after the copy boundary. The fixture verifies unique rows and the once-adjusted 30% return.
- **C2: agree in part.** The dated-symbol allowlist prevents copying the wrong class, and membership selects one CIK. A proved symbol transition still breaks forward returns (C6).
- **C3: agree in part.** Fresh metrics read the stored prices and splits in the insider gate. The warm-cache path still uses the result of an earlier price check after those inputs change (C5).
- **C4: agree.** The linked CIKs share a holding key in the lineage panel. The fixture removes the second month's 1% switch cost for the same exposure.

### C5. The lineage snapshot cache omits the stored prices used by the insider gate
- Severity: high (a warm cache preserves a stale shortlist).
- Where: `src/backtest.py:149–213`, `src/db/lineage.py:245–267`, `src/screen.py:93`.
- Evidence: The new insider CTE reads `lineage_stored_prices` and `lineage_stored_split_factor`. The dated prices and static split fingerprints resolve to the scoped views, which omit predecessor rows once the copy begins. In the PR's in-memory C3 fixture, the first snapshot built once and reported a $400,000 cluster. Adding a stored $12 predecessor close on the date of the $40 buy changed fresh metrics to a missing cluster. The lineage input hashes stayed equal and the warm cache rebuilt zero snapshots.
- Test: Extend the C3 proof to a warm cache. Add the $12 stored close after caching, then require one rebuild and the same cluster decision as a clean cache. Include the stored split inputs used by that gate in the fingerprint.

### C6. An explicitly proved symbol change still makes the holding's return unknown
- Severity: medium (return and benchmark observation omitted).
- Where: `src/backtest.py:255–276`, `src/db/lineage.py:229–235`, `tests/test_m13_price_lineage.py:207–211`.
- Evidence: The new dated-symbol fixture proves that both sides of OLD → SUCC are copied, but only checks the 52-week high. The return break still compares the raw tickers across successive closes. In memory, the proved $12 OLD close on May 31 and $13 SUCC close on June 28 gave ret_1m NULL and price_break_1m TRUE, with another quote on July 1 to make the window mature.
- Test: Extend the proved OLD/SUCC fixture with a $12 May close and a $13 June close, with market data through July. A May entry and June exit should measure 8.33% with no break. Keep unproved symbol changes flagged. Preserve the original dated symbols for cover-page checks.


Re-check round 2 at `780f731376f5c3e2f53cd2c15793936a86a7e2a7` (2026-12-16).

- **C1 and C4: previous agreements stand.** Overlapping keys are deduplicated and the proved holding switch carries the same holding key. C8 covers a gap with no overlap.
- **C2: agree in part.** Proved symbol transitions now retain forward returns. The valuation price gate still treats those transitions as breaks (C7), and predecessor-only closes can disappear (C8).
- **C3 and C5: agree.** The warm cache now detects changes to the stored close and split inputs used by the insider gate. Both warm-cache regressions passed.
- **C6: agree.** The return check accepts proved transitions under either CIK, keeps unproved transitions blocked, and preserves the dated cover symbol. All six focused C5/C6 cases passed on this head.

### C7. The valuation price gate quarantines a proved symbol transition

- Severity: high (an eligible pick drops out of the lineage shortlist).
- Where: `src/db/queries/fundamentals.py:260`, `src/db/lineage.py:300`, `src/screen.py:130`.
- Evidence: In the in-memory renamed-series fixture, the OLD → SUCC transition is explicitly proved. With a qualifying insider purchase, the lineage rank for CIK 1111 on 2024-09-03 is `quarantine` with only `ticker_change`. The otherwise identical single-symbol control is `shortlist` with no issues. The valuation guard counts raw tickers even though the return check recognizes the proved series.
- Test: Add a qualifying purchase to the proved-rename fixture and check the default rank across the transition. The proved case should shortlist like the single-symbol control. An unproved transition must still be blocked and the cover lookup must keep the dated symbol.

### C8. Copy scope erases a predecessor close when there is no corresponding copied close

- Severity: high (missing historical input and a look-ahead dependency).
- Where: `src/db/lineage.py:239`, `src/db/lineage.py:244–257`.
- Evidence: In memory, both series use the proved SUCC symbol. The predecessor has a stored 2024-09-03 close of $12. The successor has only an October 31 close. That later row admits the edge to the copy scope, and the historical predecessor's scoped closes and rank are both empty on September 3. The scoped view drops every predecessor row after the copy boundary, so there is no matching copied close to replace the available one.
- Test: Add a predecessor-only date and a later successor close to a proved same-symbol fixture. The earlier screen must retain the available close. Also check that actual overlapping keys still resolve to a single price or action and that unproved series remain separate.

Re-check round 3 at `3d75abc6135a11caee92e66d39178711b642d451` (2026-12-19).

- **C7: agree.** The proved rename passes both the valuation and return checks. An unproved change still quarantines and a single ticker across the copy boundary does not register a change. The dated symbol remains available to the cover check.
- **C8: agree in part.** The original September 3 close is retained and duplicate price keys remain unique. The same proved series can still lose a stored corporate action where the close switches to the copy (C9).
- Twelve C6–C8 cases passed independently in the isolated exact-head export. Both required pytest checks passed on this head.

### C9. A predecessor-only split disappears at the first copied close

- Severity: high (the same proved holding reports a wrong return with no break flag).
- Where: `src/db/lineage.py:253–267`, `src/backtest.py:281–287`.
- Evidence: Start from `only_the_october_close`. The proved SUCC series has a predecessor-only September 3 close of $12 and a successor-only October 31 close of $8, with another $8 close November 1. The predecessor records a 2-for-1 split on October 31. The successor has no matching split. The October 31 copied close makes `arg_max(own, price_date)` false and the scoped predecessor split disappears. The September 30 entry's one-month leg yields -33.33% with `price_break_1m=false`. Adding that same split under the successor produces +33.33% and one scoped split. The predecessor's action and the two closes are on the same quote-proved ticker.
- Test: Keep the predecessor-only split on a copied-close boundary when it is proved to belong to the same share class, or leave the return unknown if the action cannot be reconciled. Check the overlapping split counts once and an unproved series cannot contribute its action.

Re-check round 4 at `09108c6f40864ea489e423a8eec2986b5424d8ef` (2026-12-19).

- **C8: agree.** The predecessor's unmatched close remains available. The copy still supplies the close on an overlapping date.
- **C9: agree.** The proved 2-for-1 split counts once at the first copied close and produces +33.33%. The dividend and held-action controls also pass. The new date-disagreement check introduces look-ahead in the screen (C10).
- All 10 C9 cases passed locally. Both required pytest checks passed on the reviewed commit. The C10 reproduction used an in-memory database.

### C10. A later split record changes the earlier screen

- Severity: high (look-ahead changes valuation and quarantine).
- Where: `src/db/lineage.py:288–303`, `src/db/queries/fundamentals.py:266–268,412–413`.
- Evidence: The date-disagreement check searches copied actions on both sides of the predecessor's ex-date. A later match moves the earlier action from `splits` to `price_actions_held` at its original date. In the proved SUCC boundary fixture, move the succession date to November 15. Give the predecessor October 29 and 30 closes of $12 and $6 and a 2-for-1 split on October 30. Its October 30 screen shows $12M market cap, a $6 52-week high and no issues. Add only a successor 2-for-1 split dated October 31, leaving all closes unchanged. The October 30 market cap falls to $6M, the 52-week high rises to $12, and `held_source_action` appears. The later action entered the earlier screen through the backdated hold and the removal of the October 30 split.
- Test: Query the October 30 metrics before and after inserting the October 31 action. Require market cap, 52-week high and issues to match. Once both dates are visible, a return spanning the conflict should still be unknown with a break, and the split should never adjust that leg twice.


Re-check round 5 at `1cf972b007a43ad9e2e0a585f47607530ba514f6` (2026-12-20).

- **C10: agree.** The earlier split remains applied as of its own date. The later conflicting record only becomes held on its own date. October 30 market cap, 52-week high and issues agree with and without the later record. The return spanning that conflict remains unknown with one applied split. A copied action that depends on the first successor close also waits until that close when earlier predecessor closes are present.
- All 15 C9/C10 tests passed independently at this exact head, including the stored-ticker hold control and the 40-case dated-row check. Four targeted next-close and pinned SQL tests passed after the merge with main. Both GitHub pytest jobs succeeded at the reviewed head.
- No new findings. The scope remains the opt-in lineage backtest and lineage replay. I did not change the method of record, run a live replay or open the production database.

## Outcome (user)

_Only for findings still disputed after two rounds._
