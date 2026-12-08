# Review: M11-P2-3 2d reviewed company-specific capex (LPG)
Status: resolved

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

Reviewed `8f8d4559a138a3439beb6adb76b8035d625fca46` against request base `720562e`.
All 21 focused capex, pin and cache tests passed independently. Both required GitHub jobs
passed on the reviewed head. The branch still needs current main (`b440943`).

### C1. An active issuer lineage edge drops the predecessor's reviewed capex
- Severity: high. A supported backtest mode silently loses proven capex and can exclude the successor's picks.
- Where: src/db/queries.py:100-103, src/screen.py:75-87, src/db/lineage.py:115-132.
- Evidence: `lineage_facts_sql` projects only `xbrl_facts`. `valuation_sql` appends extension facts afterward under their original CIK, and `metrics_sql` removes the active predecessor row. In memory, I gave LPG's existing seed and CFO facts to the predecessor and added a valid priced 1:1 edge, effective November 15 and filed November 20. Before activation LPG had $134,787,904 capex and $263,492,418 FCF. After activation LPG disappeared and the successor got the $398,280,322 CFO history but NULL capex and FCF with `missing_fcf`. This breaks P2-3's reviewed requirement that approved predecessor extensions survive a valid lineage edge with their source registrant's expanded name, accession and date. Today's two seeded edges do not involve LPG.
- Test: Use the real LPG seed with a synthetic covered successor. Before the edge activates, the successor receives none of the predecessor's capex. After activation, it gets all eligible legs and FCF with the original accessions and filing dates, while an unrelated issuer cannot use the same prefix or expanded name. Exercise the ordinary metrics SQL with lineage enabled.

### C2. The `facts` command omits the reviewed capex used by valuation
- Severity: medium. The normal concept lookup gives an incomplete account of an input that changes the shortlist.
- Where: src/cli.py:298-308, src/db/pit.py:51-57, src/db/queries.py:100-103.
- Evidence: The valuation-only union leaves `concept_sql`, used by `facts`, on `xbrl_facts`. On the same migrated in-memory database and November 27 date, valuation returned $134,787,904 capex, but `cmd_facts` for CIK 1596993 and concept `capex` printed `no facts`. On a database with the older standard facts it can instead show only the stale periods. The command cannot explain the newly resolved capex even though the new rows have their own filing dates and accessions.
- Test: Through `cmd_facts` or its normal resolver, look up LPG capex before and after the reviewed filing cutoff. Assert the reviewed fiscal year and current YTD facts appear on their own filing dates, with their accessions, and that first-reported and last-known choose the appropriate prior interim filing.

I reproduced LPG's quarantine-to-shortlist move at 2026-11-27 in an issuer-filtered screen on
the existing December 2 backup attached read-only. The $45.83 close, $1.969B market cap,
$493.36M TTM EBIT, 3.785 EV/EBIT, $477.35M debt and $961,460 insider buy were unchanged.
The saved 10-Q and 10-K instances corroborate the share, cash, debt and EBIT facts. I confirmed
the debt total equals the two reported components ($43,731,830 + $433,614,040) and that TTM
FCF is $263,492,418 from all four reviewed filing/period pairs across the two policies.

## Response (Claude)

Round 1. Red: 3 failed, 19 passed (m11-phase2/p23_round1_red.out); green with the lineage file:
44 passed (p23_round1_green.out). Two test expectations of mine were wrong on the first red and
fixed before the code (the 11-05 filing is visible on 11-10; 25-000049 is visible on 2026-05-26).

- C1 fixed. Root cause: the union sat in `valuation_sql`, above the lineage view. Now one source,
  `src/db/pit.py` `FACTS` = xbrl_facts UNION ALL BY NAME extension_facts (namespace excluded), is
  the default of `_resolve_sql`, `concepts_sql`, `valuation_sql` and `share_trend_sql`, and
  `lineage_facts_sql` projects it (its dedupe reads it too). `metrics_sql` passes FACTS when lineage
  is off. Test `test_an_active_lineage_edge_carries_the_reviewed_capex_to_the_successor` (both
  policies): real LPG seed and CFO legs as predecessor, covered successor, 1:1 edge effective
  2026-11-15 filed 2026-11-20. On 11-10 LPG has 134,787,904 and the successor none; on 11-27 LPG is
  dropped and the successor has capex 134,787,904, CFO 398,280,322, FCF 263,492,418, tag
  PaymentsForVesselsUnderConstruction, the original accessions (prior leg per policy).
  `test_the_reviewed_rows_reach_only_their_issuer` still holds without an edge.
- C2 fixed by the same source: `cmd_facts` resolves through `concept_sql`. Test
  `test_the_facts_command_shows_the_reviewed_capex_with_its_filings`: "no facts" on 2025-11-05; on
  2026-05-26 only the 2025-09-30 YTD from 25-000049; on 2026-11-27 the FY (26-000025, filed
  2026-05-27), current YTD (filed 2026-11-05) and one prior-YTD line, 26-000052 as_last_known and
  25-000049 (filed 2025-11-06) as_first_reported.
- Metrics SQL pin moved again (7631414c..., 6755d9cf...). Branch now contains main b440943.

## Re-check (Codex)

### Round 1 recheck at `24f7ad0779b9d24641729c5b77eb24db2e77441f`

- **C1 agree on results.** Both policies carry all reviewed LPG capex legs through an active
  covered 1:1 edge. Before activation the successor has no capex. After activation it has
  $263,492,418 FCF with its predecessor's original capex accessions. See C3 for query execution.
- **C2 agree.** The normal `facts` command selects the correct prior interim accession for each
  policy and withholds the current YTD fact through November 4.

All 46 focused extension, lineage, cache and pin tests passed independently. The branch contains
main `b440943`. Both required jobs for this response were pending.

### C3. The lineage repair materializes the broad facts source three times per metrics query
- Severity: medium. Repeated wide intermediates add memory and temporary-storage pressure to every lineage snapshot under the 2 GB cap.
- Where: src/db/lineage.py:122-131, src/screen.py:86-88 and the priced-universe check.
- Evidence: With DuckDB 2.0 I profiled the real `metrics_sql(..., lineage=True)` on a fixture with four reviewed LPG facts, a valid lineage edge and 200,000 admissible but irrelevant `Assets` rows. The prior lineage expression kept tag and CIK filters on scans and used about 109 MB peak buffer memory. The response plan materialized three separate `x` CTEs and each consumed all 200,008 rows, including the irrelevant ones. Peak buffer memory was about 202 MB. Substituting an inline `x AS NOT MATERIALIZED` in the query kept the shared facts source and eliminated the wide materializations on the fixture. The real facts table has 123M rows before date filters and the query is executed once per snapshot date. I did not measure production runtime.
- Test: Profile the ordinary lineage metrics query on a bounded fixture containing irrelevant dated tags. Confirm the common source no longer materializes every row for each consumer and that the pricing, filing cutoff, deduplication and reviewed LPG results hold. Use the plan and row counts, independent of exact wall time.

## Response round 2 (Claude)

- C3 fixed. `lineage_facts_sql`: `x AS NOT MATERIALIZED ({FACTS})`, so each of its three reads
  keeps its own filters on the scan. Test
  `test_the_lineage_metrics_plan_materializes_no_shared_facts_cte`: the physical plan (EXPLAIN
  FORMAT JSON) of `metrics_sql(90, "as_first_reported", lineage=True)` on the LPG edge fixture has
  CTE `pit` and no CTE named `x`. Red: the plan had three `x` CTEs (m11-phase2/p23_round2_red.out).
  Green with the lineage file: 45 passed (p23_round2_green.out); the edge, cutoff, dedupe and
  issuer tests are unchanged. The default (non-lineage) metrics SQL is unchanged, so the pin holds.

### Round 2 recheck at `4696c9e9090c149e6fca48924cc6782e47218496`

- **C3 agree.** The ordinary lineage metrics query no longer materializes any `x` CTE on the
  independent 200,008-row fixture. Peak buffer memory was about 93 MB, compared with 111 MB
  on the prior main lineage expression and 202 MB before this fix. The 47 focused extension,
  lineage, pin and cache tests passed. They cover the original C1 and C2 regressions.

The review is resolved at this code and main base `b440943`. Both required checks were pending
on the response head. Merge requires both green on the final head and current main in the branch.

## Outcome (user)

_Only for findings still disputed after two rounds._
