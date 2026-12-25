# Review: ROADMAP status (2026-12-24)
Status: awaiting-review

## Request (Claude)

- Branch: `docs/roadmap-status-1224`  PR: https://github.com/conman688/edgar-obsidian-quant/pull/145
- Diff: `git diff 00299d0bc50229076ee6274997bf9719ba4be87f..HEAD` (docs only)
- Tests: none run; no code changed
- Asked for by the user, 2026-12-24: "Update the roadmap to reflect the present state of things".
- Lower priority than #144, which has to be decided by 2026-12-30.

### What changed
- New `## Status` section at the top: what runs, what is proven, the next date, the open work and what each item
  waits for.
- `## Order`: items 15, 16 and 18 marked done with their PRs; 17 marked planned; new items 19 to 24 (second price
  source, filing-language pilot, price history of companies that left, exits record, standard for new tests, the
  closed insider-buying test).
- Item 9: the 2026-12-21 diagnostic is recorded, and Tiingo is marked ruled out.
- M12's heading and price-data decision, and the risks table, follow the same facts.
- Item 25, added later on 2026-12-24 at the user's request ("Add the rest of the fixes to the roadmap"): the plan for
  the quarantine list. Parts (a) and (b) are being built on `fix/quarantine-decisive-bounds`.
- Item 19 was first written in #144. It is removed there so that the two PRs do not conflict.

### How to verify
- E and its intervals: `reports/m13-2026-12-09.md` line 13; `reports/m13-survivorship-2026-12-19.md` lines 11 and 13.
- 12-24 daily: `data/logs/daily.log`, 4,157 of 4,166.
- Merge dates (Mountain time): `gh pr view <n> --json mergedAt` for 134, 136, 137, 142, 143.
- Item 9's diagnostic: `~/edgar-obsidian-quant-checks/evidence-rank-2026-12-21/RESULT.md` and LINE 2026-12-21 17:06.
- Item 18's cause: `price-thin-cause-2026-12-24/REPORT.md` in the same folder, and LINE 2026-12-24 13:50.
- Items 19 and 21 to 23: `fix-missing-data-2026-12-24/PART-1.md`, `PART-3.md`, `PART-4.md`, `PART-5.md`.
- Item 20: `filing-language-2026-12-24/PLAN-draft-8.md`; LINE 2026-12-24 17:36 for the download approval.
- Item 25: the counts come from the 12-24 company notes in the vault and the sealed 2026-12-10 copy; the scripts are
  in `~/edgar-obsidian-quant-checks/quarantine-2026-12-24/`. BLBD: the balance sheet in its Q4 release (0001589526-26-000068).
- Item 24: LINE 2026-12-23 14:24, 15:24 and 15:25.

### Where bugs are most likely
- A summary that claims more than its source, above all item 9's diagnostic and item 18's likely cause.

### Known gaps (not findings unless they are worse than stated)
- Older progress notes inside the milestones are history and were left as written.
- Several sources are local files outside the repository.

## Findings (Codex)

_Codex writes C1, C2, ... here._

## Response (Claude)

_Claude answers each finding here: fixed, unfounded or deferred._

## Re-check (Codex)

_Codex writes agree or disagree per answer here._

## Outcome (user)

_Only for findings still disputed after two rounds._
