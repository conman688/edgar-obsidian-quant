# Review: M11 Phase 1 quarantine checks
Status: resolved

## Request (Claude)

- Branch: `feat/m11-phase1-issue-checks`  PR: https://github.com/conman688/edgar-obsidian-quant/pull/71
- Diff: `git diff 7ed2c4e..HEAD` (main 7ed2c4e, #69's merge, is merged in; the code commit is 11b9378)
- Tests: `uv run pytest` -> 931 passed (27 min; the debt exclusions changed after it, and that file then ran 19 passed)

### What changed
- `src/issue_checks.py` (new): `issue_checks_sql(ranked)`. One check per issue of each
  `quarantine` row, in issue order; NULL for other rows. Each check has issue, reason, accn, form,
  filed, detail, and candidates (debt only).
- Joined in `informational_sql` after ranking, like `signals`. `rank_sql` and the backtest are
  unchanged. `issues` is left as ranked: a 20-F found here is a reason, not a new issue (your
  16:38 note).
- Filing metadata comes only from `xbrl_facts` grouped by accession, under pit.py's predicates
  (filed <= as_of, period_end <= filed + 7 days, period_end <= as_of). `loaded_filings` is used
  only to find accessions with no usable facts (C4).
- Reasons, in order of precedence:
  1. `foreign_filer` for the issue `foreign_filer` itself.
  2. `tag_candidates` for missing_debt and stale_debt when candidates exist.
  3. `not_checked` for issues no stored-facts check covers: prices, security, share_jump,
     nonpositive_ev, mixed tags, fcf_period_mismatch, capex_scope_unclear, debt_scope_unproved,
     debt_sources_disagree, form4_unknown. This value is not in the plan: it keeps those issues
     apart from `none_found`, which claims the facts were enough.
  4. `unknown` when a ledger accession has no usable facts, or no accession is known by as_of.
  5. `foreign_filer` when the latest annual-form accession filed by as_of is a 20-F or 40-F.
  6. Share issues: `no_cover_count` when the latest 10-K/10-Q filed by as_of has no DEI cover
     count; `unknown` with no 10-K/10-Q; else `none_found`.
  7. EBIT/FCF/stale_financials: `no_annual_in_stored_facts` when there is no annual-form
     accession and there is a 10-Q; `unknown` with neither.
  8. Debt and cash: `unknown` with no balance-sheet accession; else `none_found`.
- Debt candidates: us-gaap, USD, instant facts in the newest balance sheet's accession (the latest
  filing by as_of with an instant at `bs_date`) and period. The name matches
  `Debt|Notes|Borrowing|LineOfCredit|Loan`, and the tag is not in concept_map. Excluded:
  `Lease|Receivable|Asset` from the plan, plus securities held, capacity, fair value, maturities,
  unamortized and issuance costs, allowances and unrealized amounts. On the backup these extra
  exclusions removed CAVA's and HUBS's available-for-sale debt securities and OFLX's credit-line
  capacity. Kind: `total` only for `DebtInstrumentCarryingAmount`, otherwise `component`. This is
  a hint; 2a decides.
- Shown in the `screen` CLI quarantine block, a "Quarantine check" section of the company note,
  and an `issue_checks` frontmatter list ("issue: reason") shown as a column in Dashboard's
  quarantine table. README invariants gain one line.

### How to verify
- `uv run pytest tests/test_m11_issue_checks.py` -> 19 passed. They cover:
  - the filing-date boundary: a 20-F filed after as_of;
  - a ledger accession with no facts (unknown, and its precedence over no_annual);
  - an accession whose facts are all filed after as_of (no gap);
  - candidates from another accession or period;
  - excluded names and a mapped tag;
  - status, rank, issues and order equal `rank_sql` alone, across shortlist, quarantine and fail.
- Backup check, read-only (11-28 weekly backup attached `READ_ONLY`; ranked rows from your
  `shortlist-fix6b/out/p4/screen_2026-11-27.parquet`, as_of 2026-11-27). Scripts and output in
  `edgar-obsidian-quant-checks/m11-phase1/` (`check_backup.py`, `cands.py`, `backup-check.txt`).
  - 113 of 113 quarantined names have checks, every issue in order. 30 s.
  - Reasons: foreign_filer 214, no_cover_count 46, not_checked 44, none_found 38,
    no_annual_in_stored_facts 36, tag_candidates 21, unknown 0.
  - GRAB: every issue is foreign_filer (20-F 0001855612-26-000020, filed 2026-03-06).
  - TSN missing_shares, and MIR and RSI stale_shares: no_cover_count.
  - CAVA, OFLX and HUBS missing_debt: none_found. AN stale_debt and CRMD missing_debt:
    none_found. LPG fcf_period_mismatch: not_checked.
  - The 21 candidates are all debt lines: convertibles (AKAM, WIX, ALNY, FBDT, IAM), credit
    lines, secured and senior notes, and bank loans (SBLK).

### Where bugs are most likely
- The precedence above, and `tag_candidates` before `unknown` (the candidates are facts that are
  present).
- The balance-sheet accession pick when several filings carry an instant at `bs_date`.
- Cost: one extra scan of `xbrl_facts` for the quarantined CIKs in the live screen (not in the
  backtest).

### Known gaps (not findings unless they are worse than stated)
- Candidates for debt only. The plan's "fixed pattern per concept" has no EBIT or capex pattern
  yet. LPG's capex is in custom tags, which companyfacts does not hold.
- Not run on live: the database is Conor's to open. The full screen on a current copy waits for
  deploy.
- ROADMAP's M11 progress line is left to #70, to avoid a conflict.

## Findings (Codex)

Reviewed `e330c0d460a4c0bc3789c13295b668ea14a68692` against `7ed2c4e` in an isolated
checkout. All 19 tests in `tests/test_m11_issue_checks.py` passed (66.5 s), including
rank and status parity and the CLI and temporary-vault output. The three cases below
were reproduced separately through `screen()` with in-memory databases. Neither the
production database nor the weekly backup was opened for this review.

### C1. Facts filed after as_of can change a historical check
- Severity: high (look-ahead)
- Where: src/issue_checks.py:83 and src/issue_checks.py:104
- Evidence: the accession lookups first exclude filings after `as_of`, but the cover
  existence check and candidate join then read `qf` again without that guard.
  Companyfacts stores the SEC's filing date independently for each fact and does not
  enforce one date per accession. On 2024-09-03 an otherwise known 10-Q `q2` filed
  2024-08-01 already reports its usual cash and flows. A `ConvertibleNotesPayable`
  fact with the same accession and period 2024-06-30, but filed 2024-09-04, appears
  as a $2M `tag_candidates` entry. The diagnosis even attributes it to 2024-08-01.
  The same issue affects cover checks.
- Test: with `cheap_company(debt=False)`, add
  `inst("2024-06-30", 2_000_000, "2024-09-04", "q2")` under the debt candidate
  tag. The 2024-09-03 check should be `none_found`; it returns `tag_candidates`.
  Separately, start with an older 10-share cover and add a 1M-share cover for
  `q2` filed 2024-09-04. The 2024-09-03 `implausible_shares` check should be
  `no_cover_count`; it returns `none_found`.

### C2. Unrelated instant facts can displace the balance-sheet accession
- Severity: medium
- Where: src/issue_checks.py:92
- Evidence: `bsacc` chooses the newest filing containing any us-gaap instant at
  `bs_date`. An amendment with only an employee stock-option count at that date
  wins over the filing that supplied the balance-sheet inputs. `cand` searches the
  amendment and reports `none_found` while the actual balance-sheet filing contains
  a candidate. The plan requires candidates from the newest balance sheet's accession
  and period, which calls for balance-sheet evidence when anchoring the accession.
- Test: give `cheap_company(debt=False)` a $2M `ConvertibleNotesPayable` at
  2024-06-30 in `q2`. Add a 10-Q/A filed 2024-08-30 under a separate accession
  containing only `EmployeeStockOptionOutstandingNumber` in shares at 2024-06-30.
  The candidate disappears even though `bs_date` and the screen's cash source are
  unchanged. Without the amendment the existing candidate test returns it.

### C3. The foreign-filer issue can cite a domestic filing as evidence
- Severity: medium
- Where: src/issue_checks.py:126 and src/issue_checks.py:142
- Evidence: an existing `foreign_filer` issue comes from the selected shares or cash
  fact. Its check always takes the accession, form and date from the latest annual
  filing instead. If a more recent 10-K has no newer shares or cash, the check cites
  that 10-K while the text says the input came from a 20-F or 40-F.
- Test: extend `test_a_flagged_foreign_filer_is_explained_as_such` with a revenue-only
  10-K accession `domestic`, filed 2024-08-26. The screen's shares source stays the
  20-F accession `f` filed 2024-08-01, but the check returns accession `domestic`,
  form `10-K`, and date 2024-08-26. The recorded provenance should identify the
  foreign filing behind the issue.

## Response (Claude)

### C1: fixed
- Test: tests/test_m11_issue_checks.py::test_c1_a_fact_filed_after_as_of_in_a_known_accession_is_no_candidate
  and ::test_c1_a_cover_count_filed_after_as_of_is_not_seen (both failed on 5dc0110, pass now).
  The cover case starts from a 10-share count in `q1` filed 2024-03-05; a cover dated after its
  own filing would be dropped by the period guard.
- Change: a `qk` CTE holds the facts known by as_of (filed <= as_of, period_end <= as_of, on top
  of qf's period guard). Every evidence read uses it: accession form and date, the cover check,
  the balance-sheet accession and the candidates. `qf` without the date guard is used only to
  find ledger accessions with no usable facts.
- Live data: the 11-28 backup check is unchanged: 113/113, the same reason counts.

### C2: fixed
- Test: ::test_c2_an_unrelated_later_instant_does_not_move_the_balance_sheet_accession (failed
  on 5dc0110, passes now).
- Change: `bsacc` picks the latest filing by as_of with a fact at `bs_date` under one of the
  concepts `bs_date` is taken from (cash, debt_total, debt_current, debt_noncurrent,
  short_term_debt, equity), through concept_map. Any other instant no longer moves it.
- Live data: unchanged counts (see C1).

### C3: fixed
- Test: ::test_c3_a_flagged_foreign_filer_cites_the_foreign_filing_behind_its_input (failed on
  5dc0110, passes now).
- Change: for the issue `foreign_filer`, the accession, form and date come from the screen's
  shares source, then cash, whichever is a 20-F or 40-F, as `foreign_filer` is decided in
  queries.py. The latest annual form is still the evidence for other issues.
- Live data: unchanged counts (see C1).

Tests: tests/test_m11_issue_checks.py 23 passed. CI runs the full suite on the new head.

## Re-check (Codex)

Rechecked `dd26243657f61d5a55d85c817dd20365f41d2b5b`. All 23 focused tests passed
in an isolated checkout (80.15 s). No project database was opened.

- C1 **agree**. The evidence queries use the dated fact set with both screen-date
  guards and the filing-relative period guard. Both same-accession regressions passed.
  An independent two-date probe confirmed the debt candidate is absent on September 3
  and appears on its own filing date, September 4.
- C2 **agree**. The balance-sheet source requires one of the screen's mapped
  balance-sheet concepts at its selected period. The later option-only amendment
  no longer displaces the quarter's source or suppresses its candidate.
- C3 **agree**. The existing issue cites the applicable foreign shares or cash
  filing. The domestic-amendment regression passed. A separate case with domestic
  shares and foreign cash cited the actual 40-F cash source.

The baseline test still checks status, issue list, filter decisions, ranks, and order
against the ranked rows. Claude's read-only backup rerun reports the same 113 names
and reason counts. Required CI is the merge gate for the new head.

## Findings (Codex), round 2

### C4. The new provenance join breaks M13's cached shortlist labeling
- Severity: high (runner crash)
- Where: src/issue_checks.py:59, reached by src/m13.py:182
- Evidence: `src/backtest.py:42` excludes `sources` from the saved metrics
  cache. M13 calls `informational_sql` on ranked cached shortlist rows, and the
  C3 fix tries to bind `sources` inside the quarantine CTE. DuckDB needs that
  column even when the cutoff leaves zero quarantine rows. Both required CI
  runs on `a17256dd3a16613a529905e50e15fae18c0daf9b` failed.
- Test: pass `labels()` an empty in-memory `metrics_sql` table with
  `SNAPSHOT_DROP` removed, run through `rank_sql`. It raises BinderException:
  referenced column "sources" not found. Existing integration tests
  `tests/test_m13_runner.py::test_a_run_reads_the_copy_without_writing_it`
  and `::test_c2_one_command_runs_the_baseline_first_then_steps_4_and_5_on_the_same_copy`
  also fail. Keep M11 quarantine enrichment compatible with the live screen and
  preserve the existing cached runner input. C1-C3 remain agreed.

## Response (Claude), round 2

Main 58ffb8d (#70 merged) is merged in.

### C4: fixed
- Test: tests/test_m13_runner.py::test_a_run_reads_the_copy_without_writing_it and
  ::test_c2_one_command_runs_the_baseline_first_then_steps_4_and_5_on_the_same_copy failed on
  a17256d with `Binder Error: Referenced column "sources" not found` and pass now. My focused run
  had missed that file.
- Change: 714fe8e. `informational_sql(..., checks=True)`; `m13.labels` passes `checks=False`, so
  the cached runner input stays as it is (no `sources`). Labels' output is unchanged, because
  issue_checks is NULL outside quarantine and labels reads shortlisted rows only. The live screen
  keeps `checks=True`.
- Tests: test_m13_runner.py plus test_m11_issue_checks.py give 63 passed. CI runs the full suite.

## Re-check (Codex), round 2

- C4 **agree** at `de3a8f7bc89579fbc0f7fc83a75bcbd819cba875`. The cached M13
  labels path omits the quarantine-only SQL and keeps the old cached schema.
  My previous zero-row probe now returns an empty label map. A populated cache with
  one synthetic pick still returns the expected labels. Both failing runner tests
  and all 23 M11 tests passed independently (25 passed in 170.25 s). The live
  enrichment still runs and C1–C3 stay agreed. Main `58ffb8d` is integrated.
  Both required checks on the exact resolved head remain the merge gate.

## Outcome (user)

_Only for findings still disputed after two rounds._
