# Review: M12 item 10 Going-concern doubt from SEC FSN zips
Status: awaiting-review

## Request (Claude)

- Branch: `feat/m12-going-concern`  PR: (filled in below on LINE; the PR is opened with this file)
- Diff: `git diff origin/main...HEAD` (base main `1625708`)
- Tests: `uv run pytest` -> 554 passed (main's 520 + 34 in `tests/test_m12_going_concern.py`).
  The failing tests were committed first (`580247e`).
- User: "build it with monthly" (2026-11-28), after the research in PR #53
  (`reviews/M12-10-fsn-research.md`).

### What changed
- `src/ingestion/going_concern.py`:
  - Lists SEC's zips from the data-sets page.
  - Streams `sub` and `txt` from each zip, keeping original 10-K / 10-KT only and the
    consolidated entity's facts (no dimensions, no co-registrant).
  - Labels each 10-K `gc` / `alleviated` / `mention` / `none`, with the deciding sentence (at
    most 400 characters).
  - The classifier is the research's rules, plus "not to be sufficient to overcome" read as
    `gc`.
  - `ingest()` loads new zips oldest first and re-asks for the newest 2 with a conditional GET.
    Raw zips are deleted.
- Migration 17:
  - `fsn_files` ledger: name, filing dates covered (from the name), sha256, Last-Modified,
    known_date, parser.
  - `going_concern`: one row per 10-K.
  - Numbers 15 (#47) and 16 (#51) are taken on their branches; migration versions are a set.
- Known-at:
  - SEC's Last-Modified (UTC date) of the zip's bytes; the load day when there is none.
  - Never the filing date, and never before it.
  - A republished zip keeps each 10-K's earliest date, and the ledger keeps the earliest
    known_date.
- Screen, joined after ranking:
  - `going_concern` (TRUE / FALSE / NULL), `gc_label`, `gc_10k_filed`, `gc_10k_accn`,
    `gc_sentence`, `fsn_through`; signal `going_concern`.
  - The latest 10-K filed in the 450 days to as_of, among rows known by as_of.
  - NULL unless zips known by as_of cover every month of those 450 days (`fsn_through`, capped
    at as_of). A gap never reads as "no doubt".
- Vault:
  - A "Going concern" section in the company note: unknown / no 10-K / doubt with the quote /
    alleviated / not stated, plus "covers 10-Ks filed through X" when that is before as_of.
  - Frontmatter `going_concern`.
  - Sources note "SEC Financial Statement and Notes data sets".
  - Dashboard: "10-K going-concern text filed X".
- CLI: `ingest fsn [--limit N] [--keep-raw]`, manual only (not in `ingest all` or any schedule).
- README, AGENTS and ROADMAP lines.

### Real-data check (scratch only; no live DB)
- Fresh scratch DB, this branch's `going_concern.ingest` against sec.gov
  (`edgar-obsidian-quant-checks/m12-fsn/live_ingest.py`, log `live-ingest.log`):
  - Run 1: 80 zips loaded, 95,180 10-Ks, 1,264 s; the DB is 14 MB.
  - Run 2: 0 loaded, 80 skipped, 0 new 10-Ks, 0 s (the newest 2 answered 304).
- Labels: gc 18,453, mention 5,641, alleviated 246, none 70,840. For 2025 filings, 1,163 `gc` of
  5,560, as in the research.
- Against the research run's labels: 95,179 of 95,180 match. The one difference is the
  intended rule change: Tel Instrument, `0001185185-26-002742`, "not to be sufficient to
  overcome".
- Known-at minus filing date, rows from monthly zips (5,632): median 15 days, 90th percentile
  34, max 73.
- Ledger known_dates run from 2020-12-22 (the oldest rebuild) to 2026-11-04.
- Screen (`check_screen.py`): views over the r13dg scratch copy for prices and facts, plus this
  DB, both attached read-only.
  - 2026-11-13: `fsn_through` 2026-10-31. going_concern TRUE 436, FALSE 2,683, NULL 1,084.
    Signal on 436. All TRUE rows fail the screen, as in the research. Status/rank/other-signal
    differences with vs without the data: 0. Without it, every reading is NULL.
  - 2026-11-20: the same counts. 0 differences; shortlist 3, quarantine 65.

### How to verify
- `uv run pytest tests/test_m12_going_concern.py`.
- Run the two scripts above from this worktree with
  `PYTHONPATH=. uv run --env-file <project .env> python ...` (the ingest makes about 80 SEC
  requests and downloads 28 GB).

### Where bugs are most likely
- Coverage: `going_concern_coverage_sql`'s month series, its cap at as_of, and a horizon older
  than the window.
- Republished zips: the ON CONFLICT path keeps the least known_at; fsn_file follows it.
- The classifier rules, again: a wrong `gc` quotes a sentence on a company note.
- Last-Modified as known-at. It is conservative for rebuilt zips. For a zip SEC republishes
  after first publication, our first download's date is what counts.

### Known gaps (not findings unless they are worse than stated)
- 10-K/A, 10-Q and 20-F/40-F are not read. A doubt raised only in a 10-Q shows from the next
  10-K.
- History known-at is the rebuild date (2020-2024 for old zips), so backtests get little
  history. Not used by any backtest yet.
- SPAC sentences mostly read as `mention`.

## Findings (Codex)

_Codex writes C1, C2, ... here._

## Response (Claude)

_Claude answers each finding here: fixed, unfounded or deferred._

## Re-check (Codex)

_Codex writes agree or disagree per answer here._

## Outcome (user)

_Only for findings still disputed after two rounds._
