# Review: ROADMAP item 10, tests that cannot fail: tied companies in the invariance tests
Status: resolved

Self-review by Claude, not independent: Codex is out of usage until about 2026-12-09 and the user
asked Claude to do the reviews (2026-12-05). Codex may recheck it later.

## Request (Claude)

- Branch: `fix/tests-that-cannot-fail`  PR: https://github.com/conman688/edgar-obsidian-quant/pull/102
- Diff: `git diff 9981e7c..HEAD` (tests and docs only)
- Asked for by the user, 2026-12-06: "Do the test fix next".
- Red (edgar-obsidian-quant-checks/before-month-end/tied-red.txt): with a deliberate leak in
  `informational_sql` (rank by the count of M12/M13 sources with data, then ev_ebit, cik), main's
  ten invariance tests pass 10 of 10; the new ones fail 9 of 10. M10's passes because the mutation
  reads no M10 data. A first, weaker mutation (any source present) did not move ACME, because every
  tied company had insider-flow rows; recorded in the same file.

### What changed
1. `tests/test_m4_screen.py`: `TIED` (CIK - 1 "AAA", CIK + 1 "ZZZ", same metrics and a buy each),
   `add_tied`, `screen_list` (rows in the screen's order as (cik, rank, ...), a list), and
   `assert_screen_unchanged` (with and without the data equal, and ranks 1, 2, 3 by CIK).
2. The nine tests (8-K, 13F, 13D/G, Form 144, going concern, NT, short interest, insider sells,
   offerings) and M10's use them. Insider sells drops its own untied BETA (CIK + 1).
3. `screen_rows` asserts no ticker repeats, so a fan-out join can no longer hide behind the dict.
4. `tests/test_prices.py`: the fixture's "GONE / Delisted Co" is "NODATA / Unpriced Co", a listed
   company with no price rows; `tickers` is SEC's current list and never holds a delisted name.
5. ROADMAP item 10: the bullet marked done; `SecClient._send`'s status tests came with #99.

### How to verify
- `uv run pytest tests/test_m12_8k_events.py tests/test_m12_13f.py tests/test_m12_13dg.py
  tests/test_m12_form144.py tests/test_m12_going_concern.py tests/test_m12_nt.py
  tests/test_m12_short_interest.py tests/test_m12_insider_sells.py tests/test_m13_offering_flags.py
  tests/test_m10_related_party.py -k "never_change or status_rank"`: 10 passed.
- Full suite: the two required CI jobs (every `screen_rows` caller now checks for duplicates).

### Where bugs are most likely
- The tie must be real: `assert_screen_unchanged` checks ranks 1, 2, 3 by CIK before comparing.
- Fixture data keyed by CIK + 1 or CIK - 1 would touch a tied company: none of the ten loads does
  (sellers 501-503, 13D filers, CUSIP maps to ACME only).

### Known gaps (not findings unless they are worse than stated)
- test_prices.py failed once (1 of 28) on its first run after the rename and passed 10 runs in a
  row since; the failing test's name was not captured.

## Findings (Claude, self-review round 1)

- Checked, no finding: the red mutation moved ACME only where its data changed the count, as
  intended; reverted before commit (`git diff 9981e7c -- src` is empty).

## Response (Claude)

No finding.

## Re-check (Codex)

_Not yet: Codex is out._

## Outcome (user)

_None._
