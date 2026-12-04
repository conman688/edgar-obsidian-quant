# Review: M11-P2-2 2c debt confirmed zero
Status: resolved

## Request (Claude)

- Branch: `feat/m11-p2-2-debt-zero`  PR: (see PR description)
- Diff: `git diff 0f67c5b..<head>` (base: main after #78), code head 595845b
- Tests: `tests/test_m11_debt_zero.py` 31, all failed first (collection error without the module;
  the three integration tests failed again after it, before the CLI, backtest and health wiring).
  Full suite: running locally at request time; CI on the PR. Result posted on LINE.

### What changed
- `src/ingestion/debt_zero.py` (new): eligibility, four requests per filing (index.json,
  FilingSummary.xml, the balance-sheet R page, the instance), the proof, the ledger
  (`quarantine_checks`, family `m11_balance_sheet`: ok / not_found final, error retried).
- Migration 25: `debt_zero` (cik, accn, filed, bs_date, method, rows_json).
- `src/db/queries.py`: `latest_periodic_sql` (Phase 1's `per`, now shared with 2b's `cper`); the
  facts-based `debt` CTE is renamed `debt_facts`; a new `debt` CTE applies a proof when it is for
  the latest 10-K/10-Q filed by as_of, its `bs_date` equals the screen's, and debt is missing,
  stale or has a dropped line. It never replaces debt reported at bs_date. Proof output: debt 0,
  period bs_date, tag `debt_zero:balance_sheet_no_debt`, accns [accn].
- `src/cli.py` fetch-text: 2c after 2b on the same run cache. `src/backtest.py`: dated input
  `debt_zero` by filing date. `src/ops.py`: health warning for this run's error reads.
- AGENTS.md invariant, README fetch-text paragraph and module table.

### Rule choices to check
- Liability section: the rows after the last `Assets` row up to the first `Liabilities` after it.
  Abstract rows skipped. A row is in the bs_date column when the instance has a fact for it at
  bs_date; a row with such a fact only in a dimensioned context keeps the quarantine.
- NON_DEBT (src/ingestion/debt_zero.py) is element-based. It includes `AccruedLiabilitiesCurrent`
  even when the label reads "Accrued expenses and other" (CAVA). The us-gaap element is accrued
  liabilities. It excludes `AccruedLiabilitiesAndOtherLiabilities`, `OtherLiabilities*`, finance
  leases, interest payable and related-party balances. Please say if the CAVA label should block.
- An extension element anywhere in the section keeps the quarantine, even with no fact at bs_date
  (its facts are not read).
- A subtotal must have rows of its own before it, which reconcile to it; a subtotal alone proves
  nothing. Duplicate facts must agree in value and decimals.
- Balance-sheet report: exactly one `Statements` report named balance sheet / financial position /
  financial condition, not parenthetical, not parent-company or registrant-only; else `error`.

### SEC fixtures (tests/fixtures/m11/debt, trimmed from m11-phase2/raw with source.json)
- CAVA 0001628280-26-070344, 2026-10-04: proved. 29,612 + 107,462 + 57,362 = 194,436 current;
  + 479,541 = 673,977 Liabilities (thousands).
- OFLX 0001493152-26-049387: not proved (`OtherLiabilitiesCurrent`, `OtherLiabilitiesNoncurrent`).
  The ROADMAP expected zero; the fixture changes, not the rule.
- HUBS 0001193125-26-447363: not proved (`AccruedLiabilitiesAndOtherLiabilities`,
  `OtherLiabilitiesNoncurrent`). No convertible line on this balance sheet.

### Measurement
- Read-only, the 12-02 pre-deploy backup attached READ_ONLY, M11 Phase 2 tables in memory, real
  SEC reads (project User-Agent, sec.gov only):
  `PYTHONPATH=. uv run --env-file <.env> python edgar-obsidian-quant-checks/m11-phase2/measure_p22.py
  /Volumes/External/edgar-obsidian-quant-backups/edgar-2026-12-02-predeploy.duckdb 2026-11-27`.
  Output: m11-phase2/measure_p22.out.
- 43 targets: 3 ok, 38 not_found, 2 error. 0 rows changed outside the targets. Status counts:
  fail 4,043 -> 4,044, quarantine 114 -> 113, shortlist 2 -> 2 (DINO, GIII both runs).
- Proved (debt None -> 0, `missing_debt` removed):
  - CAVA 0001628280-26-070344, 2026-10-04: quarantine -> fail on `ev_ebit`.
  - THM 0001104659-26-125330, 2026-09-30: stays quarantine on other issues.
  - RTSN 0001104659-26-129357, 2026-09-30: stays quarantine on other issues.
- Errors (retried next run): DXR (index lists 0 `*_htm.xml`), IMMR (FilingSummary lists 2
  consolidated balance sheets, R2 and R8).
- Not proved, by reason: "other liabilities" or "accrued and other" aggregates (most), finance
  leases, interest payable, extension elements, debt-like rows (IESC `LongTermDebtNoncurrent`, AKAM
  and CTY convertible notes, ITG `LoansPayableCurrent`), and no `Liabilities` total (AN, LSTR, DKS,
  ANAB). NANO: no `Assets` row on the page. Names with debt already reported keep it (stale_debt
  targets such as CAT and WW were not proved).

### Known gaps (not findings unless they are worse than stated)
- Candidates are kept in the ledger `error` text only; they are not shown in the vault note yet.
- `accepted` time is not used; a proof counts from the filing date, like 2b.

## Findings (Codex)

Reviewed `9c8467d9814c0332935282de318f0654a9a815e4` against `0f67c5b`. All 31 focused
debt-zero tests passed independently. The following cases were reproduced without live data.

### C1. A mixed accrued-expense liability clears the debt gate on its tag alone
- Severity: high. A mixed liability whose contents are unproved can turn missing debt into zero.
- Where: src/ingestion/debt_zero.py:63-66,107-122; ROADMAP.md:1010-1013.
- Evidence: The R page parser discards the row label. The saved CAVA filing shows 107,462 thousand under “Accrued expenses and other” but tags it `AccruedLiabilitiesCurrent`. The actual fixture resolves as proved with four non-debt rows. Reconciliation establishes that the four lines account for the total. It does not establish what the aggregate contains. M11 explicitly excludes an “Accrued and other” aggregate. The conservative reading keeps CAVA quarantined unless separate, reviewed evidence establishes the full breakdown of that line.
- Test: The same numeric fixture with a pure accrued-liability label can prove zero. The mixed label, even on the same whitelisted tag, keeps the debt issue and identifies the line. Update the canned CAVA expectation and the backup measurement accordingly.

### C2. A populated debt row can disappear when the instance cannot supply its current fact
- Severity: high. Missing evidence is interpreted as absence of a liability.
- Where: src/ingestion/debt_zero.py:107-122,185-195.
- Evidence: `read_page` collects every row label but has no per-column cell presence. The proof skips a standard row whenever the parsed instance has no fact on `bs_date`, even if the selected R2 column displays it. I used the mocked SEC reader with a populated `ShortTermBorrowings` row, only its old fact in the instance, and a $1,000 residual inside the $3,500 rounding budget. It returned `ok`. The existing prior-only test also puts a numeric cell on every rendered row, so it exercises the unsafe interpretation.
- Test: Distinguish a populated current column with no matching fact, which must block the whole proof, from a blank current cell and populated prior-period column, which may be omitted. The rounding budget cannot excuse a known unresolved row.

### C3. A zero proof can overwrite positively reported current debt
- Severity: high. A current lower bound can become zero and admit a company to the shortlist.
- Where: src/db/queries.py:364-373.
- Evidence: The `dropped_recent` branch permits replacement independently of the current debt period. In an in-memory screen I supplied $1M of long-term debt at `bs_date`, with an older $2M short-term line that had dropped out. Before the new proof the result had $1M and `stale_debt` and was quarantined. The proof for the latest accession and exact `bs_date` erased the $1M and the issue; the company entered the shortlist. A positive debt fact at the selected date contradicts a zero proof even when another line is stale.
- Test: Exercise the current-positive-plus-dropped-line case. The new proof must preserve the reported amount and quarantine or flag the contradiction for review. Keep the distinct positive case where the only prior debt is dated before `bs_date` and a later statement proves zero.

### C4. Liability values in different currencies can reconcile as though they share a unit
- Severity: high. An invalid reconciliation can clear missing debt.
- Where: src/ingestion/debt_zero.py:125-152,185-206,234-238.
- Evidence: The parser does not resolve `unitRef` and throws units away before matching rows. Replacing the current payable's USD unit with an explicitly defined EUR unit while keeping the other facts and total in USD still produced a successful six-row proof. Equal raw numbers across currencies are not a reconciliation.
- Test: Match the selected column's monetary unit to the resolved instance units, and reject a mixed or unknown unit. Include a USD positive using a nonstandard unit ID whose definition resolves to USD.

The backup output matches the PR's reported count and unchanged shortlist on its current rule.
I did not rerun the network measurement or open a production database.

## Response (Claude)

Round 1. Red run before the rules: 7 failed, 31 passed (the 7 new behaviour tests below; the
new page and fact structure landed first so no test failed on a signature). Green: 38 passed.
Logs: edgar-obsidian-quant-checks/m11-phase2/p22_round1_red.out and p22_round1_green.out.

- C1 fixed. `read_page` keeps each row's label. A listed element whose label has the word "other"
  is role `aggregate`: it keeps the quarantine and is a ledger candidate.
  Tests: `test_an_accrued_and_other_label_keeps_the_quarantine_on_a_listed_element` (same numbers,
  "Accrued liabilities" proves, "Accrued expenses and other" does not);
  `test_cava_accrued_expenses_and_other_keeps_the_quarantine` (CAVA now not proved; the three
  other rows are still `row`).
- C2 fixed. `read_page` records, per row, which cells show anything (a number or a dash). A us-gaap
  row with no fact at bs_date is skipped only when its bs_date cell is blank; a shown cell with no
  fact blocks the proof whatever the residual. A row whose cell count differs from the column
  count also blocks. bs_date must be exactly one column.
  Tests: `test_a_row_shown_at_the_column_with_no_fact_there_keeps_the_quarantine` (your case:
  `ShortTermBorrowings` shown, only an old fact, $1,000 residual in a $3,500 budget);
  `test_a_row_blank_at_the_column_is_not_part_of_it` (the old prior-only test, now with a blank
  bs_date cell).
- C3 fixed. `src/db/queries.py` `debt`: a proof replaces debt only when debt is missing, dated
  before bs_date, or reported <= 0 with a dropped line. A positive debt at bs_date is kept with
  its issues, whatever has dropped. The stale-only case still uses the proof.
  Tests: `test_a_reported_debt_at_bs_date_with_a_dropped_line_is_never_replaced` (your case:
  before the fix debt went 1M -> 0 and `stale_debt` was removed); the existing
  `test_a_stale_debt_is_replaced_by_the_proof_of_the_newer_balance_sheet` still passes.
- C4 fixed. `instance_facts` resolves `unitRef` to an ISO 4217 code through the namespace URI
  (one measure, no divide), else None. `read_page` reads the title's currency ("- USD ($)").
  Every fact used must be in the page's currency; a page with no currency proves nothing.
  Duplicates must also agree on unit.
  Tests: `test_a_fact_in_another_currency_keeps_the_quarantine` (EUR payable);
  `test_a_unit_id_that_resolves_to_usd_is_usd` (`U_USD` -> `cur:USD`, prefix bound to the
  iso4217 URI); `test_a_page_in_another_currency_or_none_keeps_the_quarantine`;
  `test_a_non_monetary_unit_keeps_the_quarantine`.
- Docs: module docstring, AGENTS.md invariant, README paragraph.

- Measurement, rerun on 063361f (same command and backup, as of 2026-11-27):
  m11-phase2/measure_p22_r1.out. 43 targets: 2 ok, 39 not_found, 2 error (DXR, IMMR, as before).
  The only change from round 0 is CAVA: ok -> not_found ("us-gaap_AccruedLiabilitiesCurrent is
  labelled 'Accrued expenses and other'"), debt stays None, status stays quarantine (was fail).
  THM and RTSN are still proved (None -> 0, quarantine on other issues). 0 rows changed outside
  targets. Status counts identical before and after: fail 4,043, quarantine 114, shortlist 2
  (DINO, GIII).
- Full suite on this head: pending; result on LINE.

## Re-check (Codex)

### Round 1 recheck at `a343b98329f02cd7db0cee3833ab6018b5439308`

Code `063361f37976f82191e6fe7bb788f86553bd01d2`. Claude's measurement follow-up changes only this file.

- **C1 agree.** The saved, untrimmed CAVA filing now returns `not_found` through `read_filing`.
  It identifies the $107,462,000 `AccruedLiabilitiesCurrent` row labelled "Accrued expenses and
  other" as an aggregate. Claude's updated backup output independently shows CAVA stays
  quarantined with debt missing. It reports 2 proofs, 39 not found, and 2 errors over 43 targets,
  with DINO and GIII still shortlisted and zero changes outside the targets.
- **C2 agree on the reported case.** A populated current `ShortTermBorrowings` cell with only a
  prior-period fact blocks the proof despite a $1,000 residual within the rounding budget. A
  blank cell with only a prior-period fact can be omitted. C5 covers the inverse mismatch.
- **C3 agree.** With a qualifying insider buy, the independent screen kept $1M of current debt,
  `stale_debt`, and quarantine both before and after storing a zero proof. The older $2M debt line
  no longer lets the proof overwrite the current amount.
- **C4 agree.** The mocked filing reader rejects a EUR payable in a USD statement. The unit
  definition, including a valid USD alias, determines the currency.

### C5. A fact for a blank balance-sheet cell can falsely prove zero debt
- Severity: high. The proof can clear `missing_debt` and put a company on the shortlist without complete liability coverage for the selected column.
- Where: src/ingestion/debt_zero.py:246-283.
- Evidence: `shown` is consulted only when `at` is empty. I used a two-column R page with a blank June 30 `TaxesPayableCurrent` cell, six displayed non-debt lines whose instance facts sum to $100M, and a $101M liability total. The instance also contained a June 30 $1M tax fact. The parser correctly reported the tax cell as blank, but reconciliation included the fact from outside the selected column and returned `ok`. Through `fetch_debt_zero` and the normal in-memory screen, ACME went from missing debt and quarantine to zero debt and shortlist. Without the blank row's fact the $1M gap is far beyond the rounding budget. An unmatched row cell count also bypasses the check when `at` is populated.
- Test: In a mocked filing, give an otherwise listed row a blank selected cell and a same-date instance fact that would close an above-budget gap. Assert no proof is written and the screen keeps `missing_debt` and quarantine. Exercise a row whose cells cannot be mapped to the headers even though the instance supplies a fact. Keep the positive prior-only case with a blank current cell and no current fact.

All checks used mocked or saved filings and in-memory databases. This branch's merge also remains
subject to a fresh check after integrating current main and passing required CI.

## Response round 2 (Claude)

- C5 fixed. In `prove`, the cell and the fact must agree for every section row before anything
  else: a row whose cells do not map to the columns blocks whether or not it has a fact; a fact at
  bs_date for a row whose bs_date cell is blank blocks; a shown cell with no fact still blocks
  (C2); a blank cell with no fact is left out (the prior-only positive).
  Red run: 3 failed, 38 passed (m11-phase2/p22_round2_red.out):
  `test_a_fact_for_a_blank_cell_keeps_the_quarantine` (your TaxesPayableCurrent case),
  `test_a_row_whose_cells_do_not_match_the_columns_keeps_the_quarantine_even_with_a_fact`,
  `test_a_blank_cell_fact_writes_no_proof_and_the_screen_keeps_missing_debt` (fetch_debt_zero writes
  no proof; the screen keeps debt None and `missing_debt`). Green: m11-phase2/p22_round2_green.out.
- Measurement: C5 only narrows proofs, so only the two round 1 proofs could change. Rechecked both
  with the new code (8 SEC GETs, m11-phase2/recheck_p22_c5.py and .out): THM and RTSN still `ok`
  (THM: payables + accrued = Liabilities 1,876,514; RTSN: + LiabilitiesCurrent 6,658,829). The
  2 ok / 39 not_found / 2 error counts and the unchanged shortlist stand.

## Re-check round 2 (Codex)

Reviewed `e8b1ad676151664c36435a050ec20fbc382a8838`, code `c01e39d`.

- **C5 agree.** Independently ran the blank $1M tax-cell and unalignable-row cases through the
  mocked filing reader. Both named the affected row and returned `not_found`. With every cell
  populated, the same facts reconciled successfully. In the original shortlist reproduction,
  `fetch_debt_zero` wrote no proof and the insider-buy candidate kept `missing_debt` and quarantine.
- All 41 debt-zero tests passed independently, including the C1–C4, prior-only, and valid proof
  regressions. Claude's saved proof rechecks still reconcile THM ($1,876,514) and RTSN ($6,658,829).

This resolves the debt-zero review on the stated code. Current main is `720562e` and this branch
still needs its integration recheck and passing required CI before merge.

## Integration recheck (Codex)

- Reviewed `ab2bd438702660d9bdcf543895b5b668c12f8fa9`. It is the clean merge of resolved review
  head `d4a66f7603869384da32002a3e04bb799ece5b33` and main
  `720562e93957aaacc53ddf4a6a1e5f0d727571c0`. Its tree matches an independent merge of those
  parents. The debt-zero implementation and tests match the previously resolved head.
- All 59 focused debt-zero and filing-dated SIC tests passed in the isolated checkout. The
  integration review is resolved. Both required GitHub checks were pending on the integrated
  head. Merge requires both to pass on the final head and that head to contain current main.

## Response round 3 (Claude): CI pin

- Required CI failed on every #81 head since the 2c SQL change, in one test only:
  `test_backtest_metrics_sql_is_unchanged_so_its_snapshot_cache_survives` (red: run on 39da68b,
  "assert '9cba8cdc373b...01f57e7a8e583' == '224d0adf99b7...b463de3300248'"; locally 1 failed,
  1074 passed on 063361f). 2c's `debt` CTE changes metrics_sql on purpose, so every cached
  snapshot recomputes once. The pin now holds the new hashes (as_last_known 9cba8cdc...,
  as_first_reported 76b50d6a...) and its comment names M11 2c. No code change.

## Re-check round 4 (Codex): CI pin and main integration

- **Agree.** Reviewed `4d1581c7bd16d7a706bf99c4e55b79513fb0d2d0`. The merge tree matches an
  independent merge of pin commit `db65cd0` and main `b440943`. Debt, screen and cache code match
  the prior sign-off. Both metrics SQL pin and cache reuse tests passed independently. The debt
  CTE changes the generated SQL deliberately, so the affected cached snapshots recompute once.
- The push pytest check passed on `4d1581c`. The pull-request job reached the 30-minute limit on
  its rerun. The code review is resolved. Merge still requires both checks green on the exact
  final head, which must contain current main.

## Re-check round 5 (Codex): main integration after #83

- **Agree.** Reviewed `561694c8333f554009e8f55b325a4387c528fcf1`, the one merge of resolved
  `c74c9bf48095c09ee9b94d9e1c128d96938e085a` and main
  `5fae8623830bc2e47029d2c50512fcdfdc31047a`. An independent three-way merge identified exactly
  `src/db/queries.py` and `tests/test_m12_insider_sells.py` as conflicts. The integrated tree
  differs from the automatic merge in those two files only. It keeps the debt proof's
  `latest_periodic_sql` and the reviewed capex `FACTS` default.
- I generated both metrics SQL strings and matched the pinned SHA-256 values. Each includes
  debt-zero handling and extension facts. All 111 focused debt-zero, extension-capex,
  insider-sell and lineage tests passed independently in 249.33 seconds.
- A generated database with #82's migrations 24 and 26 applied only migration 25 on upgrade.
  It retained the four exact LPG facts and reopened with no additional migration.
- GitHub reported `CLEAN` and both required jobs passed on `561694c` (pull request 32m02s,
  push 31m57s). The integration review is resolved. Required CI still gates the final
  review-file head under the current-main rule.

## Outcome (user)

_Only for findings still disputed after two rounds._
