# Review: M13 item 10 fix 5, NT/8-K quarter gate counts unlisted pairs
Status: resolved

> Self-review by Claude (Codex out of usage until about 2026-12-09). Not independent: Codex can
> recheck later.

## Request (Claude)

- Branch: `fix/m13-nt8k-unlisted-gate`  PR: https://github.com/conman688/edgar-obsidian-quant/pull/106
- Diff: `git diff origin/main..fix/m13-nt8k-unlisted-gate`
- Tests: `uv run pytest` (full suite, local) and CI

### What changed
- `reports/m13-nt8k-plan-2026-12-04.md`: a dated amendment (2026-12-06), committed before the
  code. A quarter also fails when its unlisted pairs are more than 1% of listed plus unlisted, so
  an empty index (|I| = 0) passes only with no unlisted pair.
- `src/nt8k_check.py`: `MAX_UNLISTED_PCT = 1` in `_quarter_checks`. Unlisted pairs count only
  when filed before the quarter's read bound (`nt8k_quarters.indexed_at`). Module docstring.
- `tests/test_m13_nt8k_index.py`: 5 tests.
  - A quarter that lists nothing, with a loaded 8-K and NT unlisted: fails for both sources.
  - 1 of 100 unlisted passes; 2 of 100 fails.
  - A month whose window touches such a quarter is unknown.
  - An 8-K filed after the quarter's read bound is not unlisted (self-review C3).
- ROADMAP M13 item 10, fix 5: the record.

### How to verify
- `uv run pytest tests/test_m13_nt8k_index.py` should print 63 passed.
  - Before the code, 3 of the first 4 new tests failed; the 1% case passed already. The C3 test
    failed against the first draft (unlisted 1, pass False).
- Live, read-only, 2026-12-06, old rule against new:
  - 0 of 128 checks fail under either rule, and no quarter has an unlisted pair before its bound.
  - `source_coverage` over 2012-01-31 to 2026-10-31 is unchanged: `late_filing` has 11 unknown
    months and `8k_red_flag` 20.
  - The header-only 2012q2-q4 bytes have their bound at the quarter's first day. So their months
    were already unknown, and the 13,390 unlisted 8-Ks did no harm.

### Where bugs are most likely
- The denominator: U is counted by the loaded pair's filing quarter, and I by the index quarter.
  A pair filed on a quarter's last day and listed in the next quarter is listed, so it is not in U.
- The read bound: U uses `filed < indexed_at`, the same day the index's coverage ends.
- Integer arithmetic at the boundary: `100 * u <= 1 * (n + u)`.

### Known gaps (not findings unless they are worse than stated)
- SEC still serves 2012q2-q4 `form.gz` header only (214 to 218 bytes). Until it restores them,
  neither index source is known on every month, so step 5 cannot test them. The bound rule
  already showed that; this change does not alter it.

## Findings (Codex)

> Round 1, written by Claude in Codex's place (self-review).

- **C1 (check).** Could a quarter that is fine today now fail on a few unlisted pairs, for example
  8-Ks filed after the index was read?
- **C2 (question).** Is a stricter gate allowed after the plan was reviewed?
- **C3 (bug, high).** The first draft counted every loaded pair as unlisted, whatever its date.
  The live 2026q4 index was read 2026-12-05, and the daily loads 8-Ks after that. Within days
  2026q4 would pass 1% unlisted and fail, making 2026-10-31 unknown for `8k_red_flag`, so the
  source would never be tested.

## Response (Claude)

- **C1 fixed with C3.** Unlisted pairs now count only before the read bound. Live, no quarter
  has an unlisted pair. If one ever failed, its months would be unknown, never a false known.
- **C2 fixed by order.** ROADMAP item 10 requires a dated amendment first. It is committed before
  the code (6ddb4cf, corrected for C3 in the next commit), with no return computed.
- **C3 fixed, test first.** `test_a_pair_filed_after_the_quarters_read_bound_is_not_unlisted`
  failed against the first draft (unlisted 1, pass False). The plan amendment was corrected
  before the code, and its live numbers re-measured.

## Re-check (Codex)

> Self re-check by Claude: C1 to C3 agree. Codex may re-check from 2026-12-09.

## Outcome (user)

_Only for findings still disputed after two rounds._
