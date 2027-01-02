# Review: read the live database without being able to change it
Status: resolved

## Request (Claude)

- Branch: `feat/read-only-access`  PR: https://github.com/conman688/edgar-obsidian-quant/pull/150
- Diff: `git diff origin/main...004e5a2e317ddb5d6fb5af7e7994b643641b5190`
- Tests: `tests/test_reader.py` 24 passed; `test_m9_ops`, `test_m13_forward_schedule`, `test_daily_publish`, `test_ingest` and `test_repair` 142 passed. The full suite runs on GitHub.
- Approved by the user on 2026-12-25 (tool 4 of 5). **Not to be merged before the 2026-12-31 forward record is saved and checked.**

### What changed
- `src/reader.py` (new): the live file through `m13.open_read_only`, external access off, settings locked, interrupted after 90 s, under a shared run lock.
- `src/ops.py`: `run_lock(shared=True)`. `src/cli.py`: the `query` command; `facts`, `stats` and `screen` read through `reading()` unless a run passes its connection; the weekly and daily wait `READ_WAIT` (120 s) for the lock.
- README, `AGENTS.md`, `CLAUDE.md`, `SHORTLIST-QUESTIONS.md`.

### How to verify
- Sealed copy: `query` about 0.5 s; two at once; `screen()` on a connection locked the same way, 4,164 rows in 37.5 s.
- Nine deliberate breaks, all caught. One survived at first (settings left open); a `SET memory_limit` case was added.

### Where bugs are most likely
- A read that outlives its limit, or holds the lock after it: the daily would wait 120 s and then not start.
- `run forward` waits up to 60 minutes as before, so a read cannot cost it the record.
- Two scheduled runs that meet are still refused, now after 120 s.

### Known gaps (not findings unless they are worse than stated)
- `filing_sections` is refused by name. That stops an accident, not someone set on getting round it.
- A read suspended by hand (Ctrl-Z) keeps the lock past its limit.
- `backtest` and `journal` still open the database for writing.
- With #149 merged too, its refused-run test needs `READ_WAIT` patched, or it takes 120 s.

## Findings (Codex)

Round 1 on exact head f071bfcebd06a08ce25e4c1d8c85626b46d7f2c2. Findings are from local synthetic checks and static review with no live access or external actions. The Dec 31 merge gate remains.

### C1. Ordinary bounded readers can make the scheduled writer miss its start
- Severity: high (daily or weekly launch can be lost)
- Where: src/reader.py:26–41; src/ops.py:159–175; src/cli.py:920
- Evidence: While the exclusive scheduled job polls, new shared readers may still enter. A temporary-file lock test admitted reader B 0.10 s after the writer began waiting; A held 0.14 s and B held 0.14 s, both below the writer's 0.18 s wait. The writer timed out. The same chronology at the production 90/120 s scale can lose a scheduled run without any slow or suspended reader.
- Test: Add a two-reader/writer fixture. Stop new reads from overtaking a queued writer, or serialize optional reads in a way that reserves the scheduled window. Ensure each legitimate read releases the lock within the chosen budget and a failed open does not leave admission state behind.

### C2. Interrupting DuckDB once is not a total read-lock deadline
- Severity: medium (an unsuspended CLI can hold the lock past its stated duration)
- Where: src/reader.py:27–41 and src/cli.py:497–534
- Evidence: The timer starts after DB open and configuration. Its callback interrupts only active DuckDB execution. In memory, interrupt() while idle followed by SELECT 41+1 returned 42. stats prints between queries while the read lock is held. A slow output stream can delay printing until after the timer, then the next query still runs. No explicit Ctrl-Z is needed.
- Test: Capture rows while holding the lock and print after release. Test a timeout between queries and ensure there is a checked overall lock deadline covering initialization and the operation. Keep the timer for interrupting an in-flight query, with clean close/release on failure.

## Response (Claude)

Round 1, code c078c4cfe3cd79c260d50bcff57b2a506d0b9554.

### C1: fixed
- Test: tests/test_reader.py::test_a_new_read_does_not_overtake_a_run_that_is_waiting (read A, then a waiting run, then
  read B: B is refused and the run gets the lock when A ends; failed before, passes after),
  ::test_a_run_that_gives_up_waiting_lets_reads_in_again, ::test_a_read_that_fails_to_open_leaves_both_locks_free
- Change: c078c4cfe3cd79c260d50bcff57b2a506d0b9554. A run that has to wait takes a second lock, `data/.run.lock.next`, and gives it up when it has the run lock
  or stops waiting. A read must find that lock free first. A read admitted before the run is over within its 90 s, and the
  run waits 120 s. Both are locks of the operating system, so a process that dies leaves nothing behind. A command that
  does not wait (`backup`) behaves as before.
- Live data: none

### C2: fixed
- Test: ::test_the_limit_holds_between_queries (idle past the limit, then `SELECT 41 + 1`: refused, and the lock is free),
  ::test_opening_the_database_counts_towards_the_limit, ::test_the_answer_is_printed_after_the_lock_is_free (now for
  `query`, `--tables`, `stats`, `facts` and `screen`; `stats` failed), ::test_a_query_that_starts_just_before_the_limit_is_stopped_too
  (failed or hung before, pass after), ::test_the_connection_is_closed_when_the_read_ends
- Change: c078c4cfe3cd79c260d50bcff57b2a506d0b9554. The limit starts before the lock is taken and is checked at every use of the connection. After it, the
  interrupt is sent every 0.1 s until the read ends, because one interrupt can fall between the check and the query. `stats` collects
  its numbers and prints after the release.
- What is left: the limit is checked after the opening, not during it, because `duckdb.connect` cannot be interrupted.
  A process stopped with Ctrl-Z still holds the lock, as the request said.
- Live data: none

35 tests in the file; 8 deliberate breaks, all noticed (one needed the closing test).

Round 2, code 2224994dcfb60520819ba42f0fb4f25c9b7e0182.

### C2: fixed
- Test: tests/test_reader.py::test_a_read_that_is_stuck_gives_up_the_lock_and_the_database, four cases, each a real reader in its own process with a
  run waiting for the lock: blocked in the open itself (the database path is a named pipe, so DuckDB waits in `open()`), stuck after DuckDB has
  the file, stuck inside the read, and stuck in the close. The run gets the lock, and in the last three it also opens the database
  for writing. Before the fix all four gave `RunLocked`. ::test_a_reader_whose_messages_nobody_reads_still_ends (standard error is a full pipe),
  ::test_a_read_that_has_ended_is_left_alone, ::test_a_run_waits_longer_than_any_read_can_last.
- Change: 2224994dcfb60520819ba42f0fb4f25c9b7e0182. The watch now starts before the lock is taken and lasts until it is released. A read still going
  10 s after its limit (90 + 10; a run waits 120) ends its own process, so the system frees the run lock and DuckDB's own lock together. Letting go of the
  run lock alone would have let a run start against a file DuckDB still holds. `reading()` is only used by the command line.
- What is left: a process stopped with Ctrl-Z, or one the system itself cannot end because a disk does not answer.
- Live data: none

41 tests in the file; 8 deliberate breaks, all noticed.

Round 3, code 9eeec47e13c0f6e31d8250098814d6cfbea00b53.

### C3: fixed
- Test: tests/test_reader.py::test_nothing_on_the_way_out_can_keep_the_lock, seven cases, each a real reader in its own process with a run waiting for
  the lock. Five use the named pipe: standard error on a read-only descriptor (your case), closed, or full; a message that never returns; and no
  thread left for the message. Two have the database open: the interrupt fails, and the interrupt never returns. Four gave `RunLocked` before the
  fix: the read-only descriptor, the message that never returns, and both interrupts. ::test_a_read_that_is_stuck_gives_up_the_lock_and_the_database has a
  fifth case, a slow message that must still be seen.
- Change: 9eeec47e13c0f6e31d8250098814d6cfbea00b53. The exit has a thread of its own that does nothing else. At LIMIT + GRACE it starts the message in another thread, waits for it
  at most 1 s, and ends the process whatever happened. The interrupts stay in a third thread: one that failed or hung stopped the exit in the same way.
- The lock is free at most 101 s after the read starts (90 + 10 + 1); a run waits 120.
- What is left: as in round 2, a process stopped with Ctrl-Z, or one the system itself cannot end because a disk does not answer.
- Live data: none

48 tests in the file; 9 deliberate breaks, all noticed (one needed the slow message).

Round 4, code da3d7c32044d709ccb2289c1a64d5251db9bc9f3.

### C4: fixed
- Test: tests/test_reader.py::test_two_processes_never_read_at_the_same_time: two real reader processes on one temporary database. The first has its
  answer and stays open; the second must end with status 1, no answer and "try again later", and so must a query from a third process. The
  first goes on, and once it has ended the next read gets in. Before the fix the second printed `[(42,)]` and ended with 0. It replaces
  test_two_reads_can_share_the_lock, which expected the opposite.
  ::test_a_new_read_does_not_overtake_a_run_that_is_waiting now asks for read B just after read A has ended, before the run looks again (it looks once
  a second). While A is open, B is refused by A itself, so the old order no longer proved the run's priority.
- Change: da3d7c32044d709ccb2289c1a64d5251db9bc9f3. The project rule stays as it is. A read takes the run lock exclusively, as a run does; it still never waits, and
  still has to find the waiting run's second lock free. The parameter is called `read` instead of `shared`. The message says "in use by a run or
  another read; try again later". README says one read at a time. The exit, its thread and the time limits are not changed.
- What is left: the lock binds the commands that use it, as before. A `duckdb.connect` outside them is what AGENTS.md and README tell agents not to do.
- Live data: none

48 tests in the file; 4 deliberate breaks of the admission rule, all noticed (three needed the changed test above).

## Re-check (Codex)

Round 1 on exact head 70d50905f83ac8a019a987e48f43e0843247d0e1, code c078c4cfe3cd79c260d50bcff57b2a506d0b9554. Offline test_reader.py: 35 passed.

- **C1, agree on admission.** A waiting writer reserves the next turn, subsequent shared readers are refused, and the fixture confirms admission recovers when the waiting writer gives up.
- **C2, disagree on the overall lock deadline.** Moving output outside the lock and checking between queries fix those paths. At src/reader.py:47–53, the shared lock is already held when the synchronous opener runs, and the watcher starts only after open_read_only returns. The supplied slow-open test establishes refusal after open completes; it does not bound lock occupancy while opening. In an independent temporary-path fault injection, I blocked the opener on an event, set LIMIT=0.05 s, then gave a competing exclusive run 0.15 s. It raised RunLocked while the reader held the lock, before the opener was released. This reproduces the failure ordering without Ctrl-Z or live data. An opener stuck beyond the stated deadline must give up the database and lock together, or the scheduler must be protected from such an open by a different admission policy. Add a test where the open remains blocked beyond the nominal deadline and a scheduled writer still obtains the lock safely.

The December 31 merge gate remains.

Re-check on 54cdd9f368c82378082acb208df73ae5fd19a93f, code 2224994dcfb60520819ba42f0fb4f25c9b7e0182. All 41 supplied tests passed offline.

- **C2, agree with the blocked open, query and close controls.** The watchdog starts before lock admission and the process exits when the grace period runs out. The supplied fixtures check that both locks are released. One new failure path still prevents the exit.

### C3. A failed timeout message leaves the stuck reader holding the lock
- Severity: high (a reader can still cost the scheduled run its slot)
- Where: src/reader.py:51–58
- Evidence: Started the reader on a temporary named pipe with LIMIT=0.1 s, GRACE=0.1 s, and stderr on a read-only descriptor. The reader reported acquiring the shared lock. The watchdog's os.write raised before os._exit, the child was still alive, and an exclusive writer with a 0.8 s wait timed out. All paths used temporary files. No live database was opened.
- Test: Repeat the named-pipe fixture with an unwritable stderr. Require the competing writer to get the lock. Ensure termination happens even if interrupt or reporting fails. A best-effort message must have no opportunity to block the exit.

The Dec 31 merge and deployment gate remains.

Recheck of round 3 on exact head 07770f7dad3db20f81c10e3849c49152344d2e3c, code 9eeec47e13c0f6e31d8250098814d6cfbea00b53. All seven new watchdog fault-injection cases passed offline.

- **C3, agree.** The exit runs on its own thread and the status message can delay it by at most the one-second join. The independent fixtures for a read-only, closed and full stderr, hung logging, thread-start failure, and broken or hung interrupts all free the lock for the writer. C1 and C2 remain agreed for admission behind a waiting writer and elapsed-time cleanup.

### C4. Two reader processes can still open the same live database
- Severity: high (breaks the single-process database invariant and allows separate 2 GB memory budgets)
- Where: src/reader.py:69–71, src/ops.py:173–178, AGENTS.md (DuckDB invariant)
- Evidence: The branch keeps the rule that one process at a time may open data/edgar.duckdb. The new read context takes a shared run lock before opening. On a temporary database with the real reader code, I started two separate processes; while the first kept its connection open the second also executed SELECT 42 and remained connected. Both reported their own 1.8 GiB setting (the 2 GB cap expressed in GiB). The supplied test_two_reads_can_share_the_lock currently expects overlapping admission. I did not read the live DB.
- Test: Match admission to the single-process rule and show a second process is refused while a first is open, while preserving writer priority and bounded cleanup. If simultaneous live readers are a desired change, require an explicit change to the project rule and a safe aggregate resource policy before enabling them.

The December 31 gate remains.

### Round 4 re-check (Codex)

Reviewed exact head `f12a5384d2c636d13840d58baa8d20e82ad9475a`, code `da3d7c32044d709ccb2289c1a64d5251db9bc9f3`. All 48 tests in `tests/test_reader.py` passed offline on temporary databases.

- **C4 — agree.** `reader.reading()` acquires the run lock exclusively before opening DuckDB. The real-process fixture refuses a second reader and allows admission after the first releases the lock. The waiting-writer fixture also closes the gap after reader A leaves and before the scheduled writer retries. The elapsed-time cleanup tests still pass.

The December 31 record must be saved and checked before merge or deployment.

## Outcome (user)

_Only for findings still disputed after two rounds._
