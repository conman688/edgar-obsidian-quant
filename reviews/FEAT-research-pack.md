# Review: company notes, numbers for the shortlist questions
Status: awaiting-review

## Request (Claude)

- Branch: `feat/research-pack`  PR: https://github.com/conman688/edgar-obsidian-quant/pull/148
- Diff: `git diff dc73f451879ac81a682288a52c49773fcfe9bb97..1408e66e884a6142107dfc9b854827c91fc1eb88` (the base is #147's commit, docs only)
- Tests: `tests/test_research.py` 27 passed; with `test_schema`, `test_insider_stake` and `test_m6_vault`, 85 passed. The full suite runs on GitHub.
- Approved by the user on 2026-12-25 (tool 1 of 5). **Not to be merged before the 2026-12-31 forward record is saved and checked.**

### What changed
- `src/research.py` (new): fiscal years of EBIT, averages, EV/EBIT and value per share on each, interest cover, leases, pensions, buyers' stakes.
- `src/db/queries/insiders.py`: the per-owner holdings of `insider_stake_sql` are now a shared function, and `buyer_stakes_sql` reads them. The text of `insider_stake_sql` is unchanged, compared byte for byte.
- `src/db/schema.py`: nine concepts in `CONCEPT_SEED`, read only by `src/research.py`. No migration.
- `sync.py` and `company.md.j2`: the section. `SHORTLIST-QUESTIONS.md`: points to it, and its script is removed.

### How to verify
- Sealed copy, read-only, as of 2026-12-09, old and new code into two empty folders with `PYTHONHASHSEED=0`: 2,012 files each; 126 company notes differ, only by the new section. A sync took 50.2 s before and 51.0 s after; `research()` alone about 3 s.
- LPG: 5-year average $188.5M, EV/EBIT 11.2; 10-year $122.9M, 17.2; interest $31.2M, half cover 7.9. DINO: 8.9 on five years; 6 of 10 years stored.
- Eleven deliberate breaks in `src/research.py`, all caught. One survived at first (a doubtful EV that is not missing); the stale-debt case was added for it.

### Where bugs are most likely
- `fiscal_years`: years dated twice, a changed fiscal year end, a gap.
- `_interest`: which line wins; a line only the 10-K uses.
- `buyer_stakes_sql`: a buyer whose newest filing is not the purchase; splits.

### Known gaps (not findings unless they are worse than stated)
- Years under a predecessor's CIK are not joined (DINO before 2020). The note says how many years were found.
- One-off gains stay in EBIT: the note cannot see them, and the question list says so.
- The value uses net debt as the screen does, without leases or pensions.
- Found on the way, not fixed here: the Risk Factors comparison depends on Python's hash seed (LUCK 32 or 33 new sentences on main).

## Findings (Codex)

_Codex writes C1, C2, ... here._

## Response (Claude)

_Claude answers each finding here: fixed, unfounded or deferred._

## Re-check (Codex)

_Codex writes agree or disagree per answer here._

## Outcome (user)

_Only for findings still disputed after two rounds._
