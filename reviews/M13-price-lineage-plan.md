# Review: M13 price lineage plan (predecessor priced from its successor's series)
Status: resolved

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

Self-review by Claude at e0d2f1e, at the user's request (2026-12-14: "Do the review yourself").
Checked against the code and the 12-10b copy, read-only.

### C1. Moving the rows cuts the series in two at the succession
- Severity: high (lost returns and wrong windows)
- Where: plan Part A.1; `src/backtest.py:247` (a leg's exit is `ASOF LEFT JOIN prices p ON p.cik =
  l.cik`); `src/db/queries/fundamentals.py:247-259` (`hi`, `brk`, `tkc`: 365 days by CIK).
- Evidence: under A.1, the predecessor's rows stop at `effective`. A 12-month leg opened by Exxon
  (34088) at 2025-09-30 targets 2026-09-30. After 2026-07-01 the rows sit under 2115436 only, so
  the leg has no exit price. The reverse also breaks: the successor's 52-week high, price-break and
  ticker-change windows after `effective` lose every row before it. Alphabet in 2015-11 would see
  one month of history.
- Fix: the predecessor's view gets the successor's whole series, before and after `effective`, for
  legs and windows. The successor keeps all its rows. Double counting is prevented by membership,
  not by moving rows (C2).

### C2. One member per date needs its own switch, and the plan has two dates
- Severity: high (double counting or a gap)
- Where: plan Parts A.1 and A.4.
- Evidence: with C1's copy, both CIKs hold the series on every date. The facts half switches at
  `active_from`, but A.1 switches prices at `effective`. Between the two dates a CIK would have
  prices and no facts, or the reverse. Today both dates are equal for both edges, but nothing
  makes that hold.
- Fix: one switch date for both halves, `active_from`. Before it, the predecessor is the panel
  member (its facts, the copied closes), and the successor's row is dropped. From it on, the
  successor is the member, as the facts half already makes it. Test: on every date exactly one of
  the two CIKs is in the panel, the benchmark (`sv_u`) and the universe counts.

### C3. Continuity must cover every date that is copied
- Severity: medium (a series priced from the wrong security)
- Where: plan Part A.2.
- Evidence: the Alphabet quote speaks of 2015. Before 2014-04-03, Class A traded as GOOG.
  Yahoo's GOOGL series under 1652044 starts 2010-01-04 at old-GOOG levels (2013-03-28 close
  794.19), with a 1.998 split on 2014-04-03. That series is Class A throughout, but the 2015 quote
  does not say so. The 2015 10-K does: Class A "listed ... under the symbol GOOG since August 19,
  2004 and under the symbol GOOGL since April 3, 2014". Exxon's quote also speaks only of 2026.
- Fix: each edge records `continuity_from` and a quote covering that date through `effective`.
  The copy starts at `continuity_from`. An edge without such a quote copies nothing.

### C4. A predecessor with several classes must still meet the multi-class rule
- Severity: medium (market cap from one class)
- Where: plan Part A; `fundamentals.py:421,549` (`cover_unverified` gives
  `multi_class_unverified`, which gives no market cap).
- Evidence: from 2014-04-03 to 2015-10-02 Google had Class A, B and C. The copied series is Class
  A only. The rule reads the issuer's own per-class cover counts (`cover_shares`), so it should
  apply to 1288776 unchanged, but the plan does not test it.
- Fix: a test that Google in 2014-06 is valued only as the existing multi-class rule allows (a
  proved case, or `multi_class_unverified` and no market cap). The test is written before the
  build, not assumed.

### C5. The plan does not say why using a 2026 edge for 2013 is not look-ahead
- Severity: low (documentation)
- Where: plan Part A.
- Evidence: the facts half is point in time through `active_from`. The price half uses an edge
  known only in 2026 to price 2013. The closes themselves were public on their own dates, under the
  same symbol (C3's evidence). The edge only fixes where they are stored; it adds no later
  information to any date.
- Fix: say so in the plan, and that no copied close is dated after the as-of date it serves.

## Response (Claude)

All five fixed in the plan (Parts A and B and the Tests list rewritten). The plan has no code, so
there is no failing test yet. Each fix adds a numbered test that the build must write first.

- C1 fixed: Part A.1 copies the successor's whole series under the predecessor, and the successor
  keeps its rows. Tests 1 and 3 cover a leg across the switch and a window after it.
- C2 fixed: Part A.3 sets one switch date, `active_from`, for membership and facts. The old A.4 gap
  question is gone. Test 2 checks one member per date in the panel, `sv_u` and the counts.
- C3 fixed: Part A.2 adds `continuity_from` with a quote. The seed values are Exxon's (to be read
  from its own 10-K before the build) and Alphabet's: 2004-08-19, from the 2015 10-K quote. Test 4
  checks that no close before `continuity_from` is copied.
- C4 fixed: Test 6 covers Google in 2014-06 under the multi-class rule.
- C5 fixed: Part A.5 explains the point-in-time reading.

## Re-check (Codex)

Self re-check by Claude of the revised plan (same branch, next commit).
- C1 agree: A.1 copies the whole series. B lists legs, `adj` and the 365-day windows, all read
  through the view. Tests 1 and 3.
- C2 agree: A.3 has one switch date, and the copy never enters a cross-section twice. Test 2
  checks the panel, `sv_u` and the counts.
- C3 agree: A.2 requires `continuity_from` and a quote. The Exxon quote before the succession is
  still to be read, and until then the Exxon edge copies nothing, by A.2's own rule.
- C4 agree: test 6, written before the build.
- C5 agree: A.5.

Outcome: resolved. Before Codex reviews the build PR, the Exxon continuity quote must be read and
the multi-class result for Google known (test 6).

## Outcome (user)

_Only for findings still disputed after two rounds._
