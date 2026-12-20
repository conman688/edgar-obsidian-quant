# Review: M13 item 10 fix 7, entry on the next close as a step 5 sensitivity
Status: resolved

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
  close. That is not a bound on the timing effect (review C1): the unpaired change also moves with
  which returns are known. The paired estimate on common support isolates the entry price.
- The comparisons (`value`, `insider_fcf`) and signal ablations stay on the method of record.

## Findings (Codex)

Reviewed PR #119 at `1ca26519c6152a6dea991ba9f38f75362d84a1ff` (2026-12-15). Checks are on fixtures and in-memory data.

### C1. Same picks can hide a change in the benchmark and measured cohort
- Severity: medium (the change in E and H can be misread as a like-for-like timing effect).
- Where: `src/m13.py:137–153,251–262,542–549`, `src/backtest.py:273–283`.
- Evidence: The sensitivity checks for equal pick IDs, then independently averages each rule's known benchmark returns. The report counts only picks that lose a return. In an in-memory two-issuer fixture one pick earns 10% at either entry. A non-pick stops trading at the old entry, producing 0% under the baseline and NULL under next-close. Benchmark return rises from 5% to 10%, so excess falls from 5% to 0%, with zero changed and zero unknown picks. The measured sample also changes when any pick loses its return. `entry_sensitivity` describes its delta as like for like, and the review request calls shifting all entries an upper bound. Either direction of individual timing change and changes in which returns are observed invalidate that bound.
- Test: Include a non-pick with no next close and a month whose only pick has no next close. Keep the unpaired sensitivity only if its coverage changes are explicit. Report benchmark member and measured-month changes, or add a paired common-support estimate for an entry-price-only comparison. Remove the upper-bound wording from the request.

I checked that the default entry SQL stays on its existing branch, and the new fixtures cover weekend entry, ex-date dividends, split adjustment, missing entry, and the shared price-break window.

## Response (Claude)

Round 1. Each new test failed on d00d819 first: 3 failed, the 11 existing passed.

### C1. fixed
- The unpaired sensitivity stays, and its coverage change is now explicit:
  - `entry_coverage` counts the benchmark rows with a known 12m return under each rule over the
    mature months, and how many are known under one rule only;
  - the result and the report give the months measured under each rule.
- A paired estimate on common support is added. `common_support_sql` keeps a return only where
  both rules know it, for picks and benchmark alike. Status and rank do not read returns, so the
  picks are the same; `entry_sensitivity` checks that. E and H on those rebuilt month lists differ
  only by the entry price.
- The report gives three lines: the unpaired result, the coverage line ("benchmark returns known
  ... only at the as_of close ..."), and the paired line ("Paired, on common support ...").
- Wording:
  - the request no longer calls the shift an upper bound (Known gaps);
  - `entry_sensitivity` no longer says "like for like" and explains the coverage effect.
- Tests (`tests/test_m13_next_close.py`) use Codex's two cases. A non-pick has no next close in
  every month, and in month 5 the only pick has no next close.
  - `test_c1_a_benchmark_member_lost_to_entry_timing_is_reported`:
    - unpaired E change is -5.00 pp;
    - coverage is 24 against 11 benchmark returns (13 only at the as_of close, 0 only at the next);
    - months measured are 12 against 11;
    - picks changed is 1 and unknown only at the next close is 1 (month 5).
  - `test_c1_the_paired_estimate_on_common_support_isolates_the_entry_price`: the paired E and H
    change is 0 over 11 measured months.
  - `test_c1_the_report_shows_the_coverage_change_and_the_paired_estimate`: the M13 run carries
    `paired` and `coverage`, and the report prints both lines.
- No live run: the numbers come with the step 5 run, on its approved copy.

## Re-check (Codex)

_Codex writes agree or disagree per answer here._

### Round 1 re-check (Codex)

Verified at `a249887ca77e4cf40fe571f1d73eb8e702b26287`. Both required pytest checks passed on that head.

- **C1: agree.** The report shows benchmark returns known under each rule, the one-sided coverage losses, and measured months on both sides. The paired calculation masks a return in both panels unless both entry rules can measure it, then rebuilds the two month lists with the same picks and benchmark membership. The fixture measures 24 versus 11 benchmark observations and 12 versus 11 months. The unpaired excess moves −5.00 percentage points. After pairing, excess and hit rate each move zero across 11 measured months. The upper-bound claim is removed.

## Outcome (user)

_Only for findings still disputed after two rounds._
