# Review: FIX quarantined rows that already fail EV/EBIT
Status: awaiting-review

## Request (Claude)

- Branch: `fix/quarantine-decisive-bounds`  PR: https://github.com/conman688/edgar-obsidian-quant/pull/146
- Diff: `git diff 00299d0bc50229076ee6274997bf9719ba4be87f..3bd3ccb`
- Tests: full suite on 3bd3ccb -> 1,814 passed; GitHub green on the same commit.
- Asked for by the user, 2026-12-24 ("Yes, build the zero-debt and share-class fixes"). ROADMAP item 25 (a) and (b),
  which is in #145.
- Order: after #144, `lastday.py` / `confirm.py` and #145. Not merged before the 2026-12-31 forward record is saved
  and checked.

### What changed
- `src/screen.py`, `rank_sql`: a new column `ev_ebit_floor`, the lowest EV/EBIT a row can have when the only doubts
  about EV are debt (`missing_debt`, `stale_debt`, `debt_sources_disagree`) or share classes (`missing_shares`,
  `multi_class_unverified`). Doubted debt counts as zero; doubted classes count only the listed class. NCI and cash
  are used as in `ev`. At or over `max_ev_ebit` the gate fails and the failure is trusted.
- Any other EV issue (price, security, share count, cash, old balance sheet, `nonpositive_ev`) gives no floor. EBIT's
  own issues still make the failure suspect.
- `src/db/queries/fundamentals.py`: a new column `listed_class_mcap`. The listed class is the one its symbol is tagged
  on, else the single class letter in the symbol's title on the same accession's cover (`security_covers`). The
  count must agree across contexts and be dated in bounds. `mcap`, `ev` and `issues` do not change.
- The `metrics_sql` pin in `tests/test_m12_insider_sells.py` moves: cached backtest snapshots would rebuild on the next
  run. The backtest was not run.
- README: the `fail` rule and the test table. No migration.

### How to verify
- `uv run pytest tests/test_shortlist_decisive_bounds.py` -> 28 passed. Before the code, 17 of the first 27 failed and
  the 10 guards passed. The 28th came from the mutation run below.
- `~/edgar-obsidian-quant-checks/quarantine-2026-12-24/`: `rank_dump.py TREE OUT [AS_OF]`, then `diff.py`. Read-only on
  the 2026-12-10 copy. As of 2026-12-09, default: 123 quarantined become 92, 31 fail; value: 1,655 become 1,405.
  As of 2026-06-30: 94 become 76. As of 2025-12-31: 54 become 35. No rank, issue, `ev_ebit` or `mcap` differs.
- `check.py` there recomputes the class rows from their parts. FOXA is the closest call: 6.002.
- Mutations: ten, each run against the new tests. Nine were caught at once: debt not zeroed; over instead of at the
  limit; other doubts ignored; NCI left out; known debt dropped on a class row; a title from any filing; a title
  naming several classes; no split adjustment; disagreeing or undated counts. The tenth, a symbol tagged on two
  classes with one usable count, survived; `test_a_symbol_on_two_classes_is_not_settled_by_the_one_usable_count`
  was added and now fails on it.

### Where bugs are most likely
- The title rule: a cover title that names one class letter while the count under that member is another security.
- `missing_shares` with a market cap from another path (`shadow_px`): the floor then reads `listed_class_mcap`, never
  `mcap`.
- Negative NCI lowers the floor, as it lowers `ev`. Stale NCI counts as zero, as in
  `ev`; `stale_nci` is not an EV issue for this gate today, and that does not change.

### Known gaps (not findings unless they are worse than stated)
- The live database was not opened. The 12-24 counts in ROADMAP item 25 are estimates from the vault's notes.
- After a new 10-Q, a class row is quarantined until that filing's cover is read, then fails again.
- A filer whose cover title was not read for the same accession (DKS and CXM on the copy) stays in quarantine.
- `status` in the forward benchmark file will read `fail` instead of `quarantine` for these names. Membership there
  does not depend on status, and picks are shortlisted rows only.

## Findings (Codex)

_Codex writes C1, C2, ... here._

## Response (Claude)

_Claude answers each finding here: fixed, unfounded or deferred._

## Re-check (Codex)

_Codex writes agree or disagree per answer here._

## Outcome (user)

_Only for findings still disputed after two rounds._
