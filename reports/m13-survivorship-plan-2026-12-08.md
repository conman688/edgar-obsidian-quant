# M13 plan: a survivorship correction for the backtest (ROADMAP item 9), 2026-12-08

Written before any part of it is built or run. No return was computed for this plan.

## Decision

- 2026-12-08, the user: "2-3 names is fine as long as those are actually good choices for an
  investor." Recorded in ROADMAP: the picks stay research-only until the forward record and this
  correction both land.
- Later the same day, the user: "Yes, write the plan". Build and run come after step 5.

## The problem

The price layer is today's SEC ticker list. Every priced series runs to 2026-10, so a company that
left the market before then has no prices at all. It can never be a pick and is never in the
benchmark. The backtest therefore sees only companies that survived to 2026. Both the picks and
the benchmark are survivors, so the bias can go either way.

Measured on live, read-only, 2026-12-08:
- Population: non-financial, non-shell filers whose 10-K cover reports a public float
  (`EntityPublicFloat`) of $75M or more.
- Unpriced: no close at the float date.
- The exit columns count unpriced filers with an 8-K of that item within 730 days after the float
  date. A filer can count in more than one column.

| Float year | Filers | Unpriced | 1.03 bankruptcy | 2.01 + 5.01 merger | 3.01 delisting notice | None of these |
|---|---|---|---|---|---|---|
| 2011 | 2,557 | 56.0% | 23 | 127 | 294 | 1,127 |
| 2013 | 2,497 | 52.6% | 21 | 130 | 257 | 1,047 |
| 2015 | 2,634 | 48.4% | 43 | 203 | 362 | 894 |
| 2017 | 2,482 | 41.5% | 21 | 173 | 294 | 718 |
| 2019 | 2,471 | 34.2% | 34 | 149 | 262 | 562 |
| 2021 | 3,112 | 31.4% | 35 | 227 | 438 | 511 |
| 2023 | 2,617 | 18.2% | 38 | 150 | 246 | 219 |
| 2025 | 2,413 | 6.0% | 7 | 80 | 100 | 43 |

- The gap shrinks toward today because it is survivorship.
- Most unpriced filers show none of the three items within two years. They left later, or by a
  route these items miss (Form 15 deregistration, Form 25 alone, a going-private deal, a new
  holding-company CIK).
- The 2026-12-05 reviewer's figures (52% in 2012-2016, 39% in 2020) used a different date base.
  Both show the same pattern.

## The approach: shadow candidates with assumed exit returns

The data stays free (the 2026-11-25 decision stands). A paid price history that keeps delisted
names is a different route, and the user's call. This plan gives a **sensitivity range**, not a
true return.

### 1. Exits from filings

- An `exits` table: one row per CIK and exit event, with the event date and type.
- Types and sources:
  - `bankruptcy`: 8-K item 1.03.
  - `merger`: 8-K items 2.01 and 5.01 in the same filing, or a Form 25 within 90 days after such
    an 8-K.
  - `delisting`: 8-K item 3.01 followed within 365 days by Form 25 or 25-NSE, with no merger.
  - `deregistration`: Form 15 (15-12B, 15-12G, 15-15D), with no merger or bankruptcy first.
  - `none`: still filing 10-Ks or 10-Qs through the horizon.
  - `unknown`: none of the above, and filings stop.
- 8-K items are already on live (`filings_8k.items`). Forms 25 and 15 come from the same EDGAR
  `form.idx` files that `ingest nt8k-index` reads. Loading them onto live is a write and needs the
  user's explicit yes (see the order of work).
- Lineage: an exit whose CIK continues under a successor (M13 item 3b, `--lineage`) is not an
  exit. The successor's prices carry on where they exist.

### 2. Shadow candidates

- At each rebalance date, the default screen's legs are run on unpriced filers:
  - the insider conviction buy, the quality gates and every issue check run unchanged;
  - the insider price check, which needs a close, is skipped and counted.
- Market cap for these filers is the latest public float, at most 15 months old. A float is at
  most the market cap, so EV/EBIT computed from it is a lower bound. The valuation leg therefore
  lets in too many companies, never too few. The count admitted this way is reported.
- Population: public float of $75M or more. This keeps out OTC-only and never-listed filers,
  which the current gap counts.

### 3. Assumed returns

Each return is an excess over the priced universe's equal-weight return for the same window, by
exit type inside the 12-month horizon. Three scenarios are fixed now:

| Exit type | Low | Central | High |
|---|---|---|---|
| bankruptcy | -100% | -95% | -80% |
| delisting | -75% | -50% | -25% |
| deregistration | -50% | -25% | 0% |
| merger | 0% | +15% | +30% |
| none (still filing) | -20% | 0% | +20% |
| unknown | -100% | -50% | 0% |

- These numbers were chosen without any return. They are plain round guesses: a bankruptcy
  leaves little for shareholders, and a completed merger is usually at or above the last price.
- An exit after the horizon counts as `none` for that horizon.
- The 1-, 3- and 6-month horizons use the same table.

### 4. Corrected E and H

- Picks: each month's picks are the priced picks plus the shadow candidates, ranked by EV/EBIT
  together. The top N is kept, with N as the default screen sets it. A shadow candidate ranks on
  its lower-bound EV/EBIT, so it is more likely to make the cut. This is a further bias, and it is
  stated in the report.
- Benchmark: the priced universe plus every unpriced filer in the population, each with its
  assumed excess. Weights are equal.
- Report E (12-month excess) and H (hit rate) for each scenario:
  - with the same block bootstrap interval as the M13 run;
  - beside the uncorrected numbers on the same copy;
  - for the full window and for 2020-12 on;
  - with the gap reported per year for the population.

### 5. Reading the result (fixed now)

- **Survives:** E > 0 under the low scenario.
- **Fragile:** E > 0 under the central scenario, but not under the low one.
- **Gone:** E <= 0 under the central scenario.

Only "survives", together with a forward record that agrees, ends the research-only status of
the 2-3 names. "Fragile" or "gone" keeps it, and both are reported as found. No table value is
changed after a run.

Notice (2026-12-20): "a forward record that agrees" is defined in
`reports/m13-forward-criteria-2026-12-20.md` (only its tier "Agrees"), fixed before the first forward record.

## Order of work

1. This plan: committed before anything is built.
2. A build PR, test-first:
   - `exits`, from fixtures for each type, including a merger with a Form 25, a 3.01 with no
     Form 25, and a lineage continuation;
   - the shadow-candidate query;
   - the scenario returns, and the report section.
   Nothing on live changes except a migration that adds an empty table.
3. Live, **only after the user's explicit yes for this action:** load the Form 25 and Form 15
   rows from `form.idx` for 2011Q1-2026Q4. This reads the same SEC files as `ingest nt8k-index`,
   at the project's rate and with the project User-Agent. It writes only the new table.
4. The run uses the step 5 copy and the step 5 commit plus this build. It needs no copy of its
   own. If step 5 has already run on its copy, a new copy needs the user's separate yes. The
   result is a new dated note.

## What this does not change

- The screen, its status, rank and shortlist. Shadow candidates exist only inside the backtest.
- The method of record for E and H. The corrected numbers are a sensitivity range beside it.
- The forward record from 2026-12-31.
