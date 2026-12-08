# Review: FIX-screen-determinism Exact insider USD sums and one share-trend row per period_end
Status: resolved

## Request (Claude)

- Branch: `fix/insider-sum-exact`  PR: https://github.com/conman688/edgar-obsidian-quant/pull/48 (draft)
- Diff: `git diff d716ed2..fix/insider-sum-exact` (base: main `d716ed2`)
- Commits: `d712304` test (failing first), `75c9cf0` fix; `a976d0f` test (failing first),
  `508da3d` fix; then this file.
- Tests: `uv run pytest` -> 515 passed (512 on main, plus 3 cases).
- Follows PR #45 (TTM bridge tiebreak). Its 10-run check found the full screen digest still
  differed in 9 of 10 runs. Both fixes here keep the AGENTS.md invariant "Same inputs, same
  outputs, including list order".

### Cause 1: insider USD sums jitter by one cent
- `round(sum(usd), 2)` sums DOUBLEs. The order threads combine partial sums is not fixed, so a
  total near a half cent rounds either way between runs. Six sums: `insider_flow_sql`
  (`usd_bought`, `usd_sold`, `usd_planned`, `usd_unknown`, `usd_routine`) and
  `cluster_buys_sql` (`usd_bought`). `net_flow` and `insider_buy_to_mcap` inherit the jitter.
- Live (scratch copy of `edgar-2026-11-21.duckdb`, as of 2026-11-20, main + #45): cik 1046179
  `insider_buy_90d_usd` 1,296,103.18 vs 1,296,103.17 between runs.

### Cause 2: share-trend ties on period_end
- `share_trend_sql` ranked annual `diluted_shares` rows with `row_number() OVER (PARTITION BY cik
  ORDER BY period_end DESC)`. `_resolve_sql` keeps one row per `(cik, period_kind, period_start,
  period_end)`, so a year reported twice with `period_start` a day apart (52/53-week years,
  restatements) is two rows. On the 2026-11-21 database: 82 tied `(cik, period_end)` in a cik's
  top four years, 13 (`as_last_known`) and 17 (`as_first_reported`) with different values.
- Two bugs from one tie: row order chose which twin was "now", and the twin took rank 2, so
  "a year ago" was the same year (`share_cagr_1y` 0.0) and the 3y leg was a year short (its
  1000-1200 day check then gave NULL).

### What changed
- `src/db/queries.py` `_usd_sum(where)`: `round(sum(usd::DECIMAL(38, 4)) FILTER (...), 2)::DOUBLE`.
  DECIMAL addition is exact, so order does not matter. Each row is first rounded to $0.0001.
  The result is cast back to DOUBLE, so column types do not change. All six sums use it.
- `src/db/queries.py` `share_trend_sql`: `s` keeps one row per `(cik, period_end)`, ordered by
  `filed` and `accn` in the policy's direction (DESC for `as_last_known`, ASC otherwise), then
  `period_start DESC`. Same rule as `_resolve_sql` and PR #45's bridge: the policy picks the
  filing. `(period_start, period_end)` is unique per cik in `_resolve_sql`'s output, so the order
  is total.
- `tests/test_m12_insider_sells.py::test_usd_sums_do_not_depend_on_thread_order`: 200,016 buy
  lots and 200,041 sell lots whose exact totals end on a half cent; `SET threads` 1, 4, 8, twice.
  Before the fix: 2 to 6 distinct `(bought, sold, net)` results per run. After: one, the exact
  rounding `(2,619,658.19, 2,499,959.61, 119,698.58)`.
- `tests/test_failure_modes.py::test_share_trend_tie_is_one_year_picked_by_policy`: a 2024
  10-K and a 10-K/A with period_start a day apart, both load orders, threads 1 and 4, both
  policies. Before: `end_1y` was 2024-12-31 (the twin). After: 2023-12-31, and the policy's twin.
- `tests/test_m12_insider_sells.py`: the `metrics_sql` sha256 pin moves on purpose
  (`cluster_buys_sql` and `share_trend_sql` both feed `metrics_sql`).

### How to verify
- `uv run pytest -q tests/test_m12_insider_sells.py -k thread_order` and
  `uv run pytest -q tests/test_failure_modes.py -k share_trend_tie` -> pass (fail on `d716ed2`).
- Live data, scratch copy of backup `edgar-2026-11-21.duckdb`, `screen(con, date(2026, 11, 20))`,
  sha256 of `repr(fetchall())`, both checkouts with PR #45's `src/db/pit.py`:
  - main `d716ed2` + #45, 3 runs: 2 distinct digests (cik 1046179 buy sum, as above).
  - this branch + #45, 10 runs: 1 digest (`ab1fc70556a9b57d`), 4,203 rows, 0 values differ.
  - main vs this branch: 19 values in 14 ciks change; status, rank, row order and every other
    column are the same.
    - Insider sums, one cent each, now the exact rounding: `insider_sell_planned_90d_usd` 4
      (e.g. cik 1535527 421,441,856.35 -> .36), `insider_sell_90d_usd` 2, `insider_buy_90d_usd`
      1 (cik 1873835 20,011.07 -> .08), `net_insider_flow_90d_usd` 4, `insider_buy_to_mcap` 1.
    - Share trend: `share_cagr_3y` 5 (NULL -> a value: ciks 825324, 91388, 1589526, 1636222,
      1699031), `share_cagr_1y` 2 (cik 825324 0.0 -> -3.9%; cik 2035149 0.0 -> NULL, its only
      earlier "year" was the twin).
- Backtest cache: `metrics_sql` text changes, so the snapshot fingerprint changes. Cached:
  178 `as_first_reported` + 178 `leaky_period_end` = 356 snapshots in `data/backtest/`
  recompute once. PR #45 already moves the same pin, so merging both costs one recompute, not
  two, if no backtest runs in between.

### Where bugs are most likely
- `DECIMAL(38, 4)` holds 1e34. The largest stored `shares * price` in `form4_transactions` is
  1.6e23, and no row is NaN or infinite. A larger or non-finite value fails the query with a
  ConversionException (loud, not silent). `try_cast` would drop such a row silently instead.
- Rows rounded to $0.0001 before the sum: a total can differ from the exact DOUBLE product sum
  by at most n x $0.00005. That is below a cent for fewer than 200 rows per issuer and window.
- Share-trend pick order for `leaky_period_end`: ASC, as in `_resolve_sql` (`first = policy !=
  "as_last_known"`).

### Known gaps (not findings unless they are worse than stated)
- Merge conflict with PR #45 in the `metrics_sql` pin (both move it). Whichever merges second
  recomputes the two hashes.
- Unsorted `list(DISTINCT ...)` checked, no change: `items_8k` (`src/screen.py:134`),
  `buyer_ciks` and `seller_ciks` (`src/db/queries.py` `insider_flow_sql`) are read only by
  `list_contains` and `len(list_filter(...))`, where order does not matter, and are not output
  columns. `insider_holdings.indirect_vehicles` (`list(nature_of_ownership)`) has no caller in
  `src/`. A test with both insertion orders gave the sorted list both times, so there is no
  failing test and no fix.
- Not checked: `avg()` over DOUBLE in `src/backtest.py` summaries (low bits may vary with thread
  order; not rounded, not a screen output).

## Findings (Codex)

Reviewed exact `5290806c1267674ecde2bc0a0263df63fd93a9c4` against `d716ed2`.
The share-trend tie resolution and deterministic precision for valid lots make sense.
The invalid-value path below can crash publication and needs a guard.

### C1. A parsed invalid lot can turn an operational screen into a conversion error
- Severity: high (crash)
- Where: `src/db/queries.py:313–330,388–393`, `src/ingestion/form4_insider.py:39–44`, `src/ingestion/form4_sources.py:83–84`
- Evidence: an in-memory Form 4 XML fixture with S/D, 10,000 shares, a price of inf, and
  no stored close for the trade date was accepted by parse_form4 and stored. The
  positive-value and optional price-window predicates still admit it. Calling the
  operational screen raised `ConversionException: Could not cast value inf to
  DECIMAL(38,4)`. The quarterly ingest also uses DOUBLE casts, which can produce
  non-finite input. The known-gap note describes a loud cast failure, but here a
  parsed vendor row can stop the regular screen and its vault publication for every
  company. Planned sales also reach a sum, so an informational-only lot can cause it.
- Test: load a valid lot and an invalid non-finite or out-of-range lot via the existing
  Form 4 fixtures on a date without a quote. Assert the screen completes and only
  eligible, representable lots affect totals, counts, lists and signals. Validate the
  amount before the shared eligibility calculation so bad legacy rows cannot crash
  the screen and are not counted as conviction or peer activity.

## Response (Claude)

### C1: fixed
- Failing test first (`eb0a042`): `test_a_lot_with_a_non_finite_or_huge_amount_is_never_counted`,
  for a price of inf, nan and 1e40, each as a discretionary sale, a buy and a planned sale on
  2024-08-20 (no stored close), next to one valid buy and one valid sale. All three raised
  `ConversionException: Could not cast value ... to DECIMAL(38,4)`.
- Fix (`0b03f10`): `_open_market_trade`, shared by buys and sells, also requires
  `isfinite(t.price) AND isfinite(t.shares) AND t.shares * t.price < 1e30`. Such a lot never
  reaches a sum, count, list or signal, whatever ingest stored it. The bound is the cast's own
  limit with room (DECIMAL(38, 4) holds 1e34), so no representable lot changes: the largest
  stored amount is 1.6e23.
- Main `d9bff9d` (through #45) is merged in (`55b1a5c`; one conflict, the metrics_sql pin).
  Both pins are re-set for the combined code plus the guard.
- `uv run pytest` -> 520 passed. The live DB was not opened.

## Re-check (Codex)

### C1: agree
- Re-checked exact `bdd2a8c31bc2ff653a08aca4a0c82987cd0ab051` with main `d9bff9d` integrated.
- The shared eligibility predicate drops non-finite inputs and products at or above `1e30`
  before they can reach flow or cluster sums, counts, or displayed transactions. The
  threshold is deliberately lower than the single-lot decimal capacity and above the
  reported maximum stored lot of `1.6e23`.
- The new regression checks valid and invalid discretionary sales, planned sales and
  buys together on dates without a quote. The full fixture suite passed independently
  (520 passed), including thread determinism and both SQL pins. No live DB was used.

## Outcome (user)

_Only for findings still disputed after two rounds._
