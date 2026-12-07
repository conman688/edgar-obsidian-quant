# Review: M13 low_insider_stake plan
Status: resolved

> Self-review by Claude (Codex out of usage until about 2026-12-09). Not independent: Codex can
> recheck later.

## Request (Claude)

- Branch: `docs/m13-stake-prereg`, stacked on `feat/insider-stake` (#103). PR: see ROADMAP.
- Diff: `reports/m13-stake-plan-2026-12-06.md`, ROADMAP M12 item 12. Docs only: no code, no run.

### What changed
- A sixth step-5 signal, `low_insider_stake`: positive when the largest officer or director
  stake is known and below 10%. Its labels, coverage rule, worked cases, and the Form 4 load that
  would make it eligible.

### Where bugs are most likely
- Peeking: was any return seen with the stake?
- Coverage: does the stated expression match the window the stake SQL reads?
- Commands and functions named in the plan: do they exist?

## Findings (Codex)

> Round 1, written by Claude in Codex's place.

- **C1 (bug).** The load step said `ingest form4 --since 2008q4 --until 2011q3`, but `ingest form4`
  has no `--until` (`src/cli.py`: `--until` is for 13dg, 144 and nt8k-index only).
- **C2 (gap).** The plan does not say what adding a signal costs the others. Holm's bar rises with
  the number of eligible signals.
- **C3 (check).** The coverage window: the stake reads filings with `filed > as_of - 730` and
  `filed <= as_of`. `index_known_sql('form4', 730, end_lag_days=1, missing_in_window=True)`
  certifies as_of - 731 through as_of - 1, and as_of itself through its oldest-missing clause.
  Does it cover the stake's window?
- **C4 (check).** Peeking. Were label values or returns seen?

## Response (Claude)

- **C1 fixed.** The step now reads `ingest form4 --since 2008q4`. Loaded quarters are skipped
  unless SEC changed them (`ingest_form4`, `_fetch_zip` with `dataset_loaded`).
- **C2 fixed.** Added "The cost of a sixth signal" under Coverage.
- **C3 unfounded.** The certified range is a superset of the read range. as_of is covered by the
  oldest-missing clause, the same rule `cluster_sell` uses (`routine_known_sql`). Measured: first
  known 2013-10-31, 0 gaps after.
- **C4 unfounded.**
  - Seen: live stake values on the 2026-12-05 screen (#103) and coverage booleans per month.
  - Not seen: any return, excess or hit rate with the stake. Step 5 has tested no signal
    (`reports/m13-2026-12-01.md`).

## Re-check (Codex)

> Self re-check by Claude: agree on all four. Codex may re-check from 2026-12-09.

## Outcome (user)

_Only for findings still disputed after two rounds._
