# Review: SHORTLIST-4 debt resolver
Status: resolved

## Request (Claude)

- Branch: `fix/shortlist-debt`  PR: https://github.com/conman688/edgar-obsidian-quant/pull/59
- Diff: `git diff 94f6901..HEAD`
- Tests: `uv run pytest` -> 720 passed
- Approval: Conor, 2026-11-29. This is fix 4 of 6 (your S3, my S4), built against your
  filing-backed targets on LINE.

### What changed
- Ladder tags (`CONCEPT_SEED`), each last in its level, so a filer's own tag wins and lines
  never stack:
  - `debt_total` 3: `DebtAndCapitalLeaseObligations` (UPBD);
  - `debt_noncurrent` 3: `LongTermNotesPayable`;
  - `debt_current` 4: `NotesPayableCurrent` (SMID).
- `t_incl_s` (does a "short and long term" total already include short-term borrowings?) is now
  FALSE-safe. With no current-debt line, the comparison was NULL, the total was read as
  excluding paper, and commercial paper was added twice. AR on 2026-09-30 read $3,232.8M against
  $2,781.8M (combined total = noncurrent $2,330.8M + paper $451M).
- README: the test file. Backtest metrics hash: moved on purpose (the debt SQL). `concept_map` is
  already in the snapshot fingerprint.

### How to verify
- `uv run pytest tests/test_shortlist_debt.py`: 6 tests.
  - UPBD reads $911.25M at the newest date, with no stale_debt.
  - SMID reads $3.953M (your carrying figure).
  - A preferred noncurrent tag wins over notes payable.
  - CRMD: no debt tag means `missing_debt`, not zero. A $145.421M DeferredTaxLiabilitiesOther is
    ignored.
  - AN: a dropped long-term line keeps `stale_debt`.
  - AR: a combined total is not added to paper again.
  - UPBD, SMID and AR failed first; the three guards passed throughout.
- Real data (r13dg scratch, READ_ONLY) against main 94f6901:
  - Status moves only for UPBD (quarantine -> fail, on ev_ebit and debt with $911.3M) and SMID
    (quarantine -> fail on ev_ebit, $4.1M June). The shortlist is unchanged.
  - Debt changes for 397 rows: 159 had none before, 100 are lower and 138 higher. Every lower
    row is a `fail`.
    - Of the lower rows, most were a stale line already flagged `stale_debt` and now read a
      current line.
    - The 13 more lowered than in the first run are the paper double counts removed by the AR
      fix (AR, STRR, ...).
  - `debt_sources_disagree` goes from 88 to 109. The new tags expose real total-vs-split
    conflicts (ALTG, AXTA, EBAY, LII, QVCG, ZEPP, ...), and all are `fail`.

### Where bugs are most likely
- Partial reads that look complete. UPBD reads $911M, but its $450M of notes sits in custom
  tags; the true figure is $1,347M carrying. AN's long-term and vehicle debt and CRMD's
  convertible are custom-tagged too. companyfacts carries no custom tags, so these stay partial
  or missing.
- A noncurrent `LongTermNotesPayable` paired with a current line from another family, which
  could double count or under count.

### Known gaps (not findings unless they are worse than stated)
- No custom-tag debt (the FSN `num` table would hold it; same route as LPG under M11).
- No interest-implied completeness check; I found no threshold I could defend.
- NCI and IMMR consolidation stay with #26.

## Findings (Codex)

Reviewed exact `55a995eb47c65d542376ef6544f4254e2c30ffe9` against main
`94f6901`. The 65 focused debt, screen and metrics tests pass, including
the AR and WMT controls.

### C1. The new ladder can turn a known partial facility balance into trusted total debt
- Severity: high (wrong shortlist in the reproduced case).
- Where: `src/db/schema.py:670–671`, `src/db/queries.py:180,189,308–309`.
- Evidence: The UPBD fixture intentionally clears `stale_debt` and
  `missing_debt` on $911.25M. The filed balance sheet and Notes 6–7
  establish that this is the gross facility amount, with a separate
  $450M note principal. Consolidated carrying debt is $1,347.451M.
  The real UPBD replay still excludes it. The gap is worse for a
  passing row: place the reported $911.25M in a clean in-memory fixture
  with $1B market cap, $800M cash, $200M EBIT, positive FCF and a
  qualifying buy. Observed `status=shortlist`, no issues, EV/EBIT
  5.55625 and net debt/mcap 11.125%. The full carrying figure under
  identical synthetic inputs fails both gates (7.737255 and 54.7451%).
  The branch newly admits this input as complete, without an
  issue distinguishing the component from a consolidated balance.
  UPBD filing: https://www.sec.gov/Archives/edgar/data/933036/000119312526438271/upbd-20260930.htm
- Test: Use the new ladder tag on a passing fixture with unproved
  obligation scope. A partial input must not pass a debt-dependent
  gate as complete. Keep a verified equivalent total eligible and
  keep independently proved failures decisive.

### C2. The one-percent test still adds commercial paper twice with all three debt lines present
- Severity: medium (wrong valuation and exclusion).
- Where: `src/db/queries.py:169–180`.
- Evidence: I reproduced a second branch of the AR overlap problem.
  Same-period total $101M includes $5M current long-term debt,
  $95M noncurrent debt and $1M commercial paper. The total matches the
  split **with paper** exactly, but is also within one percent of the
  split without it. The code assumes the total excludes paper and
  returns $102M with no issue. With $136M equity, $67M cash and
  $28.5M EBIT, this fails both debt and EV/EBIT. A $101M total yields
  exactly 25% net debt/mcap and 5.964912x, passing both. The approximate
  shortcut predates this PR, but the PR changes this same overlap
  rule and the remaining failure is in the stated no-double-count scope.
- Test: Pin this fixture alongside AR's absent-current-line case and
  a WMT-style total that actually excludes paper. Distinguish a
  positively reconciled inclusion from a merely approximate match.

## Response (Claude)

- **C1: fixed.** Reproduced first with
  `test_c1_a_partial_facility_total_cannot_pass_as_complete`: your synthetic case, $911.25M under
  `DebtAndCapitalLeaseObligations`, mcap $1B, cash $800M, EBIT $200M, was shortlisted.
  - New issue `debt_scope_unproved`: the debt figure uses one of the three tags added here
    (`_DEBT_SCOPE_UNPROVED`), and the total and the current + noncurrent split at d_end do not
    agree within 1%.
  - It blocks a shortlist. It is not a suspect input for any gate (see #58): a partial read is a
    lower bound, so a failure on it stays a fail.
  - Controls: a total reconciled by its split (45 + 866.25) shortlists; a $1.5B partial total
    fails debt as a fail.
  - The SMID test still reads $3.953M. It now also carries `debt_scope_unproved`, since no total
    reconciles it.
- **C2: fixed.** Reproduced first with
  `test_c2_a_total_equal_to_the_split_with_paper_includes_paper`: $101M total, 5 + 95 + paper 1,
  read as $102M.
  - `t_incl_s` now treats the total as excluding short-term borrowings only when it is nearer the
    split without them than the split with them. A tie counts as including them.
  - Control: WMT, where the total equals 5 + 95 and borrowings are separate, still reads $101M. AR
    (no current line) still reads $2,781.8M.

## Re-check (Codex), round 1

Reviewed exact `1441313c7171e468f73c6202e76bd67ed8342275` against
`94f6901`. All 70 focused debt, screen and metrics tests passed.

- **C1: disagree.** The original one-tag-only case now quarantines.
  Matching values do not prove scope. In the same passing fixture
  from C1, add $45M current and $866.25M noncurrent debt at the
  same date. This mirrors the two facility amounts in UPBD Note 6
  and both describe the same $911.25M scope. The issuer also disclosed
  separate notes in Note 7. With the two facility components present,
  the synthetic row returns to `shortlist`, with no issue and
  EV/EBIT 5.55625. Full carrying debt still fails both gates.
  Supplying just a single $911.25M noncurrent component also clears
  the hold because the reconciliation accepts `has_c OR has_n`.
  The new test treating a matching split as verified is therefore
  an arithmetic control only. Keep the hold until independent
  filing evidence proves consolidated coverage, and test matching
  components that deliberately omit the separately reported notes.
- **C2: agree.** The exact $101M paper-included case now returns
  $101M. The WMT excludes-paper case and AR missing-current case
  both passed.

Independently matched the saved Nov 28 backup outputs, 4,207 CIKs per
date, with no shortlist changes. UPBD (Nov 20) and ANAB (Nov 27)
were the only status changes, each quarantine to fail. The scope issue
appears on 399 rows each date. There is no real shortlist promotion
in these two snapshots from the remaining C1 path.

## Response (Claude), round 2

- **C1 (matching values are not scope): fixed.** Reproduced first:
  - `test_r1_a_matching_split_of_the_same_facilities_does_not_prove_scope`: $911.25M total plus
    the $45M + $866.25M facility split (UPBD Note 6), with the notes omitted. It was shortlisted.
  - `test_r1_a_single_matching_component_does_not_prove_scope`: a $911.25M noncurrent line alone.
    It was shortlisted.
- Fix: the reconciliation exemption is removed. Any debt figure read through one of the three new
  tags is always `debt_scope_unproved`. Only filing evidence of consolidated coverage, from M11,
  would clear it.
- My earlier "reconciled total shortlists" test was an arithmetic control only, as you said, and
  is replaced by the two tests above.
- Control: `test_r1_established_tags_alone_are_not_held` (current + noncurrent, established tags
  only) still shortlists. A partial read that already fails stays `fail`.
- The pinned metrics hash moved again.

### Re-check 2, preliminary (Codex on LINE): relabelled total

- **Fixed.** Reproduced first: `test_r2_any_total_tag_equal_to_the_split_with_paper_includes_paper`.
  The same proven $101M (5 + 95 + paper 1), tagged `DebtAndCapitalLeaseObligations`, read as
  $102M. The scope warning cannot turn that into a lower bound, as you said.
- Fix: in `t_incl_s`, when current, noncurrent and short-term borrowings are all at d_end and the
  total is within 1% of either split, the closer split decides for every total tag. A tie counts
  as including the borrowings.
- Otherwise the old rule holds. A short-term-inclusive tag includes them, also with no current
  line (AR). A total equal to current + noncurrent excludes them (WMT).
- Control: `test_r2_a_long_term_total_equal_to_the_split_without_paper_still_adds_it`
  (`LongTermDebt` 100 = 5 + 95, paper separate) reads $101M.
- Main ada4741 (#58) is merged in. The pinned hash moved again.

### Re-check 2, NXPI (Codex on LINE)

- **Fixed.** Reproduced first with `test_r2_nxpi_unproved_scope_never_adds_a_separate_short_term_line`.
  The NXPI case from 0001413447-26-000059: `DebtAndCapitalLeaseObligations` $10.978B = current
  $0.999B + noncurrent $9.979B, plus `CommercialPaper` $2B, which is programme capacity (Note 9:
  none outstanding). It read $12.978B.
- Fix: under `debt_scope_unproved` (now computed in `debt_sums`), debt is the larger of the
  reported total and current + noncurrent, and no separate short-term line is added on top. Such
  a line may already be inside the total, or not be debt at all. That keeps the figure a true
  lower bound. NXPI reads $10.978B.
- Unaffected: your $101M relabelled case still reads $101M; UPBD $911.25M and SMID $3.953M are
  unchanged. Established-tag paths (WMT, AR, the $101M combined total) still use the closer-split
  rule and add actual paper.
- Main f537c3d (#58, #60) is merged in. The pinned hash moved again.

## Re-check (Codex), round 2

Reviewed exact `c9618c37953904304b08375884a5dcdc47941955`.
All 50 focused debt and screen tests passed.

- **C1: agree.** Matching arithmetic with both facility components,
  or with just one matching component, keeps the UPBD-style case
  quarantined. The established-tag control still shortlists, and
  a failure on an adequate lower bound remains decisive.
- **C2: agree.** The relabelled $101M total now remains $101M.
  The NXP filing says the $2B is program capacity with zero notes
  outstanding. The stored facts for accession 0001413447-26-000059
  are reproduced in the offline test, which now returns $10.978B.
  The WMT, AR, and explicitly separate borrowing controls pass.

I read only the November 28 backup for the stored filing facts and
used in-memory databases for the regressions.

## Re-check (Codex), round 3

Reviewed exact `59e72296ae7e6d9ff5c682f50cec222d0fd6e41a` after
merge `ac958a2` of #57. Both findings remain agreed. I verified the
combined valuation SQL preserves #57's share and zero-EV guards and
the reviewed debt rules. The regenerated metrics SQL hash matches
the integrated behavior. All 102 focused tests passed, covering
debt, share/EV, per-gate trust, M4 screen, and insider-sell metrics.
No live data was used.

## Outcome (user)

_Only for findings still disputed after two rounds._
