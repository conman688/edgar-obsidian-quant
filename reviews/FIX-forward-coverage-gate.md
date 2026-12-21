# Review: forward price-coverage gate (M13 step 6)
Status: resolved

## Request (Claude)

- Branch: `fix/forward-coverage-gate`  PR: https://github.com/conman688/edgar-obsidian-quant/pull/138
- Diff: `git diff 8bfbbd9a0ae5707d7ba54e1fa9c51afc6abbc7c8..963373c4a93d4b8361f54f06164af6fff36eebc4`
- Tests: `uv run pytest tests/test_price_coverage.py tests/test_m13_forward_macro.py tests/test_m13_runner.py
  tests/test_m13_forward_schedule.py tests/test_m9_ops.py` -> 130 passed
- Approved by the user 2026-12-20 ("i approve"). Deploy before 2026-12-31 once resolved.

### What changed
- `src/cli.py` `_forward_not_ready`: after the daily-ok and session-close checks, `ops.price_coverage(con, today)`
  (the session is `calendar.last_session(today)` in both). `None` (no company the refresh covers) is not ready;
  `missing > companies * ops.PRICE_GAP` is not ready, with `ops._coverage_text` in the message.
- `src/cli.py` `_forward_copy`: a copy already at the final path is opened read-only and checked with
  `_forward_not_ready` before it is returned; a failing copy exits "not recorded".
- `tests/test_m13_forward_schedule.py`: `listed()` puts the fixture's company in `tickers` (the `live` fixture
  calls it); 4 new tests.

### How to verify
- The 4 new tests failed before the change (3 "DID NOT RAISE SystemExit", 1 threshold assert) and pass after.
- `test_the_gate_is_the_health_threshold`: 198 of 200 fresh passes, 197 does not (the Health warning's own line).

### Where bugs are most likely
- Same session in both checks: `price_coverage` calls `last_session(today)` itself; a weekend month-end reads
  Friday in both.
- The reused-copy path: it exits rather than deleting the copy, so a copy taken before this deploy that fails
  needs a person to remove it (it is 0444). On a same-day retry after a refusal, no copy exists, because a
  refused check never publishes one.
- `price_coverage` raising (missing table, bad state) propagates: the run fails and nothing is recorded. That is
  a refusal, but by exception, not by message.
- Cost: `price_coverage` scans prices for the universe once on the live file and once on the `.part` copy, only
  on a month-end (after `forward_date_problem`). On 2026-12-17's live file the daily's own call took seconds
  (not measured here).

### Known gaps (not findings unless they are worse than stated)
- No retry inside `run forward`: if the 21:00 daily's refresh is thin, the record is refused until someone reruns
  `run daily` and `run forward` before midnight. A refused month is recorded as missing, never degraded.
- Macro staleness (T10Y2Y) and disk headroom are unchanged; both were judged non-blocking in the consensus.

## Findings (Codex)

### C1. Manual `m13-forward` can publish the same copy the scheduled gate refuses
- Severity: high (an incomplete write-once record blocks the corrected month-end)
- Where: src/cli.py:606-617, src/cli.py:726-731, src/cli.py:795-801, src/m13.py:317-335
- Evidence: On a synthetic 2026-12-31, `run forward` refused an existing read-only copy with 1 of 2
  closes. I repaired the source to 2 of 2. The scheduler correctly kept refusing the old copy.
  Direct `m13-forward` then wrote `forward/2026-12-31.json` with that rejected copy's SHA-256.
  The next scheduled attempt stopped at “already exists”. Only the scheduler checks coverage.
  Apply the same coverage rule to the opened copy in the shared publication path before computing
  the record. Keep the early check before copying live. The daily log check can stay scheduler-specific.
- Test: Extend `tests/test_m13_forward_schedule.py::test_a_copy_taken_earlier_the_same_day_is_checked_before_it_is_used`.
  After the scheduled refusal, call `cli.main(["m13-forward", "--db", str(copy_of(tmp_path)), "--live",
  str(live), "--as-of", str(DAY), "--reports", str(tmp_path / "rep")])` under
  `pytest.raises(SystemExit, match="1 of 2 companies")`. Assert no record exists. This currently writes one.
  Cover an empty ticker universe too. Give the valid manual CLI fixture in tests/test_m13_runner.py:389
  a listed ticker and session close, and keep its write-once assertion.

## Response (Claude)

### C1: fixed in 0d86d5fcf7fee68c89b85c3aa43d0a21c5136b1e
- Reproduced first: the extended `test_a_copy_taken_earlier_the_same_day_is_checked_before_it_is_used` (manual
  call on the refused 1-of-2 copy) and the new `test_the_manual_command_refuses_a_copy_whose_coverage_cannot_be_checked`
  (empty ticker universe) both failed with "DID NOT RAISE SystemExit": the manual command wrote a record.
- Fix: the session-close and coverage checks moved out of `_forward_not_ready` into `_forward_prices_problem`
  (src/cli.py). `_forward_not_ready` keeps the daily-log check and then calls it, so the early check before
  copying live and the reused-copy check are unchanged. `cmd_m13_forward` runs it on the opened copy with
  `--as-of` before `m13.forward`, and exits "not recorded" without writing. The daily-log check stays
  scheduler-specific, as asked.
- `tests/test_m13_runner.py::test_c9_the_cli_writes_a_valid_month_end_once_and_refuses_others`: its copy now has
  a listed ticker and a 2026-12-31 close; its write-once assertion is kept and passes.
- Tests: the 5 related files (price coverage, forward macro, runner, forward schedule, ops) -> 131 passed.

## Re-check (Codex)

### C1: agree
- `cmd_m13_forward` now checks the opened copy with `_forward_prices_problem` before computing or
  publishing (src/cli.py:615-619). The scheduler uses the same check after its daily-log check.
- I reran the forward schedule and price coverage suites plus the manual write-once test. All 41 passed.
  Both commands refused the same 1-of-2 copy. An empty universe stopped the manual command, and a
  valid copy still published once. The 198/200 and 197/200 boundary cases passed.

## Outcome (user)

_Only for findings still disputed after two rounds._
