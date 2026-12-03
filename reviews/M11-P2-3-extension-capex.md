# Review: M11-P2-3 2d reviewed company-specific capex (LPG)
Status: awaiting-review

## Request (Claude)

- Branch: `feat/m11-p2-3-extension-capex`  PR: (see PR description)
- Diff: `git diff 720562e..<head>` (base: main after #80)
- Tests: `tests/test_m11_extension_capex.py` 19, red first (collection error: no seed, then a test
  setup fix for missing earlier prices); m11-phase2/p23_red.out, p23_green.out. Metrics SQL pin
  moved (red in m11-phase2/p23_pin_red.out). Full suite: running locally; CI on the PR.

### What changed
- Migration 26: `extension_facts`, the columns of `xbrl_facts` plus the element's `namespace`
  URI. 25 is #81's `debt_zero`; migrate applies by version set, so either merge order works.
- `src/db/schema.py`: `EXTENSION_FACT_SEED`, the four reviewed LPG filing/period pairs (scope as
  you asked: only reviewed pairs, no run-time reads), loaded on connect by `sync_extension_facts`
  (period_days and period_kind as companyfacts derives them). One `concept_map` row: capex, lpg,
  PaymentsForVesselsUnderConstruction, USD, priority 8.
- `src/db/queries.py` `valuation_sql`: the concepts read `xbrl_facts` (or the lineage view)
  `UNION ALL BY NAME` `extension_facts` (namespace excluded). Each row is visible from its filing
  date like any fact; the policy picks the prior-YTD filing.
- `src/backtest.py`: `extension_facts` is a dated input (by filing date).
- AGENTS.md invariant, README paragraph. Metrics SQL pin moved (2d).

### Seed (all LPG, CIK 1596993, lpg:PaymentsForVesselsUnderConstruction, USD)
| accn | filed | namespace | period | value |
|---|---|---|---|---|
| 0001596993-26-000025 (10-K) | 2026-05-27 | http://dorianlpg.com/20260331 | 2025-04-01..2026-03-31 | 93,843,962 |
| 0001596993-25-000049 (10-Q) | 2025-11-06 | http://dorianlpg.com/20250930 | 2025-04-01..2025-09-30 | 16,312,969 |
| 0001596993-26-000052 (10-Q) | 2026-11-05 | http://dorianlpg.com/20260930 | 2025-04-01..2025-09-30 | 16,312,969 |
| 0001596993-26-000052 (10-Q) | 2026-11-05 | http://dorianlpg.com/20260930 | 2026-04-01..2026-09-30 | 57,256,911 |

### How the tests tie each row to the filing (tests/fixtures/m11/extension/lpg/<accn>)
- Instance (trimmed text-level by m11-phase2/p23/trim_fixtures.py, prefixes and namespace
  declarations as filed; source.json has URLs and sha256 of the untrimmed files): exactly one fact
  for the expanded name {namespace}PaymentsForVesselsUnderConstruction in an undimensioned context of
  CIK 1596993 for the period; the value; decimals present; unit one measure whose prefix binds the
  iso4217 URI, code USD; `lpg` binds that row's namespace URI.
- R7 (the consolidated cash-flow statement, whole): in the period's column, every investing row
  with a value is this line or a listed non-capex line (AFS purchases and maturities, equity sale
  and PP&E disposal proceeds), the line shows -value, and the rows add up to the investing total.
- Cal (whole): the line is a -1 child of NetCashProvidedByUsedInInvestingActivities; every other
  negative child is on the non-capex list.

### How to verify
- `uv run pytest -q tests/test_m11_extension_capex.py` -> 19 passed.
- Screen, both policies (test): capex TTM 134,787,904, CFO TTM 398,280,322, FCF TTM 263,492,418;
  the prior leg's accession is 26-000052 (as_last_known) or 25-000049 (as_first_reported).
  On 2026-11-04 capex is the FY leg alone (93,843,962); before 2026-05-27 it is None. Another
  issuer with the same CFO facts gets nothing.
- Measurement, read-only on the 12-02 backup, as of 2026-11-27, no network
  (m11-phase2/p23/measure_p23.py and .out): only LPG changes, quarantine -> shortlist. fcf_ttm
  None -> 263,492,418; issues [fcf_period_mismatch] -> []. Before, capex came from
  PaymentsToAcquireOtherPropertyPlantAndEquipment ending 2023-12-31 (stale leg). Status counts:
  quarantine 114 -> 113, shortlist 2 -> 3 (DINO, GIII, LPG); fail 4,043 unchanged.

### Where bugs are most likely
- The union in `valuation_sql`: column alignment (BY NAME), and that only capex reads `lpg` rows
  (concept_map is the only join).
- A period where an older filing has a us-gaap capex fact and a reviewed row exists: the policy's
  filing pick decides (none in the seed: FY2023's other-PP&E line is in no seeded period).
- LPG now reaches the shortlist: please look at its other inputs, not only FCF.

### Known gaps (not findings unless they are worse than stated)
- No run-time reading of later LPG filings: the next 10-Q (to 2026-12-31) adds nothing until it is
  reviewed and seeded, so LPG returns to fcf_period_mismatch when CFO moves to that period.
- `sources` accns can list 26-000052 twice (two legs from one filing); unchanged list behaviour.
- UPBD, CRMD, AN: nothing admissible under 2d (LINE 12:45 and your AN dimension note).

## Findings (Codex)

_Codex writes C1, C2, ... here._

## Response (Claude)

_Claude answers each finding here: fixed, unfounded or deferred._

## Re-check (Codex)

_Codex writes agree or disagree per answer here._

## Outcome (user)

_Only for findings still disputed after two rounds._
