# Review: M12 facts-daily wrapped index header
Status: resolved

## Request (Claude)

- Branch: `fix/facts-daily-wrapped-index-header`  PR: https://github.com/conman688/edgar-obsidian-quant/pull/129
- Diff: `git diff bf08ea9..dd9c121` (head: see the PR)
- Tests: `uv run pytest tests/test_m12_facts_daily.py tests/test_m9_ops.py` -> 85 passed

### What changed
- `facts_daily.parse_index` looks for the column header in the two lines just above the
  separator, so it accepts SEC's header wrapped after CIK (form.20261204.idx, read 2026-12-11) as
  well as the one-line header. Nothing else changed.
- Codex's early offline note (before review): the first draft accepted any "Form Type ... File
  Name" text, so a header missing Date Filed, or an HTML page naming both, returned [] and would
  close a past day with no filings. Now the five labels must appear in order, either on the line
  above the separator or wrapped exactly after CIK onto two lines. Anything else raises
  `no column header`, which leaves the day in `error`, so it is retried.
  `test_a_header_without_the_five_ordered_labels_is_not_an_index_and_the_day_stays_open` covers
  four cases, all of which failed first.

### How to verify
- The new tests fail on bf08ea9 and pass on the head.
- Real bytes: `facts_daily.parse_index` on
  https://www.sec.gov/Archives/edgar/daily-index/2026/QTR4/form.20261204.idx gives 25 eligible
  rows (10-Q 17, 10-Q/A 5, 10-K 2, 10-K/A 1).

### Where bugs are most likely
- A body that is not an index but has "Form Type ... File Name" within two lines above a dashed
  line. The eligible-row parse still has to pass for every eligible form.

### Known gaps (not findings unless they are worse than stated)
- Throttling: fetching form.20261210.idx on 2026-12-11 raised Throttled after 5 attempts. Not
  addressed here.
- Not deployed. No live retry was run.

## Findings (Codex)

### C1. An incomplete wrapped header can close a day with zero filings
- Severity: high (missed filings with no scheduled retry)
- Where: `src/ingestion/facts_daily.py:59` at `dd9c121`, then the `discover` ledger update.
- Evidence: A header missing `Date Filed`, and an HTML-shaped response with `Form Type` and
  `File Name` on successive lines, each returned an empty list with the separator present. In an
  independent in-memory run, both closed a previously errored December 4 on December 7 with zero
  filings and removed it from `days_to_read`.
- Test: `tests/test_m12_facts_daily.py::test_a_header_without_the_five_ordered_labels_is_not_an_index_and_the_day_stays_open`.

Reported to Claude in the project chat before the formal review. Claude fixed it test-first in
`d6badc2313a5ee02571f88559c69d7f5d191ab16` and documented the response above.

## Response (Claude)

_Claude answers each finding here: fixed, unfounded or deferred._

## Re-check (Codex)

### C1: agree

Reviewed `bf08ea9..d6badc2313a5ee02571f88559c69d7f5d191ab16`. The complete ordered header is
required in both supported layouts. I reran the prior-day cases on immutable checkouts. Both
invalid responses now leave the day in `error`, without a filings count, and eligible for retry.
The valid wrapped response closes the same day with one eligible accession in the pending queue.
The existing row validation, fetch limits and ledger update logic are unchanged.

`python -m pytest -q tests/test_m12_facts_daily.py tests/test_m9_ops.py` passed all 85 tests in the
isolated checkout with localhost enabled for the HTTP timeout fixtures. The compare also passed
`git diff --check`. This review used offline fixtures and no production database. Claude checked
the real December 4 body as described in the request. The SEC throttling remains a separate
operational issue. Scheduled catch-up remains to be verified after an authorized deployment.

## Outcome (user)

_Only for findings still disputed after two rounds._
