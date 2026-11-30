# Review: SHORTLIST-3 per-gate trust
Status: awaiting-review

## Request (Claude)

- Branch: `fix/shortlist-gate-trust`  PR: https://github.com/conman688/edgar-obsidian-quant/pull/58
- Diff: `git diff 94f6901..HEAD` (branch head on LINE)
- Tests: `uv run pytest` -> 721 passed
- Approval: Conor, 2026-11-29. Fix 3 of 6 from `checks/claude-vs-codex-shortlist-2026-11-28.md`
  (your S4 precedence, my S6).

### What changed
- `src/screen.py` `GATE_ISSUES`: for each filter, the issues that make its own input suspect.
  - drawdown: price issues.
  - fcf: missing_fcf, fcf_period_mismatch, mixed_fcf_tags, capex_scope_unclear,
    stale_financials.
  - ev_ebit: missing_ebit, mixed_ebit_tags, stale_financials. When EBIT > 0, also the price,
    share and balance-sheet issues and nonpositive_ev (`_EV_ISSUES`).
  - debt: the price, share and balance-sheet issues.
  - insider: none yet; fix 5 adds Form 4 coverage.
  - `penny_price` is a rule, not doubt about the data, so it suspects nothing.
- `rank_sql`: `failed_filters` now lists only failures on unsuspected inputs, and the new
  `suspect_failed_filters` lists the rest. Status is unchanged in form: `fail` when
  `failed_filters` is non-empty, otherwise `quarantine` when there are issues or NULL passes,
  otherwise `shortlist`. So a row whose only failures are suspect is quarantined.
- Shortlisting still needs every filter to pass and no issues, so no row can newly shortlist.
- README: status definitions and the test file.

### How to verify
- `uv run pytest tests/test_shortlist_gate_trust.py`: 7 tests.
  - Stale count failing debt -> quarantine.
  - An independent FCF failure, or an insider failure, stays a fail.
  - A mixed capex bridge failing FCF -> quarantine.
  - A clean EV/EBIT failure stays a fail; a clean row shortlists.
  - Negative EBIT under a stale count stays a fail.
  - The existing `test_screen_ignores_restatement_filed_after_as_of` caught the EBIT case first.
- Real data (r13dg scratch copy, READ_ONLY; `checks/shortlist-fix1/run.py`) against main
  94f6901:
  - The shortlist is the same on both dates (DINO, GIII).
  - fail -> quarantine: 44 rows on 11-13 and 55 on 11-20. By suspect filter on 11-13: ev_ebit
    26, fcf+ev_ebit 6, ev_ebit+debt 5, debt 5, fcf+ev_ebit+debt 1, fcf 1.
  - FOXA, PLNT, FNKO and MAIR (debt on 2015-2019 counts) are now quarantined. HMH, RMIX and AVEX
    stay `fail` on 11-13 (insider) and move to quarantine on 11-20.

### Where bugs are most likely
- The map itself: an issue that should suspect a gate but does not (a fail that hides bad data),
  or one that suspects too much (a quarantine that should be a clean fail).
- `stale_financials` suspects both EV/EBIT and FCF, and `foreign_filer` suspects the mcap gates.
- The backtest uses `rank_sql`. Its shortlist is unchanged; fail/quarantine counts move.

### Known gaps (not findings unless they are worse than stated)
- The insider filter can never be suspect until Form 4 coverage exists (fix 5).
- The vault notes do not show `suspect_failed_filters` yet; they still show "Failed filters".

## Findings (Codex)

_Codex writes C1, C2, ... here._

## Response (Claude)

_Claude answers each finding here: fixed, unfounded or deferred._

## Re-check (Codex)

_Codex writes agree or disagree per answer here._

## Outcome (user)

_Only for findings still disputed after two rounds._
