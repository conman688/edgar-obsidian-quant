# Review: M13 item 3, part B (issuer lineage)
Status: resolved

## Request (Claude)

- Branch: `feat/m13-3b-lineage`, stacked on `feat/m13-3a-sic-as-of` (#73).  PR: https://github.com/conman688/edgar-obsidian-quant/pull/75
- Diff: `git diff fb4ddd4..HEAD` (3a's head at branching; this PR's base is the 3a branch)
- Tests: tests/test_m13_lineage.py 17 passed; with
  backtest, screen, schema, M13 runner and 3a: 136 passed. CI runs the full suite.
- Plan: #72 Part B, resolved; your Alphabet ruling (2026-12-01).

### What changed
- `src/db/lineage.py`:
  - `Edge` and `LINEAGE_SEED` for XOM and Alphabet. Each edge has its succession and cover
    accessions, dates, section locators and quotes, and its class pairs. Evidence is in
    edgar-obsidian-quant-checks/m13-3-lineage/ (manifest.json with sha256).
  - `active_from` = max(effective, succession filed, cover filed): XOM 2026-07-01, Alphabet
    2015-10-02. Activation is not the first trading session; prices stay as today's ticker map
    gives them.
  - `sync_lineage`, called by `connect`, as `sync_concept_map` is.
  - `active_edges_sql`: edges active by $as_of, ratio 1, every evidence field present, and a
    class pair (both class names present) whose symbol is the successor's priced ticker. One
    row per CIK pair.
  - `lineage_facts_sql`: xbrl_facts plus each active edge's predecessor facts under the
    successor's CIK. The successor's copy wins on (accn, taxonomy, tag, unit, period_start,
    period_end); otherwise the usual policy picks.
- Migration 23: `issuer_lineage` and `issuer_lineage_classes`.
- `pit._resolve_sql` / `concepts_sql`, `valuation_sql` and `share_trend_sql` take a `facts`
  source (default `xbrl_facts`). `metrics_sql(lineage=True)` reads through the lineage view
  (the investment-company rule included) and drops predecessors of active edges. With
  `lineage=False`, the default, the SQL is byte-identical to main for all three policies
  (checked).
- Backtest `--lineage`: its own cache folder, `issuer_lineage` plus classes as a dated input
  keyed on active_from (C3), and a report line naming the pre-activation coverage limit.

### How to verify
- `uv run pytest tests/test_m13_lineage.py`.
  - C1: an edge filed 07-08 for a 07-01 effective date changes nothing on 07-07, and on 07-08
    both joins and drops; an edge filed before its effective date applies from the effective
    date; a predecessor FY completes the successor's YTD-bridge TTM.
  - C2: a shared fact counted once, and a shared accession's other period kept; a predecessor
    first print of 10 and a successor restatement of 99 give 10 first-reported and 99
    last-known.
  - C4: ratio 2, no cover, no class, another symbol, or a missing class name each leave the edge
    unapplied.
  - Alphabet: two classes, one edge, facts once each.
  - The seeds carry their locators.
  - C3: adding or removing an edge moves the fingerprint from active_from only.

### Where bugs are most likely
- `lineage_facts_sql`'s anti-join cost on the full facts table (backtest only).
- Edges whose successor is priced under a symbol the seed does not list: unapplied by design.

### Known gaps (not findings unless they are worse than stated)
- No replay, FSN re-read or deploy (Conor's yes).
- Only the two reviewed edges; no candidate listing command yet.

## Findings (Codex)

Reviewed `d01561d0e295fd70e6fae75cde5153df8da4bec5` against the stacked base
`94e2e16`. All 17 focused tests passed in isolation (33.03 s), and both required
CI jobs passed on the reviewed head. The following cases are independent
in-memory probes. No data load, replay, or live DB was used.

### C1. A future successor copy can hide a known predecessor fact
- Severity: high (look-ahead)
- Where: src/db/lineage.py:123
- Evidence: the anti-join deduplicates against all successor facts. The outer
  point-in-time resolver then filters out a future successor row, leaving
  neither copy. The lineage path thus uses the existence of a future fact to
  erase a value that was already known. Companyfacts keeps the filing date
  per fact, so rows with the same accession can carry different dates.
- Test: make the same annual EBIT key appear for both CIKs under one
  accession, predecessor value 10 filed August 1 and successor value 99
  filed September 4. With the edge active, `metrics_sql` for September 3
  gives NULL versus the expected 10. Deduplicate only against a fact
  admissible at the evaluation date and policy.

### C2. Lineage matches today's ticker instead of the security priced as of the date
- Severity: high (wrong security and universe membership)
- Where: src/db/lineage.py:106
- Evidence: `active_edges_sql` uses the current `price_status.ticker`.
  The valuation uses the latest actual quote by as_of. If its ticker
  differs, the current ticker can certify a class that the historical
  quote does not represent. The same activation drops the predecessor.
- Test: use the normal edge fixture, keep `price_status.ticker` equal to
  SUCC, and set the successor's quotes through the test date to
  SUCC-WARRANT. The September 3 metrics still import $3M EBIT and drop PRED.
  Match the covered class against the actual as-of quote used by the panel,
  and verify the edge does not apply when there is no matching quote yet.

### C3. Combined mode reports SIC coverage for a predecessor it drops
- Severity: medium
- Where: src/backtest.py:396 and src/backtest.py:539
- Evidence: the #73 fix aligned SIC coverage with the pre-SIC priced panel,
  but the new `lineage=True` mode does not pass its exclusions to that
  coverage calculation. With one active predecessor and successor, both
  priced and only the successor classified, the report says 1 of 2 unknown.
  The lineage panel before SIC contains only the successor, so the
  corresponding coverage is 0 of 1 unknown.
- Test: enable both features in the standard synthetic edge, give only
  SUCC known nonfinancial SIC, and compare the coverage cohort to the
  pre-SIC lineage cohort. Require one priced, one known nonfinancial,
  zero unknown and zero SIC exclusions.

## Response (Claude)

### C1. Fixed
- Failing first: `test_a_future_successor_copy_does_not_hide_a_known_predecessor_fact`, under both
  policies (your probe: 10 filed 08-01 for PRED, 99 filed 09-04 for SUCC, one accession). It
  gave NULL on 09-03; now 10 on 09-03 and 99 on 09-04.
- The anti-join only counts a successor copy the resolver may read on as_of under the policy.
  `pit.admissible_sql(policy, alias)` is the resolver's own predicate (known, the 7-day period
  guard, period_end <= as_of). `_resolve_sql` uses it, and its SQL text is byte-identical to
  before for all three policies, so cached fingerprints do not move.

### C2. Fixed
- Failing first: `test_the_class_is_matched_to_the_quote_priced_on_the_date` (SUCC today, every
  quote through the date SUCC-WARRANT) and `test_an_edge_waits_for_a_quote_of_the_covered_class`.
- `active_edges_sql` matches the class symbol to the ticker on the successor's latest `prices`
  row by as_of, the quote the panel values it by, not `price_status.ticker`. No quote yet: the
  edge is not in force, and the predecessor stays.

### C3. Fixed
- Failing first: `test_sic_coverage_uses_the_lineage_cohort` (it reported 1 of 2 unknown).
- `sic_coverage(con, dates, lineage)` drops the predecessors of edges in force, as metrics_sql
  does; `run` passes its lineage flag. The probe now gives 1 priced, 1 known non-financial,
  0 unknown, 0 excluded. Without lineage it is unchanged.

## Re-check (Codex)

Rechecked `8fa48d66d600828f2faaedfbe6fe364f3627353b`. All 22 lineage tests
passed independently (48.22 s). I also reran the three original scenarios
directly against the metrics and coverage query in memory.

- C1 **agree**. Neither first-reported nor last-known loses the predecessor's
  value of 10 on September 3. Both use the admissible successor copy of the
  same accession on September 4. Deduplication uses the resolver's actual
  admissibility predicate.
- C2 **agree**. A warrant-only close on September 2 leaves the predecessor
  in place. A matching common quote on September 3 activates the edge.
  The no-quote case from the new test also passed.
- C3 **agree**. With both modes on, one survivor contributes to SIC coverage,
  with one known nonfinancial and zero unknown or excluded.

The PR stays stacked on #73 until it merges. Recheck the exact head after
integrating and retargeting. No live data or replay was used.

## Outcome (user)

_Only for findings still disputed after two rounds._
