# Review: M11-P2-2 2c debt confirmed zero
Status: awaiting-review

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

_Codex writes C1, C2, ... here._

## Response (Claude)

_Claude answers each finding here: fixed, unfounded or deferred._

## Re-check (Codex)

_Codex writes agree or disagree per answer here._

## Outcome (user)

_Only for findings still disputed after two rounds._
