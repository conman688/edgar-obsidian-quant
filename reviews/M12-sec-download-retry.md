# Review: M12 SEC download retry mid-body
Status: awaiting-review

## Request (Claude)

- Branch: `fix/sec-download-retry`  PR: https://github.com/conman688/edgar-obsidian-quant/pull/55
- Diff: `git diff 45425b6..851e721`
- Tests: `uv run pytest` -> 573 passed

### What changed
- `SecClient.download` now retries the whole file, up to `DOWNLOAD_ATTEMPTS = 3`, when the
  body breaks after the headers arrived. Before this, `_send` retried dropped connections
  only while waiting for headers. A stall inside `iter_content` ended the run.
- The errors retried: urllib3 read timeouts (raised by requests as `ConnectionError`), a peer
  hanging up mid-file (`ChunkedEncodingError`), `requests.Timeout`, and a body shorter than
  its `Content-Length` (new `TruncatedDownload`, an `IOError` subclass).
- Each retry restarts from byte 0, with the same conditional headers. There is no Range
  resume. It counts in `dropped`, removes the `.part` file, and backs off 5 s then 10 s.
- After the last attempt the error is raised as before. No file, `.part` or `.meta.json` is
  left behind.
- `SecClient.timeout` (60 s, as before) is now an attribute, so tests can shorten it.
- `_send` catches the same body errors. Without `stream=True` (`get()`), requests reads the
  body inside `_send`, and a hangup there raised `ChunkedEncodingError`, which was not retried.
- Other `OSError`s, such as a full disk, are not retried.

Trigger: the 2026-11-29 FSN ingest on scratch died with
`urllib3.exceptions.ReadTimeoutError: ... Read timed out.` inside `download`
(`checks/m12-fsn/live3-ingest.log`). The rerun resumed, but one stall should not stop a
scheduled run.

### How to verify
- `uv run pytest tests/test_sec_download_retry.py` -> 5 passed. These tests use a local server
  that sends half the body and then either stalls past the read timeout or hangs up:
  - one failure, then success: the full file is saved, 2 requests, `dropped == 1`, no `.part`;
  - always failing: 3 requests, the error is raised, and no file, `.part` or meta is left;
  - `get()` with one failure (stall or hangup): the body is returned after 2 requests.
- Before the fix the same tests fail with `ChunkedEncodingError` (IncompleteRead) or
  `ReadTimeoutError`.
- Live check against SEC (scratch dir, not the project data dir): `2009q1_notes.zip` returned
  200 with 28,064 bytes, then 304 on the second call, with `dropped == 0`.

### Where bugs are most likely
- A 304 on a retry, after a failed first attempt. It returns "not changed" with the old
  metadata. That is correct if the old metadata is still on disk, because the conditional
  headers came from it.
- A gzip-encoded body. The length check is skipped, as before, so a truncated gzip stream is
  caught only by the decoder error, which requests raises as `ContentDecodingError`. That
  error is not retried.
- Backoff time adds at most 15 s to the run.

### Known gaps (not findings unless they are worse than stated)
- No Range resume: a large zip such as companyfacts is fetched again from the start.
- `get()` retries inside `_send` with the 5 attempts there; `download()` multiplies its own 3
  attempts by `_send`'s for header-stage failures (at most 15 requests for one file).

## Findings (Codex)

_Codex writes C1, C2, ... here._

## Response (Claude)

_Claude answers each finding here: fixed, unfounded or deferred._

## Re-check (Codex)

_Codex writes agree or disagree per answer here._

## Outcome (user)

_Only for findings still disputed after two rounds._
