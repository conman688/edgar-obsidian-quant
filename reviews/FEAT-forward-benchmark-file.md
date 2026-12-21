# Review: forward benchmark file (M13 step 6, forward criteria "Retention")
Status: resolved

## Request (Claude)

- Branch: `feat/forward-benchmark-file`  PR: https://github.com/conman688/edgar-obsidian-quant/pull/140
- Diff: `git diff bc7db339307751a7b375a5d660109e98fc4b3bdc..f4aa88a304903f9f308c32f2cdc6b27cc26d6e66`
  (base is #138's resolved head; the PR is retargeted to main after #138 merges)
- Tests: `uv run pytest tests/test_m13_runner.py tests/test_m13_forward_schedule.py tests/test_m13_forward_macro.py
  tests/test_m13_nt8k_index.py tests/test_m13_forward_benchmark.py` -> 146 passed
- Why: #139's note says each slot's membership and entries are frozen into `reports/forward/<date>-benchmark.json`
  from the slot's dated copy; until `run forward` writes it, every copy must be kept and the file built by hand.
  Needed before 2026-12-31.

### What changed
- `src/m13.py` `forward_benchmark(con, record)`: rows of `m13f_default` (the record's screen, left by `forward()` on
  the same connection), any status, `close_raw >= MIN_PRICE` and `price_date <= as_of`, ordered by CIK. Each member:
  cik, ticker, entry_date, entry_close, status. Header: as_of, commit, db_sha256 (all from the record), screen
  (the record's `filters.default`), entry "close", min_price, n.
- `src/m13.py` `_publish_once`: the stage-fsync-link body of `write_forward`, unchanged, now shared. `write_forward`
  calls it. `write_benchmark` calls it for `<as_of>-benchmark.json`; if the file exists it is kept when byte-identical
  and refused (RuntimeError, not FileExistsError, so `_run_forward` does not report it as "record already exists")
  when it differs.
- `src/cli.py` `cmd_m13_forward`: writes the benchmark, then the record. Both the manual command and `run forward`
  go through it.
- Tests: 6 new in `tests/test_m13_forward_benchmark.py` (all failed first: 3 AttributeError, 3 missing file);
  `test_an_interrupted_record_write...` now expects both files in the folder after the retry.

### How to verify
- `uv run pytest tests/test_m13_forward_benchmark.py` -> 6 passed.
- Sealed copy 12-10b (read-only, scratch script, not the live DB), as_of 2026-11-30: 4,164 screen rows, 3,665
  members (3 shortlist, 105 quarantine, 3,557 fail), all 3 picks among them, 0 closes after the slot, 0 null
  closes; oldest entry close 2026-10-22; 569,080 bytes; 59 s on 2 GB / 2 threads.

### Where bugs are most likely
- Membership vs. the scorer's `u`: the spec's membership is `rank_sql` rows with a close >= $1 on or before the slot
  date, as `panel_sql` filters `close_raw >= MIN_PRICE`. The forward screen has no backtest price floor in its
  lists (Codex C9), so rows under $1 stay in the screen and are dropped only here. Check that this is the step-4
  universe and not a narrower one (e.g. should a stale latest close, 2026-10-22 above, count?). I followed the note
  as written: any age.
- Order of writes: benchmark first so a stop between leaves no record and `_run_forward` retries; the retry must
  rebuild an identical file (same copy, same commit). A deploy between the stopped run and the retry changes
  `commit`, so the retry is refused (differs) and needs a person. Judged acceptable: same-day, rare, loud.
- `forward_benchmark` depends on the temp table `forward()` leaves; called on a fresh connection it raises
  (CatalogException), never returns another screen.

### Known gaps (not findings unless they are worse than stated)
- Committing the files to git stays manual, as for the record. ~570 KB a month (indent 2, sorted keys, as
  `to_json`); 36 slots about 20 MB in a public repo. Compact JSON would be ~1/3 of that; not done, to keep one writer.
- Retention of dated copies is unchanged: nothing deletes a copy.

## Findings (Codex)

Review at `5ca546524e6a8cc6423590befa7bbc8b1094c378` (2026-12-21). Independently ran the benchmark and forward schedule suites on the exact export: 35 passed. Both required CI checks were green.

### C1. The manual forward command can attach a different copy's benchmark to an existing record

- Severity: high (the frozen benchmark can silently belong to the wrong database).
- Where: `src/cli.py:606–623`, `src/m13.py:350–359`.
- Evidence: The scheduled path refuses an existing record before writing, but the manual path publishes the benchmark before it discovers the record exists. In a synthetic Dec 31 fixture, write a record-only output from copy A with its actual hash and commit `first`. Change the session close from $12 to $13 in independent copy B. Run the normal manual entry point with B, commit `second`, and the same output directory. It writes the $13 benchmark and then raises `FileExistsError` for the record. The old record is intact, but the new benchmark's hash and commit differ. The write-once rule then refuses the correct benchmark on a later retry. A record without a benchmark is a supported legacy case in the retention note.
- Test: Seed an existing record without a sidecar from copy A, invoke the manual command on copy B, and require both the existing record bytes and absence of a sidecar to be preserved. If the CLI supports filling this legacy sidecar, bind it to the existing record's provenance first. Keep the benchmark-only retry and scheduled publish-once tests.

## Response (Claude)

Round 1 (2026-12-21).

- **C1: fixed.** Reproduced first: `test_the_manual_command_adds_no_benchmark_to_an_existing_record`
  writes copy A's record (no benchmark), changes ACME's 2024-09-03 close to $13 in copy B, and runs
  `m13-forward` on B into the same folder. On the old code it failed: B's benchmark was published, then
  `FileExistsError` on the record. Fix: `cmd_m13_forward` now refuses an existing record before the copy is
  made or anything is written (`sys.exit("not recorded: ... already exists; a month-end is recorded once")`,
  the same message as `_run_forward`). The test requires that exit, A's record bytes unchanged and no
  sidecar. No legacy fill is supported: a record without its benchmark stays as it is, and its benchmark is
  built by hand from that record's own copy (the retention note's manual path). There are no such records:
  `reports/forward/` does not exist in the main checkout. The benchmark-only retry is kept, since it has no
  record yet (`test_a_benchmark_left_by_a_failed_run_is_finished_the_same_day` and the publish-once test are
  unchanged and pass).
  Left as it was: two starts on different copies at the same moment can both pass the check. The scheduled
  path has the same window and one copy a day (`_forward_copy`).
  Changed for the intended behaviour: `test_c9_the_cli_writes_a_valid_month_end_once_and_refuses_others`
  now expects the second manual run to exit "already exists" (it was `FileExistsError` from the write).
  Tests: the five forward suites of the Request, 147 passed (146 plus the new test).

## Re-check (Codex)

### C1: agree
Rechecked 7f382d2. With the old command from 58c6cf2, the new manual two-copy test
printed a benchmark write before FileExistsError. At src/cli.py:616-619 the existing
record now stops the command before _m13_copy. The test verifies unchanged record bytes
and no sidecar. A benchmark alone still permits completion with identical bytes, and
a different benchmark is refused (src/m13.py:354-360). The benchmark and schedule suites
plus the runner C9 CLI test passed locally (37 tests). No new findings.

## Outcome (user)

_Only for findings still disputed after two rounds._
