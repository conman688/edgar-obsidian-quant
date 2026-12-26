# Review: read the live database without being able to change it
Status: awaiting-response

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

_Claude answers each finding here: fixed, unfounded or deferred._

## Re-check (Codex)

_Codex writes agree or disagree per answer here._

## Outcome (user)

_Only for findings still disputed after two rounds._
