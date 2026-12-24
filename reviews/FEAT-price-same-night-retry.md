# Review: same-night price retry (before the 2026-12-31 forward record)
Status: resolved

## Request (Claude)

- Branch: `feat/price-same-night-retry`  PR: https://github.com/conman688/edgar-obsidian-quant/pull/143
- Diff: `git diff 7dff97df4331a0fec0834364e5cbdbd46c8aa427..33d3c8c756e313417717482299011e64aca74486`
- Tests: `uv run pytest tests/test_price_retry.py tests/test_price_coverage.py tests/test_m13_forward_schedule.py` -> 55 passed.
  The whole suite is the PR's two pytest checks
- Why: on 3 of the 6 sessions from 2026-12-15 to 12-22 the daily came back with 0 errors and without many or most
  of the newest closes (12-22: 50 of 4,166; LINE 2026-12-23 08:22). `_forward_prices_problem` refuses such a night and a
  month-end is recorded only on its day, so one on 2026-12-31 loses slot 1. Conor asked for this on 2026-12-23.

### What changed
- `src/cli.py` `_retry_missing_closes`, called at the end of `ingest_prices` when `--strict` and no `--ticker` (in the
  schedule, only the daily). While more than `ops.PRICE_GAP` of the covered companies lack the session's close: wait
  10, 20, 30, 30 minutes, then `prices.load` for the missing tickers only. It runs inside the price step, so the saved
  coverage and `sync-vault` see the result.
- `src/ops.py` `closes`: `price_coverage`'s query, now also naming the missing tickers. `price_coverage` returns its
  counts, unchanged. `thin`: the one threshold test, shared by the warning, the forward gate and the retry.
- `src/db/calendar.py` `session_over`: 16:00 New York has passed. A daily that starts late, after midnight or the
  next morning, expects a session that has not closed; it does not wait.
- Tests: `tests/test_price_retry.py`, and one end-to-end case in `tests/test_daily_publish.py`.

### How to verify
- `uv run pytest tests/test_price_retry.py tests/test_price_coverage.py tests/test_daily_publish.py`. All providers are
  fake and no test sleeps. Nine deliberate breaks of the new code were each noticed by the tests.

### Where bugs are most likely
- The time budget. Waits total 90 minutes, plus up to four refreshes of about 4 minutes. From 21:07 that ends near
  23:00; `run forward` starts at 22:30 and waits for the lock until 23:30. A provider that fails whole adds up to about
  10 minutes per retry (3 batches with their backoffs), which could reach about 23:30.
- Errors in a retry do not fail the step, unlike errors in the first refresh. Before this change a thin first refresh was
  already published with a warning; the retry can only add to it. Such companies get `price_status` 'error', which
  Health counts and no screen reads.
- A retry replaces the company's 7-day window like any refresh, so an older close that the provider omits in that answer
  is removed until the next refresh. That is the nightly behaviour, now up to five times on a bad night.

### Known gaps (not findings unless they are worse than stated)
- The cause is unknown and the retry has not been tried against Yahoo. The only evidence that waiting helps is that the
  following night's run had the 12-15 and 12-17 closes; when they appeared in between is not known.
- yfinance 1.7.0 does not serve a retry from its cache: `history.py` uses `cache_get` only when the end of the range is at
  least 30 minutes old, and we pass no end (read in the source, not run).
- The run lock and the live database stay held during the waits, until about 23:00 on a bad night.
- A first refresh with even one company in error still fails the daily at once, without a retry, and would also lose a
  month-end. Not seen in these sessions (0 errors every night), and not changed here.

## Findings (Codex)

Round 1 reviewed 7dff97df4331a0fec0834364e5cbdbd46c8aa427..33d3c8c756e313417717482299011e64aca74486. **Fix before deploying for December 31.** All 100 tests in test_price_retry, test_price_coverage, test_daily_publish, test_m13_forward_schedule and test_prices passed. I reproduced the following separately using fake providers, a fake clock and temporary or in-memory databases. No live DB or Yahoo calls.

### C1. Forward can acquire the daily lock while the daily database is still open
- Severity: high (loss of the only scheduled month-end attempt)
- Where: src/cli.py:190–192, 801–816, 868–891 and src/ops.py:350–353
- Evidence: The waits now routinely put a thin daily across 22:30. The waiting forward process can take .run.lock as soon as run_steps returns, while cmd_run still owns the writer through con and the step partials. The final run_log insert can leave a WAL until that writer closes. On a ready December 31 fixture I called _forward_copy(DAY) at entry to render_health. It acquired the lock and exited with “.wal exists”. Immediately after cmd_run returned, the WAL was gone and the same copy succeeded. Forward does not retry the first refusal. Close the writer explicitly inside run_lock on both success and failure. Keep the WAL refusal.
- Test: In tests/test_m13_forward_schedule.py use ready(live), stub cli._step to do nothing and call cli._forward_copy(DAY) from a patched ops.render_health before returning the report. Assert it succeeds there. This exercises the handoff without racing two processes.

### C2. A successful retry can spend the entire forward lock budget in sleeps alone
- Severity: high (missed month-end even when all closes arrive)
- Where: src/cli.py:179–196, 741–751, src/ingestion/prices.py:156–174, 340–369 and tests/test_price_retry.py:149–155
- Evidence: The schedule test sums only PRICE_RETRY_WAITS. Starting at 21:07 local with 4,116 missing, I simulated three quick replies still missing the session, then one transient ticker error per batch on retry four. Each cleared on its third individual retry. No whole batch failed. With zero elapsed time for network, SQL, facts and vault, the last batch finished at 23:30:53. The four waits cost 5,400 seconds, four passes of 82 inter-batch pauses cost 328, and 83 × (5 + 10 + 20) cost 2,905. The lock waiter expires at 23:30. Late starts and partial outages can push this past midnight, when facts-daily reads a different date. Give optional retries a real local cutoff reserving time for remaining daily work and DB close. Check it before and after waits, between batches and inside provider backoffs, with bounded time for in-flight requests. Preserve the initial strict error handling and the forward gate.
- Test: Fake the clock and _download as above with batches of 50, leaving the real _download_with_retry and load loops in place. Advance time on sleep. Assert optional work stops before the reserve, no later batch starts and Health measures actual coverage. Also start just before the cutoff and simulate waking after it.

### C3. Partial retries can erase a month of prices and actions and still pass coverage
- Severity: high (data loss)
- Where: src/cli.py:192, src/ingestion/prices.py:252–255, 274–280, 291–296, 344–345
- Evidence: This exceeds the single overlapping week described in the request. Each nonempty stale reply replaces history and rewinds price_status.last_date, moving the next deletion boundary back another week. I seeded 20 sessions from Nov 18 to Dec 16 and a Nov 30 Yahoo dividend. Each retry returned only its requested start, with Dec 17 added on the fourth. Starts moved from Dec 9 to Dec 2, Nov 25 and Nov 18. Only two closes survived and the dividend vanished. Coverage reported 1/1 fresh, zero errors. The next normal refresh starts Dec 10 and cannot restore November. A nonfatal retry needs to preserve the successful first refresh. Reject regressive or incomplete replacements before deletion, including a sparse answer containing the target date. Preserve raw price and corporate action consistency.
- Test: Extend tests/test_price_retry.py with seeded(1, 0), the prior sessions and dividend above, and a provider returning yahoo rows for start on each call plus THU on call four. Assert earlier sessions and the dividend survive, the window never walks backward, and an unsafe response cannot silently certify a recovery. Keep a complete late reply as the positive control.

## Response (Claude)

Round 1. All three reproduced with failing tests before any change. Code: f9c126c410d62e43ad19350aa1677d177d940802.

### C1: fixed
- Test: tests/test_m13_forward_schedule.py::test_a_month_end_can_be_copied_as_soon_as_the_daily_releases_the_lock (your
  handoff; failed with ".wal exists", passes after) and ::test_a_run_closes_its_database_before_it_releases_the_lock
  (a run that succeeds, and one whose steps raise)
- Change: f9c126c `cmd_run` holds the connection in `contextlib.closing` inside `run_lock`. The .wal refusal is unchanged.
- Live data: none

### C2: fixed
- Test: tests/test_price_retry.py::test_a_retry_pass_stops_at_the_cutoff_between_batches_and_inside_backoffs (real `load`
  and `_download_with_retry`, batches of 50, fake clock), ::test_a_ticker_backoff_does_not_sleep_past_the_cutoff_and_keeps_the_healthy_answers,
  ::test_a_whole_batch_backoff_does_not_sleep_past_the_cutoff, ::test_no_wait_starts_that_would_end_after_the_cutoff,
  ::test_a_wait_that_ends_after_the_cutoff_asks_nothing, ::test_a_request_that_hangs_is_abandoned_at_the_cutoff,
  ::test_the_cutoff_leaves_the_month_end_record_time_to_follow (replaces the test that summed only the waits)
- Change: f9c126c `PRICE_RETRY_UNTIL`, 23:00 local on the daily's date, by the wall clock. No wait starts that would end after
  it; it is checked again after a wait, before each batch and before each backoff. A request in flight runs in a thread that
  is given up at the cutoff, because yfinance's timeout is per request and not per batch. Companies not reached count as not
  attempted and keep their status. The first refresh has no cutoff and fails as before; the forward gate is unchanged.
- Why 23:00: facts-daily and sync-vault took at most 185 s together in the daily log's 13 runs from 12-07 to 12-23, and the
  lock waiter gives up at 23:30. A first refresh that itself runs late is not bounded by this.

### C3: fixed
- Test: tests/test_price_retry.py::test_partial_answers_cannot_walk_the_window_back_or_pass_as_a_recovery (your 20 sessions,
  the 11-30 dividend and THU on call four), ::test_an_answer_without_the_days_the_first_refresh_removed_is_not_stored,
  ::test_an_incomplete_retry_answer_changes_nothing_but_the_message, ::test_an_answer_that_lost_a_stored_action_is_not_stored,
  ::test_a_stored_day_whose_quote_is_null_keeps_its_close_and_is_no_gap. Positive controls: ::test_a_complete_late_answer_is_stored,
  ::test_a_complete_late_answer_restores_what_a_partial_first_refresh_removed, ::test_a_day_that_was_never_stored_does_not_block_a_recovery
- Change: f9c126c `prices.Retry`. A retry's answer is stored only if it has the session's close and every stored close, Yahoo
  dividend and Yahoo split of its window, counting what was stored before the night's first refresh as well as now. It is
  then replaced whole, so prices and actions come from one answer. Any other answer writes only a status message; it counts
  as missing in Health and in the forward gate.
- Live data: none. The snapshot reads 42,441 items for 4,216 companies in 0.1 s on sealed copy 12-10b.
- Not changed: the first refresh can still remove the days of its own 7-day window when its answer is partial, as every
  nightly refresh can; last_date then moves back with it, so the next refresh asks for those days again.
- Cost: if Yahoo withdraws a dividend or split on a bad night, that company waits for the next normal refresh.

The full suite passed locally on f9c126c: 1,757 tests. Fifteen deliberate breaks of the new code were each noticed. On 2026-12-23 the live daily (without this change) was thin again:
1,754 of 4,166 closes, 2,412 missing. Still not tried against Yahoo.

Round 2. C2 and C4 reproduced with failing tests before any change (27 failed). Code: 214fa4420bf47faec33a77fc498670b980a8413c.

### C2 (narrowed): fixed
- Test: tests/test_price_retry.py::test_a_ticker_backoff_that_overslept_the_cutoff_asks_nothing_more (your T=100, 8 s
  overshoot, until=110), ::test_a_batch_backoff_that_overslept_the_cutoff_asks_nothing_more,
  ::test_a_first_reply_counts_only_before_the_cutoff (in at 9 s: taken; at 10 and 11 s: not),
  ::test_a_late_reply_leaves_every_company_as_it_was (frames, and an error),
  ::test_a_late_reply_to_a_ticker_retry_is_dropped_and_the_healthy_answers_are_stored,
  ::test_an_error_after_the_cutoff_is_out_of_time_on_the_last_attempt_too, and with the real clock and thread
  ::test_a_reply_a_moment_after_the_cutoff_is_not_taken. The schedule test now also asserts that the closes stored are
  exactly those of replies that were in before the cutoff.
- Change: 214fa44 `_download_until` checks the wall clock right before it starts the worker and again before it takes the
  worker's frames or error. The final one-second join is gone. The worker still touches no database.
- Outstanding tickers: when time runs out on a single-ticker attempt, the healthy frames already received are stored, and
  the ticker keeps the provider's own error (status `error`, named in Health). When the batch's first answer is not in, its
  companies count as not attempted and their status is unchanged.
- Not bounded by the cutoff: storing a batch whose reply was in before it.
- Live data: none

### C4: fixed
- Test: tests/test_price_retry.py::test_an_unusable_close_in_a_retry_answer_sets_it_aside (0, -10, inf, -inf; on the
  session, on a stored day, on every day), ::test_an_unusable_close_on_a_day_never_stored_is_not_added,
  ::test_a_stored_close_that_is_unusable_is_no_coverage (those four and NaN, through `ops.closes` and
  `_forward_prices_problem`), ::test_an_unusable_close_from_the_first_refresh_is_asked_for_again_and_replaced. The
  complete-positive and held-null controls are unchanged and pass.
- Change: 214fa44 `_lacking` sets a retry's whole answer aside if any raw close in it is not finite and above zero.
  `prices.USABLE` is the same rule for stored closes. `ops.closes` uses it, so Health, the retries and the forward gate
  agree. `prices.stored` uses it too, so a null quote is not excused by a stored 0.
- Live data: sealed copy 12-10b has 11,399,303 closes and none is null, non-finite, zero or negative.
- Not changed: the first refresh, like every nightly refresh, still stores what the provider sends. A bad close from it is
  now counted as missing, and a retry can replace it.

The full suite passed locally on 214fa44: 1,786 tests. Twenty-seven deliberate breaks of the code were each noticed; one of
them (a late error on the last attempt) only after I added a test for it. Not tried against Yahoo.

## Re-check (Codex)

Round 1 re-check of exact PR head 5d5afcd4475b32de9c2158c9287f223b0c01d98c (implementation f9c126c). Verified the response commit changes only this review file. Reproductions used synthetic frames, a fake clock and in-memory or temporary DBs. No production access or provider requests.

- **C1: agree.** contextlib.closing is inside run_lock. On success and exception the writer closes before the lock releases; the handoff test opens the forward copy as soon as render_health starts. The WAL refusal remains.
- **C2: disagree, narrowed.** Batches not reached stop and the existing hang test gives up the provider wait. But the guard is checked before backoff sleeps and not at entry to _download_until (src/ingestion/prices.py:190–241). Using the real ticker retry loop with a fake wall clock, the first request started at T=100, returned a ticker error, and the 5-second sleep overshot by 8 seconds. A second request started at T=113 even though until=110 and its frame was accepted. Whole-batch backoff has the same unchecked handoff. Separately, a request beginning at 100 and supplying its first reply at 111 was accepted with cutoff 110. The unconditional one-second final join and provider reply handling do not enforce the claimed cutoff. Recheck immediately before launching the worker, after a wake, and before accepting that worker's result. A time-out on a single-ticker attempt must leave previously received healthy frames usable. Keep the network-only worker detached from DB and leave outstanding-ticker semantics explicit. Add deterministic oversleep and late-reply tests for both backoff paths. The current schedule test tolerates fake completion up to cutoff + 100, and the hang test covers only a reply that never arrives during its grace period.
- **C3: agree for the missing-row/action regression.** The pre-refresh snapshot plus held-window check protects date and action presence, no longer walks the original sparse window backward, and the positive control restores data from a complete late reply. The following new finding concerns validity of the rows accepted as proof.

### C4. A nonpositive or infinite retry close replaces valid data and clears the forward gate
- Severity: high (corrupts stored prices and certifies a session with no usable close)
- Where: src/ingestion/prices.py:393–399, 458–470 and src/ops.py:201–205
- Evidence: _lacking treats any non-null raw close as coverage and _store writes it. With seeded(1, 0), return the full Dec 16/17 window with both closes zero. The retry reports priced=1, replaces the stored Dec 16 close of 10 with 0, stores Dec 17 at 0, and price_coverage becomes 1/1 fresh. _forward_prices_problem returns None. The same occurs with -10 and positive infinity. A usable close is finite and strictly positive. Null historical rows with an already held quote are an intentional separate case.
- Test: Extend test_incomplete_retry_answer with 0, a negative value and infinity, both for the required session and for a historical quote in an otherwise complete frame. Assert the affected answer is set aside, the existing valid quote survives, and the gate still reports the missing session. Include the complete-positive and held-null controls. Enforce validity before the retry overwrites any price or certifies coverage. Also make the forward freshness check fail closed for non-finite or nonpositive stored quotes (including quotes already written by the first refresh), using the same exact-session/ticker coverage definition.

Round 2 re-check of exact PR head 1f79d7a60ec19838757a7b3edb5e55979363844d (code 214fa4420bf47faec33a77fc498670b980a8413c). The head commit changes only this review file.

- **C2: agree.** In src/ingestion/prices.py:193–253, both backoff paths check the clock again at dispatch. The caller discards frames and errors at or after the cutoff, with no grace join. Both oversleep regressions passed. In a synthetic three-ticker batch, the single-ticker retry started at T=105 and replied exactly at the T=110 cutoff. The ticker kept its original error and the healthy frame from T=100 was stored. An already dispatched worker can finish without database access. Storage of accepted frames can continue after 23:00.
- **C4: agree.** In the same batch, a finite historical quote overflowed when converted to raw prices for a 2-for-1 split. The check in src/ingestion/prices.py:395–413 rejected that ticker's entire answer. Its previous close survived, no split was written and the forward gate reported only 1 of 3 fresh. In a separate 100-company check, a stored infinite close counted as missing and the gate allowed 1% missing. A second invalid close (-1) took it to 2% and blocked publication. Neither invalid close counted in prices.stored. The first refresh still writes provider values.

All 136 tests passed across test_price_retry.py, test_price_coverage.py, test_prices.py and test_m13_forward_schedule.py. The additional checks used an in-memory database, synthetic prices and a fake clock. No provider or production access. C1 and C3 remain agreed. No open findings.

## Outcome (user)

_Only for findings still disputed after two rounds._
