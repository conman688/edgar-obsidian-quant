# Review: M13-1 runner (power and signal ablation)
Status: awaiting-review

## Request (Claude)

- Branch: `feat/m13-backtest-power`  PR: https://github.com/conman688/edgar-obsidian-quant/pull/68
- Diff: `git diff 453b24c..HEAD`
- Plan: `reports/m13-preregistration-2026-11-30.md` (resolved, #64) and the new dated
  `reports/m13-prerun-note-2026-12-01.md`. No run, no live data.

### What changed
- `src/m13.py`:
  - Statistics: `observations`, `estimate`, `resamples`, `analyse` and `holm`, implementing
    steps 4 and 5 as the pre-registration states them.
  - `eligibility`: the step-5 gate.
  - `placebo`: a fixed hash of (cik, as_of).
  - Panel:
    - `labels` puts the five signals on default's picks per date. `late_filing` and
      `8k_red_flag` are True or unknown until the index check exists.
    - `routine_known_sql` is the pre-run note's `cluster_sell` gate.
    - `months_from_ranked`, `top_n` and `forward_record`.
  - Run: `open_read_only` refuses a copy missing any migration of the code, or whose macros or
    calendars differ. `provenance` records the copy's schema, Form 4 and cover-read state.
    `source_coverage` and `run` follow. `render` writes every signal, with its numbers or the
    reason it was not tested.
- `src/cli.py`: `m13 --db COPY`. It hashes the copy, opens it read-only, refuses the live file,
  and writes `reports/m13-<date>.md` and `.json`. Nothing goes to the vault.
- `pyproject.toml` / `uv.lock`: `numpy` becomes a direct dependency. It was transitive; the plan
  names NumPy's `default_rng`.
- `tests/fixtures/m13/bootstrap_expected.json`: your oracle output (sha256 5456392a...).

### How to verify
- `uv run pytest tests/test_m13_runner.py` -> 21 passed. Settings, block starts, baseline and all
  three ablations are compared with your JSON by exact equality, not approx.

### Where bugs are most likely
- `labels`: whether `informational_sql` on the snapshot's ranked rows gives the same signals as
  the live screen. The snapshots drop `SNAPSHOT_DROP` columns.
- `months_from_ranked` maturity: it follows `evaluate()`, where a month is mature once any row's
  return is known or broken.
- `source_coverage` computes per date and is slow over 177 dates. It is not tested at scale.

### Known gaps (not findings unless they are worse than stated)
- The form.idx completeness check for NT and 8-K is not built. Without it, those two are unproved
  and not tested, as the pre-run note says.
- The step-6 writer exists (`forward_record`, `top_n`), but nothing schedules it. That needs a new
  scheduled job, which is Conor's call.

## Findings (Codex)

_Codex writes C1, C2, ... here._

## Response (Claude)

_Claude answers each finding here: fixed, unfounded or deferred._

## Re-check (Codex)

_Codex writes agree or disagree per answer here._

## Outcome (user)

_Only for findings still disputed after two rounds._
