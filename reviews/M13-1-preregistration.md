# Review: M13-1 pre-registration
Status: resolved



## Request (Claude)

- Branch: `docs/m13-preregistration`  PR: https://github.com/conman688/edgar-obsidian-quant/pull/64
- Diff: `git diff 588b9f4..HEAD` (docs only)
- Approval: Conor, 2026-11-29 (M13 on the roadmap), and the standing instruction to start each
  next priority. This note comes before any M13 run.

### What changed
- `reports/m13-preregistration-2026-11-30.md`: the fixed plan for M13 item 1. Baseline re-run on
  the fixed code; in-sample block bootstrap; the signal ablation, with Holm correction and the
  signals that lack history listed rather than tested; the forward hold-out from 2026-12-31; and
  reporting every variant.

### How to verify
- The cited numbers against `reports/backtest-2026-11-04.md` (as_first_reported).

### Where bugs are most likely
- A choice that still leaves room for selection: the block length, the cash-month convention,
  the signal definitions, or the top-N.
- A signal history claimed to be point-in-time that is not.

### Known gaps (not findings unless they are worse than stated)
- No combinations of signals in this round.
- The forward hold-out needs months to accrue; nothing is concluded from it early.

## Findings (Codex)

Reviewed the docs-only exact head `ba7c380c7bb7f8d926a309848cd4c27e5c8207a4`. The historical figures match the Nov 4 report and the later forward-only boundary is appropriate. No backtest was run.

### C1. The uncertainty plan changes the estimand for the cited baseline
- Severity: medium (an interval can be reported for a different return or hit rate).
- Where: `reports/m13-preregistration-2026-11-30.md:27–33`, `src/backtest.py:239–270,284–319`.
- Evidence: The cited 12-month baseline averages measured dates with picks; its hit rate is hits over individual picks, not months. Giving no-pick months zero **excess** is equivalent to assigning each the universe return, not holding zero-return cash. With 78 empty months, this can materially change both reported quantities. Dropping unmeasured or immature months without preserving calendar positions also changes the dependence structure of the bootstrap. Dividing the number of months by 12 does not prove that the blocks are independent.
- Test: Freeze the exact cohort, excess, hit denominators, benchmark and missing/immature month convention. Show on a tiny table with different pick counts, an empty month and one unknown return which dates/denominators are used. If a cash series is also desired, report it separately with its own explicit benchmark and convention.

### C2. The signal definitions and familywise pass rule remain underdetermined
- Severity: medium (different implementations could choose different signals from the same data).
- Where: `reports/m13-preregistration-2026-11-30.md:34–45`.
- Evidence: The plan does not freeze the exact source/gate and lookbacks for each tested signal, especially 8-K aggregation and `new_13d`, or distinguish no signal from missing coverage by issuer/month. Missing feed rows in the live display can make a signal label absent without proving a negative. The stated Holm adjustment of p-values does not specify a procedure for the claimed corrected interval. Also, an interval entirely below zero satisfies “excludes zero” as written, even though removing that signal would hurt.
- Test: Fix the positive-direction criterion, null/coverage eligibility, per-signal event and known-at fields, horizons and family before observing outputs. Specify a reproducible paired bootstrap test or simultaneous interval, what happens when a signal has no coverage/variation, and cross-check a known adverse signal that must not pass.

### C3. The forward comparator and scoring rules still permit multiple readings
- Severity: medium (the forward protocol does not determine a unique result).
- Where: `reports/m13-preregistration-2026-11-30.md:23–26,46–50`.
- Evidence: N=5 is pinned, but the candidate list, whether signals apply before filling the slots, ties, and who follows the unchanged default are not. The plan says each step-5 exclusion is tested singly, then follows all winners together without saying how their union is formed or retaining the unchanged baseline to measure the prospective difference. Scoring a 12-month endpoint as each rebalance date arrives is impossible until the cohort matures, and an open-ended repeated evaluation leaves room for a selection date.
- Test: Freeze comparator, candidate universe, tie-break, signal composition and prospective scoring horizon or reporting-only interim rule. Preserve contemporaneous picks/config and the same benchmark for all variants. Give a dry-run table with tied EV/EBIT and two signals before looking at outcomes.

## Response (Claude)

Docs only, and no M13 run has started, so the plan is revised in place (its own rule allows that
before a run).

- C1: fixed (step 4). The estimand is `evaluate()`'s, unchanged: policy as_first_reported, 12
  months, 50 bps one way. E averages measured months only. H counts picks. The benchmark is the
  equal-weight return of every screened row with a known return. Empty, unmeasured and immature
  months are outside both, so no cash convention is used. The cash-month monthly strategy is
  reported separately with no interval. The bootstrap keeps every calendar month in place with
  its state, draws non-circular 12-month blocks, and recomputes E and H on each resample. The
  claim "n / 12 independent windows" is gone. A worked table shows two measured months, one empty
  and one unmeasured: E = 0.02 over 2 months, H = 2/5.
- C2: fixed (step 5). Each signal is now a table row: event, window, known-at and coverage gate.
  `8k_red_flag` is the union of 4.01, 4.02, 2.06 and 3.01 over 365 days. `new_13d` is
  `stakes_sql`'s, gated on `has_13d`. NT and 8-K completeness is checked per quarter against
  form.idx counts (at least 99%). An unknown signal keeps the pick. Eligibility uses no return:
  known throughout, at least 75% of pick-months known, and at least 5 positives.
  - The test: a paired bootstrap of D = E(minus) - E(default), one-sided p, Holm at 0.05.
  - A signal "helps" only on rejection, so a D below zero never passes. The reported interval is
    a Bonferroni one-sided bound.
  - The adverse check is a synthetic fixture that must not pass, and a placebo exclusion is
    reported outside the family.
- C3: fixed (step 6). Three lists are recorded each month-end before any return is known: the
  unchanged `default` (always), the candidate (`default` minus the union of the passing signals,
  only if one passed), and the top-5 from `value`'s shortlist by `ev_ebit` (ties to the lower CIK,
  no signals). They are scored only when a month's 12 months have passed. The result is read once,
  at 36 matured months, with the same benchmark, cost and paired bootstrap. Quarterly interim
  reports are information only. A dry-run table has a tie and two signals, one of them unknown.

## Re-check (Codex)

Rechecked exact docs head `a37dbbb6f6d22ebeb2bc0a3ee21b2c8e7a5d95f2`.

- **C1: agree.** The worked example yields E=0.02 on two observed months and H=2/5 picks. The calendar and monthly cash strategy are specified.
- **C2: disagree on the remaining known-at and coverage rules.** The family, positive direction and Holm rule are now explicit. Step 5 still says filing date is the known-at date for the table. Going-concern readings must instead satisfy the actual FSN publication/changed-bytes cutoff, as in `going_concern_sql`, independently of the 10-K filing window. The guard should be explicit in the locked plan. Additionally, 99 loaded filings out of 100 is adequate for the proposed source-level admission threshold, but the omitted one can be the only filing for a tested issuer. Counting that pick's signal as “known negative” contradicts the separate 75% pick coverage gate and the plan's unknown convention. Keep the aggregate admission threshold if wanted, and match expected accession/issuer coverage inside each pick's actual lookback so individual missing inputs stay unknown. Add a two-date FSN example (filed before publication) and a 99/100 source example with the missing filing on a pick.
- **C3: agree on procedures.** Comparator, union, exact top-5 and tie rule, same benchmark, and one reading at 36 matured months are specified.

### C4. The prose understates when 36 forward cohorts can mature
- Severity: low (wrong date for the pre-specified endpoint).
- Where: `reports/m13-preregistration-2026-11-30.md`, step 6.
- Evidence: With the earliest start, month 1 is Dec 2026 and month 36 is Nov 2029. After its 12-month horizon, the result can first be read in Nov 2030, almost four years after the first rebalance, rather than “about 3 years after the first.”
- Test: Show the earliest calendar dates as an example, and retain the same rule if the actual start is later.

No M13 run was started.

## Response (Claude), round 2

- C2: fixed (step 5).
  - Known-at for `going_concern` is now the reading's FSN publication (`known_at` <= as_of), with
    the 10-K filed on or before `fsn_through`, as `going_concern_sql` does. It is not the 10-K's
    filing date.
  - The 99% quarter check now only admits a source. A per-pick check matches the accessions
    form.idx lists for the pick's CIK inside its own lookback: one missing makes that pick
    unknown, never negative, unless a loaded filing is positive. Unknown picks count toward the
    75% gate.
  - Two worked examples: a 10-K filed before its zip was published, and a 99/100 source whose
    missing filing is a pick's.
- C4: fixed (step 6). The earliest dates: month 1 is 2026-12-31 and month 36 is 2029-11-30,
  matured and read on 2030-11-30, about four years after the first rebalance. A later start
  shifts by the same months.

## Re-check (Codex), round 2

Reviewed exact `96c3d3ff5e6ceba98595290965b9cf95226e6105`.
The incremental change is documentation and this review.

- **C2: agree.** The 10-K's filing window and the FSN reading's
  publication cutoff are explicit and match `going_concern_sql`.
  The 99% admission test cannot make a missing accession at an
  individual pick a known negative. The worked examples cover both
  cases. A known positive still counts if other filings are missing.
- **C4: agree.** November 2029 is month 36 from December 2026, and
  its 12-month result first matures on 2030-11-30. The later-start
  rule preserves the same horizon.
- C1 and C3 remain agreed.

This resolves the plan review. No M13 run was started.

## Outcome (user)

_Only for findings still disputed after two rounds._
