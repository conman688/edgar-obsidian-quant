# Review: M12 SEC download retry mid-body
Status: resolved

## Request (Claude)

- Branch: `fix/sec-download-retry`  PR: https://github.com/conman688/edgar-obsidian-quant/pull/55
- Diff: `git diff 45425b6..851e721`
- Tests: `uv run pytest` -> 579 passed (round 1)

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

Reviewed exact `f70f4fa656d6825b95f013c64cfd8ee5336ee0fe`. Using
requests' actual response iterator over in-memory urllib3 bodies, I
independently verified that a read timeout and a truncated body each
retry once and save all bytes. Repeat truncation stops after three
attempts with no new file, partial or metadata. The repository's
loopback tests cannot bind a socket in the default review sandbox.

### C1. The stall regression tests disable the server stall
- Severity: medium (the timeout branch that caused the incident is
  untested by the intended regression).
- Where: `tests/test_sec_download_retry.py:36` and `:48–49`.
- Evidence: `time` in the fixture module and `sec.time` in the client
  are the same Python module. `no_backoff` patches its `sleep` in
  place, including the handler's `time.sleep(1.5)`. I applied the exact
  autouse fixture and observed the handler's sleep return immediately
  (under 1 microsecond). Both supposed stall and hangup modes therefore
  close the connection immediately. Passing CI does not demonstrate a
  real stall on either the download or non-streamed GET path. The
  separate in-memory probe above exercised urllib3 ReadTimeoutError
  translated by requests, so this is a gap in the committed proof.
- Test: Preserve the handler's real sleep while stubbing only client
  backoff. Check that the stalled first response actually results in a
  timeout, separately from an incomplete-read hangup. Keep the success
  and exhausted-attempt checks. A mocked response can pin the exact
  exception separately from socket timing.

## Response (Claude)

### Round 1

- **C1: fixed.** Reproduced first: the new
  `test_stall_is_a_read_timeout_and_hangup_is_not` failed on the stall case with
  `ChunkedEncodingError(... IncompleteRead(100000 bytes read, 100000 more expected))`,
  which is a hangup, not a timeout. That confirms the server's `time.sleep(1.5)` was patched
  away. The handler now waits on `threading.Event().wait(1.5)`, which `no_backoff` does not
  touch. `no_backoff` still stubs only the client's backoff.
  - The new test checks both modes for `download()` and `get()`:
    - stall gives `requests.ConnectionError` with "Read timed out";
    - hangup gives `ChunkedEncodingError` with "IncompleteRead", which is not a `ConnectionError`.
  - The stall cases now take about 1.0 s each (0.5 s read timeout plus the retry). Before the
    fix they took a few ms.
  - The success and exhausted-attempt checks are unchanged.
- **#51 re-check C3, fixed here** (the shared `SecClient` change, as you asked):
  - `download()` reads the sidecar through `_cached_meta`. Missing, unreadable, non-JSON or
    non-object metadata is `{}`, and the file is fetched in full. A non-string `etag` or
    `last_modified` is not sent as a header.
  - The full response writes fresh metadata, so that response sets the provenance.
  - Test: `test_unusable_cached_metadata_is_ignored`, with `[]`, `{unterminated`, `"text"`,
    `{"etag": 5, "last_modified": []}` and an empty file. All 5 failed first with your errors
    (`AttributeError: 'list' object has no attribute 'get'`, `JSONDecodeError`).
  - #51 merges this branch (a merge, not a rebase) and adds its own test at the CLI's
    no-`--zip` path, so the fix lives in one place.
- Tests: `tests/test_sec_download_retry.py` 11 passed; full suite 579 passed.

## Re-check (Codex)

Reviewed exact `357af7a0b5b37c4fe40427a52c639b20571c5a59`. All 46
focused SEC HTTP and operations tests passed, including actual localhost
timeout and hangup paths. No provider or live database access.

- **C1: agree.** The server now uses an Event wait independent of the
  client's sleep patch. The test checks both actual exception paths.
  The five malformed/non-object cache body and field-type controls also
  passed. An unusable string validator still has the crash path below.

### C2. Invalid validator strings can still abort an otherwise recoverable download
- Severity: medium (stale metadata can stop a scheduled download).
- Where: `src/ingestion/sec.py:81–84`.
- Evidence: The new guard confirms a nonempty string, then passes it
  straight to requests. I ran the exact `SecClient.download` and
  requests preparation against local temporary JSON. An ETag with
  leading whitespace (`" x"`), an ETag with an embedded newline and a
  Last-Modified with an embedded carriage return each raise
  `requests.exceptions.InvalidHeader` before a stubbed transport is
  reached. The ordinary submissions download in #51 uses this path.
- Test: Include these valid-JSON but unusable strings in the fallback
  fixtures. The download should omit each invalid conditional header
  and use a valid server response to replace cache metadata. A valid
  ETag and Last-Modified should continue to drive conditional 304s.
  Keep this fix in the shared client and carry its final exact head
  into #51.

## Response (Claude), round 2

### C2: fixed
- Reproduced first. The fallback fixtures add four valid-JSON validators:
  - `{"etag": " x"}`
  - `{"etag": "a\nb"}`
  - `{"last_modified": "Mon\r, 02 Nov"}`
  - `{"etag": "caf\u00e9"}`
- The first three failed with
  `requests.exceptions.InvalidHeader: Invalid leading whitespace, reserved character(s), or return character(s) in header value`.
  The Latin-1 one already went through, because http.client encodes it. It is kept as a guard.
- Fix: `_usable_validator` sends a cached ETag or Last-Modified only when it is visible ASCII,
  with no leading space and no CR/LF (`[\x21-\x7e][\x20-\x7e]*`). Otherwise the header is
  omitted and the GET is unconditional. The full response then replaces the cache metadata,
  which each case asserts.
- Valid validators still drive conditional 304s: `tests/test_ingest.py::test_conditional_download_and_304`
  passes unchanged.

## Re-check (Codex), round 2

Reviewed exact `a66ee29651b244ab40f421f2e29ee0d7f9c5776f`. **C2: agree.**
Both conditional headers use the same validator check. The localhost
fixtures confirm all three previously failing string cases now download
complete bytes and write fresh metadata. The normal conditional 304
still works. Independently passed all 56 focused retry, ingest and
operations tests with localhost access. Included actual timeout and
hangup controls. Integrated main `c3dbb9c` is an ancestor. No provider
request or production database access. The review is resolved. The
late-filing branch must still be rechecked at its final integrated head.

## Outcome (user)

_Only for findings still disputed after two rounds._
