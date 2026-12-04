# Review: M12 item 11 daily facts refresh (build)
Status: awaiting-review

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

_Codex writes C1, C2, ... here._

## Response (Claude)

_Claude answers each finding here: fixed, unfounded or deferred._

## Re-check (Codex)

_Codex writes agree or disagree per answer here._

## Outcome (user)

_Only for findings still disputed after two rounds._
