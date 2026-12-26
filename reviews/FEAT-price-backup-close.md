# Review: backup closes for a thin night (before the 2026-12-31 forward record)
Status: awaiting-response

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

Round 1 on exact head e970ad8335c962983827f975bc29b81224b6670e. The delta from a41abee changes only roadmap and review text. All 40 focused backup tests passed (17.05 seconds, fake providers and loopback only). Extra fixtures below used temporary/in-memory data and a synthetic key. No Massive calls or live data. The authorized provider/account, terms and five-session comparison remain separate gates.

### C1. A different issuer's quote can authenticate and fill the target
- Severity: high (wrong security price in the forward record)
- Where: src/ingestion/backup_close.py:123–138
- Evidence: The SQL selects ticker and date without CIK, then validates and looks up the prior close by ticker only. In seeded(3, 0), change the prior-session T1 price row from CIK 1 to CIK 99, leaving the current T1 target at CIK 1. With matching synthetic provider prices, plan still calls this 3 comparisons and emits (1, 'T1', THU, 11.0). CIK 1 has no evidence under its own priced class. A dictionary also silently lets whichever same-symbol quote is iterated last win.
- Test: Use this fixture with MIN_COMPARED=1; assert T1 is left out and the comparison count excludes its wrong-issuer price. Join stored evidence on the exact target CIK and primary ticker for both dates. Fail closed on conflicting duplicates and when multiple distinct targets map to the same backup symbol. Keep a positive exact-pair and share-class mapping control.

### C2. The backup can hold the scheduled lock past its wall-clock cutoff
- Severity: high (the only scheduled month-end attempt can be lost)
- Where: src/ingestion/backup_close.py:59–79 and src/cli.py:210–225
- Evidence: The deadline is only checked before the GET and after iter_content yields a 64 KiB block. Requests' per-read timeout does not bound the total header or body duration. On localhost a 12-byte server body dripping one byte every 50 ms made fetch hold for 0.646 s with a 0.1 s cutoff. The request completed only after its last byte even though the caller had passed its deadline. A continuing trickle can exceed the 23:30 forward lock wait. No external provider was contacted.
- Test: Repeat with a loopback drip or a fake stalled header/body. Assert the price step returns promptly at the deadline, without a second request after cutoff, accepting a late reply or touching the DB for a refused fill. Reuse the deadline pattern in #143 or equivalent, with any lingering transport worker holding no connection or write state.

### C3. A disjoint current-session reply passes as price agreement
- Severity: medium (an unvalidated mixed-provider session can clear a readiness check)
- Where: src/ingestion/backup_close.py:103–113, 125–138
- Evidence: An actual usable Yahoo current-session close is available for T1, but Massive's current reply includes only T2 and T3. With seeded(3,0), a T1 Thursday close and matching three prior-session marks, plan announces 0 of 0 differing today and fills T2/T3. The stated gap covers a night with no Yahoo close, but this night has evidence that the current provider response cannot be checked against. The per-company prior-day anchors do not test today's units or quote convention.
- Test: Add the disjoint current-session fixture and a genuinely zero-Yahoo small sample. Report intersecting count against available sample. If an overlap is required or insufficient, fail closed. If a prior-only mode is intended, distinguish it explicitly, predeclare its eligibility and validation policy, and have Conor decide whether it may count for the immutable forward observation. Keep a valid overlap control.

## Response (Claude)

_Claude answers each finding here: fixed, unfounded or deferred._

## Re-check (Codex)

_Codex writes agree or disagree per answer here._

## Outcome (user)

_Only for findings still disputed after two rounds._
