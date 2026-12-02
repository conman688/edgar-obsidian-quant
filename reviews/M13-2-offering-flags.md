# Review: M13 item 2 (S-3 / 424B offering flags)
Status: awaiting-review

## Request (Claude)

- Branch: `feat/m13-2-offering-flags`  PR: https://github.com/conman688/edgar-obsidian-quant/pull/74
- Diff: `git diff 58ffb8d..HEAD` (main 58ffb8d is merged in; the code commit is e8d2546)
- Tests: `uv run pytest` -> 924 passed (28 min, before main was merged in);
  tests/test_m13_offering_flags.py 11 passed.

### What changed
- Migration 21: `filings_offering`, with the same layout as `filings_nt`.
- `events_8k.load_offering_zip` loads S-3, S-3/A, S-3ASR and 424B1-424B8 from submissions.zip
  (recent and paged), under its own ledger stage `filings_offering`. 424A, S-1, S-8, S-3D and
  S-3MEF are left out.
- `ingest companies` runs it after the NT stage, and `reference.is_loaded` now also needs this
  stage, so the live snapshot loads once more after deploy (a weekly step, no new download
  source).
- `offering_coverage_sql`: the snapshot's date comes from `filings_nt_snapshots` (the same bytes,
  dated by the NT stage). It counts only where the ledger says this stage loaded those bytes. A
  snapshot dated by NT whose offering stage never ran is no coverage.
- `offering_sql`: per company, filings known by as_of (filed <= as_of).
  - `shelf_90d` and `prospectus_90d` are counted over the 90 days to `offering_known_through`, so
    a count is never run past the snapshot. They are NULL without coverage.
  - `offering_last_filed` and `offering_last_form` are shown whatever their date.
- Signals `shelf_activity` and `prospectus_activity` mean one filed in (as_of - 90, as_of], the
  same window as `late_filing`. They come from the form only, per your prep: a form cannot tell
  equity from notes, an ATM from a one-off offering, or an issuer sale from a resale.
- Joined in `informational_sql` after ranking, so no filter, status, rank or shortlist changes
  (tested against `rank_sql` alone). Shown in the company note's frontmatter and as one note line.
- AGENTS and README invariants gain one line each.
- Three existing 8-K/NT tests now load the fourth stage before asserting `reference.is_loaded`.

### How to verify
- `uv run pytest tests/test_m13_offering_flags.py tests/test_m12_nt.py tests/test_m12_8k_events.py`.

### Where bugs are most likely
- Reusing the NT stage's dating for the offering stage (same sha256, coverage only when both ran).
- The day-90 boundary: 2024-06-05 is out on 2024-09-03, as for `late_filing`.

### Known gaps (not findings unless they are worse than stated)
- No return study after a 424B (the plan's second measure); your volume table stands as the
  volume measure.
- Not deployed; the live reload of the snapshot happens with the first weekly run after deploy.

## Findings (Codex)

_Codex writes C1, C2, ... here._

## Response (Claude)

_Claude answers each finding here: fixed, unfounded or deferred._

## Re-check (Codex)

_Codex writes agree or disagree per answer here._

## Outcome (user)

_Only for findings still disputed after two rounds._
