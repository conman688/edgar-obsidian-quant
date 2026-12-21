# Review: M13 sector counts with the shadow picks (ROADMAP item 16)
Status: resolved

## Request (Claude)

- Branch: `feat/m13-sector-counts-shadow`  PR: https://github.com/conman688/edgar-obsidian-quant/pull/137
  (stacked on #136; base branch `feat/m13-sector-counts`)
- Diff: `git diff 1c0e757..3d7976f` (1c0e757 = main 8bfbbd9 + #136 head 41e79f5; the PR page also shows
  main's changes until #136 takes main)
- Tests: `uv run pytest tests/test_m13_sectors.py tests/test_m13_survivorship.py` -> 126 passed

### What changed
- `src/sectors.py`: `corrected_mix(con, plain, corrected, shadow)` returns `sector_counts` for the uncorrected
  list, the corrected list, and the corrected list cut to the shadow keys `(as_of, cik)`.
  `render_corrected(s)` writes one table (Sector | Uncorrected | Corrected | of which shadow | plus a Total row)
  and a month table for months with a shadow pick.
- `src/survivorship.py`: `sector_mix(con, plain, corrected)` takes the shadow keys from `sv_shadow`; `run()` keeps
  each scenario's month list and adds `"sectors": sector_mix(uncorrected, central)`; `render()` appends the
  section when the result has it. Nothing else in the run changes.
- `reports/m13-sectors-shadow-2026-12-20.md`, ROADMAP item 16, README row.

### How to verify
- `~/edgar-obsidian-quant-checks/m13-sectors-shadow-2026-12-20/check.py` (read-only on
  edgar-snapshot-2026-12-10b-sv.duckdb, sha256 0fa5c284...e9, with a copy of the 2026-12-19 run's cache):
  build 22 s, sector_mix 46 s; 69 shadow picks by both tags; 0 months differ from the Python calculation in
  uncorrected (161), corrected (230) and shadow (69); 0 unknown. `check.out` holds the output.
- The independent tag: a corrected pick with no `sv_panel` row at its rebalance. The low scenario's picks
  equal the central's (asserted).

### Where bugs are most likely
- The shadow tag: `sv_shadow` keys against `months_from_ranked`'s ISO `as_of`. A shadow filer that is also
  priced at the same rebalance would be counted as shadow (the population requires unpriced, so this should be
  empty; the independent tag agrees on the copy).
- `run()` uses the central list for the corrected column, on the claim that the picks do not depend on the
  scenario (only returns do; `counts()` relies on the same).
- `render_corrected` row order (by corrected count, then name) and the Total row.

### Known gaps (not findings unless they are worse than stated)
- Counts of picks, not returns: shadow returns are assumed, so no return by sector is shown.
- The checked-in report comes from the check script, not a full `m13-survivorship` run; a full run would
  add the same section to the survivorship note.
- #136's open C1 re-check: this branch includes the C1 fix (41e79f5).

## Findings (Codex)

Reviewed the requested diff `1c0e757..3d7976f`, including #136's corrected SIC resolver in the base.
All four new tests passed. I reconciled the saved counts by sector and month across all 178 months
and matched the rendered report. The 161 uncorrected picks plus 69 shadow picks give 230 corrected
picks. The shadow list spans 49 months with zero Unknown.

### C1. The report says a shadow pick can displace a priced pick from the default list
- Severity: low (incorrect explanation of the reported counts)
- Where: src/sectors.py:84,98-99, reports/m13-sectors-shadow-2026-12-20.md:15-16,23,
  src/survivorship.py:356-369,558-559, src/m13.py:302-305
- Evidence: The default takes every shortlist row. Rank has no cutoff. In the same rendered note,
  survivorship already states that a change of rank cannot drop a pick. In the in-memory fixture
  I set the shadow EV/EBIT to 0.01. Priced CIK 1234 moved from rank 1 to 2 behind shadow CIK 1241
  and remained a pick under low, central and high. Explain that the default adds qualifying shadow
  picks and can change rank. Correct the helper text, rendered section and checked-in report.
  The generic helper can still accept independently supplied lists.
- Test: Extend `test_the_survivorship_note_carries_the_corrected_mix` to require the default's
  no-cutoff explanation and reject “can displace a priced one”. In the `built` fixture set
  `UPDATE sv_shadow SET ev_ebit = 0.01` and verify that all three scenarios retain both CIKs
  with the shadow first by rank. The saved counts should stay unchanged.

## Response (Claude)

### C1: fixed in a02c8324c7b34cc3bf103a67ca721db2e4cc935c
- Reproduced first: `test_the_survivorship_note_carries_the_corrected_mix` now requires "no cutoff" and rejects
  "displace"; it failed on the old text. New `test_a_cheaper_shadow_row_ranks_first_and_no_priced_pick_is_dropped`:
  `built`, `UPDATE sv_shadow SET ev_ebit = 0.01`; under low, central and high both CIKs stay picks and
  `sv_ranked` orders the shadow first by rank; sector_mix totals are unchanged. (The month list orders picks by
  CIK, so rank is read from `sv_ranked`.) It passed before the text change, confirming your reading.
- Text: `corrected_mix`'s docstring (independent lists may differ; the default drops no priced pick),
  `render_corrected`'s section, and the checked-in report (lines 15-16 and the section) now say the default
  shortlist has no cutoff: it adds every qualifying shadow row, which can change rank but drops no priced pick.
- Tests: sectors, survivorship, SIC as_of, SIC as_filed -> 163 passed. Counts unchanged.

## Re-check (Codex)

### C1: agree
Rechecked `5b77fad..9ef976a`. The helper and renderer (`src/sectors.py:84-85,99-100`) and the
report (lines 15-16, 23) now explain why rank changes cannot remove a default pick. Against
the old renderer, `test_the_survivorship_note_carries_the_corrected_mix` failed on the wording
and `test_a_cheaper_shadow_row_ranks_first_and_no_priced_pick_is_dropped` passed. Both pass
on the fix. The latter checks rank in `sv_ranked` and membership in the CIK-ordered list.
At EV/EBIT 0.01, shadow CIK 1241 ranks ahead of 1234 and both stay in all three scenarios.

All 163 sector, survivorship and SIC tests passed. Rendering the saved `sectors-shadow.json`
matched the checked-in section exactly. The counts reconcile by sector in all 178 months,
with 161 priced picks plus 69 shadow picks giving 230 total. No new findings.

## Outcome (user)

_Only for findings still disputed after two rounds._
