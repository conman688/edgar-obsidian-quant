# Review: M13 step 5, rebuild header-only quarters from EDGAR's daily index
Status: resolved (self-review, Claude; Codex out until about 2026-12-09)

## Request (Claude)

- Branch: `feat/daily-index-fallback`
- Diff: `git diff bded60c..feat/daily-index-fallback`
- Tests: `tests/test_daily_index.py` (11 new), `tests/test_header_only_index.py`,
  `tests/test_m13_nt8k_index.py`, `tests/test_m12_13dg.py`, `tests/test_m12_form144.py`: all
  passed locally. The full suite runs on CI.

### Why
- The user, 2026-12-08: stop waiting for SEC and rebuild 2012q2-q4 from the daily files ("Yes").
- SEC serves 2012q2-q4 `form.gz`, `form.idx`, `master.gz` and `company.gz` header only since
  2026-12-05 (still 214, 218 and 217 bytes for `form.gz` on 2026-12-08). The daily-index form
  files of those quarters are whole: one per EDGAR business day, last changed by SEC in 2014-2017.

### What changed
- `src/ingestion/daily_index.py`: `rebuild(client, quarter, now)` builds a quarter's form.idx from
  the daily form files of the quarter and the next one, keeping each line dated in the quarter
  once, and renders it as a quarterly form.idx.
  - Proof per file: ETag equals the MD5 of the file as stored; Content-Length and the gzip trailer
    of a gzipped transfer; the gzip trailer of an `.idx.gz` file; every line parses.
  - Proof per quarter: a daily file for every EDGAR business day of both quarters (through
    yesterday for a next quarter still running), except `CLOSED` (2012-12-24, Executive Order
    13631; 214 filings dated that day are in the 2012-12-26 file). A quarter not ended is refused.
- `form_index.EmptyIndex` (a `ValueError`): the header-only refusal from #97, now typed.
- `ingest nt8k-index` and `ingest 13dg`/`144` (`_ingest_indexed`): on that refusal they rebuild
  from the daily index; any other refusal fails the quarter as before.
- `nt8k_index`: `check_lines` split out of `verified_text`; `load_rebuilt`; `EmptyQuarter`.
  Migration 29 adds `nt8k_quarters.source` ('full-index' default, or 'daily-index'). A rebuilt
  quarter is not "read through", so a later ingest loads SEC's quarterly file once it is whole.

### How to verify (live, network only, no DB; 2026-12-08)
- Rebuilt against the whole quarterly files, by `form_index.parse_form_index` keys:
  - 2011q4: NT/8-K quarterly 20,611, rebuilt 20,616, missing 0, extra 5; SC 13D quarterly 2,589,
    rebuilt 2,594, missing 0, extra 5.
  - 2012q1: NT/8-K 21,314 / 21,320, missing 0, extra 6; SC 13D 2,954 / 2,957, missing 0, extra 3.
  - The extra lines are filings SEC has since removed: all 82 NT/8-K and SC 13D/13G extras of the
    two quarters answer 403 at SEC; the 4 fetched directly 404.
  - Newest line equals the quarterly file's (2011-12-30, 2012-03-30).
- Rebuilt 2012q2: 127 files, NT/8-K 23,169, SC 13D 2,623, newest 2012-06-29.
  2012q3: 124 files, 19,265 and 2,308, newest 2012-09-28. 2012q4: 122 files, 20,881 and 2,780,
  newest 2012-12-31.

### Where bugs are most likely
- A removed filing listed by the rebuild: in nt8k_check it is a listed pair never matched, so a pick
  whose window holds it reads unknown (never a false yes or no); the 99% bar is not near (about
  0.03% of lines). In 13dg the filing fetch records its 404 as skipped (existing behaviour).
- A late-dated filing first disseminated after the next quarter (2 SC 13G/A lines in 2012q1, filed in
  2015) is missing from a rebuild. SC 13G is not loaded by 13dg; for NT/8-K none was missing in
  either control quarter.
- Migration 29 runs on live at the first connect after deploy (the daily), like migration 28.

### Known gaps
- 13dg/144 quarter tables have no source column; the rebuild is visible only in the ingest log.

## Findings (self-review)

- S1, fixed: `daily-index` quarters were treated as read through and never re-read; now they are
  re-read so a restored `form.gz` replaces the rebuild (test
  `test_a_rebuilt_quarter_is_read_again_so_a_restored_form_gz_replaces_it`).
- S2, fixed: the header search matched "by Form Type" in the Description line; it now anchors on the
  column line (caught by the first test run).
- S3, fixed: a 62-character company name ran into the CIK when rendered; the rendered line keeps a
  space after the name and the CIK.

## Next (needs the user's yes)
- Live: `ingest nt8k-index --since 2012q2 --until 2012q4` and `ingest 13dg --since 2012q2 --until
  2012q4`, then check `nt8k_quarters`, then the yes for the step 5 DB copy.

## Live run and fix (2026-12-08, #117 deployed at 6aeb21f; the user's yes for the 2012q2-q4 ingests)

- `ingest nt8k-index --since 2012q2 --until 2012q4` under the run lock: 2012q2 23,169 lines (127 daily
  files), 2012q3 19,265 (124). 2012q4 failed and rolled back on a duplicate key: an 8-K listed in two
  daily files with two dates. `ingest 13dg` did not run. Log:
  ~/edgar-obsidian-quant-checks/daily-index-ingest-2026-12-08/.
- S4, fixed (branch `fix/daily-index-redated`): EDGAR lists a filing again when its date is corrected.
  The rebuild now keeps each (form, CIK, path) once, as the latest daily file lists it. Checked on the
  whole quarterly files: all 16 re-dated filings of 2012q1 carry the later date there; with the rule,
  2011q4 and 2012q1 have no date difference and nothing missing but the 2 known 2015 amendments.
  Rebuilt 2012q2 and 2012q3 are unchanged (23,169, 19,265); 2012q4 is 20,875 with 0 duplicate
  (accession, CIK) pairs.
- The extra lines, fetched with GET (HEAD answers 403 at SEC for any path): 2011q4 15 and 2012q1 51
  across NT/8-K and SC 13D/13G, all 404. The earlier "403" figures were HEAD answers.
