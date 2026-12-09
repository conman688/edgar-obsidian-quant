# M13 amendment: noncontrolling interest in EV, before the step 5 re-run (2026-12-08)

Written before the step 5 re-run. No return was computed for this change, on any variant.

## Decision

The user, 2026-12-08, on whether #26 goes in before or after step 5: "Before step 5 or whatever
you thinks best". Claude's pick was before, with this note.

## What changes

EV = market cap + debt - cash and short-term investments + noncontrolling interest (NCI).
- Equity NCI and redeemable NCI both count, read only at the balance-sheet date.
- A nonzero NCI line reported in the last 400 days but missing at that date raises the issue
  `stale_nci` (quarantine).
- Net cash / mcap is unchanged.

The reason is consistency: EBIT consolidates 100% of subsidiaries, so EV must include the outside
owners' share of them. This was requested 2026-11-10 and reviewed by Codex in `reviews/NCI-ev.md`
(resolved). It was held only for the M9 gate, which has since passed.

## Effect on the step 5 re-run

- Step 5 runs on code that includes this change. `metrics_sql`'s pinned hash moves, so every
  backtest month recomputes once.
- The 2026-12-01 run and the 2026-12-05 replay used the old EV. Their numbers are not re-stated.
- The step 5 note reports `default` under both EVs (old and new), so the effect of this change
  stays separate from the effect of the signals. The new EV is the method of record. The old EV is
  a comparison only and is never chosen by its result.
- Fix 7 (entry on the next close) stays a sensitivity in that note, as already planned.

## Measured on live, read-only (2026-12-08, screen as_of 2026-12-07)

Main 8d9dd90 against this branch: 4,164 rows each.
- Status counts are the same: 3 shortlist, 116 quarantine, 4,045 fail. 0 companies change status.
- The shortlist is the same: DINO (EV/EBIT 3.15 to 3.17), LPG 4.02, GIII 4.02.
- 889 companies carry nonzero NCI. `stale_nci` is on 54, and all 54 fail either way.
- For every company, EV(branch) - EV(main) = nci + nci_redeemable (0 exceptions).

Nothing else in the pre-registration or the NT/8-K plan changes.
