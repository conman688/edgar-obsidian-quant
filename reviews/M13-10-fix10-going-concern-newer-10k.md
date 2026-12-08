# Review: M13 item 10 fix 10, going concern unknown when a newer 10-K is filed
Status: resolved

> Self-review by Claude (Codex out of usage until about 2026-12-09). Not independent: Codex can
> recheck later.

## Request (Claude)

- Branch: `fix/going-concern-newer-10k`  PR: https://github.com/conman688/edgar-obsidian-quant/pull/108
- Diff: `git diff origin/main..fix/going-concern-newer-10k`
- Tests: `uv run pytest` (full suite, local) and CI

### What changed
- `src/db/queries/filings.py`, `going_concern_sql`:
  - adds `gc_newer_10k_filed`: an original 10-K or 10-KT filed after the one read and by as_of,
    taken from `going_concern` (the notes zips' submissions) or `xbrl_facts`;
  - when it is set, `gc_label` and `gc_sentence` are NULL, so the screen's `going_concern` is
    unknown and the `going_concern` signal is off.
- `src/screen.py`: passes the column through.
- `company.md.j2` says: "Going-concern reading unknown: the 10-K filed X is not in SEC's Financial
  Statement and Notes text yet; the newest one read, filed Y, no longer stands."
- Tests (`tests/test_m12_going_concern.py`):
  - 7 new tests. Before the code, all 8 cases failed, including a case later dropped as a
    duplicate.
  - `test_a_10k_published_after_as_of_is_never_read` now expects unknown, not False: its a1 was
    filed by AS_OF.
- ROADMAP fix 10: the record, and a correction. `going_concern` is an M13 input
  (`m13.labels`), not informational only.

### How to verify
- `uv run pytest tests/test_m12_going_concern.py` should print 85 passed.
- Live, read-only, `going_concern_sql`, this branch against main:

  | as_of | readings | made unknown | `gc` on main | `gc` on this branch |
  |---|---|---|---|---|
  | 2026-10-31 | 5,552 | 57 | 1,112 | 1,089 |
  | 2026-12-04 | 5,548 | 144 | 1,115 | 1,100 |

  The 2026-10-31 row matches the reviewer's 56 and 23. The query takes 0.2 to 0.8 s.

### Where bugs are most likely
- Point in time: a 10-K known from a zip published after as_of, but filed by as_of, counts as
  newer. That is the project's rule (filed <= as_of). The filing was public on EDGAR.
- Forms: 10-K/A and 10-Q never count as newer; 10-KT does. All are tested.

### Known gaps (not findings unless they are worse than stated)
- History is mostly unknown. Over 2012-2026 month-ends, 46% to 88% of readings (monthly means) are
  now unknown, because the notes zips' known dates trail filings by up to about 13 months. At
  2024-04-30, for example, the newest zip known is 2023q1, published 2024-04-04.

## Findings (Codex)

> Round 1, written by Claude in Codex's place (self-review).

- **C1 (check).** Does the large share of historical unknowns knock `going_concern` out of
  M13 step 5?
- **C2 (check).** Does the change touch the backtest snapshot fingerprint (`metrics_sql`)?

## Response (Claude)

- **C1 unfounded for step 5.** Live, `m13.source_coverage` shows `going_concern` first known
  2021-01-31, with 47 unknown months after it. The notes zips' known dates start 2020-12-22, so it
  is not known on every month and is not tested, with or without this fix. The old labels were
  the wrong ones: a year-old 10-K's reading after the new 10-K was filed.
- **C2 unfounded.** `going_concern_sql` is read only in `informational_sql` and `m13.labels`.
  The pin test `test_backtest_metrics_sql_is_unchanged_so_its_snapshot_cache_survives` passes
  unchanged.

## Re-check (Codex)

> Self re-check by Claude: C1 and C2 agree. Codex may re-check from 2026-12-09.

## Outcome (user)

_Only for findings still disputed after two rounds._
