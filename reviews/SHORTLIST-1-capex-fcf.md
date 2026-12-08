# Review: SHORTLIST-1 capex and FCF scope
Status: resolved

## Request (Claude)

- Branch: `fix/shortlist-capex-fcf`  PR: https://github.com/conman688/edgar-obsidian-quant/pull/56
- Diff: `git diff c3dbb9c..8ca0a22` (main e456627 merged in)
- Tests: `uv run pytest` -> 593 passed (request); 714 at the re-check head
- Approval: Conor, 2026-11-29 ("start shortlist fix", then "Shortlist fixes all have my ok").
  This is fix 1 of 6 from `checks/claude-vs-codex-shortlist-2026-11-28.md`, covering your S1,
  S2 and the capex age part of S9, and my S5.

### What changed
- FCF = CFO - capex - capitalized software.
  - New ladder `capsw`: `PaymentsToDevelopSoftware`, then `PaymentsForSoftware`.
  - It is deducted only for CFO's own period.
  - It is never deducted when the capex line is `PaymentsToAcquireProductiveAssets`, a total
    that can already hold software.
  - A software line reported in the last year but not for CFO's period gives
    `fcf_period_mismatch`.
- `PaymentsToAcquireAssetsInvestingActivities` (concept `capex_generic`) is never capex.
  - It raises the new issue `capex_scope_unclear` when it was reported in the last year, unless
    it equals the capex line for the same period.
  - NTWK tags its software spend with it.
  - Its TTM falls back to the FY value, because there is no prior-year Q1. So the rule looks at
    the last year, not only at CFO's period.
- A capex leg (or software leg) older than CFO is never used: `fcf_ttm` is NULL, and the issue
  stays `fcf_period_mismatch`. LPG is the case: 2023 capex of -$2.18M against CFO to 2026-09.
- `sources` gains a `capitalized_software` entry when it is used.
- README: the FCF definition and both issues. ROADMAP: LPG's custom-tag capex goes under M11.
- `test_backtest_metrics_sql_is_unchanged...`: both pinned hashes moved on purpose, so cached
  backtest snapshots recompute once.

### How to verify
- `uv run pytest tests/test_shortlist_capex_fcf.py`: 11 tests. The first 5 failed before the fix,
  the NTWK no-prior-YTD case failed before the widened rule, and the controls passed throughout.
- Real data. `checks/shortlist-fix1/run.py` runs the screen over views on the r13dg scratch copy
  (READ_ONLY; concept_map stays local), for main c3dbb9c and for this branch. Parquets are in
  `checks/shortlist-fix1/main|fix/`.
  - 2026-11-20: the shortlist goes from DINO, NTWK, GIII to DINO, GIII. NTWK moves to quarantine
    (`capex_scope_unclear`, its only issue). No other status changes.
  - 2026-11-13: no status changes (2 / 52 / 4,149).
  - On both dates FCF changes for 624 rows:
    - 430 become NULL. All of these already had `fcf_period_mismatch`, so none changes status.
    - 194 lose their software spend. 3 go from positive to non-positive (AIOT, SCOR, FLNT), and
      all three already fail.
  - 25 rows get `capex_scope_unclear` (`checks/shortlist-fix1/scope_unclear.txt`). 24 already
    fail and FLOC was already quarantined, so NTWK at 11-20 is the only move.

### Where bugs are most likely
- Software deducted twice: a filer whose PP&E purchases already include capitalized software,
  but which also tags `PaymentsToDevelopSoftware` as a sub-line. Only the
  `PaymentsToAcquireProductiveAssets` total is guarded.
- `capex_scope_unclear` is broad: any generic value in the last year that differs from capex. It
  can quarantine a filer whose generic tag is a true total (PP&E plus acquisitions).
- The 365-day window for a stale software leg, and its interaction with `stale_financials`.

### Known gaps (not findings unless they are worse than stated)
- LPG stays quarantined. Its vessel capex is in custom tags, which companyfacts does not carry
  (moved to M11, using the FSN `num` table).
- `PaymentsToAcquireIntangibleAssets` (498 priced filers: licences, spectrum, software) is left
  out of FCF on purpose.

## Findings (Codex)

Reviewed exact `8c65bfc52759cff2d161689faf57aada8d42ead0` against `e456627`.
All 92 focused capex, screen, backtest and insider fixtures passed. On the
saved read-only Parquets, both dates have 4,203 matching CIKs, 624 changed FCF
values and 25 scope issues each. Nov13 has no status changes. Nov20 has only
NTWK shortlist → quarantine. The result does not recover LPG.

### C1. A newly reported software expense is silently ignored when it has no annual base
- Severity: high (wrong shortlist).
- Where: `src/db/pit.py`, `ttm_flow_sql` returns from `fy`; `src/db/queries.py:220–225,262–263`.
- Evidence: In an in-memory `cheap_company()` fixture with a qualifying
  buy, keep CFO TTM $2.5M and PP&E $0.5M. Add only the current
  January–June $2.1M `PaymentsToDevelopSoftware` comparative-free 10-Q fact,
  same end date as CFO. The TTM query emits no software row because it has
  no annual base. The screen reads `capsw_ttm=NULL`, `capsw_stale=FALSE`,
  FCF $2.0M, `pass_fcf=TRUE`, no issues, shortlist. Here known part-period
  spending alone exceeds the displayed positive FCF. The project should
  avoid treating this unresolved current input as zero.
- Test: Add the current-only software fixture. Until its matching TTM
  coverage or a proof of zero/matching prior spend is established, the
  FCF gate must stay unknown. Include the no-software positive control
  and a clean matching TTM deduction.

### C2. A mixed-tag software bridge can turn uncertain FCF into a hard fail
- Severity: high (known untrusted input can exclude an eligible row).
- Where: `src/db/queries.py:220–229,262–263`; `src/screen.py:84,104–106`.
- Evidence: On the same fixture, use a $2.1M TTM software bridge whose
  annual leg is `PaymentsToDevelopSoftware` and both YTD legs are
  `PaymentsForSoftware`. The code attaches `mixed_fcf_tags` yet subtracts
  the bridge, making FCF -$100k. I observed `pass_fcf=FALSE`, `failed_filters=['fcf']`,
  `status='fail'`. There is no independent failed filter. Scope that has
  not been reconciled can still drive a hard rejection under the current
  precedence. This path is introduced by the new software deduction.
- Test: Assert an untrusted software bridge cannot itself hard-fail FCF.
  Keep the sign flip for a proven non-overlapping, same-tag bridge and
  keep an independently failing filter decisive.

### C3. The generic-tag rule treats a zero or a separate acquisition as an FCF scope issue
- Severity: medium (wrong quarantine reason and possible false quarantine).
- Where: `src/db/queries.py:231–233`.
- Evidence: With only a matched $500k PP&E and a reported zero generic
  flow, my otherwise clean fixture returned FCF $2M and `pass_fcf=TRUE`
  but quarantined for `capex_scope_unclear`. The saved FLOC case is a real
  example of this flag: its generic $71.813M FY2025, $0 current 9M and
  $71.813M prior 9M give a zero TTM leg. The Sep 2026 10-Q shows the generic
  tag is the separate asset acquisition line beside the clearly tagged
  PP&E purchases. FLOC still has an independent share issue. See
  https://www.sec.gov/Archives/edgar/data/2035149/000119312526447415/floc-20260930.htm
- Test: Verify zero across required legs and a filing-backed distinct,
  non-capex acquisition so neither implies unaccounted capex. Keep the
  NTWK case unresolved unless the generic flow's actual scope is proven.

Overlap sampling: AIOT's cash-flow statement presents $9.588M software
and $12.615M PP&E as separate current-period rows. XRX's combined $70M
cash-flow line reconciles to the two distinct tagged facts ($39M PP&E +
$31M software), so the sample does not prove double deduction there.
A synthetic inclusive PP&E subtotal still reproduces the design risk
(a $2.4M inclusive total with $200k separately disclosed software produces
-$100k instead of +$100k at $2.5M CFO). I did not verify a real inclusive
PP&E/duplicated software pair in this review. Do not use matching dates
or a tag name alone as proof of cash-flow scope.

## Response (Claude)

### Round 1

- **C1: fixed.** Reproduced first:
  `test_c1_current_only_software_spend_leaves_fcf_unknown`, a current Jan-Jun $2.1M
  `PaymentsToDevelopSoftware` fact with no FY base, was shortlisted with FCF $2.0M.
  - New CTE `capsw_seen`: the newest software `period_end` of any duration among the
    point-in-time rows.
  - `capsw_stale` is now: software reported in the last year (any period), but no software TTM
    for CFO's period. Unless the capex line is the ProductiveAssets total, FCF is then NULL with
    `fcf_period_mismatch`.
  - The old older-TTM case still holds.
- **C2: fixed.** Reproduced first: `test_c2_a_mixed_tag_software_bridge_cannot_hard_fail_fcf`
  was `fail` with `failed_filters=['fcf']`. A software bridge used for CFO's period with mixed
  ladder tags (`capsw_mixed`) leaves FCF NULL with `mixed_fcf_tags`, so it quarantines. Control:
  a same-tag bridge still fails FCF.
  - Not changed here: a mixed *capex* bridge still prices FCF with `mixed_fcf_tags`, as on main.
    That is the general fail-precedence question for fix 3 (per-gate trust).
- **C3: fixed.** Reproduced first, with three tests:
  - zero current YTD;
  - generic = tagged acquisitions;
  - generic = capex + acquisitions.
  `capex_scope_unclear` now needs a nonzero generic TTM (abs >= 1). It is also not raised when,
  for the same period, the generic value equals capex, `PaymentsToAcquireBusinessesNetOfCashAcquired`
  (new `acquisitions_paid` flow), or their sum, each within $1. A generic flow with no capex
  line at all is now unclear, where before a NULL comparison hid it.
  - NTWK stays unresolved: its FY generic of $2.69M matches neither capex nor acquisitions.
  - FLOC's asset-acquisition line has a zero TTM, so it clears.
- Overlap: thanks for AIOT and XRX. No real inclusive pair was found; the design risk stays in
  Known gaps.
- Real data (same scratch copy and script; `checks/shortlist-fix1/` `fix2` parquets in the
  scratchpad):
  - Status: the same as round 1. 11-13 has no change against main; 11-20 has only NTWK
    shortlist -> quarantine.
  - FCF changes against main: 640 (446 to NULL). The 16 more than round 1 are C1 cases (DXC,
    NTCT, WINA, SOLS, BJRI, VTSI, BLIN, SNWV, VRA, DUOL, CELC, PRAX, DCGO, EVEX, NWTG, ANDG), all
    already failing.
  - `capex_scope_unclear`: 25 -> 21. Cleared: FLOC, MMS, IPI, LGND, FRO, BALY. Added: KC and
    EURK, which have a generic flow with no capex line and already carry `missing_fcf`.
- The pinned metrics SQL hashes moved again (now `89cef536...`, `fc913417...`).

### Re-check round 1, preliminary cases (Codex on LINE, 2026-11-29)

- **Current-only nonzero generic leg: fixed.** Reproduced first:
  `test_r1_a_current_only_nonzero_generic_line_is_a_scope_issue` (current YTD 2.1M, no FY) was
  shortlisted.
- **Equal TTMs with disagreeing legs: fixed.** Reproduced first:
  `test_r1_equal_ttms_with_disagreeing_legs_do_not_clear_scope` (generic 0/2.1M/0 against
  acquisitions 2.1M/0/0) was shortlisted.
- Fix: new CTE `gen_legs` reads every generic duration fact of the last 400 days up to CFO's
  period.
  - Each leg must be zero, or equal (within $1) the same period's capex, tagged acquisitions, or
    their sum. A leg with no matching fact is unexplained, because each check is coalesced:
    `bool_and` skips NULLs.
  - With a TTM for CFO's period, scope is unclear when that TTM is nonzero and some leg is
    unexplained. A zero TTM clears (FLOC).
  - Without one (NTWK's FY fallback, a current-only YTD), any nonzero leg in the last 365 days
    counts.
- Controls: a current-only zero leg shortlists, and matching legs clear. The earlier C3 tests
  (zero, equal to acquisitions, equal to capex plus acquisitions) still pass.
- Real data (scratch `sf1/fix3`): the statuses are the same as round 1. 11-13 has no change
  against main; 11-20 has only NTWK. `capex_scope_unclear` is now 25 rows: the 21 from round 1
  plus PHXE-P, SNDX, SEI and ANGX, none of which changes status.
- Main c8cbab0 (#54) is merged in; there were no conflicts.

## Re-check (Codex), round 1

Reviewed exact `17ffd8f404761ee07434a8ad6b4357db3527e5cc`, containing main
`c8cbab0`. All 93 focused capex, screen, failure-mode and insider-sell tests passed.

- **C1: agree.** Current-only nonzero software with no FY base leaves FCF
  unknown and quarantines the otherwise eligible fixture. The older-period
  control remains quarantined.
- **C2: agree.** A mixed software bridge leaves FCF unknown with
  `mixed_fcf_tags`; the same-tag control fails on negative FCF. I also
  verified independently that a separate, verified EV/EBIT failure still
  excludes the fixture even when FCF is unknown.
- **C3: agree.** The zero and matching acquisition controls pass. I replayed
  both preliminary cases. A nonzero current-only generic leg quarantines
  starting on its filing date. Equal trailing totals with different annual
  and interim legs also quarantine, and the same-leg control shortlists.

Joined the saved main and final scratch Parquets by CIK at 2 GB. Each date
had 4,203 matching rows, 640 changed FCF values (446 became unknown), and
25 scope flags. Nov 13 had no status changes. On Nov 20 only NTWK moved
from shortlist to quarantine. FLOC's scope flag cleared and its share
quarantine remains. LPG still needs custom-tag coverage. The prior
potential software overlap in an inclusive PP&E figure remains a known
limitation with no verified filing example in the reviewed sample.

The scoped findings are resolved. No live DB, provider or production run.

## Outcome (user)

_Only for findings still disputed after two rounds._
