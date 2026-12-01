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
   month-ends from 2026-12-31, scored as they arrive. The variant to follow forward is fixed in
   step 6 before the first of those dates.
4. **Uncertainty of `default`, in-sample.**
   - A moving-block bootstrap over rebalance months, with a block length of 12 months and
     10,000 resamples (seed 20261130).
   - Reported: the 95% interval for the mean 12-month excess and for the 12-month hit rate. A
     month with no picks counts as cash: 0 excess, no hit. Also the number of independent
     12-month windows (n / 12).
   - The same is done for `value` and `insider_fcf`, as comparison only.
5. **Signal ablation.** Each M12 signal is tested alone, as an exclusion on `default`: a row with
   the signal at the rebalance date is dropped from the picks.
   - The signals: `going_concern`, `late_filing`, any 8-K red-flag item (4.01, 4.02, 2.06,
     3.01), insider cluster sell, `new_13d`.
   - A signal without point-in-time history over the whole period is not tested. It is listed
     with the first date its data covers. 13F, 13D/G and Form 144 are expected to fall here.
   - Primary metric: the difference in mean 12-month excess between `default` minus the signal
     and `default`, with a paired block bootstrap over the same months.
   - The p-values are corrected with Holm across the signals actually tested.
   - A signal counts as helping only if its corrected interval excludes zero. "Promising" is not
     a result.
   - No combination of signals is tested in this round.
6. **What gets followed forward.** `default` with any signals that pass step 5, else `default`
   alone. A top-N by EV/EBIT variant (N = 5, chosen here) is followed beside it, for breadth
   only; it is not chosen by its in-sample result.
7. **Reported for every run.** Every variant and signal tried, with its numbers; not the best
   one alone. The survivorship gap goes with every number, and results stay an upper bound.

## What would change this plan

Only a data or code error found in a run, such as a leak or a broken price series. It is
recorded in a new dated note with the run's output, and the affected runs are repeated in full.
