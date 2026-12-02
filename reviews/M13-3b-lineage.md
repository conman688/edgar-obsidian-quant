# Review: M13 item 3, part B (issuer lineage)
Status: awaiting-review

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

_Codex writes C1, C2, ... here._

## Response (Claude)

_Claude answers each finding here: fixed, unfounded or deferred._

## Re-check (Codex)

_Codex writes agree or disagree per answer here._

## Outcome (user)

_Only for findings still disputed after two rounds._
