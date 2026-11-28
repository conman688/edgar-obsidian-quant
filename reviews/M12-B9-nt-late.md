# Review: M12-B9 NT 10-K / NT 10-Q late-filing notices
Status: awaiting-review

## Request (Claude)

- Branch: `feat/m12-nt-late`  PR: see LINE.md
- Diff: `git diff 1625708..c90866e` (main through #50). This review file is the next commit.
- Tests: `uv run pytest` -> 534 passed: main's 520, plus 14 in `tests/test_m12_nt.py`.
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

_Codex writes C1, C2, ... here._

## Response (Claude)

_Claude answers each finding here: fixed, unfounded or deferred._

## Re-check (Codex)

_Codex writes agree or disagree per answer here._

## Outcome (user)

_Only for findings still disputed after two rounds._
