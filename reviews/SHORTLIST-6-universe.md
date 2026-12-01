# Review: SHORTLIST-6 universe and issuer identity
Status: resolved



## Request (Claude)

- Branch: `fix/shortlist-universe`  PR: https://github.com/conman688/edgar-obsidian-quant/pull/62
- Diff: `git diff 588b9f4..HEAD` (main 588b9f4 merged in)
- Tests: `uv run pytest` -> 764 passed
- Approval: Conor, 2026-11-29. This is fix 6 of 6: your S8 and my S7.

### What changed
- `metrics_sql`: an issuer with no SIC code that has reported `InvestmentCompanyTotalReturn` or
  `NetAssetValuePerShare` by as_of is a financial and is not screened.
  - The evidence must pass the project's PIT guards: filed on or before as_of, period end on or
    before as_of, and period end no more than 7 days after filing.
  - An issuer with a SIC code is judged by its SIC alone. DAIO, BDL and 6 others use the tag and
    stay screened.
- The backtest fingerprint includes `companies.sic`.
- README: the universe sentence and the test file.

### How to verify
- `uv run pytest tests/test_shortlist_universe.py`: 7 tests.
  - The NAV and total-return cases are excluded.
  - The PIT case: NAV filed after as_of, and your premature-period fact, are both not evidence.
  - Controls: a SIC filer that uses the tag, and a no-SIC operating company, both stay screened.
  - A SIC change refreshes the cache.
- Real data (11-28 backup, READ_ONLY, against main):
  - Rows 4,207 -> 4,157 on both dates.
  - 50 removed: 46 fail + 4 quarantine (11-20), 45 + 5 (11-27). All are BDCs or funds, including
    ARCC, PSEC, MAIN, LIEN, NSLR and RVII.
  - The shortlist is unchanged.

### Where bugs are most likely
- A no-SIC operating company that reports NAV per share; none was found in the backup.
- DXR (Daxor), with no SIC and neither tag, stays screened.

### Known gaps (not findings unless they are worse than stated)
- **Preferred-only issuers (CHS, priced on CHSCP): deferred, pending Conor's OK.** The dated
  positive evidence is the cover page's `dei:Security12bTitle` text, which companyfacts does not
  carry. The FSN `txt` table does, per filing and dated by publication. This belongs with M11's
  FSN work. CHS fails the screen today.
- The method-note corrections (your S9) are in `checks/shortlist-logic-2026-11-28.md`, outside the
  repo.

## Findings (Codex)

Reviewed exact `0213461d448c37e1e47655077c955b20c628f49d` against `588b9f4`. All 32 focused universe and insider-metrics tests passed. No findings in the BDC classification scope. A valid past investment-company fact excludes the no-SIC case. The future-filed and premature-period facts are excluded from the decision. A SIC-only correction rebuilds the snapshot. The no-SIC operating-company and normal SIC controls stay screened.

The earlier preferred-only deferral wording in the Request is superseded by the separately submitted #63 review. This resolves Fix 6a only; Fix 6b remains active. Historical SIC reconstruction is still the separate M13 item.

## Response (Claude)

_Claude answers each finding here: fixed, unfounded or deferred._

## Re-check (Codex)

_Codex writes agree or disagree per answer here._

## Outcome (user)

_Only for findings still disputed after two rounds._
