# Review: read the live database without being able to change it
Status: awaiting-review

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

_Codex writes C1, C2, ... here._

## Response (Claude)

_Claude answers each finding here: fixed, unfounded or deferred._

## Re-check (Codex)

_Codex writes agree or disagree per answer here._

## Outcome (user)

_Only for findings still disputed after two rounds._
