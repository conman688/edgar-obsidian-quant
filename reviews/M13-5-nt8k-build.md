# Review: M13 step 5 NT/8-K index check (build)
Status: resolved

Self-review by Claude, not independent: Codex is out of usage until about 2026-12-09 and the user
asked Claude to do the reviews (2026-12-05). Codex may recheck it later.

## Request (Claude)

- Branch: `feat/m13-nt8k-index`  PR: https://github.com/conman688/edgar-obsidian-quant/pull/96
- Diff: `git diff 6f0e195..db5e978 (code; later commits: docs and this file)`
- Plan: reports/m13-nt8k-plan-2026-12-04.md (reviewed, reviews/M13-5-nt8k-plan.md). ROADMAP Order
  item 8.
- Tests: `tests/test_m13_nt8k_index.py` (58). Red first: 7df82f3, collection fails on the
  missing `src.nt8k_check` (edgar-obsidian-quant-checks/nt8k-build/red.txt). Two later red runs
  from this self-review: red-latin1.txt, red-forward.txt. Full suite: the two required CI jobs on the head.

### What changed
- Migration 28: `nt8k_index` (quarter, accn, cik, form_type, filed) and `nt8k_quarters`
  (quarter, lines, gz_sha256, gz_bytes, last_modified, indexed_at). Empty until the live load.
- `src/ingestion/nt8k_index.py`, `ingest nt8k-index` (manual; 2011q1 to the current quarter,
  skipping quarters already read through their end). A quarter's evidence is replaced, in one
  transaction, only by a form.gz body proved whole: Content-Length present and equal to the bytes
  (no Content-Encoding), gzip read to its end with CRC-32 and length checked, the form.idx header
  and rule, and every line after the rule parsing into five fields with a `.txt` path and a date
  inside the quarter. Otherwise `BadIndex` and nothing written. One row per quarter read, so an
  empty quarter is a true zero. indexed_at = min(day after the newest line of any form, fetch).
- `SecClient.get_exact`: the body as sent, never content-decoded, with its headers.
- `src/nt8k_check.py`: the per-quarter 99% check (I = listed pairs of CIKs priced in the quarter,
  M = matched: loaded with a form of the same source and the same date), conflicts and unlisted
  reported, month coverage (every quarter the window touches read, passing, and no EDGAR business
  day in [bound, part end]), the per-pick label (rules 1-3), and screen parity (ParityError).
- `m13.labels`, `m13.source_coverage`, `m13.run` take it; `run` reports `nt8k_index` (the
  per-quarter table and parity counts). With no quarter read, both signals keep INDEX_UNPROVED and
  the labels are unchanged (True or None).
- `form_index.index_lines`: form.idx lines split on `\n` only (also used by 13dg and 144).

### Deviations from the plan
1. **No final newline.** The plan requires the text to end in a newline. SEC's form.idx does not:
   its last line is padded with spaces (2011q1, 2016q2, 2026q4, read 2026-12-05,
   nt8k-plan/tails.out). The rule would reject every real quarter. Replaced by: every line, the
   last included, must end in its `.txt` path, so a cut inside a line fails; a cut at a line
   boundary fails the gzip trailer (test: "cut at a line boundary").
2. **Key (quarter, accn, cik)**, not (accn, cik). A pair listed in two quarters keeps both lines;
   it is matched only when every listed date equals the loaded one, so it fails closed.
3. **Step 6 does not read the index** (self-review S1). `m13.forward` calls `labels` with
   `use_index=False`, so its labels are as before.

### How to verify
- Pre-check (plan part 1), 2016q2: decompressed form.gz and form.idx both 38,048,232 bytes,
  SHA-256 86728942...07ac8c, equal (nt8k-plan/2016q2.out). 243,896 lines, 0 failing the line rule.
- Dry run of this code on real bytes into an in-memory database (nt8k-build/dry_run.out):
  2016q2 kept 21,653 lines (8-K 20,377, 8-K/A 482, NT 10-K 120, NT 10-Q 674, the pre-check's
  counts); bound 2016-07-01, read through. 2026q4 kept 12,683; bound 2026-12-05 (newest line
  2026-12-04), not read through.
- `uv run pytest tests/test_m13_nt8k_index.py` -> 58 passed.

### Where bugs are most likely
- The window edges (half-open on the left) and the quarter parts in `month_known`.
- `_quarter_checks`: the joins for matched, conflicts and unlisted; the priced-CIK quarter key.
- `IndexCheck.labels`: in-play set, NULL items, the parity condition (loaded pairs dated in the
  window all matched).
- `verified_text`: anything that passes a partial body.

### Known gaps (not findings unless they are worse than stated)
- SEC regenerates closed quarters (Last-Modified 2026-12-05 on 2011q1 and 2016q2). A quarter read
  through its end is not read again, so a later SEC change shows only as conflicts or unknowns,
  never as a false zero.
- `get_exact` has no retry on a broken body; that quarter fails and is read on the next run.
- The live load (plan step 4) and the new copy and re-run (step 5) are not done: each needs
  Conor's explicit yes.

## Findings (Claude, self-review round 1)

- S1 (fixed): `m13.forward` (step 6, scheduled from 2026-12-31) called `labels`, so once the index
  is loaded on live, forward records would take the check, and a ParityError would stop a record
  that can only be written on the day. The plan says the index feeds only step 5. Test
  `test_step_6_forward_never_reads_the_index`, red before (red-forward.txt).
- S2 (fixed): `str.splitlines()` also splits on `\x85`, `\x0b`, `\x0c`, `\x1c`-`\x1e`. A UTF-8
  company name read as latin-1 can hold `\x85` ('Å' is c3 85): the line rule would reject a whole
  quarter, and `form_index.parse_form_index` (13dg, 144) would raise on it. Test
  `test_a_name_with_a_latin1_line_separator_byte_is_one_line`, red before (red-latin1.txt).
- Checked, no finding: the screen's `late_filing` reads `filings_nt` forms NT 10-K/NT 10-Q in
  (as_of - 90, as_of], and its red flags the four items' 365-day windows over `filings_8k`, the same
  rows the ungated predicate reads when every loaded pair in the window is matched; NULL `items`
  is SEC's empty string (events_8k stores '' as NULL); `test_c3` still holds (no evidence
  parameter or CLI override).

## Findings (Codex, relayed by Conor in chat, 2026-12-05)

- C1: a pair (accession, CIK) listed in two quarters with different dates is rejected by the pick
  label, but the quarter check still counts the row whose date matches the load as matched. 98
  clean matches, one missing and one such pair give 99/100 (pass) instead of 98/100 (fail). Add a
  two-quarter regression test before the ingest or replay.

## Response (Claude)

_S1 and S2 fixed above, each with its red run._

- C1 fixed. `_quarter_checks` counts a listed row as matched only when its pair has one distinct
  listed date over every quarter read (`n_dates = 1`) and the load has that date; a pair with two
  listed dates is a conflict in every quarter that lists it, as in `IndexCheck.labels`. Test
  `test_codex_c1_a_pair_listed_in_two_quarters_is_a_conflict_in_the_quarter_check`: red before,
  `assert (100, 99, 0, True) == (100, 98, 1, False)` (nt8k-build/red-codex-c1.txt); green after.

## Re-check (Codex)

No re-check from Codex came. Resolved by Claude as a self-review (not independent): S1, S2 and
C1 fixed with red runs; both required pytest jobs passed on c769646 (C1 fix plus main at 89adfdb).
Merge only once both jobs pass on the head that carries this line.

## Outcome (user)

_Only for findings still disputed after two rounds._
