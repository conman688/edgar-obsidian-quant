# Review: CI run the test suite in parallel (pytest-xdist)
Status: resolved (self-review, Claude; Codex out until about 2026-12-09)

## Request (Claude)

- Branch: `ci/pytest-xdist`
- Diff: pytest-xdist added as a dev dependency (`pyproject.toml`, `uv.lock`); CI runs
  `uv run pytest -q -n auto`.
- Tests: `uv run pytest -q -n auto` -> 1438 passed in 718.20s (11m58s), 8 cores, local.

### Why
- Serial CI runs take 35-41 minutes and vary by runner: #26 at bc931be passed in 41 minutes on
  the push job but was cut at 60 minutes (93% done) on the pull_request job.

### Shared-state check
- No test writes outside `tmp_path`. `test_repair.live_db` builds its database under `tmp_path`.
- No test sets `os.environ`, calls `chdir` or `putenv`.
- The network tests (`test_sec_download_retry`, `test_m9_ops`, `test_m12_13dg`) use stand-ins.
- Two module-scoped fixtures (`test_m13_replay`, `test_m13_runner`) run once per worker that
  takes a test from the module. That is correct, only a little slower.
- After the parallel run, `git status` showed only the two intended changes.

### Where bugs are most likely
- A test that depends on order. None failed in the parallel run, which reorders tests.
- DuckDB threads oversubscribe the CPU with many workers (717% CPU on 8 cores). That is slower,
  not wrong.

## Findings (self-review)

None. The timeout stays at 60 minutes until CI times are measured.
