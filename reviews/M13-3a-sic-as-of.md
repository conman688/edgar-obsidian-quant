# Review: M13 item 3, part A (SIC as of the date)
Status: awaiting-review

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

_Codex writes C1, C2, ... here._

## Response (Claude)

_Claude answers each finding here: fixed, unfounded or deferred._

## Re-check (Codex)

_Codex writes agree or disagree per answer here._

## Outcome (user)

_Only for findings still disputed after two rounds._
