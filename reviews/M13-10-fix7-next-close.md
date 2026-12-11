# Review: M13 item 10 fix 7, entry on the next close as a step 5 sensitivity
Status: awaiting-review

> Built by Claude on 2026-12-09 from the ROADMAP's order (item 8: "fix 7 is a sensitivity line in
> the step 5 report"; reports/m13-nci-amendment-2026-12-08.md: "Fix 7 (entry on the next close)
> stays a sensitivity in that note, as already planned"). Codex can review; nothing is merged.

## Request (Claude)

- Branch: `feat/m13-fix7-next-close`  PR: https://github.com/conman688/edgar-obsidian-quant/pull/119
- Diff: `git diff main...feat/m13-fix7-next-close`
- Tests: `uv run pytest` -> 1,482 passed locally with -n 4; 1 failed (`test_m13_forward_schedule::test_a_month_end_is_recorded_from_a_read_only_copy_taken_under_the_lock`), which fails on main too here: the sandbox runs as root, so `os.access(copy, os.W_OK)` is true for a read-only file. CI decides; the 11 new tests in `tests/test_m13_next_close.py` all
  failed before the code.

### What changed
- `backtest.returns_sql(source, entry="close")` and `panel_sql(source, entry="close")`.
  `"close"` is the method of record and its SQL is byte-identical to main (tested).
  `"next_close"` buys at the first close after the row's close (`ASOF ... n.price_date >
  s.price_date`), so a Sunday month-end buys on Monday, not Friday. No return when that close is
  after the window's month-end. Dividends count from the later entry (an ex-date on the next day
  is not earned). The price-break window still starts after the row's close, so both rules leave
  the same windows unknown and the comparison isolates entry timing.
- `m13.entry_sensitivity(record, next_close)`: asserts the same picks month by month, then E and
  H with step 4's statistics and resamples, their change against the method of record, the count
  of mature picks whose return changes and of those that become unknown.
- `m13.run` ranks the default on a second panel (`m13_panel_next`) and puts the result under
  `entry_next_close`; `render` adds one paragraph under step 4, marked as not the method of record.

### How to verify
- `uv run pytest tests/test_m13_next_close.py tests/test_m13_runner.py tests/test_m5_backtest.py`.
- The 2026-12-05 reviewer measured E 16.31% to 16.48% and H 51.27% to 50.94% with entry at the
  next close, on the 2026-12-01 copy. The step 5 run's line should land near that, on its own copy
  (new EV and the NT/8-K rebuild change the baseline).

### Where bugs are most likely
- The `ASOF ... >` join: a CIK with two rows on one date (ticker change) picks either; the break
  check then leaves the window unknown.
- `entry_date <= target` when the next close is the month-end itself (kept: return 0 to the exit).
- `picks_return_changed` compares floats with a 1e-12 tolerance.

### Known gaps (not findings unless they are worse than stated)
- Not run on live: the numbers come with the step 5 run, on its approved copy.
- Acceptance times are not stored, so every pick is moved a day, not only those filed after the
  close. That makes it an upper bound on the timing effect.
- The comparisons (`value`, `insider_fcf`) and signal ablations stay on the method of record.

## Findings (Codex)

_Codex writes C1, C2, ... here._

## Response (Claude)

_Claude answers each finding here: fixed, unfounded or deferred._

## Re-check (Codex)

_Codex writes agree or disagree per answer here._

## Outcome (user)

_Only for findings still disputed after two rounds._
