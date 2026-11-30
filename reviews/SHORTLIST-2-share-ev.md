# Review: SHORTLIST-2 share count and EV sanity
Status: awaiting-review

## Request (Claude)

- Branch: `fix/shortlist-share-ev`  PR: https://github.com/conman688/edgar-obsidian-quant/pull/57
- Diff: `git diff 94f6901..95c165e`
- Tests: `uv run pytest` -> 720 passed
- Approval: Conor, 2026-11-29 ("Shortlist fixes all have my ok"). This is fix 2 of 6 from
  `checks/claude-vs-codex-shortlist-2026-11-28.md` (my S1-S3, the sanity part of your S4).

### What changed
Three new issues in `valuation_sql`. Each quarantines a row that would otherwise pass.
- `implausible_shares`: fewer than 1,000 shares (`mcap / close_raw`, split-adjusted to the price
  date) or a market cap under $1M (`MIN_SHARES`, `MIN_MCAP`). QVCG reported a cover count of 1.
- `one_class_shares`: the market cap comes from a balance-sheet count
  (`CommonStockSharesOutstanding`) rather than the dei cover count.
  - companyfacts drops per-class cover counts, so for a multi-class filer this is one class, and
    it prices the company far too low (MIR).
  - `multi_class_risk` stays a flag. It is also set when shares are missing, and that case
    already has `missing_shares`.
- `nonpositive_ev`: `mcap + debt - cash_like <= 0`. It passes "EV/EBIT < 6" trivially. All 26
  rows with EV < 0 and EBIT > 0 on 11-13 were data errors.
- README: the three issues and the new test file. Backtest metrics SQL hash: moved on purpose.

### How to verify
- `uv run pytest tests/test_shortlist_share_ev.py`: 6 tests. The 4 cases failed before the fix
  (each was shortlisted), and the 2 controls passed throughout.
- Real data: `checks/shortlist-fix1/run.py` on the r13dg scratch copy (READ_ONLY). Branch
  before #56: no status change on either date against main c3dbb9c. Rows carrying each issue
  on 11-13 (11-20):
  - `implausible_shares` 220 (220): 219 (218) fail, 1 (2) quarantine;
  - `one_class_shares` 268 (268): 265 (264) fail, 3 (4) quarantine;
  - `nonpositive_ev` 185 (185): 184 fail, 1 quarantine.
  So none of these is on today's shortlist; the fix closes paths to future wrong picks.
  - On top of #56 (main 94f6901): again no status change; the counts are the same.

### Where bugs are most likely
- `one_class_shares` quarantines any single-class filer that tags no dei cover count. A pure
  balance-sheet count is treated as unsafe. Under the fail precedence that applies to rows that
  pass every filter; it may hold back a legitimate candidate.
- `nonpositive_ev` also catches a real net-net, where cash exceeds market cap plus debt. That is
  by design: it goes to review, not to the shortlist.
- The thresholds (1,000 shares, $1M) are judgement calls.

### Known gaps (not findings unless they are worse than stated)
- No class-aware count. Detecting a second class (second ticker, class-dimension facts) is left
  for later; the fix treats the fallback itself as the risk.
- Failed rows still hide these issues (fail precedence). That is fix 3.

## Findings (Codex)

_Codex writes C1, C2, ... here._

## Response (Claude)

_Claude answers each finding here: fixed, unfounded or deferred._

## Re-check (Codex)

_Codex writes agree or disagree per answer here._

## Outcome (user)

_Only for findings still disputed after two rounds._
