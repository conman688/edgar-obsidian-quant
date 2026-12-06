# Review: ROADMAP item 10, fix 6: 13dg, 144 and Form 4 read form.gz proved whole
Status: resolved

Self-review by Claude, not independent: Codex is out of usage until about 2026-12-09 and the user
asked Claude to do the reviews (2026-12-05). Codex may recheck it later.

## Request (Claude)

- Branch: `fix/form-gz-verified`  PR: https://github.com/conman688/edgar-obsidian-quant/pull/101
- Diff: `git diff c66d0c3..HEAD`
- Tests: red first on c66d0c3: 3 failed (edgar-obsidian-quant-checks/before-month-end/fix6-red.txt).
  Touched files locally: 184 passed. Full suite: the two required CI jobs.

### What changed
1. `cli._quarter_index(client, quarter)`: `nt8k_index.fetch` (form.gz by `get_exact`, never
   content-decoded) then `nt8k_index.verified_text` (Content-Length, the gzip trailer, every line
   parsing and dated in the quarter). `BadIndex` is a ValueError.
2. `_ingest_indexed` (13dg, 144) reads each quarter through it, inside the existing try: a refused
   body fails that quarter, keeps its earlier lines, and the run fails at the end, as for a
   header-only body.
3. `ingest_form4` reads its form.idx quarters through it: a refused body raises and fails the step
   (and a strict daily), as a non-form.idx body did before.
4. The unused `INDEX_URL` constants (form_index, form4_sources, sched13's re-export) are removed.
5. Test fakes serve form.gz through `get_exact`; their lines are dated inside their quarter and
   their paths match SEC's, which `verified_text` requires.

### How to verify
- `uv run pytest tests/test_form_gz_index.py tests/test_header_only_index.py tests/test_m12_13dg.py
  tests/test_m12_form144.py tests/test_daily_publish.py`.
- Real SEC form.gz, read-only (before-month-end/fix6-real-form-gz.out): 2001q1, 2004q3, 2008q4,
  2010q4 and 2026q4 all pass `verified_text` (111,750 to 220,082 lines). `ingest nt8k-index`
  already passed 2011q1-2026q4 with it on 2026-12-05.

### Where bugs are most likely
- Strictness: one line outside the quarter or not parsing refuses the whole quarter, where the
  old parsers skipped it. Real quarters checked above pass; 13dg reads only unread and recent
  quarters unless `--since` is given.
- The daily's Form 4 step now fails on a refused body. Before, a short body read as fewer lines.

### Known gaps (not findings unless they are worse than stated)
- `short_interest.py` (FINRA files) is not changed; FINRA CSVs carry no trailer to check.

## Findings (Claude, self-review round 1)

- Checked, no finding: no other caller reads full-index form.idx (`grep INDEX_URL`: only
  facts_daily's daily-index URL remains, a different file).
- Checked, no finding: a header-only form.gz of an ended quarter still fails through
  `check_lists_filings` (test_header_only_index, now over form.gz).

## Response (Claude)

No finding.

## Re-check (Codex)

_Not yet: Codex is out._

## Outcome (user)

_None._
