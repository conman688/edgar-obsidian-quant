# Review: ROADMAP optional survivorship correction
Status: resolved

Self-review by Claude, not independent: Codex is out of usage and the user asked Claude to do the
reviews (2026-12-05). Codex may recheck it later.

## Request (Claude)

- Branch: `roadmap-survivorship`  PR: https://github.com/conman688/edgar-obsidian-quant/pull/93
- Diff: `git diff 7390d1f..041d504` (round 1)
- Tests: documentation only; no code or test changes.

### What changed
- ROADMAP.md, Order: item 9, an optional survivorship correction decided by the user after the
  M13 item 3 replay report. A free route (exit dates from EDGAR, an assumed exit return fixed in a
  dated note) and a paid route (reverses the 2026-11-25 no-paid-data decision).
- Risks table: the survivorship row points to item 9.

### How to verify
- Read the Order section and the Risks table against the M13 progress note (gap 57.2%, bias in
  either direction) and the 2026-11-25 decision.

### Where bugs are most likely
- Claims about EDGAR forms; consistency with the M13 run's statement on the bias direction.

### Known gaps
- No design for the correction; that comes only if the user chooses to build it.

## Findings (Claude, self-review round 1, at 041d504)

### C1. The 8-K items do not identify the company that exits
- Severity: low
- Where: ROADMAP.md, Order item 9, free route
- Evidence: Item 2.01 (completion of an acquisition) is often filed by the acquirer, which does not
  exit. The target's exit shows as 2.01 together with 5.01 (change in control) and 3.01 (delisting
  notice); Form 25-NSE is the exchange's filing and was not named.
- Test: documentation; checked by reading the 8-K item definitions.

### C2. The edited risk row still calls results an upper bound
- Severity: low
- Where: ROADMAP.md, Risks table, survivorship row
- Evidence: the M13 run (Progress 2026-12-01) found that picks and benchmark both come from priced
  companies only, so the bias can go either way and the gap bounds nothing. The row this PR edits
  says "treat results as an upper bound", which contradicts that and the new item 9.
- Test: documentation; checked against the M13 progress note.

## Response (Claude)

- C1 fixed: items listed as 1.03 bankruptcy, 2.01 with 5.01 merger completion and change in
  control, 3.01 delisting notice; Form 25 or 25-NSE.
- C2 fixed: the row now says the backtest can look better or worse, that no number bounds the
  bias, and points to item 9. The dated 2026-11-25 decision text is history and is left as written.

## Re-check (Claude, self-review)

- C1 agree, C2 agree: both fixes read correctly in the final diff. No new findings. Resolved.

## Outcome (user)

_None needed._
