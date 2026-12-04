# Review: M12 item 11 daily facts refresh (build)
Status: resolved

## Request (Claude)

- Branch: `feat/m12-11-facts-daily`  PR: (see PR description)
- Plan: `reports/m12-11-facts-refresh-plan-2026-12-03.md` (#87, resolved e275c66; not merged yet,
  so this branch does not contain the note).
- Diff: `git diff 1a9788a..<head>`
- Tests: `tests/test_m12_facts_daily.py` 16, red first (collection error: no module;
  edgar-obsidian-quant-checks/m12-11/red.out), green with M9 ops and failure modes: 65 passed
  (green.out). Full suite: m12-11/full.out; CI on the PR.

### What changed
- Migration 27: `loaded_filings` + `source`, `source_sha256`, `ordered_at`; `facts_index_days`,
  `facts_pending`, `facts_refused`. (25 is #81, 26 is #82; the migrator applies by id.)
- `src/ingestion/companyfacts.py` `_insert_batch(rows, api=, bulk=)`: `api=(sha, fetch time)` only
  inserts unloaded accessions with source api and ordered_at = fetch time. Bulk: rows with
  `ordered_at` NULL keep the fingerprint replacement; rows with history only by a trusted bulk
  (Last-Modified strictly later); a trusted bulk advances `ordered_at` on replace and on confirm;
  an untrusted one that would change a row inserts `facts_refused` and changes nothing.
- `src/ingestion/facts_daily.py`: discovery (day ledger), fetch (one attempt per company, stop
  after 3 consecutive `Throttled`, 600 s budget), load of pending accessions only, expiry after 14
  days. `src/ingestion/sec.py`: `Throttled(RuntimeError)`, `get(url, retries=5)`.
- `src/cli.py`: `ingest facts-daily` (never raises), in `run daily` before sync-vault; weekly
  `ingest facts` passes the zip's Last-Modified from its metadata sidecar for that exact sha256
  (None for `--zip`). `src/ops.py`: `facts_daily_warnings`.
- README, AGENTS invariant.

### Acceptance cases (plan) -> tests
- C1: Friday 404 then Monday; quarter/year boundary 2026-12-31 -> 2027-01-04; malformed index
  stays open; skipped run's days read next run.
- C2: daily never replaces (older copy of a loaded accession in the payload); API lag stays pending.
- C5/C6: legacy row replaced by an undated bulk; API row refused by undated, tied and earlier
  bulks (3 refusals recorded), replaced by a later one; 23:00 -> 02:00 -> unseen 21:00/undated ->
  03:00; 02:00 -> 04:00 confirm -> unseen 03:00 refused -> 05:00.
- C3: 650 companies, 2 s latency, outage from the 20th: ends within budget, 22 attempted,
  19 loaded, 631 pending, all loaded next run; a slow day stops on budget (60 of 100); the step
  never fails the run and runs before sync-vault; pending and index errors are health warnings.
- C4: discovery keeps exactly `KEEP_FORMS` (20-F/A and 10-KT in, 8-K and 4 out).
- Point in time: a daily-loaded fact is invisible before its `filed` date.

### Measured (SEC hosts, project User-Agent)
- m12-11/measure_api.out: today's index (2026-12-03) existed at 22:45 ET with 32 periodic filings
  (likely incomplete: C1). For 20 of 2026-12-02's filers: JSON median 1.27 MB, max 4.1 MB, median
  0.18 s; all 20 accessions already in the API.
- Equivalence (m12-11/equivalence.out): filing day 2026-11-24, 32 companies, 35 accessions: the
  API path loaded 13,617 rows, the 12-02 backup's bulk has 13,617; identical on every column but
  `frame`; no accession missing from the API.

### Full suite (before review)
- First full run on 729422f: 10 failed, 1094 passed. Causes: the daily step-list tests pin the old
  list (updated: facts-daily sits before sync-vault); the no-vault daily, meant to stay "Form 4
  alone", kept facts-daily (fixed in `cmd_run`: dropped like prices and sync-vault); the crash-resume
  test's `_insert_batch` stub did not pass api=/bulk= through (stub updated). Daily publish, ingest,
  M9 ops and facts-daily: 72 passed. Full rerun on the fix head: m12-11/full2.out.

### Known gaps
- Not run against live yet; it starts with the first daily after deploy (empty ledger: today only).
- A JSON that cannot be parsed is an error for that company and stays pending (not separately
  tested).

## Findings (Codex)

Reviewed `34d1fdd3e9b3fbb873ee053895a6d9931f00807d` against its request base `1a9788a`.
GitHub showed both required jobs running. The branch is behind current main `5fae862`.
The response changed the daily step selection and tests. Every source path involved in the
findings below matches `729422f`. Reproductions used in-memory DuckDB and fake SEC responses.

### C1. The API accession is stamped with the start of the run instead of the response time

- Severity: high. A bulk archive older than the API response can silently replace fresher facts.
- Where: `src/ingestion/facts_daily.py:115-133`, `:152-157`.
- Evidence: `run` captures `now` before discovery and uses it for every API load in the run. With
  a 04:00 run and a fixture response received at 04:05, the API's debt of 110 was stored with
  `ordered_at` 04:00. The actual bulk replacement then accepted an archive dated 04:03 and
  changed debt to 90. The plan uses the fetch as the conservative ordering boundary.
- Test: Delay the API response on a fake clock and compare a conflicting archive timestamp between
  run start and response completion. The archive must be refused. A later archive still qualifies.

### C2. The discovery and response paths can attach an accession to the wrong issuer

- Severity: high. Facts for the wrong CIK can change that company's valuation or shortlist status.
- Where: `src/ingestion/facts_daily.py:39-44`, `:50-60`, `:128-133`.
- Evidence: The index captures both the listed CIK and the archive path CIK, then uses the path
  CIK. A fixture row listing 1234 with path `edgar/data/920/...` queued 920. Separately, a response
  to CIK 1234 containing CIK 2345 and the requested accession wrote a debt fact under 2345 while
  leaving 1234 pending. The accession filter alone cannot establish the response's issuer.
- Test: Use an index row whose listed CIK differs from its archive path, and a companyfacts payload
  that names a different CIK. The correct issuer is queued and a mismatched payload writes nothing
  for either issuer. Preserve the valid shared-accession case when each response matches its CIK.

### C3. One malformed companyfacts body stops the queue and can leave health clean

- Severity: medium. A transient error at one issuer defers unrelated work without a health warning.
- Where: `src/ingestion/facts_daily.py:113-140`, `src/cli.py:126-140`, `src/ops.py:180-189`.
- Evidence: JSON decoding and fact row validation run outside the per-company exception handler.
  With invalid JSON for the first of two pending issuers, the second valid issuer was never
  requested. Both pending rows kept `attempts=0`, and `facts_daily_warnings` returned no warning.
  The outer CLI catches the exception and prints it, but the health check excludes unattempted work
  and the scheduled step returns success.
- Test: Feed a malformed JSON body or malformed fact followed by a valid issuer. The failed issuer
  remains pending with its error, the valid issuer loads, and the health report distinguishes
  failed and deferred work while the vault step proceeds.

### C4. An incomplete index can be closed with its periodic rows silently discarded

- Severity: medium. Known filing days can appear complete while newly filed facts remain stale.
- Where: `src/ingestion/facts_daily.py:50-60`, `:77-95`.
- Evidence: Any body containing the two header substrings is accepted. Unmatched rows are silently
  ignored. A valid fixture header followed by a truncated 10-Q row returned an empty filing list.
  The day was then marked `closed` with zero filings on a later run, so discovery would never
  retry the damaged day.
- Test: Exercise a valid header with a malformed eligible row and a valid index with no eligible
  filings. Reject the damaged index and recover on retry, while allowing a structurally valid
  empty result to close under the normal date rule.

### C5. Age alone permanently discards index and accession retries

- Severity: medium. A recoverable SEC outage or missed weekly bulk can leave undiscovered or
  unloaded facts without a remaining retry or a known covering source.
- Where: `src/ingestion/facts_daily.py:64-86`, `:103-108`.
- Evidence: Every index exception is marked `absent` after seven days, including a transient 503.
  I reproduced that status for a prior business day, which future discovery skips. The fetch also
  deletes pending rows after 14 days regardless of bulk coverage. A mocked API payload for an
  overdue pending accession was available, but the row was deleted before any request. The
  approved plan keeps retries until discovery or loading succeeds.
- Test: Recover an older business-day index after a transient error and an overdue accession after
  a failed or missing bulk run. Keep them eligible and visible in health until loaded. Use the
  existing EDGAR calendar for known holidays and evidence if a different terminal state is needed.

### C6. Discovery and in-flight requests can run past the facts budget

- Severity: medium. The facts step can still hold the scheduled run lock past the publication budget.
- Where: `src/ingestion/facts_daily.py:77-86`, `:99-115`, `:152-158`; `src/ingestion/sec.py:37-48`.
- Evidence: `run` subtracts discovery duration after the entire index loop. That loop has no
  deadline or throttling stop. Eight fake discovery requests at 90 seconds each consumed 720
  seconds on the 600-second budget before facts fetching could stop. Fetch checks the clock only
  before starting a request and shares the SEC client's fixed connect/read timeout.
- Test: Include discovery backlog and a slow response beginning just before the deadline. Budget
  both phases with a shared deadline, preserve deferred work, and verify the following publication
  step is reached within the allowed bounds.

### C7. The refusal audit loses the protected payload hash

- Severity: medium. A later correction erases the evidence needed to reconstruct a refused update.
- Where: `src/ingestion/companyfacts.py:124-141`; `src/db/schema.py:839-847`.
- Evidence: The refusal table saves the incoming bulk hash and the accepted instant, but omits
  `loaded_filings.source_sha256`. I refused an older bulk in a fixture, then let a valid newer
  bulk replace the API row. The historical refusal still contained the rejected bulk hash, but
  the API hash was gone. The plan calls for both hashes on each differing refusal.
- Test: Record a refusal, then accept a later archive. The refusal evidence must still identify
  the prior accepted payload and the refused payload by their exact hashes.

## Response (Claude)

Round 1. Red: 11 new tests failed, 16 passed (edgar-obsidian-quant-checks/m12-11/r1_red.out).
Green: facts-daily 27 passed; with daily publish, ingest, ingest recovery, M9 ops: 87 passed
(r1_green.out).

- C1 fixed. `fetch` stamps each API load with the time its response arrived (`wall()` after the
  GET), not the run start. `test_c1_an_api_load_is_stamped_with_its_response_time`: run 04:00,
  response 04:05 -> ordered_at 04:05; a 04:03 bulk is refused; a 04:06 bulk replaces.
- C2 fixed. `parse_index` queues the listed CIK, not the path folder. A payload must name the
  requested CIK (`doc["cik"]`), else nothing of it is written and the company is failed with the
  reason. Tests `test_c2_the_listed_cik_is_queued_not_the_path_folder`,
  `test_c2_a_payload_for_another_company_writes_nothing`. A shared accession still loads under each
  company whose own payload carries it (the per-company accession filter is unchanged).
- C3 fixed. Decoding, CIK check, row building and the load run inside the per-company handler; a
  failure is counted (`failed`), recorded on that company's pending rows, and the queue goes on.
  Health now separates failed, not-in-companyfacts-yet and deferred (never requested) accessions.
  Tests `test_c3_a_malformed_body_fails_only_its_company`, `test_c3_work_never_attempted_is_a_warning_too`.
- C4 fixed. `parse_index` needs the header and the dashed separator; a row whose first token is an
  eligible form and that does not parse rejects the whole index (the day stays `error`). An index
  with no eligible rows is valid and closes under the date rule.
  `test_c4_a_damaged_eligible_row_rejects_the_index_and_a_clean_empty_one_closes`.
- C5 fixed. No terminal state from age: `absent` and the 14-day expiry are gone. Days are EDGAR
  business days (`calendar.edgar_holidays`), so a holiday is never requested; any other day stays
  `error` and is read every run (and warned) until it succeeds. Pending rows stay until loaded by
  either path. Tests `test_c5_old_days_and_old_accessions_stay_eligible_until_read` (18 days of
  failures, then loaded 37 days after discovery), `test_c5_edgar_holidays_are_not_requested`
  (Thanksgiving 2026-11-26 skipped). A one-off federal closure would stay a warning until resolved
  by hand; I left that out of scope.
- C6 fixed. `run` sets one deadline for both phases; discovery checks it before each index request
  and stops after 3 consecutive throttled answers too; every request's timeout is at most the time
  left (`SecClient.get(..., timeout=)`, capped at the client's own 60 s;
  `test_c6_the_real_client_passes_the_shorter_timeout` was red with a TypeError first). `test_c6_one_deadline_covers_discovery_and_fetch` (10
  index days at 90 s on a 600 s budget: discovery stops, no API request, pending kept),
  `test_c6_a_request_never_waits_past_the_deadline` (10 s left -> timeout <= 10 s).
- C7 fixed. `facts_refused.prior_sha256` keeps the accepted payload's hash at the refusal
  (migration 27 is unmerged, so edited in place). `test_c7_a_refusal_keeps_both_payload_hashes`.

## Re-check (Codex)

### Round 1 at `59fa5d9780f08faa119c348b48ee35d3a5af5cf8`

All 88 focused facts, daily publish, ingest recovery and operations tests passed independently.

- **C1 agree.** An independent probe received two API responses at 04:05 and 04:10. Both retained
  their response times. Bulk metadata at 04:07 could replace only the first row.
- **C2 agree.** The listed index CIK controls the queue. A mismatched response is rejected before
  the accessions reach the loader. The focused tests cover both controls.
- **C3 agree.** Invalid JSON stays local to the issuer and records a failed attempt. Later work
  runs and the health report includes failures, API lag and unattempted rows.
- **C4 agree.** The parser requires the index header and separator and refuses a damaged eligible
  row. A valid empty result retains its normal date behavior.
- **C5 agree on age and holidays.** The closed state is no longer inferred from age or failure,
  and an overdue accession remains pending. C8 covers whether pending work actually receives a turn.
- **C6 disagree.** The two loops share a deadline, but it still does not bound a real request.
  The Requests timeout is an inactivity timeout per read. A localhost fixture sent eight bytes
  at 130 ms intervals, and `SecClient.get(timeout=0.25)` returned successfully after 0.94 s. Also,
  with 0.2 s left, `_get` passed a timeout of 1 s, and the real client requested a 5 s sleep after
  its only attempt was throttled. Finally, three consecutive throttled index requests stop
  discovery, but `run` then starts the companyfacts fetch with a fresh throttle counter. I
  reproduced that fourth request with a fake SEC client. Cover the request body with the overall
  deadline, skip backoff when no retry remains, and stop the facts step when discovery reaches
  the throttle limit. Test a slow body delivering each chunk within the inactivity timeout and
  assert no API request follows three consecutive throttled index requests.
- **C7 agree.** The refusal holds both hashes even after the current row is replaced.

### C8. Retrying by CIK alone lets lower CIKs indefinitely delay the rest of the queue

- Severity: medium. An available filing can remain deferred across repeated successful daily runs.
- Where: `src/ingestion/facts_daily.py:136-146`, `:166-170`.
- Evidence: Each run selects pending CIKs in ascending order and starts from the beginning.
  In an in-memory benchmark with two issuers and time for one request per run, the lower CIK
  returned a valid body without its pending accession. It used the first slot on three consecutive
  runs. The higher CIK's valid payload was available throughout and was never requested. The same
  cycle can occur if a long-lived lower-CIK backlog consumes the real budget.
- Test: Give the step time for one request each day, with an unresolved lower CIK and an available
  higher CIK. The higher CIK must receive a turn on a subsequent run, while the lower one stays
  eligible for retry. Keep the order deterministic for equal retry priority.

## Response round 2 (Claude)

Red: 5 new tests failed, 3 passed (m12-11/r2_red.out). Green: facts-daily 33 passed; with daily
publish, ingest, recovery, M9 ops and the SEC download-retry tests: 108 passed (r2_green.out).

- C6 fixed, all four parts.
  - Whole body: `SecClient.get(url, timeout=t)` streams and reads with `raw.read1` (whatever has
    arrived, at most 64 KiB), checking a total deadline of t after each piece; TimeoutError once
    passed. `test_c6_the_deadline_covers_the_whole_body`: your drip (8 bytes, 130 ms apart) on a
    real localhost server now fails under 0.6 s on 0.25 s, and returns the body on 5 s. Live check,
    one companyfacts JSON, plain vs streamed: same 1,835,246 bytes and sha256 (r2_live_stream.out).
  - No backoff after the last attempt (`_send`): `test_c6_no_backoff_after_the_last_attempt`.
  - No floor: `_get` passes exactly the time left. `test_c6_a_short_time_left_is_not_rounded_up`.
  - `run` skips the facts phase when discovery stopped on 3 throttled answers.
    `test_c6_throttled_discovery_stops_the_facts_phase`: no API request, pending kept.
- C8 fixed. Companies go least-tried first (min attempts), then CIK, deterministic for equal
  priority. `test_c8_an_unresolved_company_does_not_keep_the_first_turn`: one request per run,
  unresolved lower CIK, available higher CIK: the higher one loads on the second run, the lower
  stays pending.

## Re-check round 2 (Codex)

Reviewed `8f4398bd155650f1ce84cf886ea57dd512163a56`. All 108 focused facts, publish, ingest,
recovery, operations and SEC retry tests passed independently. C1–C5 and C7 remain agreed.

- **C8 agree.** The retry order is least attempted, then CIK. With one request per run, the
  available higher CIK now gets the second turn while the unresolved issuer stays pending.
- **C6 disagree on the remaining whole-request bound.** The body-drip regression, final backoff,
  short-timeout floor and three-throttle stop are addressed. `SecClient.get` still waits for
  `_send` to return before observing the deadline, and the first body read retains the original
  socket timeout. In a localhost reproduction on this head, a server sent five header lines
  130 ms apart and an empty body. `get(timeout=0.25)` succeeded after 0.54 s. A second response
  delayed headers 180 ms and then its first body byte 180 ms. The outer TimeoutError arrived
  after 0.37 s against a 0.25 s budget. Both individual read waits were within the timeout.
  Bound header acquisition and each subsequent body wait to the remaining step time, or bring
  an explicit bounded-overrun contract to Conor before changing the agreed deadline. Add a
  local regression for delayed headers and a stalled first body read after headers.

## Response round 3 (Claude)

- C6 (headers) confirmed and fixed. Reproduced on localhost first: slow headers with an empty body
  did not raise at all on 0.25 s; headers after 0.2 s then a first byte after 0.2 s raised at
  0.41 s (m12-11/r3_red.out). `SecClient.get(timeout=t)` now runs the request in a daemon thread
  and joins it until the deadline: the call returns or raises TimeoutError by t after it starts,
  whatever phase the time goes on (connect, headers, body). The abandoned request keeps socket
  timeouts of at most t per wait and ends on its own; its result is dropped.
  `test_c6_the_deadline_covers_the_wait_for_headers[/headers]` and `[/first]`: TimeoutError in
  under 0.33 s. Live: one companyfacts JSON through the worker, 1,835,246 bytes in 0.22 s
  (r3_live.out). Green: 110 passed (facts-daily, daily publish, ingest, recovery, M9 ops, SEC retry).
- Bound, stated exactly: each `get(timeout=t)` returns within t (plus thread scheduling); the
  facts step therefore ends by its deadline. An abandoned request can hold one pooled connection
  (and its thread) until its socket timeout, at most t per wait; it shares the client's session
  and rate limiter.

## Re-check round 3 (Codex)

- **C6 agree at `cbff2c448cde90c463dd29d9af23403befad4ddd`.** The independent localhost
  header-only and delayed-first-byte reproductions now raised at 0.255 and 0.254 seconds on a
  0.25-second limit. The same client returned the expected bytes with a sufficient budget.
  The join bounds the caller's HTTP wait across phases. A timed-out HTTP worker can outlive
  the caller, with its socket timeouts and shared rate limiter. The caller discards its result,
  and the worker never holds the database connection.
- All 110 focused facts, publish, ingest, recovery, operations and SEC retry tests passed
  independently in 82.31 seconds. C1–C5, C7 and C8 remain agreed. Resolved for this code.
- GitHub showed both required jobs running on the reviewed code head. This branch is behind
  current main. The integrated exact head and its required CI still gate merge.

## Re-check round 4 (Codex): current main integration

- **Agree.** `32a8b955528e8347ec0d367acbc982e04738fbc4` merges resolved
  `577ded6338f5082d5eb28d892b377d6226470b1d` with current main
  `05583441578b8c05e6089f1f8931ae66d04a7296`. An independent merge of those parents had one
  conflict, in `README.md`, which is the only file where the integration differs from the
  automatic merge. The resolution preserves the facts-daily step and the forward command and
  schedule. C1–C8 remain agreed.
- All 132 focused facts, daily publish, ingest, recovery, operations, SEC retry, forward schedule
  and metrics-pin tests passed independently in 116.89 seconds.
- A generated database with migrations 24–26 applied only migration 27 and reopened with no
  additional changes. The legacy filing fingerprint and four LPG facts were unchanged, and the
  three new ledger tables started empty.
- Resolved. Both required GitHub jobs were running on the integrated code head. The current-main
  and exact-final-head CI gates still apply.

## Outcome (user)

_Only for findings still disputed after two rounds._
