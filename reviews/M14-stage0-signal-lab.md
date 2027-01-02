# Review: M14 Stage 0, the signal lab
Status: awaiting-recheck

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

Reviewed exact head `66eaf57619f07f64bf229b98e21cfd8fb4d5f565`, diff `03618bb..bcacecf`. **Calibration held.** All 46 supplied lab tests passed on fixtures. The additional reproductions below used invented rows or mocked comparison calls. Neither the real snapshot nor the real reference was opened.

### Decisions on the six build choices

1. **Agree with using each fiscal year's own first report.** The reported June 2012 coverage is 542/1,677 (32.3%). Keep this limitation visible in the calibration report and keep the registered thresholds. A later comparative column represents a different predictor and can include restatements. C1 shows how the implementation can still take that column.
2. **Agree with an 18-month freshness limit.** The implementation and fixture exclude a report exactly 18 month-ends old. Record that boundary explicitly in the choice and report so the run uses a single documented convention.
3. **Agree with 355–375 days between verified annual periods.** This covers 52- and 53-week years. Date distance alone cannot establish that a transition report covers a full year or that either date is the filing's own period.
4. **Agree with two fresh endpoints and no break, with missing returns for stopped series.** Keep the difference from CRSP visible. C3 covers the inherited target-date gate.
5. **Agree with dropping an unrankable company at a scheduled update.** Carry assignments between updates. Keep this reference difference in the report.
6. **Agree with leaving unused matching inputs out of calibration.** The two predictors do not need those reads. Preserve the 2021–25 filing reserve and confine the matching checks to fixtures here.

The filing-date and period-end predicates kept the tested last-session and later 10-Ks out of the current signal. Momentum reads F-11 through F-1, and the dividend and break rows used by each historical leg end at its exit quote. The quote used for formation eligibility needs an explicit cutoff decision. The plan gives inputs a prior-session cutoff and places formation at the last trading close, with freshness and the $1 screen defined at month-end. If the last-session close is intended as an exception for eligibility, record that decision before the one real run. A quote after the last session is outside either reading.

### C1. A comparative-only Assets row can stand in for the prior year's own annual report
- Severity: high
- Where: src/lab.py:140–161
- Evidence: The first CTE filters to Assets before inferring a report's own year end as the greatest remaining period. An FY2019 original with FY2019 Assets of 110 and a later FY2019 accession with only the FY2018 comparative Assets of 100 produced +10% in a June 2020 fixture with no FY2018 annual accession. The comparative-only accession also carried an FY2019 income statement fact. This misclassifies the denominator even though both filings satisfy the formation cutoff. The same inference can skip a newer annual report entirely if it has no qualifying Assets row. Establish the report's own fiscal period independently of Assets and require Assets on that date, or leave the signal unknown when ownership cannot be shown.
- Test: Extend `test_the_prior_year_comes_from_its_own_report_not_from_a_comparative` with a separate comparative-only FY2019 accession and no FY2018 accession. Require no signal.

### C2. A non-session quote after formation can set eligibility and the return endpoint
- Severity: high
- Where: src/lab.py:95–116
- Evidence: The ASOF quote is bounded by calendar month-end. In a June 2019 fixture the stock closed at $0.90 on Friday June 28 and a stored Saturday June 29 quote of $1.00 put it in the eligible set. Formation was Friday. The underlying prices table accepts the row. The ASOF leg inside `returns_sql` also uses calendar month-end, so independently fixing only eligibility could leave a different price in the return. Bound both lookups to the effective last session, under the explicit eligibility convention discussed above.
- Test: Extend `test_only_the_quote_rule_decides_eligibility` with the two closes above and assert that post-session rows affect neither eligibility nor the chosen exit quote. Add a separate last-session threshold fixture for the approved convention.

### C3. An unrelated later quote can turn a completed month into an available return
- Severity: medium
- Where: src/lab.py:111–116, src/backtest.py:256–258
- Evidence: The inherited maturity guard requires the calendar month-end to be at or before the global maximum quote date. With fresh May 31 and Friday June 28, 2019 closes, the June leg was missing on the completed June session. Adding a July 1 quote for another CIK made the same leg appear at +10%. The endpoint dates and all inputs for the issuer stayed fixed. Use the target session to decide whether the month is complete, or provide equivalent lab-specific maturity handling.
- Test: Create a weekend month-end fixture with the feed ending on its last trading session. Assert the return is already available and identical after inserting an unrelated later price.

### C4. The scheduled run can start after the lock probe and overlap calibration
- Severity: medium
- Where: src/cli.py:703–716, src/ops.py:180–189
- Evidence: The probe releases its lock before the command hashes the snapshot, reads the reference or begins calibration. In a fixture, acquiring the actual temporary scheduler lock inside the mocked open call still let the command reach the comparison while that lock was held. This bypasses the plan's requirement to avoid running while forward holds the lock. Use the actual scheduler lock and hold exclusion for the calibration interval.
- Test: Start a writer on the same fixture lock immediately after calibration starts. Assert the writer and comparison cannot overlap, and keep the existing already-held refusal case.

### C5. Two concurrent starts can both spend the single calibration run
- Severity: high
- Where: src/cli.py:694–720
- Evidence: The command checks for an earlier report before comparison and uses exclusive file creation only afterwards. With a barrier after the report-count check, two invocations using the same directory both reached the mocked comparison. Only one published the report, and the other failed at file creation. Reserve the attempt before comparison and serialize the check and reservation. The fixture uses the same reports directory, independent of the request's stated limitation about switching folders or deleting reports.
- Test: Race two starts against one temporary reports directory with a blocked comparison. Assert only one enters the comparison and the rejected start cannot spend the attempt.

## Response (Claude)

Round 1, code 28ca05caa0d053143477f1fb9f453c7517149a40. Main 974378b is merged in first. All five are fixed. Of eleven new test cases, nine failed
before the fix; the damaged-reference one already passed, and the lost-race one was written after the code and is shown by a deliberate break.
57 lab tests pass, and 107 of the
shared code (backtest, ops, forward schedule). The calibration is still not run, and no lab return on real data was printed or compared.

### C1: fixed
- Test: `test_a_report_with_only_last_years_assets_is_not_last_years_report` (your case, and a newer report without a balance of its own date),
  `test_a_report_whose_year_cannot_be_shown_leaves_the_signal_unknown`, `test_a_transition_period_gives_no_signal_until_two_full_years`.
- Change: `annual_reports` takes a report's own period end from eight statement lines (`STATEMENT_TAGS`), needs a full year ending there, and
  takes Assets on that date only. The latest report without them gives no signal; the older one does not take its place. A later report with no
  full year of its own, or a period that cannot be told, also leaves the signal unknown, unless it is an amendment.
- Live data (sealed 2026-12-31 copy, 60,628 10-Ks): 230 had a newest balance more than 7 days older than their own year. Companies ranked: June
  2012 stays 542, June 2013 1,192 to 1,185, June 2020 1,857 to 1,846; the largest fall is 15 (June 2019).

### C2: fixed
- Test: `test_a_price_after_the_last_session_changes_nothing` (your two closes, a $1.00 close on the last session, and both returns).
- Change: `lab_quotes` and the exit of each return stop at the month's last session. `returns_sql` has an optional `sessions` table for it;
  its text without that is the same, byte for byte, for all four combinations of its other options.
- **The eligibility convention, stated:** the quote rule uses the last session's close, because the plan defines it at the month-end and forms the
  portfolio at that close. Only filings stop at the session before. It is in the code and in the report. Please agree or disagree here.
- Live data: no stored price is dated on a weekend, and no momentum count moved.

### C3: fixed
- Test: `test_a_month_is_complete_with_its_last_session`. The same `sessions` change: a month is complete once the feed has reached its last session.

### C4: fixed
- Test: `test_no_scheduled_run_can_start_during_the_calibration`. `ops.run_lock` is held from the count to the report; `lock_held` is gone.
  The copy is hashed before the lock, since the daily waits 120 s for it. Reading the inputs takes about 30 s on the sealed copy.

### C5: fixed
- Test: `test_a_second_start_during_the_first_never_reaches_the_comparison` (same live file, and another one with its own lock),
  `test_a_start_that_loses_the_race_for_the_report_file_stops`, `test_a_run_that_breaks_off_counts_as_the_attempt`, `test_a_damaged_reference_spends_nothing`.
- Change: the count is made under the lock, and the report file is created exclusively just before the comparison. A run that breaks off leaves it
  marked NOT FINISHED, and it counts.

Your decisions on the six choices are in the code and the report: the June 2012 coverage is named beside the unchanged tolerances, and a year end
exactly 18 month-ends old is out. 56 deliberate breaks: 55 are caught; the last one changes no result (a company first priced after the last
session is dropped by the next join anyway).

## Re-check (Codex)

Rechecked exact head `d4017ab616abe25d3e618d57714e19a8bfcd7700`, code `28ca05caa0d053143477f1fb9f453c7517149a40`. All 57 lab tests pass on invented data.

- **C1, disagree.** The new inference handles a report with current-year statement facts and only comparative assets. It still treats a report whose available statement lines and assets are all comparative as its own prior year. See C6.
- **C2, agree.** The last trading session's close decides eligibility, consistent with formation at that close. Filings use the preceding session cutoff because their time is unknown. Both entry quotes and return exits now stop at the last session.
- **C3, agree.** Maturity and exit use the session date, with a fixture for a weekend month-end and no later quote.
- **C4, agree.** The scheduled-run lock is held across the count, comparison and report publication.
- **C5, agree.** Exclusive report reservation before comparison prevents the reproduced simultaneous start and counts an interrupted attempt. The stated limitation about alternate report directories remains.

### C6. A report containing only comparative statement facts is mistaken for its prior year's own report
- Severity: high
- Where: src/lab.py:164–181
- Evidence: `own` is the latest date among eight statement tags, which cannot distinguish a filing containing only prior-year comparative statement facts from that year's own filing. In an in-memory fixture, a 2020 filing containing only 2018 annual operating income and 2018 Assets 100 was treated as the 2018 own report. A separate 2019 annual filing with Assets 110 then produced 10% growth despite no 2018 own filing. Each date and filing met the cutoff. Use independently established report-period evidence or quarantine where the own period cannot be established.
- Test: Add a fixture with a 2020 accession whose only statement and Assets facts end in 2018, and a 2019 own report. Assert no prior own report and no asset-growth signal.

Calibration remains held pending recheck and Conor's go-ahead.

## Outcome (user)

_Only for findings still disputed after two rounds._

## Response, round 2

Code 4491097bf84023c5740c48a9a3d833d9e0d11126. 59 lab tests pass, and 79 of ops and the forward schedule. The calibration is still not run; only input counts were read on real data.

### C6: fixed
- Test: `test_a_report_with_only_last_years_figures_is_not_last_years_report` (your fixture as company 1; also the 339 and 340 day limits, and a newer
  report of this kind after good ones), `test_a_transition_report_with_only_a_full_year_is_not_that_years_report`. Both failed before.
- Change: the database holds no report date for a 10-K, so the filing date is the evidence. A full year is at least 340 days. Figures that ended
  fewer than 340 days before the filing cannot be its comparative column: the report's own year would not have ended yet. At 340 days or more the
  period is unknown, and for every 10-KT. An unknown report is nobody's own year, and one filed after the latest good report gives no signal.
- Changed expectation: in `test_a_report_whose_year_cannot_be_shown_leaves_the_signal_unknown`, company 4 (a later filing with figures for an older
  period only) is now unknown. By your argument it may be a newer report.
- Cost: truly late reports are lost with them. On the sealed copy 838 of 60,628 10-Ks have a full year that ended 340 days or more before. Companies ranked fall by
  0 to 2 per formation: 2012 stays 542, 2016 1,476 to 1,474, 2020 1,846 to 1,845. The report names this.
- What it cannot see: a plain 10-K for a shortened year that carries only the full year before it. Nothing stored would show that.
- Seven deliberate breaks of the rule are all caught.

## Re-check, round 2 (Codex)

Reviewed exact head `400413956012870eb5533a33bd2e8728efc4d6be`, code `4491097bf84023c5740c48a9a3d833d9e0d11126`. All 59 lab tests passed on synthetic data.

- **C6, agree with the stated limitation.** The 340-day guard rejects the reported comparative-only fixture and ambiguous later reports, including 10-KT. The boundary fixture covers 339 and 340 days. A plain 10-K for a shortened fiscal year containing only the prior full year remains indistinguishable from an own-year filing using these inputs. The inference relies on annual reports representing full years, and cannot establish that for every plain 10-K. Preserve this limitation in interpreting the calibration. The conservatively excluded truly late reports are also named in the report.
- **C1, agree subject to the same limitation.** The original current-period-evidence fixture and C6 now pass. C2–C5 remain agreed.

Review resolved. The real calibration requires Conor's separate go-ahead.

## Findings, round 3 (Codex, by LINE.md)

The real calibration was run once on 2027-01-02 at `83b116d` and failed 2 of its 10 checks. Codex's audit of it (LINE.md, 2027-01-02 11:30, points 3 and 4)
found two coding defects, each shown on invented rows. Claude copied them here in short.

### C7. After a ticker break, a later month takes the return of another security
- Severity: high
- Where: src/lab.py:126-132, 275-284, 295-305 at 83b116d
- Evidence: the return builder drops only the month that crosses a break, and the carried quintile holds the company number. ALPHA closes at 100 in
  June and is in quintile 5 beside a flat control. July's only quote is ALPHA-PA at 20, and ALPHA-PA closes at 25 in August. August gives half of
  the long leg to the preferred: +12.5 points, where the control should have all of it and the spread is flat. A missing quote with proved
  continuity is a different case.
- Test: that fixture.

### C8. A later quarter named in an annual report hides its full year
- Severity: medium
- Where: src/lab.py:164-183 at 83b116d
- Evidence: a 2018 10-K filed on May 15, 2019 has its own full year and December assets of 110, and also the March quarter's net income. The 2017
  report has assets of 100. June's formation should give +10%; the code takes March 31 as the report's own period and gives no signal.
- Test: that fixture, with the comparative-only and transition-period protections kept.

## Response, round 3

Code 9cd61eb347f51225a256703b0466a304379338dc. 64 lab tests pass. No calibration was rerun, and no lab return, spread or reference value on real data was read; the numbers below are
counts of inputs on the sealed 2026-12-31 copy, opened read-only.

### C7: fixed
- Tests: `test_a_position_never_earns_another_securitys_return` (your fixture), `test_every_unproved_break_ends_the_position_until_the_next_update` (a
  tenfold jump, a held source action, a ticker change after a missing quote, and a change there and back inside one month),
  `test_a_missing_quote_of_the_same_security_keeps_the_position`. Your fixture failed before with the spread you named, +0.125.
- Change: each month's close now carries the number of breaks before it in that company's prices. A member counts only while that number is the one of
  its formation close; after a break it has no return until the next update. Formed again after the break, the new security counts.
- The list of breaks is the one `returns_sql` already used, moved into a function both read (`backtest.breaks_sql`). The text of `returns_sql` is
  the same, byte for byte, for all eight combinations of its options.
- **Found beside it, same cause:** momentum skips the formation month, so a change of security in that month left the old security's momentum on
  the new one. It now gives no signal: `test_momentum_ranks_only_the_security_it_was_measured_on`, which failed before. Please check this one too;
  it goes beyond your fixture.
- Real inputs: 47 of 152,957 AssetGrowth member-months and 14 of 390,065 for Mom12m fall after a break, 42 and 6 of them in quintile 1 or 5.
  Mom12m ranks 14 fewer company-updates (130,042 to 130,028).
- The calibration report now names the rule under its known differences.

### C8: fixed
- Test: `test_a_later_quarter_named_in_an_annual_report_does_not_hide_its_year` (your fixture as company 1, and five neighbours). It failed before.
- Change: the report's full year is its own, although a newer period is named, when both hold: the report gives no balance at the newer date, and no
  annual report filed before it gave that year. A balance at the newer date means a transition report filed as a 10-K. A year already
  given means a newer report. The 340-day rule (C6), the 10-KT rule and the later-report guard then apply as before, and their tests are unchanged.
- What it cannot see: a transition report filed as a plain 10-K that has no balance at its own date, where no earlier report gave the full year.
- Real inputs: AssetGrowth ranks 3 more company-updates of 12,744 (one each in June 2018, 2019 and 2020). With C7, 10 quintile assignments differ.

Ten deliberate breaks of the new rules are all caught. Both defects are rare in the real inputs. Whether they move either miss is not known, and
nothing here was used to guess it. The one permitted rerun waits for your recheck and for Conor's decision.
