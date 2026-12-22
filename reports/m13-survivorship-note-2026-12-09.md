# M13 item 9: survivorship correction, run note (2026-12-09)

> Notice (2026-12-20): superseded. Codex's re-check resolved and #126 merged as 8bfbbd9; the report of
> record is `reports/m13-survivorship-2026-12-19.md`, reading **survives** as an issuer-level
> sensitivity (low E 9.8%, central 12.4%; 0 of 69 shadow picks with timely common-class proof).
> The text below is kept as written.

The run of the plan `reports/m13-survivorship-plan-2026-12-08.md` (build #120). The report of
record is `reports/m13-survivorship-2026-12-09.md`; `.json` is its companion. Both are unedited.

Reading: **fragile** under the rule the plan fixed before any run (part 5). E is above zero under
the central scenario (3.8%) and below it under the low one (-2.7%). The 2-3 names stay a research
list. Under part 5, the status ends only when both hold: a correction that reads "survives" and
a forward record that agrees. This run is fragile, so a good forward record alone does not end it.

Superseded in part (review round 1, 2026-12-10): the post-merge review fixed the shadow population
(never-listed issuers such as Publix, 82 of the 200 shadow picks, are out; a security already
quoted under a successor's CIK, such as Exxon, is not shadowed twice; lineage and same-day exits
follow the panel's rules; 8-K amendments count). The numbers below are from the d198a00 run.

Rerun (2026-12-10, user's yes): a retrospective sensitivity, not the report of record (re-check
round 1, C8 and note C5; user, 2026-12-10). Its outputs are `reports/m13-survivorship-2026-12-10.md`
and `.json`, code ed13de4, on a new
read-only copy `edgar-snapshot-2026-12-10-sv.duckdb`, sha256
252a55b5686bfb7fcfa86f0701ae32c243fa342a0c86d0e07b4ce9c6b6ab3690, taken after 2010q4 of the exit
index was ingested onto live (634 lines; the C4 coverage check found that quarter unread). The run
took 3,587 s. Reading: **survives** (part 5: E > 0 under low).

| Full window | E | 95% interval | H |
|---|---|---|---|
| uncorrected | 16.8% | -0.1% to 44.1% | 52.0% |
| low | 7.8% | -5.4% to 28.3% | 36.5% |
| central | 10.5% | -1.5% to 29.8% | 39.7% |
| high | 13.2% | 1.2% to 31.7% | 69.0% |

Shadow picks fell from 200 to 100 in 67 months, as the fixes predicted (C6 removed 92, C2 removed 8).
Their exits: none 95, merger 4, bankruptcy 1. From 2020-12-31, central E is 8.0% (-2.4% to 16.3%).

What this run does and does not show, kept apart (re-check note C5):
- The run result: under its inputs, low E is +7.8% (95% interval -5.4% to +28.3%), which the sign
  rule reads as "survives". Every interval except high's includes zero.
- Its evidence limit: its listing gate admitted a filer on evidence dated after the rebalance. For
  80 of the 100 shadow picks, the first listing record came later (often the eventual Form 25). Its
  8-K diagnostic also missed 8-Ks listed only in the index (10 windows, not 0).
- The decision criterion (plan part 5): a point-in-time correction that reads "survives". This run
  does not meet it. The next run uses a dated listing rule (Form 8-A12B or a common cover, filed by
  the rebalance; no delisting since), and becomes the report of record if its review resolves.
- The second condition is separate: a forward record that agrees. 2026-12-31 is its first month,
  not its end; it needs a year or more of months. The names stay a research list until both hold.

Point-in-time rerun (2026-12-10, re-check round 1; the user chose: load Form 8-A12B, then rerun).
Superseded by the Dec 15 rerun below (re-check round 2, C9): `reports/m13-survivorship-2026-12-10b.md`
(`.json` is its companion), code 05c4c2f.

Data: `edgar-snapshot-2026-12-10b-sv.duckdb`, sha256
0fa5c28449608e835cf2edab75c758929c27fe3a83e9ea9eaabbacaf421fd4e9. It is the Dec 10 copy plus
migration 31 and Forms 8-A12B and 8-A12B/A for 1993q1-2026q4: 37,042 lines, 16,004 filers, filed
1994-01-05 to 2026-12-09, no quarter failed. Live was not written: migration 31 exists only on
#126, and the deployed daily refuses a database newer than its code. So the only differences from
the Dec 10 run are the code fixes and the listing index. The run took 2,810 s.

Reading: **survives** (part 5: E > 0 under low).

| Full window | E | 95% interval | H |
|---|---|---|---|
| uncorrected | 16.8% | -0.1% to 44.1% | 52.0% |
| low | 9.6% | -3.4% to 30.8% | 40.8% |
| central | 12.2% | -0.2% to 32.6% | 39.0% |
| high | 14.8% | 2.2% to 34.9% | 65.9% |

- The run result: shadow picks fell from 100 (Dec 10) to 71, in 51 months. Their 12-month exits:
  none 67, merger 4. From 2020-12-31, central E is 8.2% (-2.2% to 16.4%). Every interval except
  high's, full window, includes zero.
- Its evidence limits:
  - The dated rule leaves many unpriced filers as "listing unknown" (outside the population, not
    shadowed). In 2012 it is 505 of 698; in 2020, 267 of 504; in 2025, 104 of 144. Most are
    listings older than EDGAR with no later 8-A12B, or never listed at all (Publix). The
    correction therefore covers the filers it can date, not the whole gap.
  - Neither form names the class.
  - The 8-K diagnostic is now 0. The same query on the Dec 10 population gives 10; all 10
    windows belong to filers the dated rule removes.
- The decision criterion: part 5's first condition, a point-in-time correction that reads
  "survives", is met by this run if its review resolves. The unknown bucket is the open risk:
  a reader who thinks it hides failed listings should weigh the low scenario's interval, which
  includes zero.
- The forward record is the second condition. It starts 2026-12-31 and needs a year or more of
  months. The names stay a research list until both hold.

Superseded (re-check round 2, C9 and C10, 2026-12-15): the Dec 10b run above admitted a filer on
any 8-A12B or 8-A12B/A, including an amendment or a registration after a delisting, and it called
that filing a listing of the screened common stock. Its +9.6% stays provisional.

Corrected (2026-12-19, re-check round 3, C11): the Dec 15 report counts 63 of 69 shadow picks with
no common cover. The count is **69 of 69**: its query accepted another issuer's cover. Proposed
report of record, pending Codex's re-check: `reports/m13-survivorship-2026-12-19.md` (`.json` is its
companion), code 2205010, a full rerun on the same copy and cache, 858 s. No other count and no E,
H, interval or month count changed (four interval ends differ in the last float digit).

Rerun (2026-12-15, re-check round 2; the user chose option 1: tighten the rule and label it):
`reports/m13-survivorship-2026-12-15.md` (`.json` is its companion), code 4ecd839, on the same
read-only Dec 10b copy (sha256 above). Its class count is wrong (above). The only differences from
Dec 10b are the code fixes:
- Listing: only an original 8-A12B filed before any delisting starts a listing. An 8-A12B/A never
  does, and an 8-A12B after a delisting does not readmit. A cover naming a common class still
  counts, filed by the rebalance.
- Coverage: the Last-Modified exception now covers only the 1993 pilot full-index quarters.

The run took 4,094 s. Reading: **survives** (part 5: E > 0 under low).

| Full window | E | 95% interval | H |
|---|---|---|---|
| uncorrected | 16.8% | -0.1% to 44.1% | 52.0% |
| low | 9.8% | -3.4% to 31.8% | 41.2% |
| central | 12.4% | -0.2% to 33.5% | 39.4% |
| high | 14.9% | 2.1% to 35.4% | 66.1% |

- The run result: shadow picks 69 in 49 months (Dec 10b: 71 in 51). Their 12-month exits: none
  65, merger 4. From 2020-12-31, central E is 8.2% (-2.3% to 16.4%). Every full-window interval
  except high's includes zero.
- What the shadow population is: an issuer-level registration sensitivity, not proof that the
  common stock was listed. The form index names no class and no exchange certification date.
  - Class: none of the 69 shadow picks has a cover naming a common class filed by the
    rebalance. Every admission rests on an issuer's Form 8-A12B alone, which can register a
    preferred stock, a note or a warrant.
  - Effective date: none of the 69 has a dated exchange certification. An 8-A12B's filing date
    can come before the listing takes effect (Form 8-A, General Instruction A(c)).
  - The rule now never readmits after a delisting, so a real relisting stays out (conservative).
- Listing unknown (unpriced, no dated evidence; not shadowed): 537 in 2012, 305 in 2020, 122 in
  2025 (Dec 10b: 505, 267, 104). The correction covers the filers it can date, not the whole gap.
- The decision criterion: if this review resolves, the run reads "survives" under part 5 as an
  issuer-level sensitivity. It is not a common-class point-in-time proof. A reader who thinks the
  proxy admits the wrong securities, or hides failed listings in the unknown bucket, should weigh
  the low scenario's interval, which includes zero.
- The forward record stays the second, separate condition (first month 2026-12-31).

## The run

- Code d198a00 (main after #120). Data: a new read-only copy of live,
  `edgar-snapshot-2026-12-09-sv.duckdb`, sha256
  39c165992edef572831f1f71cc1a1fb434dd16d0a8bdcf0a5d84bfe6dea1c531.
  - The step 5 copy predates the exit table, so this run needed a new copy (user's yes, plan
    order of work step 4).
  - The copy was taken with the run lock free, no WAL and no open handle, and checked against live
    with `cmp`.
- Before the copy, `ingest exit-index` loaded Forms 25 and 15 for 2011q1-2026q4 onto live under
  the run lock (user's yes): 64 quarters, 43,003 lines.
- The priced snapshots reuse step 5's cache. The uncorrected row reproduces step 5's method of
  record exactly: E 16.8% (-0.1% to 44.1%), H 52.0%, 84 measured and 82 empty months.
- Months 2012-01-31 to 2026-10-31, mature through 2025-10-31; 50 bps one way; 10,000 block
  bootstrap draws, all valid. Run time 5,807 s.

## Corrected E and H

| | E, full window | 95% interval | H | E from 2020-12-31 | 95% interval | H |
|---|---|---|---|---|---|---|
| uncorrected | 16.8% | -0.1% to 44.1% | 52.0% | 8.4% | -3.9% to 19.0% | 48.0% |
| low | -2.7% | -9.5% to 4.5% | 27.1% | 2.7% | -4.6% to 8.9% | 42.0% |
| central | 3.8% | -2.4% to 10.8% | 37.8% | 6.0% | -2.0% to 12.7% | 50.0% |
| high | 10.2% | 3.7% to 17.6% | 76.9% | 9.3% | -0.4% to 17.4% | 62.5% |

- Full window: 140 measured months under every scenario, against 84 uncorrected. Empty months fall
  from 82 to 26.
- From 2020-12-31: 46 measured months, against 40 uncorrected.
- The interval of every corrected E contains zero except under the high scenario (full window).
- The reading uses the full window, as the plan fixes. From 2020-12-31, where the price gap is
  smaller (29.0% in 2021, 4.4% in 2026), E is positive under all three scenarios. All three
  intervals there still contain zero.

## Where the drop comes from

The JSON has no per-month detail. `decomp/decomp.py` (in the run folder) rebuilds the month lists
from the same copy and cache, read-only, at 5ee627b, whose survivorship code is the same as
d198a00's. It reproduces all four full-window E values exactly.

| Central scenario | Months | E uncorrected | E corrected |
|---|---|---|---|
| Measured before, gained shadow picks | 59 | 27.1% | 14.0% |
| Measured before, no shadow pick | 25 | -7.5% | -6.4% |
| New months, shadow picks only | 56 | (empty) | -2.5% |
| All | 140 | 16.8% (84 months) | 3.8% |

- Picks in measured months: 347 under the correction, against 152 before. 195 of them are shadow
  picks (200 in all, 5 in immature months).
- 189 of the 200 shadow picks are `none`. The full label rule: `none` when the window holds no exit
  dated inside the 12 months; or when a qualifying lineage continuation (an edge in force by the
  target) comes first, even if an exit would fall later in the window; or when the filer made a
  periodic filing within 150 days before the target or after it; or when its only exit falls after
  the target (re-check note C3). 188 of
  the 189 filed a periodic report at or after the target; the other (Questcor, July 2013) last
  filed 2014-07-25 and exited 2014-08-14, after its 2014-07-31 target. The central scenario gives
  a `none` row the priced universe's return plus 0%. So under central, most shadow picks earn about
  the benchmark, less the 1% round-trip cost.
- E therefore falls for two reasons:
  - In the 59 measured months that gained shadow picks, the priced winners now share the month
    with picks assumed to be average. Their E halves, from 27.1% to 14.0%.
  - The 56 months that were empty now count, at a median of -0.4% each. Their mean is -2.5%
    because 2 of the 56 fall below -5%. The worst month, -95.5%, holds the one shadow pick with a
    bankruptcy exit.
- The benchmark moved little: -0.9 points on the shared months under central (-6.1 under low, +4.3
  under high).
- What this means: the correction does not measure the unpriced picks. It assigns them a return
  from a fixed table, and the table, not the data, sets most of the corrected E. The `none` row
  carries the most weight: 189 of the 200 shadow picks are `none`, and that row moves from -20%
  (low) to +20% (high). Under high, nearly every shadow pick is a hit, so H there (76.9%) says
  little.

## What the shadow rows add

- On the average month-end, 856 unpriced filers have a float of $75M or more (44 to 1,313).
- The shadow rows pass the screen 200 times in 120 months. None of them had a close for the
  insider price check, so it was skipped for all 200.
- A shadow row ranks on its float, a lower bound on market cap. That cuts both ways: its EV/EBIT
  reads lower, so it passes the EV/EBIT gate more easily, and its net debt against market cap reads
  higher, so it fails the debt gate more easily. For example, $21M net debt and $20M EBIT on an
  $80M float give EV/EBIT 5.05 but debt 26.25% (fails the 25% gate); on $90M, 5.55 and 23.33% (both
  pass). It also changes a shadow row's EV/EBIT rank. The default variant has no top N, so a rank
  change alone cannot add or drop a pick; only the gates decide membership (re-check note C4).
- Exits within 12 months:
  - Shadow picks: merger 4, unknown 5, bankruptcy 1, deregistration 1, none 189.
  - Whole population: merger 18,448, delisting 5,460, bankruptcy 3,156, deregistration 2,411,
    unknown 2,101, none 120,797 (row-months).
- Form 15-12B stops in EDGAR's own index in 2022-06 (2024q1 has none, and 15-12G rose to about 129
  a quarter). So deregistrations after mid-2022 are dated from 15-12G and 15-15D only. This is not
  a bug.

## Reading

- **Fragile.** Under all three fixed scenarios, full-window E is lower than step 5's 16.8%: a few
  points under central (3.8%) and below zero under low (-2.7%). The scenarios are assumptions, not
  measurements, so this bounds nothing: the plan's point stands that the missing prices can bias
  both the picks and the benchmark either way. No corrected interval in the full window except the
  high one excludes zero.
- The plan's fixed consequence holds: "fragile" keeps the research-only status of the 2-3 names.
  No table value or rule was changed after the run.
- Two things stand out without changing the reading:
  - The full window includes 2012-2016, where 47% to 55% of the population had no price. The
    recent window holds up better (central 6.0%, low 2.7%), but on 46 months and with intervals
    that contain zero.
  - The question that decides the correction is whether unpriced picks that keep filing beat
    their benchmark. Real prices for those names answer it. Free ones exist for part of them: the
    2026-12-10 WIKI coverage check (ROADMAP item 9) found 12-month returns for 57 of the 200. The
    forward record is a separate test: part 5 needs it to agree with a "survives" correction, and it
    cannot stand in for one.

## Files

- Run folder: `~/edgar-obsidian-quant-checks/m13-survivorship-run-2026-12-09/`. It holds
  `ingest_exit_index.sh`, `ingest.log`, `take_copy_and_run.sh` and `.out`, `run.log`, `out/`, and
  `decomp/` (`decomp.py`, `decomp.out`, `decomp.json`).
