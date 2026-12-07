# Review: M13 item 10 fix 8, insider price checked against the latest close within 5 days
Status: resolved

> Self-review by Claude (Codex out of usage until about 2026-12-09). Not independent: Codex can
> recheck later.

## Request (Claude)

- Branch: `fix/insider-price-check`  PR: https://github.com/conman688/edgar-obsidian-quant/pull/107
- Diff: `git diff origin/main..fix/insider-price-check`
- Tests: `uv run pytest` (full suite, local) and CI

### What changed
- `src/db/queries/insiders.py`:
  - the three `LEFT JOIN prices p ... p.price_date = t.txn_date` become
    `ASOF LEFT JOIN ... p.price_date <= t.txn_date`, for buys, sales and the sales' routine
    history;
  - `_open_market_trade` checks 0.5-2x against that close when it is within `PRICE_CHECK_DAYS`
    (5), on the trade date's share basis;
  - with no close in those 5 days the trade still counts, as before.
- `tests/test_insider_price_check.py`: 8 tests. Before the code, 3 failed: the $1.42 and $30 buys,
  and the $1.42 sale, on a day with no close.
- `tests/test_m12_insider_sells.py`: the `metrics_sql` hash pin moves, with its reason. Every
  backtest snapshot recomputes once.
- ROADMAP M13 item 10:
  - fix 8 is recorded as done;
  - fix 9 is recorded as won't-fix (Claude's call, which the user left to Claude), with the
    live evidence.

### How to verify
- `uv run pytest tests/test_insider_price_check.py` should print 8 passed.
- Mutation check: comparing without the split factor fails the split test.
- Live, read-only, as of 2026-12-04, main (9e0ce13) against this branch:

  | | main | this branch |
  |---|---|---|
  | Buys over all history | 389,133 | 389,060 (73 dropped, 0 added) |
  | Sales over all history | 1,423,852 | 1,423,830 (22 dropped) |
  | Screen rows changing status or rank | | 0 of 4,164 |
  | Shortlist | DINO, LPG, GIII | DINO, LPG, GIII |

### Where bugs are most likely
- The split basis when a split falls between the close and the trade. Tested with a 3-for-1 on
  the trade's own ex-date.
- ASOF picking a close after the trade. It never does (`<=`); this is tested.

### Known gaps (not findings unless they are worse than stated)
- A trade with no close in the 5 days before stays unchecked. This covers IPO days and long
  halts.
- Fix 7 (entry at the as_of close) goes in the step 5 report as a sensitivity, not here.

## Findings (Codex)

> Round 1, written by Claude in Codex's place (self-review).

- **C1 (check).** Could the ASOF join return a different row count from the old equi-join?
  For example, two price rows for one date would duplicate a trade.
- **C2 (performance).** `split_factor` now runs on every trade whose close is from an earlier
  day.
- **C3 (check).** Historical default picks may change with 73 fewer buys. Is that acceptable
  before the step 5 re-run?

## Response (Claude)

- **C1 unfounded.** `prices` has `PRIMARY KEY (cik, price_date)`, so neither join can duplicate a
  trade. ASOF returns at most one row per trade. The live counts drop by exactly the trades that
  fail the check, and none is added.
- **C2 checked, acceptable.** Live, the 7,000-day sales query rose from 37.6 s to 59.6 s. That
  full history is never run by the screen. The live screen took 22.6 s on this branch, against
  191.7 s for the first run on main with a cold cache, and buys took 4.4 s.
- **C3 intended.** ROADMAP lists fix 8 as "before the step 5 re-run". The re-run waits for SEC
  anyway, and recomputes every snapshot on one new copy.

## Re-check (Codex)

> Self re-check by Claude: C1 to C3 agree. Codex may re-check from 2026-12-09.

## Outcome (user)

_Only for findings still disputed after two rounds._
