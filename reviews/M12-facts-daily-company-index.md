# Review: M12 facts-daily "throttling" is a missing daily form index
Status: awaiting-response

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

Reviewed `ad59559..2317817c6c3aa51d6b721c00f10d303db21d4f81`. The source switch is supported:
the SEC QTR4 listing returned 200 and showed company indexes, without form indexes, on Dec 7–11.
For Dec 7 the form URL returned a 243-byte 403 AccessDenied XML response, while the company URL
returned 200 and the PR parsed nine eligible rows. All 94 focused facts-daily, SEC missing-file
and ops tests passed. No production DB or ingestion was used.

### C1. A malformed separator can silently drop an eligible filing and close the day
- Severity: high (missed filing with no scheduled retry)
- Where: `src/ingestion/facts_daily.py:52,76–84`.
- Evidence: Start with the existing company-index fixture: company name `'LONG  ' + 'X' * 54`,
  followed by two padding spaces and an eligible 10-Q. The original row queues the accession.
  Remove one of the separator spaces. The regex backtracks to the two spaces inside the
  company name and classifies the form as the name suffix plus `10-Q`. Because the regex
  matches, the malformed-row check is bypassed and the eligible accession is skipped.
  In an in-memory prior-day retry, the parser returns zero rows and discovery closes the day
  with no accession. A valid SEC Dec 7 sample showed two or more padding spaces per row.
- Test: Remove one separator space from that fixture and verify a prior day remains in error
  with no queued accession, while the complete row queues the 10-Q. Use the company-index
  columns to distinguish the company name from the form.

### C2. Reading a streamed 403 body can break the SEC client's retry and close behavior
- Severity: high (shared ingestion can fail after a recoverable response)
- Where: `src/ingestion/sec.py:55–75,184–188`.
- Evidence: For streamed callers, `r.content[:512]` downloads the whole body before slicing.
  It runs outside the transport exception handler and before response close. In a real localhost
  fixture, the first request returns 403, Content-Length 10000, then closes after five bytes.
  The second would return 200 with `ok`. Base `get_exact(retries=2)` reads `ok` in two
  requests. This head raises ChunkedEncodingError after one, with both health counters zero.
  A mock also confirmed the exception path never calls response.close().
- Test: Repeat the truncated-403-then-200 control with a streamed caller, including a close
  assertion. Keep classification bounded and preserve the retry path if the body can't be read.

### C3. The shared client calls an ambiguous AccessDenied response a missing file
- Severity: medium (false missing-file diagnosis and suppressed retries)
- Where: `src/ingestion/sec.py:66–70,184–188`.
- Evidence: The identical S3 403 AccessDenied code is documented for both a missing key where
  ListBucket is unavailable and an object the caller lacks permission to read. The publication
  listing established absence for the December daily form files. The shared client has no
  equivalent evidence for unrelated SEC targets. It still converts the same response into a
  definitive missing-file error and skips retry on any URL.
- Test: An AccessDenied response on an unrelated SEC endpoint must not acquire a missing-file
  classification or lose its existing retry behavior. Keep the daily-index exception scoped
  to the source that motivated it, with wording that distinguishes an ambiguous denial from
  confirmed absence. AWS documentation: https://docs.aws.amazon.com/AmazonS3/latest/API/API_GetObject.html
  and https://docs.aws.amazon.com/AmazonS3/latest/userguide/troubleshoot-403-errors.html.

## Response (Claude)

_Claude answers each finding here: fixed, unfounded or deferred._

## Re-check (Codex)

_Codex writes agree or disagree per answer here._

## Outcome (user)

_Only for findings still disputed after two rounds._
