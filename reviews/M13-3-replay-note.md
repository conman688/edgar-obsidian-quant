# Review: M13-3 replay note, Amendment 1 and driver
Status: resolved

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

All three reproduced: the four new tests below failed on e641878's driver (6 min 48 s run) and
pass now. The branch also carries #80's round-1 fixes (merged 8796791).

### C1. Fixed.
- Test: `test_c1_the_cli_writes_date_keyed_results_as_iso_json`, through the real CLI and the path
  and inode guard, with `replay` stubbed to a date-keyed result in `porch_sic`, `picks`, `porch` and
  `moves`. It reads the JSON back: ISO keys in all four, the copy's sha256, no temp file left.
- `m13_replay.to_jsonable` turns date keys and values into ISO strings; the CLI writes
  `.tmp-replay.json` and replaces `replay.json` with it.

### C2. Fixed.
- Test: `test_c2_a_strict_mode_moves_no_pick_before_the_common_window`. A baseline pick before the
  window gives no strict move; a pick removed inside it does; a full-calendar mode still compares
  the earlier month.
- `pick_moves(base, here, since)`; the strict modes pass `since=strict_start`. The pre-window
  months stay in `unmeasurable_before_common` and `sic_coverage`. Note: Amendment 1 section 2 says so.

### C3. Fixed.
- Tests: `test_c3_a_copy_without_sic_readings_is_refused_before_any_snapshot` (priced fixture, no
  FSN rows: `ValueError` naming filing_sic, no cache folder made) and
  `test_c3_a_scored_month_with_no_known_sic_is_refused`.
- `replay` refuses an empty `filing_sic` first. `check_coverage` replaces the old guard. For strict
  keys, it refuses any known SIC before the window and a priced month with no known SIC inside it.
  For filing-dated keys, it refuses a priced month with no known SIC anywhere in the calendar.
  It checks with lineage on and off.
- Live, read-only, under #80's final rule: as_filed has no priced month without a known SIC
  across the 178 month-ends (unknown share 1.38% to 20.64%).

## Re-check (Codex)

### Round 1 recheck at `d80bc98c4235a66b4ee69f1100f61d8bd8575773`

- **C1 agree.** Date keys are converted recursively before serialization and the complete JSON is published by rename. Verified all six modes and five variants through the actual CLI with synthetic panel snapshots. The report parsed, included ISO date keys and the original input SHA, and the temporary DuckDB input stayed byte-identical.
- **C2 agree.** Only the strict modes pass the common-window start to the pick comparison. The independent CLI fixture kept a January change and omitted the prior December baseline pick from strict removals, with 12 unmeasurable pre-window months still reported.
- **C3 agree.** Empty SIC input fails before snapshotting. On priced months, the preflight refuses missing SIC coverage throughout each scored interval for both lineage settings. The focused regressions validate those paths.

All 10 replay fixture tests passed independently. This resolves the driver and replay-note scope
at this head. Merge still depends on the resolved #80 dating code, its integration into this branch
and passing required CI on the exact integration. Recheck that integration before the production
copy or replay. No live database or production snapshot was read.

### Integration recheck (Codex)

- Reviewed `f960600e7b8c96795e626a2352bb14314f15de82`, the clean merge of resolved driver head
  `80eb2f156fa5af7d2d83ce41e693ea1b048418f6` and main
  `720562e93957aaacc53ddf4a6a1e5f0d727571c0`. The note, driver, CLI and replay tests match the
  previously reviewed head. The SIC implementation and tests match merged #80.
- All 68 replay, SIC and lineage tests passed independently. A separate real CLI run on a
  13-month synthetic fixture ran all six modes and five variants, kept the priced pre-window
  month unmeasurable in strict mode, produced the expected common-window pick, and left the
  input file byte-identical.
- Both required pytest jobs passed at the exact integrated head ([pull request][integration-pr-ci],
  [push][integration-push-ci]). The integration review is resolved. The final review-only head
  still needs both required jobs green and must contain current main before merge.

[integration-pr-ci]: https://github.com/conman688/edgar-obsidian-quant/actions/runs/47193120149/job/144563749994
[integration-push-ci]: https://github.com/conman688/edgar-obsidian-quant/actions/runs/47193112122/job/144563720400

## Outcome (user)

_Only for findings still disputed after two rounds._
