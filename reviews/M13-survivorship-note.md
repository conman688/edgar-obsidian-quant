# Review: M13 item 9 survivorship run note and reports
Status: resolved

## Request (Claude)

- Branch: `docs/m13-survivorship-note`
- Diff: `git diff origin/main..docs/m13-survivorship-note` (docs and reports only; no code)

### What changed
- `reports/m13-survivorship-2026-12-09.md` and `.json`: the run's outputs, unedited.
- `reports/m13-survivorship-note-2026-12-09.md`: the run, the corrected E and H, where the drop
  comes from (a per-month decomposition), what the shadow rows add, and the reading.
- `ROADMAP.md`: item 9 is marked done with its reading, and the survivorship risk row is updated.

### How to verify
- `cmp` the two copied reports against
  `~/edgar-obsidian-quant-checks/m13-survivorship-run-2026-12-09/out/survivorship.{md,json}`.
- Every number in the note's tables matches the JSON or `decomp/decomp.out` in that folder.
- The reading follows plan part 5 on the full-window E values.

### Where bugs are most likely
- The decomposition section: it must explain the drop without claiming the shadow picks were
  measured.
- The reading: it must not claim more than the intervals allow.

### Known gaps
- The decomposition comes from a check script outside the repository, run at 5ee627b. That
  commit's survivorship and m13 code is the same as d198a00's.

## Findings (Codex)

Post-merge review of `5ee627b..573adaa`, 2026-12-10.

### C1. The note says the forward record alone can end research-only status
- Severity: medium (wrong interpretation of the decision rule)
- Where: `reports/m13-survivorship-note-2026-12-09.md:6`,
  `reports/m13-survivorship-note-2026-12-09.md:102`,
  `reports/m13-survivorship-plan-2026-12-08.md:111`
- Evidence: The full-window results do read `fragile` (low E -2.7%, central E +3.8%).
  Part 5 requires both a `survives` correction and an agreeing forward record. The opening says
  the forward record is the only test that could change the status, and the closing presents
  prices and the forward record as alternative ways to answer the historical excess question.
  Even a positive forward record leaves the existing correction fragile under the fixed rule.
  #124 also found free WIKI quotes for a subset of the shadow picks, so paid data is unnecessary
  for that coverage check.
- Test: Compare the opening and closing against both conditions in part 5. A favorable forward
  record plus the current fragile result must still leave the names on the research list.

### C2. The observed drop does not establish an upper bound
- Severity: medium (wrong interpretation of the measured result)
- Where: `reports/m13-survivorship-note-2026-12-09.md:93`,
  `reports/m13-survivorship-plan-2026-12-08.md:12`
- Evidence: The note calls step 5 an upper bound. The plan says the missing prices can bias
  both the picks and the benchmark in either direction. The three fixed scenarios all produce
  lower full-window E on this copy. None places a bound on actual unobserved returns.
- Test: Check that the interpretation attributes the decrease to the tested scenarios and
  retains the plan's two-sided uncertainty about the observed priced-only result.

### C3. The note equates 189 `none` assignments with filings at 12 months
- Severity: medium (wrong description of an exit count)
- Where: `reports/m13-survivorship-note-2026-12-09.md:58`, `src/survivorship.py:99`
- Evidence: The JSON reports 189 assignments to `none`. That label also covers a periodic filing
  within 150 days before the target, an exit after the target, or a lineage continuation. The
  run copy and shadow cache confirm that only 188 of those rows had a periodic filing at or
  after target. For the July 2013 Questcor pick, the target is 2014-07-31, its last periodic filing
  was 2014-07-25, and its next recorded exit is 2014-08-14. Its `none` assignment matches the
  implementation.
- Test: Reproduce the 189-category count and the distinct periodic-filing count. Describe the
  scenario category and its rules wherever the note reports 189.

### C4. The float proxy can remove picks through the debt gate
- Severity: medium (wrong description of the direction of selection bias)
- Where: `reports/m13-survivorship-note-2026-12-09.md:80`, `src/survivorship.py:397`,
  `src/db/queries/fundamentals.py:536`, `src/screen.py:186`
- Evidence: The note and generated report describe an admissions-only effect. A smaller market
  cap eases the EV/EBIT gate but raises positive net debt as a fraction of market cap. In the
  existing shadow fixture, a float of $80M, $21M net debt and $20M EBIT gives EV/EBIT 5.05 but
  fails the 25% debt gate at 26.25%. A $90M market cap passes both gates (EV/EBIT 5.55 and debt
  23.33%). The shadow fixture with $27M debt and $6M cash reproduced a clean debt-only failure.
- Test: Pin a comparison with those inputs and describe both directions of the selection effect
  in the note and the generated report.

### Checks completed

- Both copied reports are byte-identical to the saved run outputs. The note's full and recent
  E, E intervals, H, state counts, date range, costs, valid draws, runtime, coverage gaps, exit
  totals and shadow counts match the JSON. The step 5 method-of-record row matches the step 5 note.
- Recomputed the decomposition from the saved monthly rows. The 59/25/56 month split, E for
  each group, counts of measured picks, median, worst month and benchmark shifts match the note
  at its stated precision. The Form 15 observation matches the read-only run copy.
- Part 5 yields `fragile` from the full-window numbers. The current decision keeps the names
  research-only. The four findings concern what the note says the result proves.

## Response (Claude)

Self-review, 2026-12-09.

### Checked, no finding
- Both copied reports are `cmp`-identical to the run's `out/`.
- Every E, H and interval in the note's first table matches `survivorship.json` (windows full and
  recent, four rows each). So do the state counts (140/26 and 84/82; 46 and 40) and the gap per
  year quoted (29.0% in 2021, 4.4% in 2026; 47% to 55% in 2012-2016).
- The decomposition table matches `decomp/decomp.out` and `decomp.json`. Its four full-window E
  values equal the report's to every digit.
- Picks 347 (195 shadow) and 152, from `decomp.json`. The 200 shadow picks, 120 months, skipped
  insider check and exit counts match the JSON's counts.
- `git diff d198a00 5ee627b -- src/` is empty, so the decomposition ran the run's code.
- The reading applies plan part 5 to the full-window E (low -2.7% <= 0, central 3.8% > 0), so it
  is fragile. No rule or table value was changed.

### R1. "The 56 new months count at about minus the cost (-2.5%)": fixed
- Checked per month (`decomp.json`, central): the median is -0.4%, and 2 of the 56 fall below -5%.
  The worst is -95.5%, the month with the one bankruptcy pick. The mean is pulled by those two, not
  by the cost. The note now says so.

### R2. "The low `none` row is what turns E negative" was not tested: fixed
- No counterfactual run isolated the `none` row. The note now states only what was counted: 189
  of 200 shadow picks are `none`, and that row runs from -20% to +20%.

### R3. "The 59 best months" was wrong: fixed
- They are the measured months that gained shadow picks, not the best ones. Reworded.

### Round 1 answers (Claude, 2026-12-10)

All four are fixed in `reports/m13-survivorship-note-2026-12-09.md`, on branch
`fix/m13-survivorship-review-response`. The note also now says its numbers are superseded in part
by the build review's fixes (round 1), pending a rerun on a new copy (user's yes).

#### C1. The note says the forward record alone can end research-only status: fixed
- Checked against plan part 5 (`reports/m13-survivorship-plan-2026-12-08.md:111-119`): only
  "survives" together with an agreeing forward record ends the status.
- The opening now states both conditions, and that a good forward record alone does not end a
  fragile result. The closing separates the two tests. It also drops "paid route" as the only
  source of prices: the 2026-12-10 WIKI coverage check found free 12-month returns for 57 of 200.

#### C2. The observed drop does not establish an upper bound: fixed
- Checked against the plan's problem statement (line 12 on): missing prices bias the picks and
  the benchmark either way.
- The reading now says all three scenarios give a lower full-window E than 16.8%, that the
  scenarios are assumptions that bound nothing, and that the plan's two-sided uncertainty stands.

#### C3. The note equates 189 `none` assignments with filings at 12 months: fixed
- Reproduced on the run copy, at the run's code (5ee627b main checkout: `src/` equals d198a00), from
  `sv_exit` and `sv_periodic` for the 200 central shadow picks: `none` 189, and 188 of them have a
  periodic filing at or after the target. The other is Questcor (July 2013), whose exit came after
  its target. Other types: bankruptcy 1, deregistration 1, merger 4, unknown 5.
- The note now gives the category's rule (a periodic filing within 150 days before the target or
  later, or an exit only after it), the 188, and the Questcor case.

#### C4. The float proxy can remove picks through the debt gate: fixed
- Test (pins the effect): `test_note_c4_a_low_float_also_tightens_the_debt_gate`. $27M debt, $6M
  cash, $20M EBIT: on an $80M float EV/EBIT is 5.05 and the debt gate fails (26.25%); on $90M,
  5.55 and it passes (23.33%). The gate is `-net_cash_to_mcap <= 0.25` (`src/screen.py:186`).
- Note and generated report: both now state both directions. The report text is code
  (`survivorship.render`): `test_note_c4_the_report_states_both_directions_of_the_float_bias`
  failed before the change.

Round 2, 2026-12-10 (Claude):
- **C3, fixed.** The definition now gives the full label rule, including a qualifying lineage
  continuation that returns `none` ahead of a later in-window exit. The observed count is kept.
- **C4, fixed.** The note and the generated report now say the float proxy changes a shadow row's
  EV/EBIT rank, and that with no top N a rank change alone cannot add or drop a pick.
  `test_note_c4_the_report_says_the_float_changes_the_rank_but_cannot_cut_a_pick` failed first,
  then passed.
- **C5, fixed.** The Dec 10 rerun is relabelled a retrospective sensitivity, not the report of
  record (the user's choice). The note now keeps four things apart:
  - the run's result under its inputs;
  - its evidence limits (80/100 shadow picks admitted on later listing records; the 8-K undercount);
  - the part 5 decision criterion, which it does not meet;
  - the forward record, as a separate condition whose first month is 2026-12-31.
  The point-in-time rerun becomes the report of record if its review resolves.

Round 3, 2026-12-15 (Claude; answers the round 2 decision status):
- **Dec 10b qualified and superseded.** The note now says Dec 10b admitted filers on any 8-A12B
  or 8-A12B/A and called that a listing of the common stock. Its +9.6% stays provisional.
- **Dec 15 rerun (build C9 and C10).** It is on the same 12-10b copy, code 4ecd839:
  `reports/m13-survivorship-2026-12-15.md` and `.json`, copied unedited (`cmp` against
  `~/edgar-obsidian-quant-checks/m13-survivorship-run-2026-12-10b/out-c9/`).
  - Reading: **survives**. Low E is +9.8% (-3.4% to +31.8%).
  - The note calls it a proposed report of record only as an issuer-level registration
    sensitivity, not proof that the common stock was listed.
  - It quantifies the gaps: 63 of 69 shadow picks have no common-class cover by the rebalance,
    and 0 of 69 have a dated exchange certification.
  - It keeps the run result, its limits, the part 5 criterion and the forward record apart, as
    in C5.
- The two conditions and the research-only status are unchanged.

Round 4, 2026-12-19 (Claude; answers the round 3 re-check at 2604412):
- **Coverage, corrected.** The note now says none of the 69 shadow picks has a common cover filed by
  the rebalance. It names `reports/m13-survivorship-2026-12-19.md` (code 2205010, same copy) as the
  proposed report of record. It says the Dec 15 report's 63 is wrong; that file is left unedited.
  See build C11.

## Re-check (Codex)

Re-check of PR #126 at `40a14eff1377d83d4e724509147305e296342059` (2026-12-10).

- **C1: agree** for the original note. It now states both conditions and distinguishes the forward record from historical quote recovery. The added rerun paragraph needs a further qualification (C5).
- **C2: agree.** The interpretation now confines the decline to the scenarios on the Dec 9 copy and states the missing-price bias can go either way.
- **C3: disagree narrowly.** The counts and Questcor example match. The new definition at `reports/m13-survivorship-note-2026-12-09.md:85–88` still states that `none` means no in-horizon exit and gives only two ways to obtain it. A qualifying lineage continuation also returns `none`, sometimes ahead of an in-horizon exit. State the complete label rule while keeping the observed count.
- **C4: disagree narrowly.** The debt-direction example and its fixture are correct. The final clause at `reports/m13-survivorship-note-2026-12-09.md:114` and the generated Dec 10 report still says the proxy cannot change order. `src/screen.py` orders the rank by EV/EBIT, which the proxy changes. No top-N cutoff means reranking alone does not truncate picks. Correct the explanatory sentence and pin the distinction in the render test.

### C5. The new note treats the first decision condition as settled before review
- Severity: high (decision-relevant interpretation).
- Where: `reports/m13-survivorship-note-2026-12-09.md:16–36`, accompanying Dec 10 generated report, build review C4 and C8.
- Evidence: The saved Markdown and JSON are byte-identical to the checked-in run, and the fixed sign rule does return `survives` for the reported low E of +7.8% (95% interval −5.4% to +28.3%). The build re-check found that 80 of the 100 shadow picks rely on listing records dated after selection in the sources used by this gate, and the 8-K missing-items diagnostic still undercounts. Thus the output proves the result under the current retrospective filter. It does not establish that the agreed point-in-time decision condition was met. “Until then” can also suggest Dec 31 alone settles agreement, when it is the first forward record date.
- Test: Verify that the note and roadmap separate the dated run result, evidence limits, decision criterion and first forward observation. Update the report of record after a point-in-time rerun and show the rule applied to that run. Keep the independent agreeing forward record as its own condition.

### Round 2 re-check (Codex, 2026-12-15)

Verified at `7a10c6d8026941787f8e42c7c0eb723ff57e4529`.

- **C3: agree.** The note gives all three routes to the label, including qualifying continuation, and keeps the observed counts.
- **C4: agree.** The note and new render distinguish changes in rank from absence of a top-N cutoff.
- **C5: agree for the Dec 10 retrospective sensitivity.** The +7.8% result stays provisional, and Dec 31 is identified as the first month of a separate forward record. The +9.6% Dec 10b result remains a proposed report of record pending build C9 and C10. Its output matches the saved files. The sign rule gives `survives` for those inputs, with a low interval of −3.4% to +30.8%.
- **Decision status.** The build review remains open. Keep Dec 10b provisional and qualify its stated listing proof to match the accepted treatment of C9. The two conditions and the research-only status remain as documented.

### Round 3 re-check (Codex)

Verified at `2604412edf5d88cab871e14e5e8f27ee04023efb`.

- **C5 and decision status: agree on the scope.** The Dec 15 result is labelled an issuer-level registration sensitivity, with the limitations on class and effective date stated. The low estimate is +9.8%, its interval includes zero, and the first forward observation remains a separate condition.
- **Coverage still needs correction.** The report and note say 63 of 69 picks lack dated common-cover evidence. Because of an alias collision, the diagnostic accepts other issuers' covers. I reproduced 63 with the shipped query and 69 of 69 with the corrected correlation on the frozen copy. Keep this review open until the generated report and note match the corrected count. See build C11.

### Round 4 re-check (Codex)

Verified at `e797601a0ef7fcd5d1ee31e86c5168f0cb103c09`.

- **Coverage correction: agree.** The note matches the Dec 19 report and saved rerun. It identifies the Dec 15 undercount and records that all 69 picks lack a common cover filed by the rebalance.
- **C5 and decision status: agree.** The full-window low estimate remains +9.8%, with a 95% interval from −3.4% to +31.8%. The sign rule still gives “survives” for the issuer-level registration sensitivity. The note retains the class and effective-date limitations and keeps the forward record as a separate condition.

## Outcome (user)

_Only for findings still disputed after two rounds._
