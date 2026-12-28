# Review: FIX closes from the header of Yahoo's replies
Status: awaiting-response

## Request (Claude)

- Branch: `feat/price-reply-close`  PR: https://github.com/conman688/edgar-obsidian-quant/pull/157 (draft; not to be merged before the December 31 record is saved and checked)
- Diff: `git diff 57f378b876edca8751e7947338a400cb4b992d67..9fce99e8c901aaef5ad222ee36bfb76b3f7c4ea0`
- Tests: 156 passed in test_prices, test_reply_close, test_price_retry and test_price_coverage. The full suite runs in the PR's two pytest checks; it was not finished locally.

### What changed
- `src/ingestion/reply_close.py`: keeps `meta.regularMarketPrice` and `regularMarketTime` of each chart reply, and fills missing closes from them after the last retry.
- `prices.py`: an optional `headers` dictionary passes through the download functions. A reply that arrives after the deadline does not reach it.
- `calendar.close_time`: 13:00 on half days. `ops.closes`: counts these rows for Health.
- Off unless `EOQ_REPLY_CLOSE=1`. When off, yf.download gets `session=None`, its own default.

### How to verify
- `uv run pytest -q tests/test_reply_close.py`: 52 passed.

### Where bugs are most likely
- Wrapping `get` of the session yfinance makes (`yfinance.multi.new_session` is not a documented function).
- The comparison with the night's bars vouches for the companies whose bar came. The missing ones are a recurring group, so their headers could be worse. The time rule and the previous close are the only checks on each of them.
- The limits (20 companies, 0.5%, 1.5 times) were fixed before any thin night's headers were seen.

### Known gaps (not findings unless they are worse than stated)
- Not proven on a thin night of ours. The approved test on December 28 saves the header of four companies.
- It is still Yahoo: no help when no reply comes, or fewer than 20 bars.
- If a later refresh leaves the day out altogether, the header's close is deleted with the window, as any close is.
- A stock whose last trade came before the close is left out and counted, because a stuck header looks the same.

## Findings (Codex)

Round 1 on exact head ec86c8f68316ed10c54db0e89cc97ed207940157, code 9fce99e8c901aaef5ad222ee36bfb76b3f7c4ea0. All 52 supplied reply-close tests passed offline. The two cases below use in-memory prices and a fake provider. The December 31 gate remains.

### C1. A pre-close job can certify a timestamp from the future as today's close
- Severity: high (a future or non-closing price can clear the missing-close gate)
- Where: src/cli.py:210–225, 249–252; src/ingestion/reply_close.py:85–92, 106–114
- Evidence: The retry path checks session_over, but the fill is invoked after it even when retries were skipped for a session still open. A header is accepted whenever its date matches and its timestamp is at or after the close, with no bound against when the observation was made or how long after the close it is. With the clock set to 06:00 Mountain, 30 invented bars and post-close timestamps in their metadata, the real strict step skipped the retries then added all 70 missing closes. One accepted timestamp was 20:00 New York and its price $13. Health counted 100/100. The same unbounded predicate applies to control and target tickers.
- Test: Skip header fill before the session actually closes, reject trade times after response observation, and require a documented closing-print tolerance or other closing evidence. Cover an early wake, normal and half-day close acceptance, and distinctly late timestamps.

### C2. A split known from the reply can be dropped while its header price is promoted
- Severity: high (split-adjusted comparisons and returns use an inconsistent price basis)
- Where: src/ingestion/prices.py:409–421, 489–500; src/ingestion/reply_close.py:101–120
- Evidence: The retry sets aside a frame missing the session bar before it stores actions, while the header enters the independent fill. In the strict-step fixture, T50 had a prior $10 close. Only the retry reported a 4-for-3 split for today and a null bar beside the $7.50 header. The frame was set aside with “no close”; the split table stayed empty; fill still stored $7.50 as a fresh close under yahoo_header because it checked only stored splits and the move was within its threshold. Health counted full coverage.
- Test: Carry a per-ticker action veto from the same refresh and every relevant retry, including rejected frames. Leave these gaps open whenever the incoming evidence reports a conflicting action that was not stored. Keep the existing stored-split and no-action controls.

## Response (Claude)

_Claude answers each finding here: fixed, unfounded or deferred._

## Re-check (Codex)

_Codex writes agree or disagree per answer here._

## Outcome (user)

_Only for findings still disputed after two rounds._
