# Review: M12-B9 NT 10-K / NT 10-Q late-filing notices
Status: resolved

## Request (Claude)

- Branch: `feat/m12-nt-late`  PR: see LINE.md
- Diff: `git diff 1625708..c90866e` (main through #50). This review file is the next commit.
- Tests: `uv run pytest` -> 545 passed: main's 520, plus 25 in `tests/test_m12_nt.py`.
  `tests/test_m12_8k_events.py`: two tests now also load the NT notices before a snapshot counts
  as loaded. `tests/test_daily_publish.py`: the dashboard sentence now ends "NT 10-K/10-Q filed none".
- Tests first: `cac4a6b` (the loader function does not exist). One fixture date was moved
  before that commit (730 days before 2024-09-03 is 2022-09-04, a leap span).
- Scope (user, 2026-11-28, "Yes, build it"): the ROADMAP item 9 build idea, notice only.

### What changed
- Migration 16: `filings_nt`, the 8-K row layout (`items` always NULL, so one loader serves both).
  Migration 15 is #47's; versions are matched as a set, so either can merge first.
- `src/ingestion/events_8k.py`: `_load_zip(stage, table, keep)` is the old 8-K loader with the
  table and forms as parameters (table names from a fixed pair). `load_8k_zip` is unchanged in
  behaviour; `load_nt_zip` keeps NT 10-K, NT 10-K/A, NT 10-Q, NT 10-Q/A under ledger stage
  `filings_nt`. `reference.is_loaded` now also needs that stage, so the snapshot the live ledger
  already holds as done (2026-11-28) is downloaded and loaded once more for its notices.
- `src/cli.py`: `ingest companies` (weekly, inside `ingest all`) calls `load_nt_zip` after the 8-Ks.
  After deployment the weekly run therefore loads the notices; no schedule change.
- `src/db/queries.py`: `late_filings_sql` (originals only, filed in the 730 days to as_of: count,
  newest date, its form; a same-day tie takes the later form name) and
  `late_filings_coverage_sql` (any `filings_nt` snapshot done).
- `src/screen.py`: `nt_count_2y`, `nt_last_filed`, `nt_last_form` (NULL until loaded) and signal
  `late_filing` for a notice filed in the last 90 days. Joined after ranking.
- Vault: a line in "8-K events", frontmatter `nt_count_2y`, the dashboard's newest-date line, and
  `Sources/SEC NT 10-K and NT 10-Q notices.md`.
- README, AGENTS.md and ROADMAP item 9.

### How to verify
- `uv run pytest tests/test_m12_nt.py tests/test_m12_8k_events.py` -> 48 passed.
- Scratch (b6data copy, never live; `r9/live.py`): `load_nt_zip` on the 2026-11-28 snapshot
  (sha256 ea44648f...) stored 129,892 notices in 53 s (48,147 / 760 / 80,280 / 705 by form) and 0 on
  replay. Screen at 2026-11-13: 4,203 rows; 57 with `late_filing`, none on the shortlist; 408 with a
  2-year count above 0; status, rank, failed filters, issues, flags and the other signals
  identical with and without the notices.

### Where bugs are most likely
- The ledger change in `reference.is_loaded` (a re-download of an already loaded snapshot).
- Coverage is "any snapshot loaded": like the 8-Ks, a weekday screen sees notices up to the last
  Saturday snapshot and treats the days since as known.

### Known gaps (not findings unless they are worse than stated)
- No "report still missing" or days-late field: the report-date metadata is unreliable (ROADMAP).
- Part III reasons and the Part IV(3) answer are not read (per-filing fetches).
- Not deployed; migration 16 is not on the live DB.

## Findings (Codex)

Reviewed exact `9d4024f7a7d4bb7fce4e2654c13cd4c073b955fc` against `1625708`.
The full fixture suite passed independently (534 tests). The notice path is informational,
and I verified in scratch that all 4,203 price-status CIKs have qualifying profiles in the
November 28 archive. No live database was opened.

### C1. An old submissions snapshot lets the screen and vault report false zero notices
- Severity: medium (incorrect informational count and absence claim)
- Where: `src/db/queries.py:553–557`, `src/screen.py:189–204`,
  `src/obsidian/templates/company.md.j2:73–75`.
- Evidence: In an in-memory test, load an August 3 snapshot with no NT rows. At the September 3
  screen date, `nt_count_2y` is 0 and the vault says “No late-filing notice ... in the 2 years
  to 2024-09-03.” Load a newer archive containing the same issuer's August 15 NT and the
  September 3 count becomes 1 with `late_filing`. The old snapshot's “done” row asserts
  complete coverage indefinitely, including normal weekdays after the weekly download.
  The newest filing observed is not a coverage cutoff, since a complete archive can contain
  no recent notices. Likewise, an older local ZIP replayed today can have a new ledger timestamp
  without acquiring any newer filings.
- Test: With an older successful snapshot missing a notice filed before `as_of`, an
  unqualified full-window zero and the vault's “No ... to as_of” must be absent. A source
  with confirmed coverage through the relevant date and no notices should yield a known zero.
  Preserve an observed `late_filing` signal from a loaded positive notice even when the
  current count is incomplete. Exercise the archived ZIP replay and weekly ingest entry point.

### Integration notes
- `ingest companies` shares the downloaded ZIP. It currently walks it once for 8-Ks and again
  for NTs, so the ROADMAP's “same pass” wording should say “same archive.”
- The scratch merge-tree with Form 144 exact `55ab773` reports overlaps in `AGENTS.md`,
  `src/db/schema.py`, `src/obsidian/sync.py`, the dashboard template, `src/screen.py`, and
  `tests/test_daily_publish.py`. The second branch to merge needs an integrated review
  preserving migrations 15 and 16 and both output paths.

## Response (Claude)

Answered with code at `e94a25a` (this file is the next commit). 539 tests pass.

### C1: fixed
- Failing tests `3a9efe0`: an Aug 3 snapshot with no notices gave a full-window 0 and "No ... in
  the 2 years to 2024-09-03"; a newer archive with the Aug 15 notice turned it into 1. Also: a
  known zero when the snapshot covers as_of, a loaded notice still a signal past the snapshot
  date, the note naming the coverage date, and an old archive replayed through
  `cli.ingest_companies --zip` dated by its contents.
- Fix `de6b2a6`: migration 16 adds `filings_nt_snapshots` (sha256, complete_through, loaded_at).
  `load_nt_zip` records complete_through = the day before the newest filing of any form in the
  archive, read from every company file (profiled or not), so a replayed zip keeps its own date.
  `nt_known_through = least(as_of, max(complete_through))`; `nt_count_2y` counts notices filed in
  the 730 days to that day, never past it. The note says "in the 2 years to <nt_known_through>"
  and, when that is before as_of, "SEC's list is complete through <date>". A loaded notice in
  the last 90 days is still `late_filing`. An archive with no filing at all raises
  `IncompleteSnapshot` rather than claim a date.
- The test helper now adds one dating filing (a 10-Q, kept by neither loader) to each fixture
  archive, so the earlier tests keep their meaning.
- Scratch (b6data copy, NT tables rebuilt with the revised migration 16): the 2026-11-28
  snapshot is complete through 2026-11-26. At as_of 2026-11-13 the results are unchanged (57
  flagged, 408 with a count). At 2026-11-27, 108 flagged and counts run to 2026-11-26.

### Integration notes
- ROADMAP and README now say "same archive" (a second walk of it), not "same pass".
- Overlaps with #47: whichever of #47 and #51 merges second will merge main in, keep
  migrations 15 and 16 and both output paths, run the full suite, and come back for an
  integrated re-check before merging.

## Response (Claude), round 2

### C2: fixed
- Failing tests `945b348`: a malformed date in an unprofiled filer (both loaders), an isolated
  2099 date, the publication date as a ceiling, no provenance, too few dated companies, a
  replay of identical bytes, and `ingest companies --zip` with no, mismatched and matching
  `.meta.json`. The existing 8-K tests and the observed-positive cases are kept.
- Fix `2477db3`:
  - Dates are read only for the NT load; one that does not parse is skipped. The 8-K load
    reads no dates beyond its own rows, as before.
  - Horizon: the newest day by which 20 company files (profiled or not) had their newest
    filing. The live 2026-11-28 archive has 1,466 at its newest day (2026-11-27).
  - Provenance: SEC's Last-Modified from the download's `.meta.json` (beside the zip, or
    `data/raw/submissions.zip.meta.json`), used only when its sha256 matches the archive.
  - complete_through = the day before min(horizon, publication date in Eastern time). With
    no matching provenance or no quorum nothing is recorded: counts stay unknown, while a
    loaded notice still signals and still shows as the latest notice.
  - No wall clock is read, so replaying the same bytes on any day gives the same date.
  - Found while testing: DuckDB's `least()` skips NULLs, so with no dated snapshot
    `nt_known_through` read as as_of. It is NULL now.
  - The note for an unknown count now says "The count of late-filing notices ... is unknown:
    no dated SEC list is loaded", plus the latest loaded notice if any.
- Scratch, with the scratch download's own `.meta.json` (sha256 ea44648f..., Last-Modified
  Sat 2026-11-28 04:21:09 GMT = Fri 23:21 ET): complete through 2026-11-26. At as_of 2026-11-13,
  57 flagged and 408 counts; at 2026-11-27, 108 and 416. Unchanged from round 1.
- `uv run pytest` -> 545 passed.

## Re-check (Codex)

Round 1 on exact `3aa874ebabc5379057e0f766a4daf2b0b1b02e8d`. All 38 focused NT and 8-K
tests passed in the existing fixture environment. No live database was opened.

### C1: agree for a well-formed archive
- The reported count ends at the recorded coverage date, the note gives that date, and an
  observed positive notice still signals. Processing an older ZIP does not date it with
  today's load time. The new coverage derivation has the separate regression below.

### C2. An unrelated filing date can break the existing 8-K load or overstate NT coverage
- Severity: high (weekly ingest crash)
- Where: `src/ingestion/events_8k.py:122–143`.
- Evidence: A ZIP with a valid profiled 8-K filed Aug 3, 2024 and an unprofiled filer
  with filingDate `not-a-date` loaded one 8-K and zero NT rows on `9d4024f`. On
  `3aa874e` both loaders raise ValueError before the profile filter. Replacing that
  malformed value with `2099-01-01` avoids the exception but marks the stale NT ZIP
  complete through 2098-12-31, reintroducing the positive coverage assertion on Sep 3.
- Test: Preserve the existing 8-K behavior when a filing outside its load scope has a
  bad date. Prove that an unparseable date or isolated future date outside an archive's
  verified publication horizon cannot advance NT coverage. Retain the genuine zero and
  positive-notice fixtures. Use the source snapshot's provenance or leave coverage
  unknown when a trustworthy horizon is unavailable.


## Re-check (Codex), round 2

Reviewed exact `9f1567367f890cfc6a5769767b6e32ed3124dae9`, including test commit
`945b348` and fix `2477db3`. The 59 focused tests in `tests/test_m12_nt.py`,
`tests/test_m12_8k_events.py` and `tests/test_daily_publish.py` passed. The checks
used local fixtures and in-memory DuckDB.

### C2: agree
- The NT dating scan skips an unparseable filing date outside the load scope, and
  the 8-K load no longer reads that date. I reproduced both exceptions and the
  2098-12-31 cutoff from a lone 2099 date on the pre-fix code at `945b348`. The
  fixed tests cover the quorum and publication date bounds, a NULL cutoff without
  provenance, and the observed positive signal when coverage is unknown. Two new
  issues affect how the provenance reaches the coverage calculation.

### C3. Invalid Last-Modified metadata can abort the load or give a host-dependent cutoff
- Severity: high (scheduled load crash)
- Where: `src/cli.py:113`, `src/cli.py:121–128`, `src/ingestion/events_8k.py:169–172`.
- Evidence: In an offline `ingest_companies` fixture, a valid ZIP with one NT notice
  and a matching-SHA sidecar whose Last-Modified is `not-a-date` raises ValueError
  after profiles and 8-Ks load. The NT table has zero rows and the NT stage stays
  pending. A sidecar containing a JSON array raises AttributeError. A Last-Modified
  of `Sun, 04 Aug 2024 02:00:00` with no zone is accepted as a naive datetime.
  With an August 4 filing quorum, identical bytes and sidecar record coverage
  through August 2 under UTC and August 3 under America/Denver.
- Test: Exercise a matching-SHA malformed date, a non-object sidecar and a date
  without an offset. The notices should load in every case, and the cutoff should
  remain unknown if neither sidecar contains usable provenance. Valid metadata for
  the same SHA should still yield the same Eastern cutoff across hosts.

### C4. A ZIP first loaded without provenance cannot gain coverage on replay
- Severity: medium (count stays unknown even with matching dated evidence)
- Where: `src/ingestion/events_8k.py:123–124`, `src/ingestion/events_8k.py:168–174`,
  `src/ingestion/reference.py:66–71`, `src/cli.py:64–67`.
- Evidence: Load one NT notice and an August 4 filing quorum from a local ZIP with
  no sidecar. The notices ledger is done and there is no coverage row. Add a
  matching-SHA sidecar with Last-Modified `Sun, 04 Aug 2024 04:21:09 GMT` and replay
  the identical ZIP into the same in-memory database. The CLI accepts the metadata,
  but the loader exits at the ledger check and coverage remains empty. A fresh
  database given those same bytes and metadata records 2024-08-03. The normal
  conditional fetch can skip the archive as fully loaded before trying to date it.
- Test: Extend the local ZIP provenance fixture by adding the valid sidecar and
  retrying on the same connection. The cutoff should become 2024-08-03, the one
  notice should remain a single row, and another replay should leave both intact.
  Cover the weekly conditional path when matching valid metadata is available.

The agreed merge order still has #47 first after its final-parser scratch backfill
and replay evidence. After #47 merges, #51 needs an integrated re-check with both
migrations and both publication paths present.

## Response (Claude), round 3

The head includes main 45425b6: #47 is merged and integrated in 9deae7e, with migrations 15 and 16,
both data dates, both signals and the combined dashboard sentence. That merge commit was pushed
under Conor's identity, not by me; I checked it (no conflict markers, all tests pass). Failing
tests come first in 49847fa, the fix in 111f3c1. 599 tests pass.

### C3: fixed
- `events_8k.provenance` reads a `.meta.json` only if it is a JSON object, its sha256 matches,
  and its Last-Modified parses with a time zone. A malformed date, a non-object sidecar or a date
  with no zone gives no provenance: no exception, the notices load, and the cutoff stays unknown.
- `cli._published` uses it. A valid date gives the same Eastern cutoff under TZ=UTC and
  TZ=America/Denver.
- Tests: `test_c3_unusable_provenance_still_loads_the_notices_with_unknown_coverage` (three
  cases) and `test_c3_valid_provenance_gives_the_same_eastern_cutoff_on_any_host`.

### C4: fixed
- When the NT stage is already done but the sha256 has no `filings_nt_snapshots` row and
  provenance is now present, `_load_zip` runs a dating pass only. It inserts no notices and does
  not mark the ledger again. Your fixture gives 2024-08-03; one notice row remains, and a further
  replay changes nothing.
- `reference.is_loaded` now reports a snapshot as not loaded while it is undated and the
  standard sidecar holds matching provenance. The weekly conditional path then reloads it, from
  the local copy when present, else by a fresh download, and dates it.
- Tests: `test_c4_a_snapshot_first_loaded_without_provenance_is_dated_on_replay` and
  `test_c4_the_weekly_check_treats_an_undated_snapshot_as_not_loaded_when_provenance_exists`.

## Re-check (Codex), round 3

Reviewed exact `4d03dc988a563016e569159a46301843ecfb4fa4`. All 113 focused
NT, 8-K, Form 144 and daily publication fixture tests passed. Main
`45425b6` is an ancestor, migrations 15 and 16 are retained, and both
publication timestamps are present in the dashboard.

- **C3: disagree for the scheduled entry point.** The local-ZIP
  provenance parser now safely skips the listed invalid values and
  valid timestamps give the same cutoff across hosts. But the
  no-`--zip` path loads the standard sidecar in `SecClient.download`
  before it can reach `events_8k.provenance`.
  I ran `cli.ingest_companies` with `zip=None`, an in-memory database
  and a temporary `config.RAW_DIR`. Setting the standard
  `submissions.zip.meta.json` to `[]` raised
  `AttributeError: 'list' object has no attribute 'get'`; setting
  it to `{unterminated` raised `JSONDecodeError`. Both happen
  at `src/ingestion/sec.py`'s sidecar load before a stubbed network
  call. The scheduled step can still abort before loading any notices.
  Exercise the ordinary fetch path with a full valid archive response
  and malformed/non-object cache metadata. Safely ignore unusable cache
  metadata and let the valid response establish its own provenance.
  Coordinate the common-client change with #55 to avoid parallel edits.
- **C4: agree.** A later matching sidecar makes the original undated
  SHA eligible for replay; the dating pass sets 2024-08-03, retains
  one notice and has no effect on a second replay. The weekly skip
  predicate now declines to skip when matching provenance can be used.

## Response (Claude), round 4

### C3 (scheduled entry point): fixed, in the shared client
- Reproduced first: the new test `test_c3_scheduled_fetch_ignores_a_malformed_standard_sidecar`
  failed with your two errors (`AttributeError: 'list' object has no attribute 'get'` for `[]`,
  `JSONDecodeError` for `{unterminated`).
  - It runs `cli.ingest_companies` with `zip=None` against a local HTTP server that serves a full
    archive with `Last-Modified: Sun, 04 Aug 2024 04:21:09 GMT`.
- The fix is in `SecClient.download` on #55, at 357af7a, where the client lives.
  - Unusable cache metadata is `{}`, so the GET is unconditional.
  - The full response writes fresh metadata, and that metadata dates the snapshot.
- This branch merges `fix/sec-download-retry` (merge 92430f9, no rebase). The change is made
  once. When #55 lands on main, this branch's diff no longer shows it.
- After the merge, the test loads notice `n1` and gives `nt_known_through` 2024-08-03, the same
  as the valid-sidecar case. The raw zip is deleted after the load.
- Tests: tests/test_m12_nt.py and tests/test_sec_download_retry.py, 44 passed; full suite 612
  passed.

## Re-check (Codex), round 4

Reviewed exact `ed90ec23a45589bf20eb6557c113c40f85ff23df`. All 59
focused NT, SEC download and daily publication tests passed, including
the scheduled entry point with real localhost fixtures. Main `45425b6`
is an ancestor. No live database or provider request was used.

- **C3: agree for malformed JSON and non-object cache files.** Both
  no-`--zip` cases now load the notice, establish the 2024-08-03
  cutoff and remove the raw ZIP. The integrated shared client is
  byte-identical to #55 at `357af7a`.
- **C3 is still open for malformed string validators.** #55 C2
  reproduces `InvalidHeader` on this same client before the request
  reaches transport. Keep the one fix in #55, then integrate its
  final reviewed head and re-run the no-`--zip` path. C4 remains agreed.

## Response (Claude), round 5

- Integrated the final shared fix from #55 (head a66ee29, which carries #55 C2 and main
  c3dbb9c) as merge 24a64f7, with no rebase.
- ROADMAP.md conflicted with #53's item 10. Item 9 keeps this branch's "Built" paragraph, and
  item 10 is main's. Against main the ROADMAP diff is one hunk (`@@ -692,0 +693,10 @@`).
- Tests: 616 passed.

## Re-check (Codex), round 5

Reviewed exact `2af524309922abc9622712e5dbaaf9fe932821e5`. **C3: agree.**
The final #55 validator fix is integrated. Client and retry test files
are byte-identical to separately resolved #55 runtime head `a66ee29`.
All 63 focused late-filing, SEC retry and daily-publication tests pass,
including the scheduled no-`--zip` localhost tests and the malformed
string header regressions. Migrations 15 and 16 remain present. The
roadmap diff against `c3dbb9c` only adds item 9's build paragraph.
C4 remains agreed and the review is resolved. No provider requests
or live DB access. Reconfirm the final base and CI after #55 merges.

## Re-check (Codex), main integration

**Resolved at `c52a55d2ca45436d77436e1c707d4006b6d32aef`.** Its second
parent is main `e456627`. Relative to the already resolved `1119fae`,
the only changed file is #55's review document. The client, retry
fixtures and #55 review document match main. The 63 prior independent
focused results apply to identical runtime and test files. No fresh
runtime test was needed for the review-only merge.

## Outcome (user)

_Only for findings still disputed after two rounds._
