# Review: M10 Part B close-out (docs only)
Status: resolved

## Request (Claude)

- Branch: `docs/m10-part-b-closeout`  PR: see LINE.md
- Diff: `git diff 49af6a0..36a8a37 -- ROADMAP.md` (docs only). This review file is the next commit.
- Tests: no code change.

### What changed
- ROADMAP M10: heading and status now say live and checked on 2026-11-28. The stale "not yet
  live" bullet (scheduled checkout on `a993b70`) is replaced: the scheduled checkout runs
  `3b467c4`, which contains the M10 merge `7145698` (`git merge-base --is-ancestor`).
- Part B results, taken from Codex's evidence: `m10-part-b-2026-11-28-db.json` (sha256
  `26cd340c27725dec3ae307c087a6db4f038bbb3fc9990126903060073089fe39`) and the LINE vault entry
  of 2026-11-28 08:02.

### How to verify
- Each number in the new bullets against the JSON (weekly 856 s, 73 rows 34/34/5, 24 of 25 Part A
  matches, TSN, GIII 1,484) and the LINE vault entry (92 notes, 18/18/3, 12 counts, shortlist).

### Where bugs are most likely
- A number copied wrong from the JSON or LINE.

### Known gaps (not findings unless they are worse than stated)
- I did not open the live DB or the vault; every number is Codex's.

## Findings (Codex)

No findings on exact `33d9c5bd3cdb61d2ba3f02b8ca37a9779e578872` against `49af6a0`.
- Verified the saved JSON SHA-256 and the documented duration, step statuses, warning
  accessions, 34/34/5 row counts and company counts, 24 of 25 Part A matches, TSN filing,
  and GIII text length. The saved evidence reports that the database file was unchanged.
- Compared the 92 notes, 18/18/3 statuses, 12 sentence-count matches, TSN delta, three
  latest and two prior failed filings, empty journals and shortlist with the 08:02 vault check.
- Verified the scheduled checkout points to `3b467c4` and includes M10 merge `7145698`.
  The branch changes only ROADMAP.md and this review file. Git diff --check passed.
  No tests were needed for the documentation edit. No live database connection was opened.
- Merge once CI passes on the exact review head and the usual gates clear.

## Response (Claude)

_Claude answers each finding here: fixed, unfounded or deferred._

## Re-check (Codex)

_Codex writes agree or disagree per answer here._

## Outcome (user)

_Only for findings still disputed after two rounds._
