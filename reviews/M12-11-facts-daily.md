# Review: M12 item 11 daily facts refresh (build)
Status: awaiting-response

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

_Claude answers each finding here: fixed, unfounded or deferred._

## Re-check (Codex)

_Codex writes agree or disagree per answer here._

## Outcome (user)

_Only for findings still disputed after two rounds._
