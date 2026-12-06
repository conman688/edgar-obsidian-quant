# Review: M13 step 5 follow-up: refuse a header-only form.idx for a quarter that has ended
Status: resolved

Self-review by Claude, not independent: Codex is out of usage until about 2026-12-09 and the user
asked Claude to do the reviews (2026-12-05). Codex may recheck it later.

## Request (Claude)

- Branch: `fix/header-only-index`  PR: https://github.com/conman688/edgar-obsidian-quant/pull/97
- Diff: `git diff cead92c..c402b5d` (code and tests; later commits: this file)
- Tests: `tests/test_header_only_index.py` (6). Red first: 5 failed, 1 pinning test passed
  (edgar-obsidian-quant-checks/header-only/red.txt). Full suite: the two required CI jobs.

### What changed
- `form_index.check_lists_filings(quarter, text, now)`: raises ValueError when a form.idx lists no
  filing of any form (no line with a date and an `edgar/` path) for a quarter that ended before
  `now`. Called before any change by `form_index.load_index` (13dg, 144),
  `form4_sources.load_index`, and `nt8k_index.load_quarter` (re-raised as `BadIndex`).
- `form_index.quarter_bounds` moved from `nt8k_index` (imported back there; `nt8k_check` still
  imports it from `nt8k_index`).
- `cli._ingest_indexed` (13dg, 144): a quarter whose body raises ValueError keeps its earlier
  lines; the other quarters and the filing fetch go on; the run raises RuntimeError at the end.
- `tests/test_m13_runner.py::test_c10`: its empty 2024q3 body is read with `now=2024-09-03`
  (while the quarter ran), so the test still checks one read quarter with no lines.

### How to verify
- `uv run pytest tests/test_header_only_index.py` -> 6 passed.
- Live fact behind it (edgar-obsidian-quant-checks/nt8k-live/2012-empty.out, read 2026-12-05
  20:43 MST): 2012q2 form.gz 214 bytes, form.idx 205 bytes, 0 lines; 2012q3 218/209 bytes, 0 lines;
  2012q1 form.gz 5,262,633 bytes, 309,519 lines. All Last-Modified 2026-12-05 07:13 GMT.

### Where bugs are most likely
- The "ended" test: `quarter end < now.date()`. On the quarter's last day a header-only body is
  still accepted (0 lines, bound = quarter start, so the quarter is not read through and is read
  again).
- `newest_filed` decides "lists no filing": its regex needs an ISO date then an `edgar/` path.
- The CLI now catches ValueError per quarter: it also catches the older "not an EDGAR form.idx"
  error, which used to stop the whole 13dg/144 run. Network errors still stop it, as before.

### Known gaps (not findings unless they are worse than stated)
- Form 4 (daily): `ingest_form4` does not catch per quarter. A header-only body for an ended,
  unpublished quarter (the previous quarter until its data set appears) now raises and stops the
  daily's Form 4 step, as an HTML error page already does, instead of deleting that quarter's Form 4
  lines. The earlier lines stay.
- A body cut short with some lines left is not caught here (nt8k's gzip trailer and Content-Length
  checks catch a cut transfer; form.idx over plain HTTP has no such check). Out of scope.
- Live: 13dg's 2012q2-q4 rows deleted on 2026-12-05 come back only when SEC restores those
  quarters and 13dg is ingested again.

## Findings (Claude, self-review round 1)

- Checked, no finding: every existing test that loads an index body with no line either reads a
  quarter still running or adds a `through` line, except `test_c10` (changed above, same intent).
  The 13dg, 144, Form 4, nt8k, shortlist-coverage, index-upgrade and new suites pass locally
  (161 + 32 passed).
- Checked, no finding: the refusal runs before `con.begin()` in all three loaders, so nothing is
  deleted; the tests compare the index and quarters tables before and after.
- Checked, no finding: `nt8k_index.verified_text` still accepts SEC's real 2012q2 bytes (header,
  rule, newline, nothing after), so the refusal comes from the new check with its own message.

## Response (Claude)

_No findings to answer._

## Re-check (Codex)

No re-check from Codex came. Resolved by Claude as a self-review (not independent). Merge only once
both required pytest jobs pass on the head that carries this line.

## Outcome (user)

_Only for findings still disputed after two rounds._
