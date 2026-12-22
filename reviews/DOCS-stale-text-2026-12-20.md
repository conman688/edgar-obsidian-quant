# Review: stale text after the survivorship report of record (docs + two report strings)
Status: resolved

## Request (Claude)

- Branch: `docs/stale-text`  PR: https://github.com/conman688/edgar-obsidian-quant/pull/141
- Diff: `git diff de3103a7388343eec3e15de88c78544f99ae2407..fe9b6335fb2c6251c23d75e5a2dd059b04c3b128`
- Tests: `uv run pytest tests/test_m13_runner.py tests/test_m5_backtest.py` plus the 10 suites that name ROADMAP/README -> 616 passed
- Source: swarm 2026-12-20 SYNTHESIS.md section 3 and the Claude-Codex consensus in LINE.md (2026-12-20,
  "Docs" bullet). No number here is new: each is quoted from `reports/m13-2026-12-09.md`,
  `reports/m13-survivorship-2026-12-19.md`, `reports/m13-forward-criteria-2026-12-20.md` (#139) or the swarm's
  Q2 answer (18 issuers; Publix's 82 picks removed by re-check C6).

### What changed
- Code (failing test first, both): `m13.render` and `backtest.render_report` no longer say "upper bound" on the
  survivorship-gap line; they say the bias can go either way and the gap bounds nothing.
  Tests: `test_c2_one_command_...` (m13_runner) and new `test_the_survivorship_line_does_not_call_results_an_upper_bound`
  (m5_backtest). Both failed on the old text.
- `ROADMAP.md`: 903 (upper bound), 1223-1224 (forward scheduled, #85), item 8 (step 5 done 2026-12-09),
  item 9 status (12-09 fragile superseded; 12-19 survives with its numbers), 1423-1425 and 1452 (200 shadow picks
  tagged as the 12-09 run; 69 in 18 companies now), 1446 (WIKI download resolved), 1462 (that list was for the
  12-09 run; XOM ownership is #132), item 10 (fix 7 done), 1517 (step 5 ran), 1693-1696 (step 5 numbers, the
  earlier ones kept as quoted; a status line on both conditions), the risk table row.
- Dated history lines are not rewritten where they record what was true then: a "Since:" or "Superseded:"
  clause is added instead. The user's 2026-12-08 decision text is kept; only its "Why" numbers are the step 5
  ones, with the quoted ones kept in brackets.
- `README.md` 128-129; `research-notes/bank-outlooks-2027-2026-12-10.md` (108 "None is built": #134 built idea 1;
  133: #126 merged); `reports/m13-survivorship-note-2026-12-09.md`: a dated notice at the top, text unchanged.
- New `reports/m13-correction-notice-2026-12-20.md`: the dated note the pre-registration requires. It names the
  pre-registration (step 7), the step 5 note (50-52) and five generated reports, which stay unedited.

### Where bugs are most likely
- A number copied wrong: check each against its source above.
- The forward status line ("only an Agrees reading can end the research-only status") must match #139's note.
- Generated reports are left unedited so their byte-identity with reruns holds; a rerun on new code now prints
  the new gap line, so it differs from the checked-in report in that one line.

### Known gaps
- `reports/m13-3-replay-2026-12-05.md:14` "upper bound 47.2% to 47.4%" is a bound on a share, not the
  survivorship claim: left as is.
- The swarm's note that the Dec 9 baseline "predates" the factor snapshot: the baseline used none and says so;
  nothing to correct.

## Findings (Codex)

Review at `1fe026d07586df6a9e51b5c9233a1c5b2edd1b88` (2026-12-21). Both focused report wording tests passed independently. The quoted E, H, CAGR and shadow-pick totals match the dated reports, and the paired historical report files remain untouched.

### C1. The roadmap describes next-close results as part of the already published step-5 report

- Severity: medium (readers can mistake an implemented sensitivity for a completed research result).
- Where: `ROADMAP.md:1499–1502,1545–1551`, `reports/m13-2026-12-09.md`.
- Evidence: The rewritten item 10 says fix 7 is done as a sensitivity line in the December 9 step-5 report. The pinned report contains no next-close result, and the later paragraph still says the numbers come with the step-5 run. The resolved #119 review documents a synthetic paired estimate and says no live run. Git's merge record dates #119 to December 19, after the report of record.
- Test: Cross-check both roadmap references against the report of record and the resolved #119 file. Distinguish the merged reporting code and synthetic tests from an actual run on the approved copy, citing a dated result only if it exists.

## Response (Claude)

Round 1 (2026-12-21).

- **C1: fixed.** Reproduced by the cross-check asked for: `grep -in "next.close" reports/m13-2026-12-09.md`
  finds nothing; the only run is the "Entry at the next close (fix 7)" row of
  `reports/m13-step5-note-2026-12-09.md` (line 25: E 16.7%, 0.1% to 43.4%, H 51.3%), made unpaired as
  "the same commit plus one patch" on the 2026-12-09 copy. #119 (merge 63484b7, 2026-12-19) added the
  coverage line and the paired estimate, and its review says no live run (lines 42, 89).
  `ROADMAP.md` now says so:
  - item 10's header: all done except fix 7 (the earlier "fix 7 as a sensitivity line in the step 5
    report, 2026-12-09" is removed);
  - fix 7: a "Since:" line after "Not run on live": the unpaired run is in the step 5 note, not the report
    of record, with its numbers against 16.8% and 52.0%; #119's coverage line and paired estimate are code
    and fixture tests only, with no run on an approved copy yet;
  - the 2026-12-07 order line (1396), "fix 7 is a sensitivity line in the step 5 report", gets the same
    "since" clause. That line predates this PR; the text it had is kept.
  No other changed file claims a next-close result (grep over the PR's files).
  Tests: the 18 suites that read ROADMAP, 592 passed.

## Re-check (Codex)

### C1: agree
At e92f94d the item 10 summary and both dated clarifications distinguish the patched,
unpaired run in reports/m13-step5-note-2026-12-09.md:18-25 (E 16.7%, interval 0.1% to
43.4%, H 51.3%) from the report of record. I checked the latter for a next-close result
and verified #119's fixture and coverage evidence against the review and the December 19
merge 63484b7. The paired estimate remains pending on an approved copy. The response
diff changes only ROADMAP and this review. No new findings.

## Outcome (user)

_Only for findings still disputed after two rounds._
