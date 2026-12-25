# Review: backup closes for a thin night (before the 2026-12-31 forward record)
Status: awaiting-review

## Request (Claude)

- Branch: `feat/price-backup-close`  PR: https://github.com/conman688/edgar-obsidian-quant/pull/144
- Diff: `git diff 00299d0bc50229076ee6274997bf9719ba4be87f..a41abee843fb1632b18f46b6407639f4bc292b2a`
- Tests: `uv run pytest tests/test_backup_close.py tests/test_price_retry.py tests/test_price_coverage.py tests/test_prices.py tests/test_m9_ops.py`
  -> 187 passed. The whole suite is the PR's checks
- Why: Yahoo left closes out on 4 of the 7 sessions from 2026-12-15 to 12-23. #143 asks again until 23:00; if that
  does not help on 2026-12-31, the first forward month-end is lost. Conor asked for a fill-only backup on 2026-12-24.
- **Not to be merged on a resolved review alone.** It has never been run against Massive: that needs a free account and
  key from Conor. The merge also needs the comparison below to pass, by 2026-12-30. Otherwise it stays out.

### What changed
- `src/ingestion/backup_close.py` (new): `fetch` (one request, one session, all stocks), `plan` (the agreement checks and
  the closes to add), `fill` (stores them, all or nothing).
- `src/cli.py` `_fill_missing_closes`, called after the retries and only on the strict whole refresh. Off without
  `MASSIVE_API_KEY`, for a session that is not today's or not over, and when 1% or fewer are missing.
- `src/ops.py` `closes`: a `backup` count when there are such closes, shown in Health. Other results are unchanged.
- `src/ingestion/prices.py` `stored`: a backup close does not count as something Yahoo's retry answer must contain.
  Without this, a filled night followed by another thin one would make the retries refuse good answers.
- The 1% limit, the forward rules and the schedule are unchanged.
- The roadmap text for this work moved to https://github.com/conman688/edgar-obsidian-quant/pull/145 on 2026-12-24, so that the two do not conflict. The diff
  above still shows it; the branch no longer changes `ROADMAP.md`. No code changed after a41abee.

### How to verify
- The tests use fakes and a local HTTP server. 21 deliberate breaks of the code: 20 are noticed. The other, committing
  instead of rolling back after a failed insert, stores nothing because DuckDB aborts the transaction.
- Rehearsal with Yahoo's stored closes in Massive's place (sealed copy 12-10b, no request): five sessions with every
  close hidden, 14 to 30 of about 4,170 left empty by the guards. Over 70 sessions from September, all companies left
  empty for any reason: median 26, most 36; the forward gate allows 41.

### Where bugs are most likely
- The two agreement checks and what they let through. The previous session is asked for split-adjusted, so that a split
  taking effect tonight shows up as a disagreement. That Massive has applied it by 23:00 is an assumption.
- `prices` has no primary key. Only the `taken` set in `plan` prevents a second row for a company and day.
- Time: two requests, each given up at 23:10 plus at most 30 s without a byte. `run forward` gives up at 23:30.
- `price_status` is deliberately not touched, so the next refresh asks Yahoo from its own last day.

### Known gaps (not findings unless they are worse than stated)
- Massive's reply format is taken from its documentation, not seen. `status` other than "OK", or a `resultsCount` that is
  not the number of rows, refuses the night.
- When Yahoo sends no close at all, there is nothing to compare for tonight, only for the previous session.
- If Yahoo's next refresh still lacks the day, the backup's row goes with the window, as any row it omits does.
- A second daily the same night after 23:10 can remove the filled rows and cannot fill them again.
- Preferred shares, units and warrants are not matched and stay empty.

## Findings (Codex)

_Codex writes C1, C2, ... here._

## Response (Claude)

_Claude answers each finding here: fixed, unfounded or deferred._

## Re-check (Codex)

_Codex writes agree or disagree per answer here._

## Outcome (user)

_Only for findings still disputed after two rounds._
