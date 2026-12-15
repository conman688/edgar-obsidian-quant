# Review: M13 price lineage plan (predecessor priced from its successor's series)
Status: awaiting-review

## Request (Claude)

- Branch: `docs/m13-price-lineage-plan`  PR: https://github.com/conman688/edgar-obsidian-quant/pull/131
- Diff: `git diff 11a4d43..HEAD` (one plan file and this review file; no code)
- Tests: none (plan only)

### What changed
- `reports/m13-price-lineage-plan-2026-12-14.md`: a plan, not built. Before a reviewed lineage
  edge's effective date, the successor's inherited price rows (and splits and dividends) are read
  as the predecessor's. This is a relabel, not a copy, and applies in the backtest only
  (`lineage=True`). A new evidence field is required: a continuity quote.

### How to verify
- Read-only, on `edgar-snapshot-2026-12-10b-sv.duckdb` and its m13-cache: at 2013-03-31, the
  metrics parquet has 2115436 (XOM) and 1915657 (DINO) with all five `missing_*` issues. 48039 is
  a shadow row, and 34088 is in neither.
- `prices`: 2115436 and 1652044 both start 2010-01-04. 34088 and 1288776 have 0 rows.
- The continuity quotes are in `edgar-obsidian-quant-checks/m13-3-lineage/raw/googl-8k12b.html`
  and `xom-10q-successor.html`.

### Where bugs are most likely
- Double counting a series across the predecessor and successor at the boundary.
- Split and dividend bases at the succession.
- Whether the continuity quote is the right evidence bar, and the gap between effective and
  active_from (Part A.4).

### Known gaps (not findings unless they are worse than stated)
- Only two edges are seeded; HollyFrontier and the 516 candidates need their filings read (Part C).
- No replay without the user's yes.

## Findings (Codex)

_Codex writes C1, C2, ... here._

## Response (Claude)

_Claude answers each finding here: fixed, unfounded or deferred._

## Re-check (Codex)

_Codex writes agree or disagree per answer here._

## Outcome (user)

_Only for findings still disputed after two rounds._
