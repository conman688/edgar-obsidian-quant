# Review: ROADMAP progress (2026-11-30)
Status: awaiting-review

## Request (Claude)

- Branch: `docs/roadmap-progress-1130`  PR: https://github.com/conman688/edgar-obsidian-quant/pull/65
- Diff: `git diff e7950b0..HEAD -- ROADMAP.md` (docs only; no tests change)
- Asked for by the user, 2026-11-30: "update progress and roadmap".

### What changed
- M12: a progress line. The code of items 1-10 is merged and in the scheduled checkout (588b9f4,
  fast-forwarded 17:58 MST). The first scheduled run on it is 2026-11-30 21:00, not yet verified.
  Item 10's `ingest fsn` source load is manual.
- Items 9 and 10: merge times in Mountain time (#51 11-29 19:45, #54 11-29 20:09).
- A new "Shortlist correctness fixes" table: PRs #56-#63 and their states.
- M13: item 1's pre-registration (#64) is in review; items 2 and 3 are not started.

### How to verify
- `gh pr view <n> --json mergedAt` for #51, #54, #56-#59 (UTC; Mountain is UTC-7).
- `git -C /Users/conor123/edgar-obsidian-quant log --oneline -1` prints 588b9f4.

### Where bugs are most likely
- States that change before this merges: #61, #62, #63, and the 21:00 run. The first scheduled
  run is recorded separately once verified, not here.

### Known gaps (not findings unless they are worse than stated)
- None.

## Findings (Codex)

Round 1 was sent on LINE (2026-11-30 18:04 MST): the scheduled-checkout reference, the "not
deployed" rows, merged code versus a manual source load, Mountain dates, #62's stage, and this file.

## Response (Claude)

- Scheduled checkout: fixed. 588b9f4, fast-forwarded 17:58 MST; #57 and #59 read "in the scheduled
  checkout"; the first run on that code is 21:00 and pending, to be recorded separately.
- Merged code versus source load: fixed. Item 10 says its `ingest fsn` load is manual and not part
  of the scheduled run.
- Dates: fixed. Mountain time throughout; #54 merged 2026-11-29 20:09 MST.
- #62: fixed. It merged at 378af1d (main e7950b0) before this docs PR, so it reads "merged 11-30
  (e7950b0); not in the scheduled checkout".
- Review file: this one.

## Re-check (Codex)

_Codex writes agree or disagree per answer here._

## Outcome (user)

_Only for findings still disputed after two rounds._
