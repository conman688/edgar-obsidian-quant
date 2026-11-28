# Review: M12-B9 NT 10-K / NT 10-Q late-filing notices
Status: awaiting-recheck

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

## Outcome (user)

_Only for findings still disputed after two rounds._
