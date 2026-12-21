# M13 item 1: pre-registration (2026-11-30)

This note is committed before any M13 backtest is run. Once a run has started, the plan below
is not changed. Anything learned from a run that would change the plan goes into a new, dated
note, and every result is reported against the plan that was in force when it ran.

## Why

`reports/backtest-2026-11-04.md` (as_first_reported) shows a 15.2% 12-month excess for
`default`, which picked on 99 of 177 months with 1.8 names on average. The wider variants show
almost none: `value` (13.4 picks) 0.4%, and `insider_fcf` (60.5 picks) 2.2%. The question is how
far the default's number can be trusted, and whether any M12 signal changes it, without
selection bias.

## Fixed before any run

1. **Code and data.** The code is main after shortlist fixes 1-6 are merged. The commit is
   recorded in the report. The data is one read-only copy of the live DB, taken once and named
   with its sha256 in the report. Nothing is re-run on a different copy without a new note.
2. **The baseline is re-run first.** The 11-04 numbers predate fixes 1-6. The re-run of the same
   five variants and both policies on the new code is the baseline. It is reported in full,
   including where it differs from 11-04.
3. **The period already seen is not a hold-out.** 2012-01-31 to 2026-10-31 has been looked at,
   so it is in-sample for everything below. The only hold-out is forward. That means the
   month-ends from 2026-12-31, each scored once its 12 months have passed (step 6). The lists to
   follow forward are fixed in step 6 before the first of those dates.
4. **Uncertainty of `default`, in-sample (round 1 revision, Codex C1).** The estimand is the one
   `evaluate()` reports and the 11-04 report cites, unchanged. Primary: policy `as_first_reported`,
   12-month horizon, cost 50 bps one way (100 bps a round trip on each pick).
   - Benchmark: on each rebalance date, the equal-weight 12-month return of every screened row
     with a known 12-month return, of any status (the `u` of `evaluate()`).
   - A month is one of four states. **Measured**: at least one pick, and every pick's and the
     benchmark's return known. **Empty**: no pick. **Unmeasured**: a pick's return unknown (a
     price break). **Immature**: the 12 months have not passed.
   - Mean 12-month excess E = the mean, over measured months, of (equal-weight net pick return
     minus benchmark). Hit rate H = picks beating the benchmark over all picks of measured months
     (a pick-level rate). Empty, unmeasured and immature months are outside both; unmeasured
     months are counted and reported.
   - No cash convention is used for E or H. The monthly strategy (one-month holding, cash at 0%
     in an empty month, against the equal-weight universe) is reported separately, as
     `evaluate()` does, with no interval.
   - Bootstrap: the calendar of rebalance months 2012-01-31 to 2025-10-31 (the last date whose
     12 months have passed), every month kept in place with its state. A moving-block bootstrap:
     blocks of 12 consecutive calendar months, start drawn uniformly from all n - 11 starts, not
     circular, ceil(n / 12) blocks joined and cut to n months; 10,000 resamples, seed 20261130,
     NumPy `default_rng`. E* and H* are computed on each resample exactly as above. A resample
     with no measured month is dropped and counted.
   - Reported: E and H with 95% percentile intervals, the number of measured, empty, unmeasured
     and immature months, and the number of measured months, which is not called a count of
     independent observations.
   - The same is done for `value` and `insider_fcf`, as comparison only.

   Worked example (cost already taken):

   | as_of | picks | state | net pick returns | benchmark | month excess | beats |
   |---|---|---|---|---|---|---|
   | m1 | 2 | measured | 0.20, 0.00 | 0.05 | 0.10 - 0.05 = 0.05 | 1 of 2 |
   | m2 | 0 | empty | none | 0.04 | outside | outside |
   | m3 | 1 | unmeasured | unknown | 0.03 | outside, counted | outside |
   | m4 | 3 | measured | 0.03, 0.00, 0.00 | 0.02 | 0.01 - 0.02 = -0.01 | 1 of 3 |

   E = (0.05 - 0.01) / 2 = 0.02 over 2 months; H = 2 / 5 picks; 1 empty and 1 unmeasured month.
5. **Signal ablation (round 1 revision, Codex C2).** Each signal is an exclusion on `default`: a
   pick with the signal known and positive at the rebalance date is dropped. The signals and their
   events (as built at the code commit). Known-at is the SEC filing date, except for
   `going_concern`, whose reading is known only once SEC has published it (round 2):

   | Signal | Positive when | Known when (else unknown) |
   |---|---|---|
   | `going_concern` | the latest original 10-K or 10-KT filed in the last 450 days (`GOING_CONCERN_DAYS`) that has a reading public by as_of, labelled `gc` (`going_concern_sql`) | `fsn_through` is not NULL and the 10-K was filed on or before it; the reading's `known_at` (the publication of the FSN zip bytes it came from) is on or before as_of; the label is not `unreadable`. A 10-K whose reading is not yet public, or no 10-K in the window, is unknown |
   | `late_filing` | an NT 10-K or NT 10-Q filed in (as_of - 90 days, as_of] | the NT source passes the completeness check below, and the pick's own filings pass the per-pick check |
   | `8k_red_flag` | one 8-K (any form `filings_8k` loads) filed in (as_of - 365 days, as_of] lists item 4.01, 4.02, 2.06 or 3.01: one signal, the union of the four | the 8-K source passes the completeness check below, and the pick's own filings pass the per-pick check |
   | `cluster_sell` | two or more distinct insiders with discretionary, non-routine sales in (as_of - 90 days, as_of] (`insider_flow_sql`, `n_sellers >= 2`) | `form4_known` for the same 90 days |
   | `new_13d` | a 13D stake of 5% or more whose first 13D was filed in the last 90 days (`stakes_sql`) | `has_13d` from `stakes_coverage_sql` |

   - Completeness check for a source without a coverage function over the past (NT, 8-K): for
     each calendar quarter, the loaded count of that form for priced CIKs must be at least 99% of
     the count in EDGAR's full-index form.idx for the same CIKs and quarter. This admits the
     source; done once, before any return is computed, and reported.
   - Per-pick check (round 2), NT and 8-K: for each pick, every accession that form.idx lists for
     its CIK and that form in its own lookback, filed by as_of, must be loaded. If any is missing,
     the pick's signal is unknown, unless a loaded filing already makes it positive. A missing
     filing is never a negative.
   - A pick whose signal is unknown is kept, not dropped, and counted toward the 75% gate.

   Two examples (made up):

   | Case | Data | Reading at as_of |
   |---|---|---|
   | FSN, 10-K filed before publication | a 10-K filed 2020-03-02, labelled `gc` in the March zip, published 2020-04-08 | 2020-03-31: unknown, since no reading is public. 2020-04-30: positive, dropped |
   | Source 99/100 | 100 NT notices in a quarter's form.idx for priced CIKs, 99 loaded; the missing one is pick X's NT 10-Q, filed 20 days before as_of | source admitted; X's `late_filing` is unknown (kept), not negative. Every other pick whose listed filings are all loaded is known |
   - Eligibility, fixed before any return is looked at: a signal is tested only if it is known on
     every rebalance month of the period for the source as a whole (the coverage function, or the
     completeness check), at least 75% of `default`'s pick-months have it known, and it is
     positive on at least 5 `default` pick-months. A signal that fails is listed with the reason
     and, for coverage, the first month it is known; it is not tested. 13F, 13D/G and Form 144
     are still expected to fail on coverage.
   - The family is the eligible signals, m of them. Test: paired moving-block bootstrap with the
     same block draws, seed and settings as step 4, on D = E(default minus the signal) - E(default),
     each E over its own measured months.
   - One-sided p = (1 + number of resamples with D* <= 0) / (1 + number of resamples). Holm at
     0.05 across the m signals.
   - A signal **helps** only if Holm rejects, which needs D > 0 in most resamples. A D below
     zero, however clear, is "hurts" and never passes. Each D is also reported with a
     one-sided Bonferroni lower bound, the (0.05 / m) percentile of D*.
   - Checks, run before the real one: a synthetic fixture where dropping the flagged picks lowers
     E must not pass, and a placebo exclusion (a fixed hash of cik and as_of dropping about the
     same share of picks as the median signal) is reported beside the family, outside Holm.
   - No combination of signals is tested in this round.
6. **What gets followed forward (round 1 revision, Codex C3).** From the first month-end after
   step 5 is reported (no earlier than 2026-12-31), three lists, each on the live screen of that
   date:
   - **`default`**, unchanged: the comparator, always followed.
   - **candidate**: `default` with a pick dropped if any signal that helped in step 5 is known and
     positive for it. If no signal helped, there is no candidate and only `default` and top-5 are
     followed.
   - **top-5**, for breadth only: the five rows with the lowest positive `ev_ebit` among the
     `value` variant's shortlist; ties go to the lower CIK; fewer than five rows means fewer
     picks. No signal is applied.
   - Recorded each month-end before any return is known: the picks, the code commit, the DB
     sha256, the filters and the signal labels, in `reports/forward/<date>.json`, committed that
     day.
   - Scoring: the step-4 estimand and benchmark, 12 months, the same cost. A month counts once its
     12 months have passed. The forward result is read once, when the first 36 forward months
     have matured. With the earliest start, month 1 is 2026-12-31 and month 36 is 2029-11-30,
     which matures on 2030-11-30: the result is read then, about four years after the first
     rebalance. A later start moves every date by the same months. It gives E and H of each list, and the
     candidate minus `default` with the step-5 paired bootstrap. Matured months may be reported
     every quarter before then as information only; nothing is chosen or changed on them.

   Dry run, a made-up date with two signals that helped (`going_concern`, `cluster_sell`):

   | row | default? | value? | ev_ebit | signals | candidate? | top-5 order |
   |---|---|---|---|---|---|---|
   | CIK 100 | yes | yes | 4.0 | going_concern known positive | dropped | 1 |
   | CIK 300 | yes | yes | 5.0 | cluster_sell unknown | kept | 3 (tie, higher CIK) |
   | CIK 200 | no | yes | 5.0 | none | not in default | 2 (tie, lower CIK) |
   | CIK 400 | no | yes | 6.5 | none | not in default | 4 |

   `default` holds 100 and 300, the candidate holds 300, and top-5 holds 100, 200, 300 and 400.
7. **Reported for every run.** Every variant and signal tried, with its numbers; not the best
   one alone. The survivorship gap goes with every number, and results stay an upper bound.

## What would change this plan

Only a data or code error found in a run, such as a leak or a broken price series. It is
recorded in a new dated note with the run's output, and the affected runs are repeated in full.

## Notice (2026-12-20)

Step 6 reads E and H but set no pass/fail bar. The bar is fixed, before the first forward record, in
`reports/m13-forward-criteria-2026-12-20.md`. Nothing above is changed.
