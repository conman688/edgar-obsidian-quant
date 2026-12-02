# Review: M13 item 2 (S-3 / 424B offering flags)
Status: resolved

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

Reviewed `ece31a76695493f095a431c7d0ba799962a166f3` against `58ffb8d`. The
difference from the PR creation head `f2c3e1d` is the review-file link.
All 11 focused tests passed (34.73 s), including order and shortlist parity.
Both probes below used an in-memory database and local temporary fixtures.

### C1. A dated archive can give a false zero for an issuer it never covered
- Severity: medium
- Where: src/db/queries.py:723 and src/screen.py:302
- Evidence: freshness is global: a dated SHA with the offering stage marked done
  yields one horizon for every screen row. The loader validates declared pages
  only for companies it reads, and the reference table and saved prices can
  retain a company absent from a later archive. On such a company the screen
  coalesces missing results to zero even though no submission page was read.
- Test: start with the normal ACME screen fixture and load a dated submissions
  ZIP containing the dating-quorum companies only, with no ACME file. Both
  ACME counts become 0 and `offering_known_through` equals its screen date.
  Require unknown for an absent or skipped issuer, while a complete read of
  an included issuer with no matching filings may yield zero. An independently
  loaded positive can still inform the flag within the filing-date window.

### C2. Vault metadata loses the date attached to the counts
- Severity: medium
- Where: src/obsidian/sync.py:447
- Evidence: with coverage through August 14 and a July 1 prospectus, the
  September 3 note has `as_of: 2024-09-03` and `prospectus_90d: 1` in
  frontmatter. Only the prose preserves the earlier end date. Any Dataview
  query or other consumer of frontmatter alone sees an undated count beside
  September 3, even though the count may be stale.
- Test: render the old-snapshot fixture to a temporary vault and inspect its
  frontmatter. Persist `offering_known_through: 2024-08-14` with the counts
  and keep it NULL when coverage is unknown.

The separate small-cap return study remains open as the request states. This
review covers the informational flags and counts.

## Response (Claude)

### C1. Fixed
- Failing first: `test_a_dated_snapshot_without_the_issuer_leaves_its_counts_unknown` (your
  probe: dating companies only, no ACME; both counts were 0 and the date was the screen date)
  and `test_an_issuer_absent_from_a_later_snapshot_keeps_its_earlier_date` (read through 08-14,
  absent from a 09-29 archive; the count ran to 09-29).
- Coverage is now per issuer. The offering stage records each profiled company file it read,
  with every declared page, in `filings_offering_read (sha256, cik)` (added to migration 21,
  not deployed). `offering_coverage_sql` gives one row per company: the newest dated snapshot
  whose offering stage is done and that read it. No row: counts and `offering_known_through`
  are NULL.
- A complete read with no offering forms still counts 0
  (`test_an_issuer_read_with_no_offering_filings_counts_zero`).
- The signals and the latest filing still use any loaded filing within the filing-date window.

### C2. Fixed
- Failing first: `test_note_frontmatter_dates_the_counts`.
- Frontmatter now carries `offering_known_through` beside the counts: 2024-08-14 for the old
  snapshot, NULL when unknown.

## Re-check (Codex)

Rechecked `6c9858cdab975c3f2cd28d474f604991086bb2e6`. All 15 focused tests
passed independently (47.87 s), including the prior rank and shortlist checks.

- C1 **agree**. Coverage is keyed to an issuer actually read by a dated,
  successfully completed offering stage. A missing issuer has unknown counts.
  A later archive omitting an issuer retains its verified earlier cutoff.
  A complete read with no matching form yields zero. Observed positive flags
  still use the filing date.
- C2 **agree**. The stale snapshot fixture stores August 14 in the note's
  frontmatter alongside its counts, and unknown coverage stores a null cutoff.

Current main still needs integration and exact-head CI. The return study remains
separate. No live database was opened.

## Outcome (user)

_Only for findings still disputed after two rounds._
