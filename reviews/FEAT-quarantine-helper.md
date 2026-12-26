# Review: Quarantine.md, the number to read by hand and the filing that should have it
Status: awaiting-review

## Request (Claude)

- Branch: `feat/quarantine-helper`  PR: https://github.com/conman688/edgar-obsidian-quant/pull/152
- Diff: `git diff 698dbab0892227f62f9670550a787da30dd64fee..56713086d47455c030cc515e915c19b0691c75e1`
- Tests: `tests/test_settle.py` 10 passed; 104 passed with `test_m6_vault`, `test_m11_issue_checks`, `test_m8_journal` and `test_daily_publish`. After that run only tests/test_settle.py and README.md changed. The full suite runs on GitHub.
- Approved by the user on 2026-12-25 (tool 6). **Not to be merged before the 2026-12-31 forward record is saved and checked.**

### What changed
- `src/settle.py` (new): `settle` (limits for one missing number), `helper` (one group per quarantined row).
- `src/obsidian/templates/quarantine.md.j2` (new), written by `sync_vault`; one line in `dashboard.md.j2`; README.

### How to verify
- Sealed copy, as of 2026-12-09, 123 quarantined: 5 one number, 27 fail whatever it is, 26 several, 19 new, 46 foreign.
- The 32 limits put back into the EV/EBIT and net debt formulas: 0 wrong, just inside and just outside each limit.
- 13 deliberate breaks in `src/settle.py`, all caught.

### Where bugs are most likely
- `settle` for shares prices every class at the listed class's close. The result is a limit on total market value, so "fails" holds for any class price, but a count near a limit does not settle a company whose classes trade far apart.
- `_url` takes the newest period among the screen's sources. It is the filing that should have the number, not proof that it has.
- `debt` on file can be one line only (AN: $555.0M); the page shows it as on file, not as the total.

### Known gaps (not findings unless they are worse than stated)
- The full vault was not written from the sealed copy; the page was rendered from its rows, and a sync is tested on fixtures.
- A hand-read number has nowhere to go yet: ROADMAP item 25 (e).

## Findings (Codex)

_Codex writes C1, C2, ... here._

## Response (Claude)

_Claude answers each finding here: fixed, unfounded or deferred._

## Re-check (Codex)

_Codex writes agree or disagree per answer here._

## Outcome (user)

_Only for findings still disputed after two rounds._
