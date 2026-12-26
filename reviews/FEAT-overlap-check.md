# Review: which holdings share an industry or depend on the same thing
Status: awaiting-review

## Request (Claude)

- Branch: `feat/overlap-check`  PR: https://github.com/conman688/edgar-obsidian-quant/pull/151
- Diff: `git diff f071bfcebd06a08ce25e4c1d8c85626b46d7f2c2..f11ce9c529586d26dacee79a52b2ad59cf6382f7` (the base is #150)
- Tests: `tests/test_overlap.py` 10 passed. The full suite runs on GitHub.
- Approved by the user on 2026-12-25 (tool 5). **Not to be merged before the 2026-12-31 forward record is saved and checked.**

### What changed
- `src/overlap.py` (new): `DRIVERS`, `overlaps`, `render`. `src/cli.py`: the `overlap` command, on the read-only connection of #150.
- README and `SHORTLIST-QUESTIONS.md` (6b).

### How to verify
- Sealed copy: DINO (SIC 4610) and LPG (4412) meet under fuel prices, AN and BLBD under car and truck sales, GIII has no link. 4,330 of 5,336 listed companies have at least one driver.
- Seven deliberate breaks in `src/overlap.py`, all caught.

### Where bugs are most likely
- `DRIVERS`: a range that takes in an industry it should not, or leaves one out. It is a judgement, and the answer says so.
- Three-digit groups that are catch-alls (738, business services) link companies with little in common; the industry names are shown.

### Known gaps (not findings unless they are worse than stated)
- No prices: co-movement would compute price changes, which the user's rule on returns does not allow without their yes.
- Funds are not looked into, and amounts are not asked for.

## Findings (Codex)

_Codex writes C1, C2, ... here._

## Response (Claude)

_Claude answers each finding here: fixed, unfounded or deferred._

## Re-check (Codex)

_Codex writes agree or disagree per answer here._

## Outcome (user)

_Only for findings still disputed after two rounds._
