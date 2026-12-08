# M13 item 1: pre-run note (2026-12-01)

Written before any M13 run, as the pre-registration (`reports/m13-preregistration-2026-11-30.md`)
allows. It changes no rule of step 4, 5 or 6. It sets three things the plan left to the build, from
Codex's offline review (`edgar-obsidian-quant-checks/m13-offline-review-2026-12-01/`), which read no
returns and no live data.

## 1. `cluster_sell`'s known flag covers the routine history

A sale counts as routine when the same owner sold in the same calendar month in each of the three
prior calendar years (`insider_sells_sql`). The 90-day `form4_known` gate does not certify those
years. Codex's probe: on 2012-01-31 the 90-day gate is true, and adding the three years of routine
history changes two sellers into one.

From here, `cluster_sell` is known at a date only when Form 4 is complete from the first day of the
sales window's first month (as_of - 89 days), three years back, through as_of - 1
(`m13.routine_known_sql`). Those are the months the routine match reads. `insider_sells_sql`
loads from 1 January of that year, which is more than the match needs (Codex review, C6). With
Form 4 data sets from 2011Q4, the first month-end with that full history is December 2014:
2014-11-30 needs September 2011, and 2014-12-31 needs October 2011. So `cluster_sell` is not known
on every rebalance month. By step 5's rule it is listed with that first date and not tested.

## 2. What counts as source coverage for each signal

Step 5 asks for each source to be known on every rebalance month. The runner decides this as
follows, before any return is read:

| Signal | Coverage evidence | Expected, from the offline audit |
|---|---|---|
| `going_concern` | `going_concern_coverage_sql` (`fsn_through`) on every month | Fails: the saved FSN publication records cover 23 of 178 month-ends, from January 2021, with gaps |
| `late_filing` | The step-5 completeness check against EDGAR's full-index form.idx, per quarter and per pick | Unproved until that check is run: a later NT snapshot is no proof of the history |
| `8k_red_flag` | The same index check | Unproved until run. A loaded 8-K whose items are NULL is unknown, not a negative |
| `cluster_sell` | Point 1, on every month | Fails before December 2014 |
| `new_13d` | Unproved on this run. The run's code predates #66, whose coverage checks the full 3-year stake window, and its own check reads only the as-of quarter (Codex review, C10) | Not tested; a later run on code with #66 is a new dated note |

For NT and 8-K, no dated, verifiable comparison with form.idx exists, and the runner takes no flag in
its place: both are recorded as unproved, with that reason, and not tested. If that comparison is
made later, it is a new dated note and steps 4 and 5 are repeated in full.

Counting units for the 75% and 5-positive gates are individual picks: one per pick and month,
an unknown pick counted in the denominator. The placebo's drop rate is the median positive share
of the tested signals only. The report gives each source's first known month and every unknown
month after it.

## 3. The data copy

Step 1 asks for one read-only copy of the live database, named by its SHA-256. Conor authorized
exactly one, for this pre-registered run, once the runner is reviewed (relayed by Codex on
2026-12-01). Before that he wrote: "do whatever you guys think is best as far as backtesting."

- It is taken from the live file after the runner is resolved, while the production run lock is
  free and nothing else has the file open: no scheduled job and no other reader. The 11-28 weekly
  backup is not used. It predates migrations 18 and 19 and the cover-page import, so it cannot
  show the deployed fixes. It stays as earlier evidence.
- Before scoring, the runner refuses the copy if any migration of the code is missing, or if its
  saved macros or calendars differ from the code's. It records the copy's provenance in the
  report: migrations, Form 4 quarters and loads by status, cover-page reads by parser and status,
  and the newest close.
- The report names the copy's SHA-256 and the exact runner commit. The copy is read once, for
  this run; a repeat needs a new note.

Step 6's record (`m13-forward`) is the live screen (as_last_known, the screen's own filters, no
backtest price floor) of a month-end from 2026-12-31. It is written once, on that day, from a
read-only copy of that day. Any other date is refused before anything is read (Codex review, C9).

If every signal fails its gate, the step-5 family is empty. The report then says so, and step 6
follows `default` and the top-5 list only.
