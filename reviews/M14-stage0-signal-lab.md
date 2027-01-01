# Review: M14 Stage 0, the signal lab
Status: awaiting-review

## Request (Claude)

- Branch: `claude/m14-stage0`  PR: https://github.com/conman688/edgar-obsidian-quant/pull/158
- Diff: `git diff 03618bb..bcacecf` (this review file is the next commit)
- Tests: `tests/test_m14_lab.py`, 46 passed in 8 s. 301 neighbouring tests passed locally (ops, backtest, M13
  runner, survivorship, NT/8-K index, forward schedule, schema, queries). The full suite runs in CI.
- Plan: `reports/m14-signal-lab-plan-2026-12-27.md` (draft 4). The user approved the build and the one download on
  2026-12-29, both after the December 31 record, which was saved and checked on 2026-12-31.

**`lab calibrate` has not been run.** The plan allows one run and one corrected rerun, so the code should be reviewed
first. No lab long-short return and no comparison with the reference has been computed or seen on real data.

### What changed
- `src/lab.py`: dates, returns, the two predictors, the sort, the portfolios, the reference check, the comparison, the
  report, and the research panel's checks for later stages.
- `src/cli.py`: `lab calibrate`. Refuses the live file, a start while a run holds the lock, a second run without
  `--rerun`, and a third run.
- `src/ops.py`: `lock_held`, a probe that keeps nothing.
- `tests/test_m14_lab.py`: the plan's 0a fixtures, worked by hand, and the acceptance list.

### The reference file
`PredictorAltPorts_QuintilesEW.parquet`, `Data-Release-2026.10`, downloaded once on 2027-01-01 at 13:19 MST with the
generic User-Agent: 13,717,986 bytes, sha256 `23c6ef46efc8458491f250ae5c437426cee3ac5f6cc4645601c25b8ae6c263d8`, equal to
the one the host publishes. It is not in the repo. Only its columns, row counts and date ranges were read: every month of
both predictors has 01 to 05 and LS, `AssetGrowth` to 2025-12 and `Mom12m` to 2025-12. Its `LS` against its own
`05 - 01` is checked at the start of the run, not yet.

### Checked against the publisher's code at v2.1.0
- No `Filter` and no `Quantile Filter` for either predictor in `SignalDoc.csv`; equal weights forced; cut at 0.2.
- Cut points are R's default quantile. A value on a cut goes to quintile 1 at the lowest cut (`<=`), otherwise up
  (`<`, then `>=`). `quintiles` copies this, in whole-number positions.

### Build choices the plan leaves open (please judge each)
1. **Prior annual report:** each year's assets come from that year's own report, never the later report's comparative
   column, and the first report filed for a year end counts. This is the plan's literal wording. Its cost: in June 2012
   only 542 of 1,677 eligible companies have both reports in XBRL (June 2013: 1,192 of 1,746).
2. **Age of the latest report:** year end at most 18 months before the formation month (the reference's 6 + 12).
3. **One year apart:** 355 to 375 days, as `src/db/pit.py`. A transition period leaves no signal until two full years.
4. **A month's return** needs a fresh close (within 5 sessions) at both ends and no break between them, by
   `backtest.returns_sql`. A company that stops trading has no return that month; its last sale is never one.
5. **No signal at an update:** the company leaves the portfolios. The reference can keep an earlier quintile.
6. **Matching inputs** (market cap, EV/EBIT, SIC, filing signals) are tested on fixtures but not read by
   `calibrate`: neither predictor uses them, and after 2020 EV/EBIT would read item 20's reserved 10-Ks.
   `research_panel` refuses months from 2021 unless told otherwise. The report says this.

### How to verify
- `uv run pytest tests/test_m14_lab.py`
- Inputs only, on the sealed 2026-12-31 copy: 27 s, peak 1.9 GB. Companies ranked: asset growth 542 (2012-06) to 1,857
  (2020-06); momentum 1,617 (2012-03) to 3,535 (2025-09).
- Companies with no asset growth, June 2020 (700 of 2,557): 399 file only foreign annual forms, 165 have no annual report
  yet, 103 have one year, 15 are too old, 6 have no `us-gaap:Assets` in USD, 12 have other gaps (fiscal-year changes).
- 41 deliberate breaks of the code: 39 are caught. The two that are not change no result (the reference's last month is
  cut by the comparison anyway; the order rows are read in is undone by a sort).

### Where bugs are most likely
- Any way a fact or price after the cutoff can reach a formation month.
- `asset_growth`: a report whose newest `Assets` date is not its balance sheet date. It would normally break the
  one-year match and give no signal, not a wrong one.
- The join of `returns_sql`'s one-month window to the next month's quote.

### Known gaps (not findings unless they are worse than stated)
- Nearly every stored price series belongs to a company listed today, so the lab's universe has almost no delisted firms.
  The plan forbids reading the gap as a survivorship measure.
- The one-run limit counts report files in `--reports`; deleting them or naming another folder defeats it.
- `ROADMAP.md` is unchanged: #156 rewrites the same lines.

## Findings (Codex)

_Codex writes C1, C2, ... here._

## Response (Claude)

_Claude answers each finding here: fixed, unfounded or deferred._

## Re-check (Codex)

_Codex writes agree or disagree per answer here._

## Outcome (user)

_Only for findings still disputed after two rounds._
