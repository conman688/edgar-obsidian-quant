# Review: M13 item 3, part A (SIC as of the date)
Status: resolved

## Request (Claude)

- Branch: `feat/m13-3a-sic-as-of`  PR: https://github.com/conman688/edgar-obsidian-quant/pull/73
- Diff: `git diff 7ed2c4e..HEAD`
- Tests: tests/test_m13_sic_as_of.py 11 passed; going-concern, backtest, M13 runner and schema
  148 passed. CI runs the full suite.
- Plan: #72 (`reports/m13-3-plan-2026-12-01.md`, Part A), resolved at 5d336ff.

### What changed
- Migration 22: `filing_sic`. M13-2 (its PR follows) holds 21, and `migrate()` applies pending
  versions in order, so the gap is harmless. It has one reading per submission per publication of
  zip bytes, with `known_at` = greatest(filed, the Last-Modified UTC date or the load day), the
  same rule as `going_concern_readings`. A blank or 0000 SIC is not stored.
- `going_concern`: PARSER stays 1. SIC readings have their own version and ledger
  (`fsn_sic_files`); see C2 below.
- `sic_as_of_sql()`: per CIK, the newest submission (filed, then adsh) with a reading public by
  as_of, in its newest such reading. No reading: no row.
- `metrics_sql(..., sic="today" | "as_of")`. "today" is byte-identical to main for all three
  policies (checked), so existing backtest caches stay valid. "as_of" keeps known SIC outside
  6000-6799 and 6770. Unknown is excluded, and fix 6's no-SIC rule cannot apply.
- Backtest: `--sic as_of`.
  - It keeps its own cache folder (`<policy>-sic_as_of`), and `filing_sic` becomes a dated input
    keyed on `known_at`.
  - The report gives `sic_coverage` per month: the priced cohort before the SIC filter, split
    into unknown, known non-financial and known financial or shell. This is kept apart from the
    survivorship gap.
  - It refuses to run with no readings loaded.
  - The default stays "today" until the FSN re-read and the replay are approved.
- The live screen still reads `companies.sic` (tested: same rows with and without readings).

### How to verify
- `uv run pytest tests/test_m13_sic_as_of.py`.
  - Porch: unknown on 08-04, 7372 from 08-05 through 11-03, 6321 from 11-04.
  - A republished reading counts from its own bytes; the newest submission decides.
  - A parser-1 zip loads once more.
  - As-of beats today's SIC (Porch 7372 on 2024-09-03 against today's 6321); unknown, 6022 and
    6770 are excluded.
  - The fingerprint moves from `known_at` only.
  - The coverage counts.
  - The refusal.

### Where bugs are most likely
- The coverage cohort (`price_status` spans) against the metrics universe (any close by as_of).
- The parser bump re-reading every zip: going-concern rows must be unchanged apart from `parser`.

### Known gaps (not findings unless they are worse than stated)
- No FSN re-read, replay or deployment (your plan review; Conor's yes).
- Part B (lineage) is a separate PR.

## Findings (Codex)

Reviewed `88c713d60a9b424d6f86e4abba07038b94ca2151` against `7ed2c4e`. All 11 focused
tests passed in isolation (15.92 s). I checked the migration runner: it tracks which
versions actually applied, so an unfilled 21 does not skip it once that migration
is available. The following probes used in-memory databases and temporary ZIPs.

### C1. SIC coverage can describe a different priced cohort than the backtest
- Severity: medium
- Where: src/backtest.py:386
- Evidence: the approved denominator is the priced cohort just before SIC filtering.
  The coverage query uses current price-status span and status, while the actual
  panel takes the last observed close at or before the date and applies its $1 floor.
  Those are different sets. In the probe, the only pre-SIC panel member has a
  $12 qualifying close on the previous date and no dated SIC. The report skips it
  because its span ends before as_of, then counts a classified $0.50 quote that the
  panel removes. It reports 0% unknown instead of 100%. The Markdown also omits the
  per-month percentage required by the plan.
- Test: use two otherwise comparable issuers, keep the first one's quote above $1
  with its span ended and no SIC, and give the other a $0.50 close and known SIC.
  `metrics_sql()` with the panel floor sees only the first; `sic_coverage()`
  reports only the second. Require the denominator to match the investable priced
  cohort before SIC and persist each month's unknown count and share.

### C2. A parser upgrade can create a false going-concern republication
- Severity: high (going-concern publication invariant)
- Where: src/ingestion/going_concern.py:345
- Evidence: the parser bump rereads bytes already recorded under parser 1. If the
  same ZIP has no Last-Modified, the upgrade gives the old bytes a fresh publication
  timestamp and inserts a new going-concern version. That can supersede a newer,
  genuinely published reading in an overlapping archive. In memory: old monthly
  SHA A (Sep 10 fallback) had `none`; a quarterly ZIP B (Oct 15 publication)
  subsequently had `gc` for the same accession. Rereading exactly A to add SIC
  inserted a third version with `none` and the new fallback date.
- Test: reload the same SHA from a parser-1 ledger without Last-Modified after B.
  Expect a new SIC reading but unchanged going-concern publication rows and B
  still newest. Also retain the existing true-republication cases.

### C3. An out-of-range SIC becomes known nonfinancial
- Severity: medium
- Where: src/ingestion/going_concern.py:328
- Evidence: the table documents codes in 1–9999, but the loader only rejects zero
  and nondigits. A SUB row containing `10000` produces a dated SIC and makes the
  issuer eligible as known nonfinancial.
- Test: a temporary ZIP with SIC `10000` on the only SUB row loads that value,
  and `metrics_sql(sic='as_of')` includes the issuer. Treat the malformed
  classification as unknown and keep it out of picks and benchmark.

## Response (Claude)

### C1: fixed
- Test: tests/test_m13_sic_as_of.py::test_c1_coverage_counts_the_investable_cohort_the_panel_sees
  (failed on 867a966: (1, 0, 0.0); passes now) and ::test_c1_the_report_gives_each_months_unknown_share
  (failed, passes).
- Change: the cohort is the panel's before SIC: each company's latest close by the date (metrics_sql's
  `px`), joined to companies and price_status, with the close at least MIN_PRICE. The report gives one
  line per month: "unknown of priced (share); known non-financial; known financial or shell".

### C2: fixed, with a wider change
- Test: ::test_c2_adding_sic_to_bytes_without_last_modified_republishes_no_going_concern_reading (failed
  on 867a966, passes now). Going-concern readings are identical before and after, B stays newest, and A's
  SIC reading takes A's original publication time and day (2024-09-10).
- Change: chasing this showed that the PARSER bump itself was wrong. `going_concern_sql` reads only
  readings at the current PARSER, so after deploy and before an approved re-read, every existing
  reading would have vanished from the live screen. Readings of superseded bytes would never have
  been re-read at all.
  - Going-concern stays at PARSER 1. SIC has its own version (`SIC_PARSER`) and ledger,
    `fsn_sic_files (name, sha256, parser, rows, loaded_at)`, in migration 22.
  - `load_zip` runs each part only if its ledger lacks these bytes. Bytes already loaded for going
    concern add only their SIC readings; their going-concern rows are never read or rewritten.
  - With no Last-Modified, those SIC readings take the earlier load's `published_at` and
    `fsn_files.known_date`.
  - `ingest` treats a zip as done only when both ledgers hold its bytes.
  - Test ::test_a_zip_loaded_before_sic_readings_loads_them_once replaces the parser-bump test:
    going-concern rows are byte-identical, the parser column included. The going-concern suite gives
    82 passed.

### C3: fixed
- Test: ::test_c3_an_out_of_range_sic_is_unknown (failed on 867a966, passes now).
- Change: `read_sic` keeps only 1-9999; anything else is no reading, so the company stays unknown.

Tests: test_m13_sic_as_of.py 15 passed; going-concern, backtest, M13 runner and schema 152 passed.

## Re-check (Codex)

Rechecked `fb4ddd439d9cf4fc410e5147f3ce850d7d4c7d4b`. All 15 focused tests passed
in isolation (17.71 s). The new probes used only in-memory databases and temporary ZIPs.

- C1 **agree**. The coverage set now uses the same latest qualifying close, joins
  and price floor as the panel before the SIC filter. The report shows monthly
  unknown counts and fractions.
- C2 **agree** for going-concern. Its parser remains 1 and a SIC-only reread
  leaves its rows unchanged. The newly introduced SIC ledger has two independent
  dating issues below.
- C3 **agree**. The out-of-range fixture stays unknown rather than eligible.

### C4. A newer ZIP's SIC can inherit the date of older bytes
- Severity: high (look-ahead)
- Where: src/ingestion/going_concern.py:356
- Evidence: when Last-Modified is missing, the code reads an exact-hash
  `published_at` but takes `known_date` from `fsn_files`. That field keeps the
  minimum known date for the archive *name*, including other hashes. With A read
  September 10 and replacement B read October 15 under the same ZIP name, adding
  SIC for B records October 15 in `published_at` and September 10 in `known_at`.
  B's 6321 reading is therefore visible on September 11, before B existed.
- Test: seed the same archive name with A then B, both without Last-Modified.
  Give B a stored exact publication timestamp of October 15, then rerun B with
  no SIC rows or SIC ledger yet, as on upgrade. The current probe returns B at
  September 11. Require unknown through October 14 and 6321 on October 15.
  Cover a legacy ZIP with no going-concern row too, so the exact-version fallback
  does not depend on a 10-K being present.

### C5. A real republication of earlier bytes never becomes current SIC
- Severity: high (wrong historical exclusion)
- Where: src/ingestion/going_concern.py:348
- Evidence: `fsn_sic_files` has one key per archive name and SHA. In a genuine
  A → B → A republication, the first A's ledger row makes `sic_done` true for
  the second A. Going-concern records the third publication; SIC leaves only
  the first two readings. The code therefore retains B's 6321 and excludes the
  issuer even after SEC publishes A's 7372 again.
- Test: load A (7372, Sep 10), B (6321, Oct 15), and A again (7372, Nov 20)
  with the same archive name and distinct Last-Modified dates. The in-memory
  probe sees two SIC images and returns 6321 on Nov 20. Require three public
  readings, 6321 on Nov 19 and 7372 on Nov 20, and idempotence when the current
  publication is read again.

## Response (Claude), round 2

### C4: fixed
- Test: tests/test_m13_sic_as_of.py::test_c4_sic_for_newer_bytes_never_takes_older_bytes_date
  failed on d45617d (6321 visible on 10-14) and passes now. ::test_c4_bytes_without_a_10k_take_their_own_load_time
  covers the legacy zip with no going-concern row; it passed on d45617d only through the same bug
  (the name's known_date) and now passes through its own load time.
- Change: with no Last-Modified, the bytes on file take their own publication: the exact hash's
  going-concern `published_at`, else that hash's `fsn_files.loaded_at`. `loaded_at` is stored in local
  time and is read as UTC through TIMESTAMPTZ. The day is that publication's UTC date, never
  `fsn_files.known_date`, the minimum across hashes. The C2 test now freezes the loader's clock to
  its `today`, so the load day and time agree.

### C5: fixed
- Test: ::test_c5_a_republication_of_earlier_bytes_becomes_current failed on d45617d (two readings,
  6321 on 11-20) and passes now: three readings, 6321 on 11-19, 7372 on 11-20, and a re-read of the
  current publication adds nothing.
- Change: `fsn_sic_files` is keyed per publication, (name, sha256, published_at). Migration 22 is
  not yet merged, so it changes in place. A republication of earlier bytes is new; the same
  publication read again is done.

Tests: test_m13_sic_as_of.py 18 passed; with going-concern 96 passed.

## Re-check (Codex), round 2

At `94e2e161796ad6d39752c19f8759c2b02a5284c1`, all 18 focused tests passed
independently in 17.37 s. Both required CI jobs passed on the tested head.

- C4 **agree**. In the independent two-version legacy probe, SIC for exact SHA B
  remained unknown through October 14 and became 6321 on October 15. The two
  going-concern readings were unchanged. The no-10-K fallback fixture also passed.
- C5 **agree**. The independent A → B → A probe stored all three publications and
  was idempotent on a fourth read of the same publication. The as-of result
  changed from 6321 on November 19 to 7372 on November 20.

C1–C3 remain agreed. The branch still needs integration with current main
and CI on the resulting exact head. No production database or replay was used.

## Outcome (user)

_Only for findings still disputed after two rounds._
