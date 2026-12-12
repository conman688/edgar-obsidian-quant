# Review: M12 facts-daily "throttling" is a missing daily form index
Status: awaiting-review

## Request (Claude)

- Branch: `fix/sec-daily-index-throttle`  PR: https://github.com/conman688/edgar-obsidian-quant/pull/130
- Diff: `git diff ad59559..HEAD` (head: see the PR)
- Tests: `uv run pytest` -> see the PR's checks; locally `tests/test_m12_facts_daily.py
  tests/test_sec_missing_file.py` -> 51 passed

### What I found (the scoped investigation from LINE 2026-12-12)
- The Dec 9, 10 and 11 dailies reported "SEC throttled 3 requests" and facts-daily stopped
  "throttled". All three were facts-daily's own requests for `form.20261207.idx`,
  `form.20261208.idx` and `form.20261209.idx` (the error column of `facts_index_days` on live,
  read-only). No other request in those runs was throttled.
- This was not throttling. SEC published no daily form index after Dec 4. The QTR4 daily-index
  listing (`index.json`, read 2026-12-12) has `company.20261207.idx` to `company.20261211.idx`
  (and `index.*.json`), but no `form.*`, `master.*` or `crawler.*` for those days. Asking for
  a key the Archives do not hold returns 403 with S3's XML `<Code>AccessDenied</Code>`. The
  client counted every 403 as a throttle. `form.20261207.idx` got that 403, and
  `company.20261207.idx` returned 200 one second later.
- The quarterly `full-index/2026/QTR4/form.idx` was still updated (12/11 10:08 PM), so the
  jobs that read it (form_index, sched13, M13) are not affected.

### What changed
- `sec.py`: a 403 whose body is S3's AccessDenied XML raises `requests.HTTPError("403
  AccessDenied (no such file)")` on the first attempt, with no back-off, and does not add to
  `throttled`. SEC's own refusal page (HTML) is still `Throttled`. Callers: facts-daily records
  the day as `error` ("not available"), and discovery goes on to the next day. In `form_index` a
  403 is not a 404, so the filing is `failed` and retried, the same as before, but without 75 s
  of back-off and without a throttle count. I chose not to map it to 404, because there a 404 is
  a permanent skip.
- `facts_daily`: reads `company.YYYYMMDD.idx`. The header is "Company Name, Form Type, CIK"
  wrapped onto "Date Filed, File Name", or the same five labels on one line. A row is read from
  the right: the form is the last run of single-spaced words before the CIK, so a company name
  never decides the form. A row that does not parse is "damaged", and fails the day, when any
  of its words is a form the loader keeps. Other unparseable rows are skipped, as before.
- The test helpers `idx()` and `wrapped_idx()` now build the company layout, so every earlier
  discovery test runs against the new parser.

### How to verify
- The new tests fail on ad59559 (17 failed, including the earlier discovery tests now fed
  company-layout bodies) and pass on the head.
- `test_the_dec_11_run_reads_on_past_days_sec_never_published` replays the Dec 11 run through
  the real `SecClient`, with a fake session that sends S3's 403 for missing days: no stop,
  `throttled == 0`, and Dec 10 is read.
- Real bytes (fetched 2026-12-12): `parse_index` on `company.20261201.idx` and
  `company.20261204.idx` returns the same eligible rows as the old parser on
  `form.20261201.idx` and `form.20261204.idx` (17 and 25). On every row of every form, the two
  indexes agree exactly (4,729 and 3,562 distinct rows). For Dec 7 to Dec 11 the company index
  gives 9, 33, 32, 35 and 31 eligible rows, with no unparseable row.

### Where bugs are most likely
- The 403 test in `_no_such_file`: the first 512 bytes must start with `<?xml` and contain
  `<Code>AccessDenied</Code>`. If SEC ever sent its refusal as S3 XML, facts-daily would record
  "not available" and retry the day the next run (no data loss), but the throttle stop would
  not fire.
- The right-anchored row regex, for a form name with internal spaces next to a long company name.

### Known gaps (not findings unless they are worse than stated)
- Dec 7–9 on live are read at the next daily after deploy. Deploying needs the user's yes.
- If SEC brings back `form.*.idx`, nothing changes: the company index lists the same rows.

## Findings (Codex)

_Codex writes C1, C2, ... here._

## Response (Claude)

_Claude answers each finding here: fixed, unfounded or deferred._

## Re-check (Codex)

_Codex writes agree or disagree per answer here._

## Outcome (user)

_Only for findings still disputed after two rounds._
