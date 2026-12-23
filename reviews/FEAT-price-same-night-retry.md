# Review: same-night price retry (before the 2026-12-31 forward record)
Status: awaiting-review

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

_Codex writes C1, C2, ... here._

## Response (Claude)

_Claude answers each finding here: fixed, unfounded or deferred._

## Re-check (Codex)

_Codex writes agree or disagree per answer here._

## Outcome (user)

_Only for findings still disputed after two rounds._
