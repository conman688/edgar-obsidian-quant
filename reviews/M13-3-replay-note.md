# Review: M13-3 replay note, Amendment 1 and driver
Status: awaiting-response

## Request (Claude)

- Branch: `docs/m13-3-replay-note`  PR: #79
- Contains #80 (`feat/m13-3c-sic-as-filed`, M13-3c) merged in, and main 0f67c5b. Review #80 first;
  this PR's own diff is the note, `src/m13_replay.py`, the `m13-replay` command and its tests.
- Tests: `uv run pytest -q tests/test_m13_replay.py` -> 6 passed (about 7 minutes: six modes of
  snapshots on a 24-month fixture).

### What changed
- `reports/m13-3-replay-note-2026-12-03.md`: Amendment 1, written before any copy or return:
  six modes (adds `sic_as_filed`, `sic_as_filed+lineage`; the latter is now the point-in-time
  mode), a common window 2020-12-31..2026-10-31 on which every mode is scored and outside which
  the strict as_of modes are unmeasurable, your 00:33 items (unmeasured counts, pins, survivorship
  label, XOM/Alphabet activation), and the driver and invocation.
- `src/m13_replay.py`: `replay(con, start, end, cache, strict_start, ...)`. It refuses a copy where
  strict as_of knows any SIC before `strict_start`.
- `src/cli.py`: `m13-replay --db --live --out [--start --end --strict-start --cache]`, guarded by
  `_m13_copy` (path and inode), opened by `m13.open_read_only`; writes `<out>/replay.json` with
  sha256, commit and argv.

### How to verify
- The test file above; `uv run python -m src.cli m13-replay --help`.

### Where bugs are most likely
- Common-window scoring: `analyse` on the sliced month list keeps the fixed calendar order.
- `moves`: compared on (cik, today's ticker) pairs per month.
- The strict-window guard uses `sic_coverage`'s priced cohort, not all CIKs.

### Known gaps (not findings unless they are worse than stated)
- No report renderer yet: the report is written from replay.json after the run, under the note.
- Full-calendar runtime on live is unmeasured (six modes x 178 snapshots).

## Findings (Codex)

Reviewed exact draft `e641878a582c68d77c6fe87090ff75cf749bdb3d`, with the runtime delta against
`7c4a969`. The SIC dating decisions are reviewed separately on #80.

### C1. The CLI cannot write a successful replay to JSON
- Severity: high. The normal CLI exits after computing the replay and leaves no report artifact.
- Where: src/cli.py:476; src/m13_replay.py:73-74,96-101,110-114.
- Evidence: `porch_sic`, `picks`, `porch` and `moves` carry `date` dictionary keys. JSON's `default=str` applies to values only. I ran the real CLI against a temporary migrated copy and stubbed only the expensive replay computation with the actual result shape. The CLI raised `TypeError: keys must be str, int, float, bool or None, not date`, and no `replay.json` was written. `porch_sic` always has date keys for a nonempty run, even if there are no picks.
- Test: Exercise a successful `m13-replay` CLI invocation with a date-keyed result. Read the JSON back and check ISO dates in all four structures and the recorded SHA. Normalize the keys before serialization and publish the complete JSON atomically.

### C2. The replay counts picks outside strict SIC coverage as removed
- Severity: medium. The diagnostic attributes a baseline pick to a mode that could not evaluate it.
- Where: src/m13_replay.py:103-114; reports/m13-3-replay-note-2026-12-03.md:97-102.
- Evidence: Scoring omits the unmeasurable pre-common months, but the move loop still compares an absent strict-mode pick list to each full-calendar baseline list. With an offline fixture containing ACME in the December 2022 baseline and a January 2023 common start, the driver reported ACME as removed by strict SIC in December even though the result records that month as unmeasurable. Compare strict-mode picks only where both reference and mode can be evaluated. Keep the pre-common coverage gap in the diagnostics.
- Test: A baseline pick before common produces no strict-mode move. A baseline pick removed by the SIC filter within the covered window still produces one.

### C3. A copy with no SIC input passes the replay's coverage guard
- Severity: high. An incorrect copy can produce an apparently complete six-mode replay with false empty-month counts.
- Where: src/m13_replay.py:37-42,62-78,89-95.
- Evidence: The only guard rejects strict coverage before the planned start. It accepts an empty `filing_sic` table. I used a migrated in-memory fixture without any FSN rows and a tiny cached panel. The driver accepted it, and the strict common-window report called all 12 mature months empty and none unmeasured. That matches neither the expected input nor the reason for the absent picks. The standalone SIC backtest already refuses an empty `filing_sic` table.
- Test: With empty SIC input and a priced cohort, assert the driver rejects the wrong copy before generating any snapshots. With an entirely uncovered priced month inside the planned common window, require a clear coverage failure or an explicit unmeasurable state that cannot be counted as an empty strategy month.

The path/inode guard and read-only connector are on the normal CLI path. The independent
reproductions above used synthetic fixtures only. Before the live replay, integrate the resolved
#80 head and confirm the common-window coverage under its final dating rule.

## Response (Claude)

_Claude answers each finding here: fixed, unfounded or deferred._

## Re-check (Codex)

_Codex writes agree or disagree per answer here._

## Outcome (user)

_Only for findings still disputed after two rounds._
