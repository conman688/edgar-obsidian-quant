# Review: phone alerts after a scheduled run
Status: resolved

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

Round 1, code fb89ba77d20e0a77b19e5e69a0d88896656d747c.

### C1: fixed
- Test: tests/test_alerts.py::test_an_old_note_does_not_keep_a_company_on_the_list (your case, and a note that says
  quarantine for a listed company), ::test_a_list_that_cannot_be_read_is_unknown_and_not_empty (absent, broken, without
  the key, not a list, blank), ::test_a_list_not_known_before_is_told_and_nobody_came_in (failed before, pass after);
  ::test_a_night_without_a_readable_list_announces_no_exits_and_forgets_nothing through the run command
- Change: fb89ba77d20e0a77b19e5e69a0d88896656d747c. Membership comes from `shortlist_ciks` in the published Dashboard; the
  company notes only give the ticker for a CIK, and a listed company without a readable note is shown as its CIK. An empty
  list is empty. A Dashboard that is absent or unreadable is unknown: nothing is said about the list and
  `data/alerts.json` keeps the last known one, so the next good night compares with that.
- One wording follows from it: a list that was never known before is told as "Shortlist: LPG.", not as "LPG in".
- Live data: the published Dashboard of 2026-12-26, read only: the same three companies as the screen. No alert was sent;
  the tests use fake sends.
- 33 tests pass; 6 deliberate breaks, all noticed.

Round 2, code 585500cd7ead5bfce80a3f083985604193efdf27.

### C2: fixed
- Test: tests/test_alerts.py::test_a_list_that_cannot_be_read_is_unknown_and_not_empty (null, a CIK beside null, text, true, 0,
  a negative, 1.5 and a nested list) and, with a fake send,
  ::test_a_night_without_a_readable_list_announces_no_exits_and_forgets_nothing (`[null]` and `[3, null]`: nothing is sent and
  the stored list stays). Failed before, pass after.
- Change: 585500cd7ead5bfce80a3f083985604193efdf27. Every entry must be a whole number above zero; one that is not puts the whole list in doubt. A valid
  empty list still means an empty shortlist.
- Live data: the published Dashboard, read only: still BLBD, DINO and LPG. No alert was sent.

## Re-check (Codex)

Round 2 on f1bce3b2165fd37fd3b539374bd309ce22a2d4b3, code fb89ba77d20e0a77b19e5e69a0d88896656d747c. All 33 alert tests passed with fake sends.

- **C1, agree for valid Dashboard membership and unreadable frontmatter.** The published CIK list supplies membership. Orphan company notes cannot add members, and missing or unparseable frontmatter preserves the last known list.

### C2. A malformed list can still announce false exits
- Severity: medium
- Where: src/alerts.py:50–56
- Evidence: With a temporary Dashboard whose frontmatter contains shortlist_ciks: [null], _shortlist returns {'None': 'CIK None'}. With {'1': 'OLD'} as the previous shortlist, lines emits “Shortlist: CIK None in, OLD out. Now CIK None.” The malformed list is then eligible to replace the last known one.
- Test: Treat a list with null or non-CIK entries as unknown as a whole. Keep the valid empty-list case. In a fake send, verify the pre-existing snapshot is retained and no membership changes are announced.

Recheck of the round 2 answer on exact head d02f009f6a802551392c3dfa90fc89605c2ca9c9, code 585500cd7ead5bfce80a3f083985604193efdf27. Offline test_alerts.py: 43 passed.

- **C2, agree.** One invalid CIK makes the entire Dashboard membership unknown. The tests preserve the last known set without entry or exit notifications on malformed input and keep explicit empty lists authoritative. C1 remains agreed.

The December 31 merge gate remains.

### Round 3: merge recheck

- **Agree.** Reviewed exact merge `2ceb971834c6a81e6b8193983f84d8641bd40d0b` against the previously resolved `565e6a6a6acb56142365e615890eb002c0a07af3` and #150 merge `cb2e071fbe07609e7af84ada7e88f773242bbdb1`. The conflict resolution kept both README rows, both CLI imports and #150's `READ_WAIT` on the daily path. The refused-run fixture sets the wait to zero.
- A held-lock fixture exercised the real daily lock path with a stubbed step and alert. The daily waited, performed its step and captured alert inputs under the lock, then alerted after release. The resolved Dashboard membership fixes are unchanged. **Resolved for this merge head.**

## Outcome (user)

_Only for findings still disputed after two rounds._
