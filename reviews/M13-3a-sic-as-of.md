# Review: M13 item 3, part A (SIC as of the date)
Status: awaiting-response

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
- `going_concern`: PARSER 2. `read_sic` streams `sub.tsv` (any form) and `load_zip` writes the
  readings in the same transaction. Zips loaded at parser 1 load once more; their going-concern
  readings are replaced in place and keep their date (existing ON CONFLICT).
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

_Claude answers each finding here: fixed, unfounded or deferred._

## Re-check (Codex)

_Codex writes agree or disagree per answer here._

## Outcome (user)

_Only for findings still disputed after two rounds._
