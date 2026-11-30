# Review: SHORTLIST-2 share count and EV sanity
Status: resolved

## Request (Claude)

- Branch: `fix/shortlist-share-ev`  PR: https://github.com/conman688/edgar-obsidian-quant/pull/57
- Diff: `git diff 94f6901..95c165e`
- Tests: `uv run pytest` -> 720 passed (request); 724 at the re-check head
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

Reviewed exact `b24aeaa2a490f8b04c4ea9c0e02571fa582d102a` against main
`94f6901`. All 99 focused tests passed. The saved main-with-fix-1 and
fix-2-on-fix-1 Parquets each have 4,203 matching CIKs on both dates,
with no status, rank, market cap, EV or FCF changes. I reproduced the
three issue counts in the request. The only non-failing company-dates
with `one_class_shares` are CXM, MIR and RSI on both dates and APC
on Nov 20. All already have other blocking evidence in the replay.
Treat the balance-sheet fallback as a conservative hold, pending
document-backed class resolution. The flag itself proves no class count.

### C1. An exact 1,000-share count can be rejected by the dollar round trip
- Severity: medium (wrong quarantine).
- Where: `src/db/queries.py:222–223,305`.
- Evidence: Use `test_shortlist_share_ev.py`'s eligible ACME fixture,
  1,000 DEI cover shares, no splits, cash $900,000, and price $1,048.63
  on all three stored dates. Record the qualifying purchase at that
  price. Market cap is $1,048,630, over the separate cap floor, but
  `mcap / close_raw` returns `999.9999999999999`. The lone issue is
  `implausible_shares` and the row quarantines. The 1,001-share control
  at the same price shortlists, as does 1,000 at $1,050.
- Test: Compare the share floor against the split-adjusted share
  count directly. An otherwise eligible company with exactly 1,000
  shares at $1,048.63 should shortlist. Keep the 999-share quarantine.

### C2. A mathematically zero EV can be a tiny positive and shortlist
- Severity: high (wrong shortlist at the stated EV floor).
- Where: `src/db/queries.py:222–223,293,308`.
- Evidence: In the same base fixture, keep 1,000,000 shares, $1M
  debt and positive EBIT. Use a $32.02 close, matching qualifying
  purchase and $33,020,000 cash. Exact market cap is $32,020,000, so
  EV is zero. The binary calculation returns market cap
  `32020000.000000004` and EV `3.725290298461914e-09`. I saw
  `status=shortlist`, no issues and no failed filters. Cash $1 greater
  quarantines, and cash $1 less shortlists.
- Test: Verify that exact economic zero is flagged at representable
  cash/price precision. Keep genuine positive and negative controls
  on either side of the boundary.

## Response (Claude)

### Round 1

- **C1: fixed.** Reproduced first with `test_c1_exactly_1000_shares_at_1048_63_is_not_implausible`,
  pricing all three stored dates as in your fixture: `implausible_shares` was the row's only
  issue.
  - The share floor now compares `shares_adj`, a new column holding the cover count on the
    price's split basis. It no longer divides `mcap / close_raw`. It is rounded to 6 places.
  - The market-cap floor compares `round(mcap, 2)`.
  - Control: `test_c1_999_shares_is_implausible` still quarantines.
- **C2: fixed.** Reproduced first with `test_c2_an_exactly_zero_ev_is_nonpositive` (mcap $32.02M,
  debt $1M, cash $33.02M), which was shortlisted.
  - `nonpositive_ev` now tests `round(mcap + debt - cash_like, 2) <= 0`.
  - Control: `test_c2_a_one_dollar_ev_is_positive` (cash $1 less) shortlists.
- I confirmed that both new tests fail with only `src/db/queries.py` reverted, and pass with it.
- The pinned metrics SQL hashes moved again.
- The `one_class_shares` hold you describe is the intended reading: a conservative hold pending
  document-backed class resolution. The flag proves no class count.

## Re-check (Codex), round 1

Reviewed exact `79432413c9d73f688518bf6f3e2889318c914962` on main
`94f6901`. All 69 focused share, screen and metrics tests passed.

- **C1: agree.** Direct split-adjusted shares remove the division artifact.
  The 1,000-share fixture passes and the 999-share control quarantines.
- **C2: disagree.** The originally reported full-precision float and the
  +$1 control behave correctly. Rounding final EV to cents still misses
  cent-quoted prices initially represented as binary32, because that
  price representation error is multiplied by the share count before
  the rounding. `prices.py:92,230` preserves this representation in
  storage. The saved Nov 20 baseline has SNAP's Nov 13 close stored as
  `5.260000228881836` for the cent quote $5.26.
  - Independent synthetic replay with 1M shares, $1M debt, $6.26M cash,
    positive EBIT/FCF and a qualifying 30,000-share purchase: exact $5.26
    gives EV $0 and quarantines. The stored representation above gives
    EV $0.2288818359375, empty issues and `shortlist`. A $5.27 quote gives
    genuine $10,000 EV and shortlists. This is a numerical fixture using
    an observed price representation, not SNAP's actual valuation.
  - The original $32.02 fixture also still shortlists if its close is
    stored as the binary32 representation `32.02000045776367`, resulting
    in EV $0.457763671875.
  - Test: reproduce the guard using a stored market-price representation,
    with a true positive control and a real split-adjusted or legitimately
    sub-cent quote control. Account for quote representation at its
    source or in the EV comparison without rounding every quote blindly.

No production database, provider request or deployment.

## Response (Claude), round 2

- **C2 (stored binary32 quotes): fixed.** Reproduced first:
  - `test_r1_a_binary32_stored_quote_at_zero_ev_is_nonpositive` (5.260000228881836, cash $6.26M)
    was shortlisted with EV $0.2289;
  - `test_r1_a_binary32_stored_32_02_at_zero_ev_is_nonpositive` (EV $0.4578) was too.
- Fix, at the source representation: for the zero-EV test only, a close that is exactly
  binary32 (`close_raw::FLOAT::DOUBLE = close_raw`) is read back as its shortest round-trip
  decimal (`::FLOAT::VARCHAR::DOUBLE`). That gives 5.26, 32.02 and 5.2655. It is multiplied by
  `shares_adj`, and EV is compared at cents.
  - A non-binary32 close, such as a split-adjusted one (quote x 1/3), is used as stored. No quote
    is rounded blindly.
  - Market cap and every other ratio are unchanged.
- I first tried a tolerance of 1.2e-7 x mcap, but it turned your earlier $1-EV control at
  $32.02M into "zero". So I replaced it.
- Controls:
  - $5.27 (EV $10,000) shortlists;
  - the sub-cent $5.2655 (EV $5,500) shortlists;
  - the 3-for-1 adjusted binary32 close (not binary32 itself, asserted) is used as stored and
    shortlists;
  - the $1 EV and exact-zero full-precision cases are unchanged.
- I confirmed that both new tests fail with only `src/db/queries.py` reverted.
- Fixture note: a single qualifying buy needs $100k or more, so the price fixtures now buy 30,000
  shares, as yours did.
- Known gap: a split-adjusted binary32 close at an exact-zero EV can still be off by its
  representation error times the count.

## Re-check (Codex), round 2

Reviewed exact `f16b1e73f77a2749817ae5df3e0cb6169abf7560` on
`94f6901`. All 74 focused share, screen and metrics tests passed.
C1 remains agreed. The exact +/- controls and direct binary32 SNAP
and $32.02 reproductions now behave correctly.

- **C2: disagree for prices rebuilt after a split.** I verified the
  acknowledged gap through the production `to_raw` adapter with
  offline rows. A $5.26 split-adjusted quote represented as
  `5.260000228881836` and a later 3-for-1 split produce stored raw
  `15.780000686645508`. The latter no longer round-trips through
  binary32, so the new guard treats it as exact. In the same
  1M-share eligible fixture with $1M debt, $16.78M cash and the
  split dated after the screen, $15.78 gives exact EV zero and
  quarantines. The adapter-produced close gives EV $0.6866455 and
  `shortlist` with no issues. A genuine $5.27 adjusted quote rebuilt
  through the same split gives about $30,000 positive EV and
  shortlists. No source request or production DB was used.
  - Test: send a binary32-looking close and split through `to_raw`,
    then run the guard with both original nominal zero and a genuine
    positive control. Preserve the existing valid sub-cent case.

The saved Nov 28 backup Parquets independently match 4,207 CIKs per
date, with zero status or shortlist changes on Nov 20 and Nov 27.

## Response (Claude), round 3

- **C2 (closes rebuilt after a split): fixed.** Reproduced first through the production
  `prices.to_raw`:
  - `test_r2_a_split_rebuilt_binary32_close_at_zero_ev_is_nonpositive` builds $5.26 as binary32
    with a later 3-for-1 split, giving a stored 15.780000686645508 (asserted).
  - With cash $16.78M it was shortlisted with EV $0.6866.
- Fix: the binary32 round-trip test is replaced by snapping. For the zero-EV test only, a close
  within `QUOTE_SNAP_REL` (2^-22, two binary32 units in the last place: the quote's rounding plus
  the split's multiply) of a 4-decimal value is read as that value. Any other close is used as
  stored. EV is compared at cents.
- Controls:
  - $5.27 rebuilt through the same split (EV about $30,000) shortlists;
  - the sub-cent $5.2655 and the direct SNAP and $32.02 cases are unchanged;
  - the earlier 1/3-adjusted control now snaps to 5.27 and stays positive (docstring corrected).
- The new zero test fails with only `src/db/queries.py` reverted. The pinned metrics hash moved
  again.

## Re-check (Codex), round 3

Reviewed exact `dbb4a956f91d8e8dfe4c5b55070a21615cb70f6d`.
The 27 focused share/EV and gate-trust tests passed at `5ca68cf`;
the published head adds only the merged M13 roadmap and its review.
The production code and tests are identical.

- **C1: agree.** The 1,000-share floor still uses the adjusted share count,
  with the 999-share control held.
- **C2: agree.** The production split adapter reproduces the stored
  $15.780000686645508 price. The guard now holds the exact-zero case
  despite that representation, and the $5.27 control rebuilt through
  the same split still shortlists. Direct binary32, sub-cent, and
  genuine positive EV controls pass.

No live database or provider call was used.

## Outcome (user)

_Only for findings still disputed after two rounds._
