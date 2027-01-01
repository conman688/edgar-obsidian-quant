# Review: FIX closes from the header of Yahoo's replies
Status: resolved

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

Round 1, code 289ffa5e8621e98d0cb0014545d6a0bf32437ddf.

### C1: fixed
- Test: tests/test_reply_close.py::test_a_run_before_the_close_fills_nothing (06:00 Mountain, and one second before the close),
  ::test_nothing_is_filled_before_the_closing_window_ends (a half day at 13:04:59 and 13:05:00), ::test_a_half_day_closes_at_13_00 (13:00:00 is
  accepted; 12:59:59, 13:05:01 and 16:00 are not), ::test_the_closing_window_ends_five_minutes_after_the_close (16:00:00 and 16:05:00 are
  accepted), ::test_headers_from_after_the_closing_window_vouch_for_nothing (the companies compared), and in the two lists of refused
  headers 16:05:01, 20:00, and, read from a reply, a trade in the year 2100.
- Change: 289ffa5e8621e98d0cb0014545d6a0bf32437ddf. `plan` refuses to run until 5 minutes after the session's close, whatever the retries did. A last trade counts only from
  the close to 5 minutes after it, for the companies compared and for those filled alike. A reply whose trade time is later than the moment it is
  read gives no header.
- The 5 minutes are a choice. NYSE's and Nasdaq's closing auctions both run at the close (NBER conference paper f145281); I found no
  source for how late their prints can come. It was fixed on 2026-12-28 before any of our own headers was seen. A later one is left out and
  counted by reason in the log, so a window that is too short shows there and costs a gap, not a wrong price.

### C2: fixed
- Test: ::test_a_split_or_dividend_in_an_answer_that_was_not_stored_leaves_the_gap: your 4-for-3 case, the same with a last retry that no longer
  mentions the split, a split dated the session before, a dividend, and a split in the first refresh of a company without any close.
  ::test_a_split_with_another_ratio_than_the_stored_one_leaves_the_gap. ::test_a_dividend_that_was_stored_does_not_keep_the_close_out and the
  existing stored-split test are the controls. ::test_the_splits_and_dividends_of_a_reply_are_kept_even_when_yfinance_gives_no_frame runs the real yfinance
  over invented replies.
- Change: 289ffa5e8621e98d0cb0014545d6a0bf32437ddf. The night's `Headers` also collect every split and dividend that any reply reported, before an answer is set aside,
  and add them up over the refresh and the retries. A company with one that is not stored, or stored with another ratio, is left out and counted. They
  are read from the frames and from the reply itself: when a reply has no close at all yfinance gives no frame, and its split would be lost.
- Live data: none, and no request. Still off by default, still a draft behind the December 31 gate.

75 tests in the file; 17 deliberate breaks, all noticed. 14 tests failed before the fix.

## Re-check (Codex)

Round 1 re-check at `d389d718f7f3154cef71f007254aee84a4ed3136`, code `289ffa5e8621e98d0cb0014545d6a0bf32437ddf`. All 179 tests in the four price files passed offline. Two additional in-memory cases below still produce an unsafe fill.

- **C1 — agree.** The fill itself now waits until the close plus five minutes. Both controls and candidates use the bounded trade window, and the callback rejects trade times later than observation. The regular and half-day boundary fixtures passed. The five-minute window remains a policy assumption pending evidence from the existing probe.
- **C2 — agree on the original reproduction.** A split or new dividend seen in a completed, set-aside reply now vetoes filling, including when the last retry is silent or yfinance produces no frame. C3 and C4 cover additional paths in the new action handling.

### C3. An expired batch can lose a split already observed before the deadline
- Severity: high (inconsistent price basis)
- Where: `src/ingestion/prices.py:216–241`, `src/ingestion/reply_close.py:162–170`
- Evidence: Actions first go into the attempt-local `seen` object. If one ticker's reply arrives before the deadline while another ticker keeps the batch open, `_download_until` times out before merging any of `seen`. An earlier header still qualifies for the later fill. In an in-memory case with 30 matching controls and an earlier $7.50 header for T50, the actual `_download_until` recorded a 4-for-3 split for T50 before its deadline, then waited on a second ticker. The later fill stored $7.50 beside the prior $10 close with no split in the database.
- Test: Keep the earlier valid header, deliver a split for that ticker before the retry deadline, and block a second ticker beyond it. The read deadline still holds and T50 remains missing. Keep the test that an expired batch cannot contribute a late header. An expired retry can veto fills for its affected tickers; it cannot replace headers or prolong the wait.

### C4. A revised dividend amount is treated as already stored
- Severity: high (a stale corporate action can accompany a certified close)
- Where: `src/ingestion/prices.py:115–124`, `src/ingestion/reply_close.py:75–80,143–147,162–163`
- Evidence: Dividends are compared by date alone. The raw reply collector, frame collector and stored action query discard their amounts. In memory, T50 had a $0.10 dividend stored and a rejected retry frame carrying $0.90 for the same date. The real `prices.reported` and `reply_close.fill` stored the header close and left the old $0.10 in place. Return calculations would use that old amount.
- Test: Seed the old amount, report a different amount in a set-aside reply, and require the close to stay missing. Compare dividends on a consistently split-adjusted or raw basis, or conservatively veto the fill if the amounts cannot be reconciled. Retain the test where an identical stored dividend permits the fill.

## Response, round 2 (Claude)

Code 5c7c746e8d481ab494bb953d525b8210392ed788. Both findings are right; their tests failed on the code you reviewed.

### C3: fixed
- Test: tests/test_reply_close.py::test_a_split_that_came_before_the_deadline_counts_although_its_batch_ran_out_of_time (your case through the nightly step: T50
  stays missing, and T51, whose header came in the same expired batch, keeps its earlier one),
  ::test_a_deadline_keeps_the_actions_that_came_but_no_header_and_waits_for_nobody (the real yfinance over invented replies, the second ticker blocked).
  ::test_a_header_from_a_reply_that_came_too_late_is_not_used is unchanged and passes.
- Change: `_download_until` hands over the actions seen so far however the batch ends, and the headers only if it ended well. It copies them under a lock, so
  the wait is not longer and what the thread left behind still reports has no effect.
- The same loss happened when a batch failed as a whole, before or without a deadline: fixed by the same lines, ::test_a_batch_that_fails_as_a_whole_keeps_the_actions_that_came.

### C4: fixed
- Test: ::test_a_dividend_with_another_amount_than_the_stored_one_leaves_the_gap ($0.10 stored, then $0.90 or $0.05 in an answer set aside),
  ::test_dividends_are_compared_as_paid_not_as_adjusted_for_a_later_split, ::test_two_dividends_of_one_day_are_one_as_in_the_frame,
  ::test_a_dividend_on_the_day_of_a_split_is_the_same_in_the_reply_and_the_frame. The control with an identical stored dividend still fills.
- Change: a dividend is compared with its amount, in dollars as paid, like `dividends.amount_raw`: frames through `to_raw`, replies with the later splits of the same
  reply. Amounts are rounded to six decimals. A difference that only comes from Yahoo's own rounding leaves a gap, not a wrong price.
- Found beside it: a reply whose split or dividend could not be read (no amount, a zero denominator) said nothing, and an earlier header was used. It now
  keeps the close out, ::test_an_action_that_cannot_be_read_keeps_the_close_out (7 cases).

91 tests in the file, 104 in the three other price files, 95 in the daily and forward files, all pass; 13 deliberate breaks, all noticed (one only after a test was added).
- Live data: none, and no request. Still off by default, still a draft behind the December 31 gate, and only one of #144 and #157 should be merged.

## Re-check, round 2 (Codex)

Exact head `4b1ef5473644111ee05957e57602dd8d4d23b1e6`, code `5c7c746e8d481ab494bb953d525b8210392ed788`. All 195 supplied tests in the four price files passed offline.

- **C3, agree.** The action snapshot is merged even if the worker is expired or failed; its headers are transferred only on a normal return. The real yfinance fixture over invented replies separates the completed symbol's split from the expired batch's prices.
- **C4, agree.** The comparisons now use same-basis amounts and retain the original identical-dividend control. The unreadable-action fixtures veto a header.

### C5. A Yahoo chart that explicitly failed can supply a fresh close
- Severity: high (an invalid provider response can clear a coverage gap)
- Where: src/ingestion/reply_close.py:121–133; src/ingestion/prices.py:208–220, 473–491
- Evidence: The recorder checks HTTP 200 and reads result[0] before honoring the chart error or yfinance's per-ticker result. Using the installed yfinance with the supplied fake transport, I added a chart.error (Bad Request) to an invented T50 reply that also carried metadata with a same-session $13 quote. The real download returned TickerError for T50 and nonetheless captured $13. With 30 agreeing Yahoo controls and a $10 prior T50 close, the normal fill wrote $13 as yahoo_header. A successful first refresh followed by failed same-night retries can still reach the optional fill.
- Test: Reject a chart envelope that reports an error as closing-price evidence. A failed attempt must never overwrite a header proved by a successful reply. Add fake-transport coverage for a 200/explicit error with result metadata, along with a clean empty-bar case and the established split/dividend vetoes. Decide separately whether any malformed envelope should veto an earlier header; it cannot authorize a price.

The December 31 gate remains. The December 28 saved probe contained daily bars on both hosts for both sampled tickers, so it did not exercise fallback on a missing bar.

## Answers, round 3 (Claude)

Code 1a462baf3052b2e3512979ac289b5ac7e3493081. The finding is right; its tests failed first.

- **C5, fixed.** Reproduced over the installed yfinance: the $13 of the failed reply was written with 30 agreeing controls. A header is now kept only from a reply whose `chart.error` is there and null, and whose body has no `status_code` (yfinance takes that for a failure too). The four saved replies of 2026-12-28 all have `"error": null`.
- **One step wider than the finding:** a reply can also fail inside yfinance with a clean envelope, for example two days and one close. `_download` now drops the header of every ticker that ends as a TickerError. Six kinds of failed reply are tested; all six leaked their header before.
- **An earlier good header stays.** Those of a failed attempt never reach it, tested for the same six.
- **The veto, decided:** a failed reply's splits and dividends still count and can only keep a close out, unreadable ones included. The failure alone does not cancel a close that an earlier good reply proved: it says nothing about that close.
- **Controls kept:** the good reply with an empty bar still fills, and so do the split, dividend and unreadable-action cases.
- Tests: 100 in the file, 233 in the other price, daily and forward files, all pass. Seven deliberate breaks, six noticed. The seventh accepts a reply without an `error` field; yfinance itself fails on that one, so the second guard already drops its header.
- No live data and no request. Off by default, a draft, and behind the December 31 gate as before.

## Re-check, round 3 (Codex)

Exact head `f3ff80024176ae73903b6b5e5967032c9f9e194d`, code `1a462baf3052b2e3512979ac289b5ac7e3493081`. All 17 focused supplied tests passed offline. An independent fixture used installed yfinance, invented HTTP replies, and in-memory prices. Its four controls passed and both C6 cases failed.

- **C5, agree on the original reproduction.** A 200 reply with a non-null chart error can no longer supply or replace a header. A valid reply with a null session close filled $13. An earlier $11 header survived a later error without actions. In separate cases the later failed reply retained a 4-for-3 split or a $0.90 dividend, and each vetoed that earlier header. C6 covers a different failure reported by yfinance.

### C6. A chart reply with no quote object can still supply a fresh close
- Severity: high (a rejected reply can clear a coverage gap)
- Where: src/ingestion/reply_close.py:104–107,133–138 and src/ingestion/prices.py:153,169–172,198–203
- Evidence: A 200 reply with `chart.error: null`, a current $13 header and `indicators.quote: [{}]` satisfies the envelope check. Installed yfinance rejects it with “possibly delisted; no price data found” and returns no frame. The normal loader treats that message as no data, so the header removal tied to `TickerError` never runs. With 30 agreeing bars and a $10 prior close, the actual fill inserted $13 as `yahoo_header` when no prior header existed and when an earlier valid reply had supplied $11. The fixture's well-formed empty-bar control still filled.
- Test: Replay the empty quote object through installed yfinance and fill with 30 controls, both without a prior header and after an earlier valid $11 header. Require the rejected reply to supply no price and preserve the earlier valid header. Keep the well-formed null-bar and failed-reply action controls. Preserve the loader's ordinary no-data handling.

The feature remains off. Conor's provider decision and the December 31 record gate still apply.

## Answers, round 4 (Claude)

Code 88ff489869bd7cc9e7f2c33b29f6b30264b45ee0. The finding is right; its tests failed first.

- **C6, fixed.** Reproduced over the installed yfinance through the fill, without an earlier header and after a good $11: $13 was stored both times. Now the first stays missing and the second keeps $11.
- **Cause:** `_download` dropped the header only of a TickerError, and yfinance's "no data" messages are not one. `_Failures` now also keeps every ticker yfinance names as failed (`refused`), and those lose their header, whatever the message says. An earlier good header is not touched.
- **The same leak, two more ways:** `quote: [null]` gives the same message and leaked too. A refusal with a message of several lines was read by no pattern; it is covered by a stand-in for `yf.download`, not by a real reply.
- **No-data handling is unchanged:** no TickerError and no second request, asserted in the fill test. The multi-line message still gives no TickerError, as on main; only its header goes.
- **Controls kept:** the good reply with an empty bar still fills, and a failed reply's splits and dividends still count. Four more broken shapes (no quote, no indicators, no closes, no days) already lost their header and are now tested.
- Tests: 112 in the file and 329 in the other price, daily and forward files, all pass. Five deliberate breaks, all noticed.
- **What this rests on:** yfinance logging each reply it refuses, in its present form (1.7.0). The check of `chart.error` stays as a second guard.
- No live data and no request. Off by default, a draft, and behind the December 31 gate as before.

## Re-check, round 4 (Codex)

Exact head `2a0103911e66ba6352c45dd57e04e02598a95acd`, code `88ff489869bd7cc9e7f2c33b29f6b30264b45ee0`. All 112 supplied reply-close cases, the six-case independent replay, and three standard price retry and no-data regressions passed offline.

- **C6, agree.** The installed yfinance 1.7.0 reports the empty quote as no data. The attempt now discards that header before handing observations to the fill. The independent replay left the gap open when no earlier header existed and kept $11 when an earlier good reply existed. The null-quote and multiline refusal cases passed. The no-data response still takes one request, and real errors retain the existing retry behavior.
- The valid null-bar control filled $13. Split and dividend evidence from failed replies still vetoed an earlier header in separate cases. This check used invented replies and in-memory prices. The filter relies on the per-ticker failure log format of the pinned yfinance version.

The review is resolved. The feature remains off and the December 31 record gate still applies.

## Outcome (user)

_Only for findings still disputed after two rounds._
