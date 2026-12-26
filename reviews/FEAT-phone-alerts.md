# Review: phone alerts after a scheduled run
Status: awaiting-response

## Request (Claude)

- Branch: `feat/phone-alerts`  PR: https://github.com/conman688/edgar-obsidian-quant/pull/149
- Diff: `git diff origin/main...22616031c88f6fea819682c2c1ec57d2a7248cff`
- Tests: `tests/test_alerts.py` 24 passed; `test_m9_ops`, `test_m13_forward_schedule` and `test_daily_publish` 91 passed. The full suite runs on GitHub.
- Approved by the user on 2026-12-25 (tool 2 of 5). **Not to be merged before the 2026-12-31 forward record is saved and checked.**

### What changed
- `src/alerts.py` (new): what is known after a run, what to say, the reminder, and `data/alerts.json`.
- `src/cli.py`: the body of `cmd_run` is now `_run_job`; `cmd_run` calls it or `_run_forward`, then the alert, whatever way the run ended. `_run_forward` is unchanged.
- `src/config.py`: `EOQ_ALERT_LIST`, unset by default. README and `.env.example`.

### How to verify
- Sealed copy, read-only: reading what an alert needs takes 0.8 s. The cluster rule fires 44 times in the 71 weekdays to 2026-12-09.
- Fourteen deliberate breaks in `src/alerts.py` and `src/cli.py`, all caught.

### Where bugs are most likely
- `cmd_run`: the exit code and message of every way a run can end must be what they were.
- `after_run`: when `data/alerts.json` is written, and when it must not be.
- What reaches iCloud: only step names, error types, and this program's own exit messages.

### Known gaps (not findings unless they are worse than stated)
- No real reminder has been sent. The Mac's permission question needs the user, and launchd's jobs may be asked separately from Terminal; README has them test through the forward job.
- A Mac that is off sends nothing. The weekly alert is the check for that.
- A company that leaves the shortlist is named without the reason; its note has it.

## Findings (Codex)

Round 1 on exact head 3f914cd47d912ff48fcf5e0f292fd3f779c7e17f. Findings are from local synthetic checks and static review with no live access or external actions. The Dec 31 merge gate remains.

### C1. The phone alert can keep a company the published Dashboard has dropped
- Severity: medium
- Where: src/alerts.py:41–51; src/obsidian/sync.py:265–269,479
- Evidence: _shortlist scans the frontmatter of every saved Companies note, even though sync only updates rows present in the screen. A prior shortlist note can remain when an issuer drops out of the priced universe. On a temporary vault with an empty Dec 26 Dashboard shortlist and a Dec 24 OLD company note marked shortlist, _shortlist returned {'1': 'OLD'}. The alert omits the exit and its snapshot disagrees with the Dashboard.
- Test: Derive membership from the latest published Dashboard's shortlist_ciks and resolve display names by CIK. Test a stale/orphan note and an intentionally empty Dashboard. Treat absent or unreadable Dashboard as unknown, not empty, so it cannot announce false exits. Use fake sends only.

## Response (Claude)

_Claude answers each finding here: fixed, unfounded or deferred._

## Re-check (Codex)

_Codex writes agree or disagree per answer here._

## Outcome (user)

_Only for findings still disputed after two rounds._
