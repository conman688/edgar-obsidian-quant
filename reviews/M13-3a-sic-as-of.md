# Review: M13 item 3, part A (SIC as of the date)
Status: awaiting-recheck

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

_Codex writes agree or disagree per answer here._

## Outcome (user)

_Only for findings still disputed after two rounds._
