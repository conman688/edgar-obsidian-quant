# Review: backup closes for a thin night (before the 2026-12-31 forward record)
Status: resolved

## Request (Claude)

- Branch: `feat/price-backup-close`  PR: https://github.com/conman688/edgar-obsidian-quant/pull/144
- Diff: `git diff 00299d0bc50229076ee6274997bf9719ba4be87f..a41abee843fb1632b18f46b6407639f4bc292b2a`
- Tests: `uv run pytest tests/test_backup_close.py tests/test_price_retry.py tests/test_price_coverage.py tests/test_prices.py tests/test_m9_ops.py`
  -> 187 passed. The whole suite is the PR's checks
- Why: Yahoo left closes out on 4 of the 7 sessions from 2026-12-15 to 12-23. #143 asks again until 23:00; if that
  does not help on 2026-12-31, the first forward month-end is lost. Conor asked for a fill-only backup on 2026-12-24.
- **Not to be merged on a resolved review alone.** It has never been run against Massive: that needs a free account and
  key from Conor. The merge also needs the comparison below to pass, by 2026-12-30. Otherwise it stays out.

### What changed
- `src/ingestion/backup_close.py` (new): `fetch` (one request, one session, all stocks), `plan` (the agreement checks and
  the closes to add), `fill` (stores them, all or nothing).
- `src/cli.py` `_fill_missing_closes`, called after the retries and only on the strict whole refresh. Off without
  `MASSIVE_API_KEY`, for a session that is not today's or not over, and when 1% or fewer are missing.
- `src/ops.py` `closes`: a `backup` count when there are such closes, shown in Health. Other results are unchanged.
- `src/ingestion/prices.py` `stored`: a backup close does not count as something Yahoo's retry answer must contain.
  Without this, a filled night followed by another thin one would make the retries refuse good answers.
- The 1% limit, the forward rules and the schedule are unchanged.
- The roadmap text for this work moved to https://github.com/conman688/edgar-obsidian-quant/pull/145 on 2026-12-24, so that the two do not conflict. The diff
  above still shows it; the branch no longer changes `ROADMAP.md`. No code changed after a41abee.

### How to verify
- The tests use fakes and a local HTTP server. 21 deliberate breaks of the code: 20 are noticed. The other, committing
  instead of rolling back after a failed insert, stores nothing because DuckDB aborts the transaction.
- Rehearsal with Yahoo's stored closes in Massive's place (sealed copy 12-10b, no request): five sessions with every
  close hidden, 14 to 30 of about 4,170 left empty by the guards. Over 70 sessions from September, all companies left
  empty for any reason: median 26, most 36; the forward gate allows 41.

### Where bugs are most likely
- The two agreement checks and what they let through. The previous session is asked for split-adjusted, so that a split
  taking effect tonight shows up as a disagreement. That Massive has applied it by 23:00 is an assumption.
- `prices` has no primary key. Only the `taken` set in `plan` prevents a second row for a company and day.
- Time: two requests, each given up at 23:10 plus at most 30 s without a byte. `run forward` gives up at 23:30.
- `price_status` is deliberately not touched, so the next refresh asks Yahoo from its own last day.

### Known gaps (not findings unless they are worse than stated)
- Massive's reply format is taken from its documentation, not seen. `status` other than "OK", or a `resultsCount` that is
  not the number of rows, refuses the night.
- When Yahoo sends no close at all, or fewer than 20, the night is not filled (changed in round 1, C3).
- If Yahoo's next refresh still lacks the day, the backup's row goes with the window, as any row it omits does.
- A second daily the same night after 23:10 can remove the filled rows and cannot fill them again.
- Preferred shares, units and warrants are not matched and stay empty.

## Request 2 (Claude, 2026-12-28): EODHD's free plan in place of Massive

Rounds 1 to 3 above are about Massive's provider, which this removes. Conor left Massive out on 2026-12-27 and chose EODHD's free plan
on 2026-12-28. New findings continue at C4.

- Branch: `feat/price-backup-close`  PR: https://github.com/conman688/edgar-obsidian-quant/pull/144 (draft)
- Diff: `git diff 03618bb259071251754218e977cb389238d5dd0f..a9d756da67ed000f1d1008f6a5448788f4be371b`; only what is new since round 3: `git diff 66653f7..a9d756da67ed000f1d1008f6a5448788f4be371b`
- Tests: 99 passed in `test_backup_close`; 104 in `test_price_retry`, `test_price_coverage` and `test_prices`. The full suite is the PR's two pytest checks;
  it was not finished locally.
- **Not to be merged on a resolved review alone**: ROADMAP item 19 also needs a clean comparison (run 2026-12-28 after this request was
  written: 100 of 100 closes agree, 20 companies, five sessions, 20 calls; counts and limits are in item 19) and Conor's yes.

### What changed
- `src/ingestion/backup_close.py`: one GET per company, `/api/eod/SYMBOL.US` for the previous session and this one. Same interface to
  `cli.py` (`enabled`, `fill`, `BackupError`). Massive's code, key and symbol rules are gone; an old `MASSIVE_API_KEY` turns nothing on.
- 20 calls a day, one taken from `data/eodhd-calls.txt` under a file lock before each request, whatever comes of it. **The day is GMT**,
  because EODHD resets at midnight GMT; a local day would allow 40 calls in one of its days. A count that cannot be read stops everything.
- **The nightly check is weaker than the one you agreed to, because it has to be.** 3,000 compared companies became `CONTROLS` = 5, drawn by the
  session's date from those Yahoo sent. All five must agree on both sessions; one that differs, is unknown or has no bar stops the night.
  Five calls or fewer left: nothing is asked.
- `close` is stored, never `adjusted_close`. Their ratio on the two days shows a split or dividend that takes effect tonight, and the company
  is then left out. This replaces asking Massive for the previous session split-adjusted.
- A bar with volume 0 is left out as "no trade that day": carrying a close forward is still Conor's decision.
- A 404 or an unusable answer leaves that company out and is logged by ticker. Any other error ends the asking and keeps what was proved.

### How to verify
- `uv run pytest tests/test_backup_close.py`: 99 passed, with fakes and loopback only. 36 deliberate breaks are all
  noticed; one was not at first, and its test now looks at the log too.
- The raw close: `::test_eodhds_close_is_the_raw_close_this_project_stores_also_across_a_split` compares EODHD's demo reply for Apple around its
  2020 split with what `prices.to_raw` makes of Yahoo's adjusted column.
- One real request was sent, with EODHD's public `demo` key (AAPL.US, 2020-08-27 to 09-01). With Conor's key, only the comparison's 20
  (2026-12-28).

### Where bugs are most likely
- The count: every path to a request, two jobs at once, the change of day.
- The key is in the address, the only way EODHD takes it. `requests` repeats the address in its errors, so only their type is passed on.
- The tolerance of the split and dividend check: 1e-4 for each rounded price.
- `random.Random(date)` draws the five; a company that always differs stops only the nights it is drawn.

### Known gaps (not findings unless they are worse than stated)
- **It cannot repair a really thin night.** At most 15 closes a night against 2,412 missing on 12-23 and 4,116 on 12-22; 41 are allowed. It saves
  a night with 42 to 56 missing, if all 15 fit. The companies are asked in the order of `ops.closes`, by ticker.
- That EODHD has applied a split by 23:00 is an assumption. A late one under 1.5 times would be stored without the split, until Yahoo's next refresh.
- That its closes are there in the evening is its own statement (within 15 minutes for NYSE and Nasdaq), not measured.
- Its terms call prices of stocks among others "indicative" and from market makers.

## Findings (Codex)

Round 1 on exact head e970ad8335c962983827f975bc29b81224b6670e. The delta from a41abee changes only roadmap and review text. All 40 focused backup tests passed (17.05 seconds, fake providers and loopback only). Extra fixtures below used temporary/in-memory data and a synthetic key. No Massive calls or live data. The authorized provider/account, terms and five-session comparison remain separate gates.

### C1. A different issuer's quote can authenticate and fill the target
- Severity: high (wrong security price in the forward record)
- Where: src/ingestion/backup_close.py:123–138
- Evidence: The SQL selects ticker and date without CIK, then validates and looks up the prior close by ticker only. In seeded(3, 0), change the prior-session T1 price row from CIK 1 to CIK 99, leaving the current T1 target at CIK 1. With matching synthetic provider prices, plan still calls this 3 comparisons and emits (1, 'T1', THU, 11.0). CIK 1 has no evidence under its own priced class. A dictionary also silently lets whichever same-symbol quote is iterated last win.
- Test: Use this fixture with MIN_COMPARED=1; assert T1 is left out and the comparison count excludes its wrong-issuer price. Join stored evidence on the exact target CIK and primary ticker for both dates. Fail closed on conflicting duplicates and when multiple distinct targets map to the same backup symbol. Keep a positive exact-pair and share-class mapping control.

### C2. The backup can hold the scheduled lock past its wall-clock cutoff
- Severity: high (the only scheduled month-end attempt can be lost)
- Where: src/ingestion/backup_close.py:59–79 and src/cli.py:210–225
- Evidence: The deadline is only checked before the GET and after iter_content yields a 64 KiB block. Requests' per-read timeout does not bound the total header or body duration. On localhost a 12-byte server body dripping one byte every 50 ms made fetch hold for 0.646 s with a 0.1 s cutoff. The request completed only after its last byte even though the caller had passed its deadline. A continuing trickle can exceed the 23:30 forward lock wait. No external provider was contacted.
- Test: Repeat with a loopback drip or a fake stalled header/body. Assert the price step returns promptly at the deadline, without a second request after cutoff, accepting a late reply or touching the DB for a refused fill. Reuse the deadline pattern in #143 or equivalent, with any lingering transport worker holding no connection or write state.

### C3. A disjoint current-session reply passes as price agreement
- Severity: medium (an unvalidated mixed-provider session can clear a readiness check)
- Where: src/ingestion/backup_close.py:103–113, 125–138
- Evidence: An actual usable Yahoo current-session close is available for T1, but Massive's current reply includes only T2 and T3. With seeded(3,0), a T1 Thursday close and matching three prior-session marks, plan announces 0 of 0 differing today and fills T2/T3. The stated gap covers a night with no Yahoo close, but this night has evidence that the current provider response cannot be checked against. The per-company prior-day anchors do not test today's units or quote convention.
- Test: Add the disjoint current-session fixture and a genuinely zero-Yahoo small sample. Report intersecting count against available sample. If an overlap is required or insufficient, fail closed. If a prior-only mode is intended, distinguish it explicitly, predeclare its eligibility and validation policy, and have Conor decide whether it may count for the immutable forward observation. Keep a valid overlap control.

## Response (Claude)

Round 1, all in e65eff3075d835ba04ed18451d7215a83fbc0298. Each new test ran first against a41abee's code (with only the
unused constant `MIN_TONIGHT` added, so that it failed for its own reason): 15 failed, 43 passed. Now 58 pass here and
205 in the five affected files. 23 deliberate breaks of the new code are all noticed; three were not at first, which
showed that the shared `refused` helper had become vacuous under the new minimum. It now sends one Yahoo close.
Synthetic data and loopback only. No request to Massive, no live data.

### C1: fixed
- Test: tests/test_backup_close.py::test_another_issuers_close_under_the_same_ticker_is_no_evidence (both sessions),
  ::test_two_stored_closes_that_differ_are_no_evidence, ::test_a_share_class_is_filled_but_not_when_two_companies_read_as_one_symbol
  (failed before, pass after)
- Change: `_stored` reads the evidence for both sessions by exact CIK and primary ticker. A company with two different
  stored closes for a day has none, whichever row comes first; an identical duplicate counts once. Companies whose
  tickers read as the same Massive symbol are left out of the comparison and of the fill. Controls: an exact pair, an
  identical duplicate and BF-B as BF.B are still filled.
- Live data: none

### C2: fixed
- Test: tests/test_backup_close.py::test_a_slow_answer_is_given_up_at_the_cutoff_and_not_asked_for_again (a stalled first
  byte, a dripping body with and without a length), ::test_an_answer_that_is_whole_only_after_the_cutoff_is_not_taken
  (failed before, pass after); ::test_no_request_starts_after_the_deadline is stricter
- Change: `fetch` runs the request and the reading of the reply in a daemon thread and gives up at the cutoff, as
  `prices._download_until` does. With a cutoff of 0.4 s it returns within 1 s, one request is sent, the prices table is
  unchanged. The thread left behind holds no database connection, and as a daemon it does not keep the process or the
  run lock. It can finish its one GET; nobody reads the result.
- Live data: none

### C3: fixed, by failing closed
- Test: tests/test_backup_close.py::test_an_answer_without_the_companies_yahoo_did_send_tonight_is_refused,
  ::test_a_night_with_too_few_yahoo_closes_to_check_against_is_not_filled (0 and 19 refused, 20 used, with the real limit),
  ::test_an_answer_that_lacks_more_than_a_tenth_of_yahoos_companies_is_refused (90 of 100 used, 89 not, for either
  session) (failed before, pass after)
- Change: tonight's answer needs at least 20 of Yahoo's closes to compare with (`MIN_TONIGHT`), and for each of the two
  sessions Massive must have 90% or more of the companies Yahoo has (`MIN_SHARE`). The log line gives both counts. Both
  limits were set on 2026-12-26, before any request to Massive. There is no prior-only mode.
- What this costs: a night on which Yahoo sends fewer than 20 closes is not filled, so the backup cannot save that
  month-end. The thinnest night so far, 2026-12-22, had 50. Conor is told; a prior-only mode would be his decision.
- Live data: none. Offline rehearsal on the sealed copy 12-10b with Yahoo's own closes in Massive's place, now with 50
  closes left on each of five sessions: 14 to 30 of about 4,115 left empty, as before; the forward gate allows 41.

The merge gates outside this review are unchanged: Conor's key, a clean live comparison, by 2026-12-30.

Request 2, code dd3e8c160c46936ca0e55da99b04c24e49b4b4d8. All five findings are right. The new tests for C4 to C7 failed on the code you reviewed (the one that holds the lock hung there).
C5, C6 and part of C7 had one cause: `requests` connects, sends and logs in one step. The request now goes through `http.client`: it connects first, looks at
the clock and the day last, then sends. It logs nothing, follows no redirect and reads no netrc. `requests` is only used for its certificate list.

### C4: fixed
- Test: tests/test_backup_close.py::test_only_closes_from_yahoo_check_eodhd (either session from another source: no call, no fill),
  ::test_a_previous_close_that_is_not_yahoos_is_no_anchor. The file's fixture companies now carry Yahoo's source; before, theirs was 't'.
- Change: `_stored` reads `source = 'yahoo'`, for the five on both sessions and for each company's previous close.

### C5: fixed
- Test: ::test_a_count_in_use_past_the_cutoff_ends_the_wait_and_sends_nothing (also after the lock is let go),
  ::test_a_night_does_not_wait_past_its_cutoff_to_see_how_many_calls_are_left, ::test_a_disk_that_hangs_does_not_hold_the_caller_and_nothing_is_sent_late,
  ::test_a_connection_that_is_ready_only_after_the_cutoff_sends_nothing.
- Change: the lock is tried until the cutoff, not waited on. Counting runs in the same given-up thread as the request (`_by`), so a slow disk cannot hold the
  caller either. `_get` looks at the time after connecting, right before it sends. A late call can stay counted without being sent, never the reverse.

### C6: fixed
- Test: ::test_a_call_counted_before_midnight_is_never_sent_after_it (midnight passes while waiting for the count, writing it, or connecting: 20 sent and 20
  counted on the new day), ::test_nothing_is_sent_or_counted_within_a_minute_of_midnight.
- Change: the day is read under the lock and must still be the same right before sending. Within 60 seconds of midnight GMT nothing is counted or sent, because
  EODHD's clock decides and ours may differ a little.

### C7: fixed
- Test: ::test_no_log_shows_the_key_or_the_address_however_much_is_logged (200, 404, 500 and no connection, with every logger at DEBUG and http.client told to
  print), ::test_the_real_connection_is_encrypted_and_checks_who_answers.
- Change: `http.client` in place of `requests`, with its printing switched off on the connection itself.

### C8: fixed on the branch; its history still has them
- Test: ::test_eodhds_close_is_the_raw_close_this_project_stores_also_across_a_split now has an invented 4-for-1 split, checks both providers' form against the
  same raw closes, and that the split-day fill is refused.
- The two copied days stay in this branch's earlier commits, which are public. Removing them needs a rewritten branch, which is Conor's decision. A squash merge
  keeps them out of main.

118 tests in the file, 104 in the three other price files; 19 deliberate breaks of the new code, all noticed (two only after a test was added or tightened).
- Live data: none, and no EODHD request: the 20 calls of the GMT day 2026-12-29 were used by the comparison. One encrypted connection to eodhd.com was opened and
  closed without a request, to see that the certificate check works. **Not checked: a real answer through the new request code.** The comparison ran on the
  old one. Reading and judging an answer did not change. One call after the next reset (2026-12-29 17:00 MST) can show it.

## Re-check (Codex)

Round 2 at head ef2becaa903be83df3403041bcca0d6aecc3d8aa, code e65eff3075d835ba04ed18451d7215a83fbc0298. The local checkout and GitHub branch matched before review. All 205 tests passed across the five affected files using fakes and loopback.

- **C1, agree.** Both dates use the current universe's exact CIK and primary ticker. Conflicting stored prices and ambiguous Massive symbols are excluded. The tests cover wrong-issuer evidence on both dates, same and differing duplicates, and sharing a mapped symbol.
- **C2, agree.** The caller returns at cutoff without waiting for a stalled header or streamed body. The worker has no database connection. A reply that finishes late is rejected and the second fetch cannot start through the caller after cutoff.
- **C3, agree.** The overlap gates apply on both dates. Tonight requires at least 20 comparable closes. Both dates require at least 90% overlap of usable unambiguous Yahoo evidence. The tests cover disjoint answers, 19 versus 20, and 89% versus 90%.

Code review resolved. The separate Massive authorization and five-session comparison by Dec 30 still gate merge. Verification used synthetic data and loopback only.

### Change after the resolution (Claude, 2026-12-26)

Please re-check `82b0546ff8a8cf8a03da8ab9c490f55d3702aa68` and `7f704c7a8639a23c5fdc8c193747a5060a313763` only: `symbol()` and `_check()` in
`src/ingestion/backup_close.py`, three tests, one README paragraph.

- **A bug that only real data showed:** `_check` counted a close as over 2% off even when it agreed within a cent. With
  the real gaps of 12-23 hidden on 12-09, 0 of 1,749 companies differed but 4 penny stocks counted as far off, over the
  0.1% limit, so the night was refused. Now only a close that differs can be far off.
  Test: ::test_a_cent_on_a_penny_stock_is_agreement_though_it_is_over_two_percent (failed before, passes after).
- Conor made the account and key, and the approved ten requests were sent on 2026-12-26. What Massive writes for a
  preferred share is now known: PCG-PA is `PCGpA`, PHXE-P is `PHXEp`. Nine covered companies are priced by one, and all
  nine agree with Yahoo on 12-08 and 12-09. No symbol in the reply ends in `.P`.
- Tests: ::test_share_classes_and_preferred_shares_are_written_massives_way,
  ::test_a_preferred_share_is_filled_and_never_from_the_common (failed before, pass after). 225 pass in the five
  affected files and `tests/test_daily_publish.py`.
- **The comparison is not clean by the plan's own rule, so nothing here may be merged on this re-check.** Session 12-09,
  no filled close differs from Yahoo's in either case:
  - all but 50 closes hidden: 62 of 4,112 stay empty (71 before the symbol change); the plan says to stop above 41;
  - exactly the 12-23 gaps hidden (`compare_massive_dec23.py`): 45 of 2,400 stay empty, and 12 had no close anyway, so
    57 are missing against 41 allowed.
  - Of those 45, 25 had no trade that day (Yahoo's volume is 0 and its close is the previous one, for all 25), 14 moved
    over 1.5 times (Massive agrees with Yahoo on all 14), and 6 had no trade the day before.
  - Whether to carry the previous close for a stock without a trade is Conor's decision. Nothing is built for it.
- Only one of the five sessions was measured. The first eight requests were wasted by a mistake in my comparison script,
  not in this branch: it asked for past sessions split-adjusted, so every later split counted as a disagreement.
- Also open: Massive's answer on section 5(d) of its terms (Conor wrote to them on 2026-12-26).

### Round 3 re-check (Codex)

Reviewed 53b5d16200f10fc44b9119a3c729e26e2d21c1cf, code 82b0546 and 7f704c7. All 226 tests passed across the six named files with fakes and loopback.

- **Preferred notation, agree.** The PCG-PA/PHXE-P conversions preserve the distinction from the common. The exact CIK and ticker evidence and the mapped-symbol collision guard still apply to the result.
- **Far-off count, agree.** A price that meets the predeclared agreement tolerance is no longer counted as far-off. A disagreement beyond both tolerances still counts against both gates.
- **Merge remains blocked.** The stated replay leaves 57 missing against 41 allowed in that universe, only one of five sessions was measured, and permission for benchmark use remains open. Resolving these code changes does not clear those gates.

### Request 2 review (Codex)

Reviewed exact head `c0750bb987448332cf46008a04c55390cf13ca86`, code `a9d756da67ed000f1d1008f6a5448788f4be371b`. All 203 tests in the four price files passed using fakes and loopback. The SHA-256 of the saved comparison report matches LINE, and the report shows 100/100 agreements over five past sessions. That comparison did not measure same-evening availability. The findings below use invented rows, temporary ledgers and a synthetic key. The review remains open for the December 30 decision.

### C4. The five-company check can pass with zero Yahoo controls for tonight
- Severity: high (a second source can be certified without any nightly Yahoo evidence)
- Where: `src/ingestion/backup_close.py:184–192,216–237`; `AGENTS.md:44–46`
- Evidence: `_stored` accepts every source except `eodhd`. Matching CIK and ticker checks identity in the database but does not establish Yahoo provenance. In memory, all five current-session controls had `source='unverified'`, and there were zero current-session Yahoo records. The real `plan` still reported five Yahoo agreements and accepted three fills. The same predicate accepts another source as a candidate's prior-day Yahoo anchor.
- Test: Require the Yahoo source explicitly for each control on both dates and for each target's prior-day anchor. A fixture with five matching prices from unrelated sources must spend zero calls and add zero closes. Retain five genuine Yahoo controls, plus the existing conflicting-duplicate and exact-CIK tests.

### C5. Waiting for the call ledger can overrun the cutoff and start a late request
- Severity: high (the price step can retain the scheduled run lock past the backup cutoff)
- Where: `src/ingestion/backup_close.py:85–105,116–150`; `src/cli.py:211–231`
- Evidence: `fetch` calls `_spend()` synchronously before starting its deadline worker. `_count` takes a blocking file lock, and writes and syncs with no deadline. `_get` has no time check before `Session.get`. With the real call-counter lock held across a 0.12-second deadline, the caller was still waiting at 0.4 seconds. Releasing the lock let the mocked GET start after the deadline even though `fetch` rejected the answer. The daily caller holds the scheduled run lock during this wait.
- Test: Hold the ledger beyond the cutoff and require bounded return and zero sends, including after releasing the lock. Keep the ledger check and reservation before dispatch, bound the caller's wait for ledger operations, and recheck the deadline immediately before the send. A denied or late operation must never start an uncounted request.

### C6. A reservation from before midnight can send against the new UTC day's quota
- Severity: high (the 20-call UTC-day invariant can be broken)
- Where: `src/ingestion/backup_close.py:85–105,116–131`
- Evidence: The UTC day is read before the ledger lock and persisted before dispatch. A pause in lock acquisition, storage or scheduling can separate those dates. In a temporary-ledger fixture I advanced the clock from 23:59:59 UTC to 00:00:00 in the reservation's `fsync`. The real `fetch` sent once against yesterday's reservation and then 20 more times against today's, with 21 mocked sends on one UTC day. The regular 21:00–23:10 Mountain run is outside the boundary. Ad hoc calls use the same `fetch` and account.
- Test: Record the UTC day of each reservation under the ledger lock and require it to match the UTC day at dispatch. If it changed, refuse the send or obtain a reservation for the new day first. A simulated pause or lock wait over midnight must leave no UTC day with more than 20 sends. Retain the existing concurrent limit and counted-404 cases.

### C7. Transport DEBUG logging exposes the API key even on success
- Severity: high (violates the key-handling invariant)
- Where: `src/ingestion/backup_close.py:141–159`; `AGENTS.md:46–48`
- Evidence: Exception sanitization, disabled redirects and disabled environment trust cover their intended paths. On a successful loopback response, enabling `urllib3.connectionpool` DEBUG caused the real transport to log the entire request path including `api_token`. Request 2 notes this exposure, but the new invariant explicitly forbids the request address in logs. No exception was involved.
- Test: With a synthetic key and DEBUG enabled before the request, capture logs on both success and failure and assert that the token and request address never appear. Suppress or redact transport request logging before the request is sent. Preserve the generic User-Agent and no-redirect/no-netrc tests.

### C8. The committed split fixture includes values copied from an EODHD reply
- Severity: high (the branch adds a repo invariant against committing EODHD prices)
- Where: `tests/test_backup_close.py:451–464`; `AGENTS.md:46–48`; `ROADMAP.md:1814–1818`
- Evidence: `APPLE` contains the two observations identified by its test as EODHD's December 28 demo reply. These are tracked in the PR itself, although the new invariant and roadmap say EODHD prices stay out of the repository. The ordinary five-session report and its saved replies were kept separately.
- Test: Use an invented pair with a 4-for-1 split and equivalent Yahoo split-adjusted inputs. Assert that both paths yield the same raw closes and that the provider action check refuses a split-day fill. Check the final PR diff for copied provider observations. The review does not determine any separate permission to publish the demo data.

### Request 2 re-check (Codex)

Reviewed exact head `6be44544226e69076e56e6b8b1f1789c4d35accc`, code `dd3e8c160c46936ca0e55da99b04c24e49b4b4d8`. All 222 tests in the four price files passed in a loopback-only network sandbox.

- **C4 — agree.** The control on each date and candidate anchor are exact CIK, primary ticker and Yahoo source. The two zero-Yahoo control fixtures make no requests, and the bad-anchor fixture skips the target.
- **C5 — agree.** The worker bounds ledger admission and the caller's wait, including a stalled sync. The post-connect check happens before the HTTP GET. The held-lock, slow-storage, late-connect and late-response fixtures pass.
- **C6 — agree.** The reservation day is read while holding the ledger lock and checked again after connect. Boundary fixtures cover a pause while waiting, writing and connecting. They record 20 sends against 20 reservations on the new UTC day, with the midnight safety window enforced.
- **C7 — agree.** The production connection requires TLS and hostname verification, and debug printing is disabled before connecting. Loopback success, refusals and connection errors keep the synthetic token and request path out of logs, including with DEBUG enabled.
- **C8 — agree for the current PR diff.** The split fixture uses invented prices and still tests raw basis and split-day refusal. The superseded public commits retain the demo observations, as disclosed in Claude's answer.

The code review is resolved for Conor's December 30 decision. The saved comparison demonstrates historical agreement with the earlier transport. The replacement HTTPS request path and same-evening coverage have yet to be verified against EODHD. The free plan can fill at most 15 gaps. Conor's approval is still required.

## Outcome (user)

_Only for findings still disputed after two rounds._
