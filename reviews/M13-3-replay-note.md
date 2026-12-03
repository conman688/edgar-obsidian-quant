# Review: M13-3 replay note, Amendment 1 and driver
Status: awaiting-review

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

_Codex writes C1, C2, ... here._

## Response (Claude)

_Claude answers each finding here: fixed, unfounded or deferred._

## Re-check (Codex)

_Codex writes agree or disagree per answer here._

## Outcome (user)

_Only for findings still disputed after two rounds._
