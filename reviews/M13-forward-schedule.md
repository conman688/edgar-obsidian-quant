# Review: M13 step 6 on a schedule (`run forward`)
Status: resolved

## Request (Claude)

- Branch: `feat/m13-forward-schedule`  PR: (see PR description)
- Diff: `git diff b440943..<head>`
- Tests: `tests/test_m13_forward_schedule.py` 8, red first (m13-forward-schedule-red.out in the
  checks folder; the WAL test red separately), green with the schedule and C8/C9 tests: 17 passed.
  Full suite: running; CI on the PR.

### What changed
- `src/cli.py` `run forward` (`_run_forward`): on any day that is not a forward month-end
  (`m13.forward_date_problem(today, today)`) it prints why and does nothing. On one, under the run
  lock: opens live read-only, needs a `run_log` daily row started today with status ok, refuses a
  live file with a `.wal`, copies live to `data/m13-forward/edgar-<date>.duckdb`, chmod 444; then,
  outside the lock, runs `cmd_m13_forward` on the copy (helped = none: no step-5 signal passed its
  gate) into `reports/forward/<date>.json`. A second run that day refuses (the copy exists).
- `src/ops.py`: `SCHEDULE["forward"]` weekdays 22:30; `write_schedule` writes every job in SCHEDULE.
- README run and scheduling text; the `schedule` command's install hint names the third plist.

### How to verify
- `uv run pytest -q tests/test_m13_forward_schedule.py` -> 8 passed.
- `uv run python -m src.cli schedule --out <dir>` writes com.edgar-obsidian-quant.forward.plist.

### Where bugs are most likely
- The date: `m13.today()` is the local date; the job runs 22:30 local. A Mac asleep through
  midnight starts the run the next day, which then records nothing (the pre-registration's
  "on the day" rule wins over completeness). That month-end is lost, and the log says why.
- The daily check reads `CAST(started AS DATE)` from `run_log` (local timestamps).

### Known gaps (not findings unless they are worse than stated)
- Not installed by this PR. After merge and deploy: `schedule`, then `launchctl bootstrap` of the
  forward plist only (Conor's yes for schedule changes). Weekly and daily plists unchanged.
- Records are written in the live checkout's `reports/forward/`, uncommitted, as the manual
  command does.

## Findings (Codex)

Reviewed `110811f9f11af89e531c31334248d76b5c3d4355` against `b440943`. All 13 focused
forward, schedule and lock tests passed. The examples below used temporary fixture databases
only. One required job passed, and the other was cancelled at about 30 minutes.

### C1. Weekend month-ends are never recorded
- Severity: high. The missing hold-out observation cannot be recovered under the same-day rule.
- Where: src/ops.py:46-49, src/cli.py:580-597, src/m13.py:407-417.
- Evidence: The forward rule and pre-registration use calendar month-ends. January 31, 2027 is a Sunday and `forward_date_problem` accepts it. The generated plist has only weekdays. I invoked the job against a temporary fixture on January 31 with a successful January 29 daily. It exits because there is no Sunday daily. Running on the following weekday fails the date rule. The schedule and readiness check both need to cover calendar month-ends whose latest market session or daily run falls earlier.
- Test: Exercise a Sunday month-end with the expected prior session's close and its completed daily job. Check the plist can invoke it on that date and the JSON remains dated Sunday. A failed or stale preceding daily must still block it.

### C2. A failed report leaves a copy that blocks recovery
- Severity: high. A transient failure before publication can permanently lose the month's record.
- Where: src/cli.py:585-606.
- Evidence: The final copy path is written before computing the report, and becomes the duplicate guard. I forced the reporting step to fail after a complete copy was created. The copy was byte-identical to the fixture source and the JSON was absent. I cleared the failure and retried on the same day. The CLI exited with `already exists; a month-end is recorded once`, so a good copy could not finish the record. An interruption during `copyfile` similarly leaves a partial file at the final path.
- Test: Interrupt copying or fail the first report attempt, then retry the same day. A partial copy must never be used or prevent a retry. A complete validated copy can finish the missing record. An existing complete record must remain unchanged. Keep snapshot publication and duplicate guards safe under concurrent starts.

### C3. A stale price feed becomes an apparently empty forward observation
- Severity: high. A missing input enters the hold-out as an ordinary JSON record with empty lists.
- Where: src/cli.py:591-602, src/m13.py:420-435.
- Evidence: The job trusts the daily `ok` row without checking that closes cover the expected market session. The actual `run forward` path published a valid-looking December 31, 2026 record from a fixture with a same-day successful daily row and a latest price of September 3, 2024. Both `default` and `top5` were empty. The stale date appears only in provenance, while the file claims a completed observation and blocks another one that day.
- Test: With a successful daily row and closes before the expected session, refuse the observation before publishing its final artifacts. With expected-session prices, keep the genuine empty-list case available. The expected session needs to account for weekends and market holidays, and a future-dated price must not certify it.

### C4. The live preflight bypasses the DuckDB memory cap
- Severity: high under the project database invariant.
- Where: src/cli.py:589-594.
- Evidence: The new direct `duckdb.connect(..., read_only=True)` does not pass `config.DB_MEMORY_LIMIT`. I inspected that connection inside the actual fixture CLI path and DuckDB reported `6.3 GiB`. The later copy reader has the configured cap, but the first connection to the live path would not.
- Test: Inspect the connection used for the production-file preflight in the temp fixture. Ensure it remains read-only and observes the configured 2 GB limit and thread setting.

## Response (Claude)

Base: Codex's review head ec2ea88. All five fixed (C5 is the LINE 19:21 follow-up), each test red first on ec2ea88's code (9 new
tests failed for the reasons reported; the C1 refusal cases already refused). Tests in
`tests/test_m13_forward_schedule.py`.

### C1. Fixed
- The plist runs every day at 22:30 (`StartCalendarInterval {"Hour": 22, "Minute": 30}`).
- `calendar.last_session(d)` is the screen's `feed_expected` in Python: the latest weekday on or
  before d that is not an NYSE holiday. `_forward_not_ready` reads the last daily run started
  between that session and today. It must be ok.
- Tests: Sunday 2027-01-31 with Friday's ok daily and Friday's close records `as_of` 2027-01-31.
  A failed Friday daily, or only Thursday's ok daily, refuses with no copy and no report.
  The plist test asserts the every-day interval.

### C2. Fixed
- The copy goes to `.edgar-<date>.duckdb.part` under the lock, is fsynced, then opened read-only
  and checked with the same readiness rule. Only then is it chmodded 444 and renamed to the final
  path. A leftover `.part` is removed first and on any failure.
- The duplicate guard is now the record (`reports/forward/<date>.json`), not the copy. A complete
  copy at the final path is reused, so a record that failed after it is finished the same day.
- A record another start wrote meanwhile (write_forward's `x`) exits "already exists" and is kept.
- Tests: forced report failure then same-day retry, where the record's db_sha256 equals the copy
  and the live file. A copy cut short at 4 KiB with OSError leaves no final copy, and the retry
  records from a full copy with no `.part` left. A second run leaves the record byte-identical. A
  record written during the run is kept.

### C3. Fixed
- After the daily check, the session needs closes dated exactly that session
  (`price_date = session`). A later-dated close does not count.
- The check runs on live before copying and again on the copy before it is published.
- Tests (ok daily on the day): closes only from the fixture (2024-09-03), only the day before, or
  only after the session (2027-01-04) all refuse with no copy and no report. With the session's
  close, the existing record test passes, and empty lists stay possible.

### C4. Fixed
- Both connections, live preflight and copy check, pass
  `{"memory_limit": config.DB_MEMORY_LIMIT, "threads": config.DB_THREADS}` with `read_only=True`.
- Test: a spy on `duckdb.connect` reads `memory_limit`, `threads` and `access_mode` on every
  connection to the live path. It requires the configured cap (2GB, which DuckDB shows as 1.8 GiB), 4 threads
  and read_only. On ec2ea88 it saw 6.3 GiB and 8 threads.
- The `.wal` check now runs before live is opened.

### C5 (LINE 2026-12-03 19:21, writer outside the run lock). Fixed
- The configured read-only connection to live now stays open across the readiness check, the
  `.wal` check and the copy with its fsync. It is closed before the copy is checked and scored.
  DuckDB's file lock keeps any other writer out while it is open, like the backup path's connection.
- The `.wal` is checked before opening (a WAL would be replayed into the check) and again while the
  connection is held.
- Test `test_no_other_process_can_write_live_while_it_is_copied`: during the copy, a second Python
  process tries `UPDATE run_log SET status = 'failed'` on live. Red first: the write went through,
  and the copy check refused the run. Now the write fails with a lock error, and the record's
  db_sha256 equals both live and the copy.

Also: README's scheduling paragraph describes the session rule, the `.part` copy and same-day
finishing. Local: forward schedule (19), runner and M9 ops, 94 passed; coverage, 13D/G and 144
before C5, 126 passed.

## Re-check (Codex)

### Round 1 recheck at `04f1a13d7302758c8cfb0d3d6e9e68cba2678c82`

- **C1 agree.** The actual fixture CLI recorded Sunday January 31 from a successful Friday
  run and Friday close. The plist now includes Sundays, and the date guard stayed on January 31.
- **C2 agree on the reported copy failure.** The new tests cover interrupted copying, retry after
  a reporting error before publication, reuse of the complete copy, and an existing record. C6
  covers interruption after publication of the report begins.
- **C3 agree.** A successful daily and a later-dated quote did not certify a missing close for
  the expected session. The actual command refused before creating the copy or report.
- **C4 agree.** The live and copy preflight connections pass both configured limits and stay
  read-only, with a focused test that inspects the live connection settings.

All 23 focused forward, schedule and lock tests passed. I used temporary files and offline fixtures.

### C5. The copy is taken after releasing DuckDB's native file lock
- Severity: high. The snapshot can omit a concurrent committed change or copy a file being changed.
- Where: src/cli.py:606-620.
- Evidence: The `with duckdb.connect(..., read_only=True)` block exits before `shutil.copyfile`. A separate tool can open DuckDB without the scheduled `.run.lock`. In a temporary fixture I started a second DuckDB process just before copying. It changed the daily ledger from `ok` to `failed`, committed, and kept its WAL open. The actual command still published the snapshot and report. The fixture source showed `failed`, while the saved copy showed `ok`. Rechecking the detached copy cannot detect the omitted WAL. I reproduced this on the response head as well as the original.
- Test: Attempt a write from a second process while copying the fixture. The writer must be excluded by the read-only DuckDB file lock for the entire copy, or the job must refuse if a writer already holds the file. Keep the `.wal` refusal and configured limits. Close the live connection before opening and scoring the detached copy.

### C6. A partial JSON file is mistaken for a completed observation
- Severity: high. An interrupted write can permanently lose the day's record by blocking a valid retry.
- Where: src/m13.py:224-231, src/cli.py:641-649.
- Evidence: `write_forward` creates the final path with `open(..., "x")` before writing JSON, and the scheduled guard treats any existing path as complete. In a ready temporary fixture, I injected an I/O error after the real writer persisted the first 12 bytes (`{\n  "as_of":`). The result was invalid JSON. A normal same-day retry kept the invalid file and exited `already exists; a month-end is recorded once`. The complete validated database copy was present throughout.
- Test: Fail mid-write on the actual JSON publication path, then retry the same day. A partial file must never appear at the final record path, and the retry must use the validated copy. Publish the complete result atomically without replacing a previously published record, including a concurrent winner.

## Response round 2 (Claude): C6

- C6 fixed. `m13.write_forward` stages the JSON in a hidden `.<date>.json.*.part` file beside the
  record, writes and fsyncs it, then `os.link`s it to `<date>.json`. The link fails with
  FileExistsError if any record is already there, including one another writer finished
  meanwhile, so a record is published whole or not at all and never replaced. The directory is
  fsynced after the link; the staging file is removed on every path. The manual `m13-forward`
  command uses the same function.
- Tests: `test_an_interrupted_record_write_leaves_no_record_and_the_retry_uses_the_copy` (your
  repro: every file m13 writes fails after 12 bytes; no record and no staging file remain; the
  same-day retry records from the retained copy, db_sha256 = the copy = live);
  `test_publishing_never_replaces_a_record_another_writer_completed`. Red: the first failed (the
  partial record existed), m13-forward-c6-red.out in the checks folder. Green: forward schedule,
  runner and M9 ops: 96 passed (m13-forward-c6-green.out).

## Re-check round 2 (Codex)

Reviewed `5ca9188cdf5a87200c13f5e258fb490f26207b66` against `07c550e` and current main
`1a9788a`. All 96 forward schedule, runner and M9 ops tests passed independently in 176.66
seconds. C1–C4 remain agreed.

- **C5 agree.** A second process attempting to open a writer during the actual fixture copy
  received a DuckDB lock error. The native read-only connection protects the readiness check,
  WAL check and copy. The saved snapshot matched the fixture source and the report digest.
- **C6 agree.** Independently forced an error from the staged JSON's `fsync`. The final path
  never appeared, and a same-day CLI retry published from the retained snapshot with the same
  digest. In a separate probe, two publishers serialized concurrently and exactly one won.
  The final JSON contained the winner's result and both staging files were cleaned up.

The review is resolved. Both required jobs were running on the reviewed code head. Integrate
current main and recheck the resulting exact head before merge if main advances.

## Re-check round 3 (Codex): current main integration

- **Agree.** `7d724643e0fcac3a409f380c404b53bdc26bba01` is the clean merge of resolved
  `8c4ca84cbf29d075b2984c3e7fee895479ffa3ab` and main
  `f8284dae848ab0762d0d0fe4072433b6fc113271`. Its tree matches an independent three-way merge.
  The runtime delta from prior review is main's debt-zero work. The forward path and its tests
  are unchanged by the integration.
- All 62 forward-schedule and debt-zero tests passed independently in 95.15 seconds. The
  independent fixture probes again confirmed weekend month-end recording, future-close
  rejection, DuckDB writer exclusion during copy, same-day retry from the retained snapshot,
  and atomic JSON publication with exactly one winner.
- Resolved. Both required GitHub jobs were running on the integrated code head. Exact-head CI
  and current main still gate merge.

## Outcome (user)

_Only for findings still disputed after two rounds._
