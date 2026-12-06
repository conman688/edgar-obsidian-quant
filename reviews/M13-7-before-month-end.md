# Review: ROADMAP item 10, before 2026-12-31: forward lock wait, SEC 5xx retry, Form 4 index and body
Status: resolved

Self-review by Claude, not independent: Codex is out of usage until about 2026-12-09 and the user
asked Claude to do the reviews (2026-12-05). Codex may recheck it later.

## Request (Claude)

- Branch: `fix/before-month-end`  PR: https://github.com/conman688/edgar-obsidian-quant/pull/99
- Diff: `git diff 32359f4..HEAD`
- Tests: red first at 0ca00fe: 14 failed, 4 passed (edgar-obsidian-quant-checks/before-month-end/red.txt).
  Full suite: the two required CI jobs.

### What changed
1. `ops.run_lock(path, wait=0)`: a held lock is tried again every second for up to `wait` seconds,
   then RunLocked ("... after waiting N s"). `run forward` passes `cli.FORWARD_LOCK_WAIT` (60 min):
   at 22:30 a daily still running made it give up at once, and a month-end not recorded on the day
   is lost. Every other command keeps wait 0.
2. `SecClient._send`: 500, 502 and 504 are retried with the same back-off as a dropped connection
   and counted in `dropped`. On the last attempt they raise HTTPError (one failed request), never
   `Throttled`, which stops a whole facts phase. 400/404 are not retried. Health text now says
   "connections or answered 500/502/504".
3. `form4_sources.parse_form_index` is `form_index.parse_form_index(text, {"4", "4/A"})`: lines split
   on \n only (a latin-1-read UTF-8 name can hold \x85), and the form type is the 17-wide column.
4. `form4_sources.fetch_filings`: a body that is not the filing's submission
   (`form_index.is_submission`, renamed from `_is_submission`) fails and is retried next run,
   instead of a permanent "no ownership XML" skip.

### How to verify
- `uv run pytest tests/test_m9_ops.py tests/test_m13_forward_schedule.py tests/test_form4_sources.py
  tests/test_daily_publish.py`.
- Real bodies (before-month-end/real-form4-bodies.out): 5 Form 4 submissions from SEC (3 filed
  2026-12-04, 2 filed 2026-10-01) all pass `is_submission` and hold ownership XML.
- Live, read-only (before-month-end/live-form4-skips.out): form4_filings source 'xml' is 18,028
  done, 0 skipped, 0 failed. No earlier skip needs re-queueing.

### Where bugs are most likely
- The lock wait: the forward holds its lock file open while waiting; it takes the lock only when
  free, so a run that starts meanwhile is not blocked by it. 22:30 + 60 min leaves 30 min of the
  day for the copy and record (test pins 30-75 min).
- 5xx on the last attempt: counted in `dropped` and raised; callers treated that HTTPError before.
- Form 4 parse: the old parser matched `line.startswith("4 ")`; the shared one reads the 17-wide
  form column. `test_daily_publish`'s fake index had "ACME Corp" inside that column; real form.idx
  never does, so the fixture was fixed, not the parser.

### Known gaps (not findings unless they are worse than stated)
- A manual load holding the lock past 23:30 on a month-end still loses that record: do not start
  long loads on a month-end evening.
- The 320 13dg filings that failed on 502/504 are retried by the next `ingest 13dg` (a live load;
  not run by this PR).

## Findings (Claude, self-review round 1)

- Checked, no finding: every fake SEC body that reaches `form4_sources.fetch_filings` in the tests
  (test_form4_sources, test_daily_publish) now is a whole submission; no other test feeds it.
- Checked, no finding: `get_exact` and `download` go through `_send`, so they get the 5xx retry too;
  `download` keeps its own whole-file attempts on top.
- Checked, no finding: `Throttled` is still raised only after 403/429/503 on every attempt
  (facts_daily's stop rule unchanged).

- S1 (found by CI on bece5bb, 5 failed of 1,271): my new Form 4 test read a column `error` (it is
  `message`), and `test_m9_ops`'s crash-resume child served a body with no accession header, which
  the new check rightly fails. I had read only test_daily_publish's failures from the local run.
  Both tests fixed; the four touched files pass locally (129).

## Response (Claude)

S1 fixed. No open finding.

## Re-check (Codex)

_Not yet: Codex is out._

## Outcome (user)

_None._
