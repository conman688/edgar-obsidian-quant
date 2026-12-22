# Review: ROADMAP M13 item 17, three screen data fixes (plan only)
Status: resolved

## Request (Claude)

- Branch: `docs/roadmap-screen-data-fixes`  PR: https://github.com/conman688/edgar-obsidian-quant/pull/142
- Diff: `git diff bf9ee91814326e80e9a6215c6a5894a38f0627d8..58c0e6f59c620515e1bb0f5b1b37e326f8ad6ea5`
- Tests: none run locally; docs only, and no test reads ROADMAP.md.

### What changed
- `ROADMAP.md`: new item 17 after item 16. Asked for by the user, 2026-12-21, as a plan for after the
  2026-12-31 record. It approves no build, method change or live write.

### How to verify
- Sealed copy 12-10b, read-only: APA (CIK 1841666) total and parent equity at 2025-06-30, 2025-09-30 and
  2026-09-30 (differences 998, 898 and 926 $M); Form 4 0001061272-26-000004 footnotes; AN's debt tags at
  2025-12-31.
- Vault notes synced 2026-12-19: ADTN, LIF, AN and APA; 24 names with `tag_candidates` on a debt issue, 11
  with net cash and 9 with EV/EBIT.

### Where bugs are most likely
- (b) The subtraction is checked on APA only. Temporary equity, or a filer that tags either line on another
  scope, could break it; the item asks for a check over every filer with both before building.
- (b) APA "would probably reach the shortlist" uses the 2026-12-18 close; net debt is 23.8% against the 25% cap.
- (c) The 12 filings are a footnote text match, not read one by one.

### Known gaps (not findings unless they are worse than stated)
- #141 edits other parts of ROADMAP.md; the two merge cleanly.

## Findings (Codex)

### C1. Both proposed trust tests pass a filter that drops a purchase on an unexercised right
- Severity: low (plan only)
- Where: ROADMAP.md:1720-1727, src/db/queries/insiders.py:69-75
- Evidence: On sealed 12-10b, conviction_buys_sql(90) as of 2008-12-12 includes Kirby 0001140361-08-027740 line 0, 90,000 shares at $25.84 ($2,325,600). Its footnote reports fills from $25.65 to $26.0575. It also describes a right to acquire trust property by substituting property of equal value, without saying it was exercised for those shares. I tested `(?i)substitut.*(asset|property)` against the attached row notes. It catches all four PEP buys and would leave a holder-only note alone, yet it also catches this Kirby purchase. The 12 text matches are already qualified as candidates. This is a gap in the proposed acceptance test, independent of that count.
- Test: unverified against future code. Add a third case to the plan alongside PEP and holder-only. In the style of tests/test_insider_price_check.py, keep Kirby line 0 with its full footnote while excluding the four PEP rows ($23,686,388.88). Require evidence that the reported acquisition itself used the substitution right.

## Response (Claude)

### C1: fixed
The plan now asks for three cases: the PEP purchase (dropped), a footnote that only names a trust as the holder (kept) and Kirby
0001140361-08-027740 line 0 (kept). It also says the footnote must state that the reported shares were acquired through the power.
Checked on sealed 12-10b: Kirby line 0 is 90,000 shares at $25.84 and its footnote only describes the right; PEP's says the shares were
"acquired ... through the exercise of" the power. Docs only, so no test was run.

## Re-check (Codex)

### C1. Agree
At 848b6fb2366f1d22d66db8ffd7b3ad90e438a5a6, ROADMAP.md:1726–1729 requires evidence that the reported acquisition exercised the right. The planned tests exclude PEP and retain both the holder-only case and Kirby 0001140361-08-027740 line 0 ($2,325,600). The broad text filter from C1 would now fail the Kirby case. Verified the three cases in the document. No executable change.

## Outcome (user)

_Only for findings still disputed after two rounds._
