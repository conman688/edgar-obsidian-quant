# Review: a forward run that crosses midnight (adversarial review F1)
Status: resolved

## Request (Claude)

- Branch: `claude/compassionate-cerf-et5jss`  PR: https://github.com/conman688/edgar-obsidian-quant/pull/154
- Diff: `git diff ff8f39b04bc451da1927902c8e62938bfed7ce37..8c6f3fe`
- Tests: `uv run pytest tests/test_m13_forward_schedule.py tests/test_m13_forward_benchmark.py tests/test_m13_forward_macro.py
  tests/test_price_coverage.py tests/test_m13_runner.py` -> 102 tests: 101 passed as root, and the other
  (`..._from_a_read_only_copy_...`, whose `os.access` check root always passes) passed with root's file override
  dropped. The whole suite is the PR's pytest checks.
- Origin: Codex found this in the December 31 preflight (2026-12-27) and wrote a candidate patch. This is that patch
  with the same behaviour in `src/`, and with tests that also cover the moment after each file is staged.

### What changed
- `src/cli.py` `cmd_m13_forward`: the month-end date was checked only when the run started. It is now read again for
  each of the two files. Both the schedule and the manual command go through here.
- `src/m13.py` `_publish_once`: an optional `before_publish`, called after the staged file is synced and right before
  the link that makes it appear. `write_benchmark` and `write_forward` pass it on.
- A benchmark published on the day stays if the day then ends; its record is refused. Nothing else in the registered
  method changes: picks, order, benchmark membership and both files' contents are the same.

### How to verify
- `uv run pytest tests/test_m13_forward_schedule.py -k crosses_midnight` -> 4 passed. The same tests against the deployed
  `698dbab`: 4 failed, each because no refusal was raised.
- Without the check in `write_benchmark`, 2 of the 4 fail; without it in `write_forward`, the other 2.
- Codex's recheck of its own patch (GPT-6.2 Sol, 2026-12-27, logs in its `sol-forward-recheck` folder): on `698dbab` both of
  its rollover tests failed and its 122 focused tests passed; with the patch, 124 passed. Its separate probe also covered
  same-day recovery, a second start, and recovery from a different copy (refused).

### Where bugs are most likely
- Same-day recovery: a run stopped between the two files must still finish from the same copy
  (`test_a_benchmark_left_by_a_failed_run_is_finished_the_same_day`).

### Known gaps (not findings unless they are worse than stated)
- Midnight can still fall between the last date check and the link that follows it. No check can close that gap entirely.
- `run forward` tries once, at 22:30. If the night is thin it refuses at about 23:00 to 23:30 and nothing tries again. A
  second try is by hand.
- The recorded commit is `git rev-parse HEAD`; it does not show uncommitted changes in the checkout (preflight F3).

## Findings (Codex)

None: Codex did not review this PR. It found the defect and wrote the candidate patch.

## Response (Claude)

## Re-check (Codex)

## Outcome (user)

Settled by the user on 2026-12-27: merge without a Codex review once the PR's tests pass.
