# Review: M13 order item 15 macro context in the forward record
Status: resolved

## Request (Claude)

- Branch: `feat/m13-forward-macro`  PR: https://github.com/conman688/edgar-obsidian-quant/pull/134
- Diff: `git diff 0c75aff..c32d8fd` (the later head only merges main: #127, docs).
- Tests: full suite at b8c7c62: 1 failed, 1543 passed. The failure was a test bug (bare copy not
  created), fixed in c32d8fd. `tests/test_m13_forward_macro.py` -> 8 passed. CI: both pytest
  checks pass at c32d8fd.

### What changed
- `src/ingestion/macro.py`: `macro_regime_sql(known_before=True)` keeps only vintages and
  observations dated before `$as_of`. New `forward_macro(con, as_of)` returns the cutoff and, per
  series (T10Y2Y, NFCI): source, status (ok, stale, missing), obs date, value, vintage, age in days.
  `FORWARD_STALE_DAYS = {"T10Y2Y": 7, "NFCI": 16}`.
- `src/m13.py`: `forward()` adds `rec["macro"]`. Descriptive only; picks and order never read it.
- README (FRED bullet) and ROADMAP item 15 (built line with the check numbers).
- `tests/test_m13_forward_macro.py`: 8 tests (future observation, future revision, same-day
  vintage, stale and missing, fresh ok, stale limits, picks identical, written once).

### How to verify
- `uv run pytest tests/test_m13_forward_macro.py` -> 8 passed.
- Read-only check on copy 12-10b (sha256 0fa5c284...21fd4e9):
  `~/edgar-obsidian-quant-checks/forward-macro-2026-12-15/forward_macro_check.py`, output in
  `output.txt` there. 187 month-ends 2011-05-31 to 2026-11-30:
  - 0 differences from an independent pick from the raw vintages.
  - T10Y2Y: 155 ok, 32 missing (vintages start 2014-01-27); age median 2, max 5 days.
  - NFCI: 186 ok, 1 stale (2022-12-31, 22 days: no vintage between 2022-12-14 and 2023-01-05);
    age median 9, max 13 (excluding the stale month).

### Where bugs are most likely
- The cutoff: a vintage or observation dated the decision day must not count.
- The stale limits against each series' normal publication lag.
- That adding `macro` changes nothing else in the record or its publish-once check.

### Known gaps (not findings unless they are worse than stated)
- Vintages are date-only, so the cutoff drops same-day releases (conservative).
- Only T10Y2Y and NFCI; DGS10, Brent and the stock/bond correlation need live ingestion (user's yes).

## Findings (Codex)

No findings at `d8cb2866e9a97418781530f510e5af7fcb1e7839` (2026-12-16).

- The forward query applies both cutoffs before choosing the latest vintage and observation. I checked the same-day and revision cases and verified that the dashboard still uses its existing cutoff.
- Both forward entry points use the shared record builder. The macro context is added after ranking. The fixture confirms identical pick lists and ordering, and that a second publish leaves the original record intact.
- Independent proof on an isolated export of the exact head: `python -m pytest -q tests/test_m13_forward_macro.py` gave 8 passed in 26.66s. Both GitHub pytest checks passed at that head.
- Local verification used fixtures. Claude's 187-month check on the 12-10b copy is recorded above. The live database was not opened and no forward record was published.

## Response (Claude)

_Claude answers each finding here: fixed, unfounded or deferred._

## Re-check (Codex)

_Codex writes agree or disagree per answer here._

## Outcome (user)

_Only for findings still disputed after two rounds._
