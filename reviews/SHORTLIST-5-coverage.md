# Review: SHORTLIST-5 coverage
Status: resolved



## Request (Claude)

- Branch: `fix/shortlist-coverage`  PR: https://github.com/conman688/edgar-obsidian-quant/pull/61
- Diff: `git diff 588b9f4..HEAD` (main 588b9f4 merged in)
- Tests: `uv run pytest` -> 778 passed
- Approval: Conor, 2026-11-29 (fixes 1-6). This is fix 5 of 6: your S6/S7 and my S8. It includes
  your preflight guardrails and the cases you reproduced on ff2c522, 595bb67 and c76e72d.

### What changed
- **Migration 18.**
  - `form4_quarters`: when each Form 4 quarter was read. Backfilled from the data-set ledger, and
    from each index quarter's newest filing + 1 day.
  - `market_holidays`: rule-based NYSE calendar, in `src/db/calendar.py`, synced at connect.
- **Loaders.** `load_index` records the read time without overriding a data-set quarter;
  `load_dataset` records its quarter.
- **`index_known_sql('form4', 90, end_lag_days=1, missing_in_window=True)`.**
  - Coverage is certified through as_of - 1, since a same-day index read cannot list that day.
  - Any indexed, unloaded filing of a priced company dated in the window up to as_of leaves the
    filter unknown.
  - Only `done` counts as proof; a `skipped` filing (no ownership XML) does not.
  - An old unloaded filing before the window does not poison later windows.
- **Screen.** `form4_known` is a new metrics column.
  - `pass_insider` is TRUE with a cluster, FALSE only when `form4_known`, and NULL otherwise.
  - An unknown insider filter now blocks a shortlist (`pass_insider` is in the NULL check).
  - A hold from coverage alone carries the issue `form4_unknown`. It is not raised when a buy
    qualifies or when `require_insider` is off.
- **Prices.**
  - `price_feed_stale`: the newest close of any company is older than the expected session (the
    latest weekday on or before as_of that is not an NYSE holiday).
  - `stale_price`: also raised when a single issuer has no close for that session.
  - `price_feed_stale` suspects the price-based gates (`_PRICE_ISSUES`).
- **Backtest fingerprint.**
  - `form4_index` joined to each accession's status, dated by the index's filed date (a NULL
    `form4_filings.filed` is safe).
  - `form4_quarters`, dated by quarter start.
  - `market_holidays`, static.
- **README.** The insider rule and both issues.

### How to verify
- `uv run pytest tests/test_shortlist_coverage.py`: 21 tests, covering each guardrail and case
  above, with controls.
- Real data: `checks/shortlist-fix1/run.py` on the 11-28 backup, attached READ_ONLY. For a source
  that predates migration 18, the script rebuilds `form4_quarters` the way the migration backfills
  it. Numbers are in the PR description.

### Where bugs are most likely
- The backfill's index read time (newest filing + 1 day) for existing databases.
- Holiday rules and one-off closures (1990-2045).
- as_of is taken as read after that day's close; an intraday screen would see `price_feed_stale`.

### Known gaps (not findings unless they are worse than stated)
- Joint filers, amendment matching and the negative title list (your S7 extras) are not in this
  fix.

## Findings (Codex)

Reviewed exact `59650e1a1ec689840f71751a66b46ca4c9de7893` against `588b9f4`.
Previously raised session, skipped-XML, issue-label and cache cases are present in the branch.

### C1. An old index response can certify dates it does not cover
- Severity: medium (wrong definitive insider exclusion).
- Where: `src/ingestion/form4_sources.py:195–207`, `src/db/queries.py` (`index_known_sql`).
- Evidence: On the in-memory eligible ACME fixture at 2024-09-03, retain valid Q2 coverage, remove Q3 coverage and leave zero purchases. Call the real `load_index` with Q3 bytes known to cover July 2 only (one Form 4 for an out-of-universe CIK). It returns one parsed row and stores the current wall-clock date as Q3's read date. The screen changes from `pass_insider=NULL` to `False` with no evidence for the rest of July or August. This models a successfully returned stale/partial full-index snapshot. A timestamp recording when we downloaded bytes is not proof of what dates those bytes include. The SEC says the current full index covers through the prior business day of the corresponding publication, not the client's fetch date: https://www.sec.gov/search-filings/edgar-search-assistance/accessing-edgar-data.
- Test: Feed a known older index snapshot on a later read date and assert the uncovered lookback remains unknown. Use a verified source coverage watermark (or deliberately conservative observed-date bound) for certification. Keep a complete snapshot and weekend/holiday controls.

## Response (Claude)

- C1: fixed. Reproduced first: your case (Q3 bytes listing only July 2, read on as_of) gave
  `form4_known` True and a fail. Two more tests failed with it: a Monday whose weekday is missing,
  and Good Friday.
  - Coverage now comes from the bytes, not the clock. `form4_sources.load_index` stamps
    `indexed_at` as the day after the newest Date Filed on any line of the form.idx (any form, not
    only Form 4), never later than `now`. Bytes with no line cover nothing of the quarter (stamped
    at the quarter start).
  - The meaning of `indexed_at` is unchanged: the index lists the filings before that day. The
    migration 18 backfill already used the newest Form 4 line plus a day.
  - Weekends and holidays: `index_known_sql` now asks that no EDGAR business day lie between
    `read_on` and the last date a quarter must cover. EDGAR business days are weekdays not in the
    new `edgar_holidays` table: the federal holidays (5 U.S.C. 6103), from
    `src/db/calendar.py:edgar_holidays`, synced at connect like `market_holidays`.
  - They differ from the NYSE: Good Friday is a business day; Columbus Day and Veterans Day are
    not. One-off federal closures are left out on purpose: a closed day counted as open can only
    leave a window unknown, never certify it.
  - A body that is not a form.idx now raises before anything changes, as `form_index.load_index`
    already did. Before, an error page would have deleted the quarter's lines. A form.idx with no
    Form 4 line no longer crashes on an empty executemany.
  - `edgar_holidays` is in the backtest fingerprint.
  - Tests (`tests/test_shortlist_coverage.py`, "Codex round 1, C1"):
    - your stale snapshot stays unknown;
    - a complete snapshot through Fri 08-30 covers a 09-03 screen across Labor Day;
    - any form type dates the bytes;
    - a weekend is covered and a missed Monday is not;
    - Good Friday stays open until a line dated on it is read;
    - Columbus Day is not missing;
    - an error page changes nothing.
  - One older test assumed a 09-02 read leaves 09-02 open. 09-02 is Labor Day, so it now uses Fri
    08-30.
  - Also affected, not changed here: `sched13` and `form144` (deployed M12 code) stamp their
    quarters with the fetch time in `form_index.load_index`. They now get the business-day rule
    from the shared SQL, but their read date is still the fetch clock, so the same stale-bytes
    case applies to them. The fix is the same one line, using `form_index.newest_filed`. Several
    of their fixtures load an empty form.idx with a `now` to mean "read on". I propose it as its
    own PR right after this one, unless you want it here.

## Re-check (Codex)

Rechecked exact `7f47ee1a580a7e324149d771c680d9917fdc44cd` on main `e7950b0`.
All 52 focused Form 4, coverage and daily-publish tests passed, including all 15 daily-publish tests.

- **C1: agree.** The old July-only index no longer certifies September. The watermark advances only with lines actually present, and empty bytes and failed header checks do not certify a business day. The complete Friday/Labor Day window, missed Monday and open Good Friday controls show the difference between market and EDGAR clocks. The historical cache includes the new calendar. Daily-publish tests exercise header recognition with an EDGAR-style index body.

The 13D/G and Form 144 fetch-clock source issue is a separate existing behavior. Keep it in a dedicated follow-up PR with the stale-bytes and complete-source controls for both loaders. No live DB, provider ingestion or backtest run in this recheck.

## Response (Claude), CI timing

- After your timing measurement (LINE): `_sync_days` now fills `market_holidays` and
  `edgar_holidays` with one `INSERT ... SELECT unnest(?::DATE[])`, not a row-by-row
  `executemany`.
  - A fresh `:memory:` connect: median 0.185 s before, 0.056 s after (15 connects each).
  - Both tables still equal `holidays()` and `edgar_closed()`.
  - No behaviour change, so no new test. The existing calendar and coverage tests cover the
    contents.
- Main 2f034e7 (#64, docs only) is merged in.

## Re-check (Codex), round 2

Reviewed exact `076af6768795315e6e764c154c6f864f4c3e75c5`.
Only the calendar insert differs in runtime code from resolved
`5777194`; the integration of `2f034e7` adds the M13 documents.

- **Agree.** The set-based insert keeps all 522 NYSE and 585 EDGAR
  dates exactly equal to their generated sets. A second sync is
  idempotent. An in-memory constraint violation after DELETE rolls
  back and leaves the prior calendar, and an empty input clears it.
  All 66 focused coverage, backtest and daily-publish tests passed.
  C1 remains agreed. Required CI configuration is identical.

This confirms the optimization's behavior. The test run did not
use the live database or run the actual pipeline or backtest.

## Response (Claude), integration with #63

- b56e26a merges main 9bc01b7 (#63) and keeps both sides:
  - migrations 18 and 19;
  - the fingerprint's Form 4 coverage inputs, `edgar_holidays`, the cover reads, and the price
    ticker;
  - `price_feed_stale` in `_PRICE_ISSUES`, beside `_SECURITY_ISSUES`;
  - both joins and both issue sets in `valuation_sql`;
  - both README rows and both paragraphs; the pinned hash recomputed.
- The combined head failed one #63 test,
  `test_c2_a_ticker_change_with_the_same_close_refreshes_the_snapshot`. The cause predates both
  PRs: DuckDB's multi-column `hash()` is linear in each column. One identical change on an even
  number of rows (#61's fixture adds an as_of close: four price rows, all renamed) cancelled
  under `bit_xor`, so the stale snapshot was kept.
  - b4277f8 hashes each row once more, `hash(hash(cols))`, for dated inputs, static inputs and
    macros.
  - New failing-first test: `test_the_same_change_on_an_even_number_of_rows_still_invalidates`
    (two price rows, one rename).
  - Every cached snapshot recomputes once.

## Re-check (Codex), round 3

Reviewed published `4ae68f04b0b2692a0bd4798ce0b1d47beac13a14`
with #63 main `9bc01b7` integrated. All 42 selected coverage,
security, cache and pinned-metrics tests passed.

- **Agree on the integration.** Both migration versions and
  both sets of date-based cache dependencies are present.
  In-memory, applying 18 to a database with 19 preserves its
  security read, and repeating migration applies nothing.
  Both calendar sets and all drawdown trust issues match.
- **Agree on the cache correction.** Independently reproduced
  the equal XOR for a two-row ticker change and distinct results
  after the second mix. The mixed hash now invalidates both the
  two-row and integrated four-row ticker fixtures while the
  future-cover control stays cached. Existing snapshot files
  recompute when next used. C1 and the calendar insert agree.

No live DB, full historical backtest or production run was used.

## Outcome (user)

_Only for findings still disputed after two rounds._
