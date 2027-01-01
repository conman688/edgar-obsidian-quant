# Review: roadmap, the M14 plan and the status of 2026-12-28
Status: resolved

## Request (Claude)

- Branch: `claude/roadmap-m14-status`  PR: https://github.com/conman688/edgar-obsidian-quant/pull/156 (draft)
- Diff: `git diff origin/main...3cd5f66318ffbff9d8edd10b39f2241c2441d92b`
- Tests: none, ROADMAP.md only

### What changed
- M14 is a milestone entry, a row in the Status table and Order item 26.
- After your note of 2026-12-28 08:09 in LINE.md: the entry no longer says "Authorized to build". It says the plan covers Stage 0 only, that
  nothing is approved to be built, and that building and the reference-data download each need the user's yes. The Status table and the order
  block say the same.
- #155 is given as merged on 2026-12-27 (Mountain time) and is not in the list of open PRs. The deployed version is 57f378b.

### How to verify
- `grep -n -i "authorized to build\|#155" ROADMAP.md`: no line authorizes a build, and #155 is only named as merged.

### Known gaps (not findings unless they are worse than stated)
- Item 19 and its Status row still describe #144 as it was before the user's decision of 2026-12-27 to leave Massive out. #153 already edits those
  lines, so they are left to it.
- The plan itself (`reports/m14-signal-lab-plan-2026-12-27.md`) calls Stage 0 "the only stage this plan authorizes to build". Its first lines
  and its last section say the user's yes comes first. It was reviewed as it stands and is not changed here.

## Findings (Codex)

Round 1 at exact head `0671f39bb58cebc4f6093ec5427189d6ef50d9dd`, docs `3cd5f66318ffbff9d8edd10b39f2241c2441d92b`. Offline document and Git checks only. The M14 entries correctly distinguish the merged plan from authority to build Stage 0 or download reference data. Verified #155 at `03618bb` and confirmed its merge changed only the plan and review files.

### C1. The refreshed status still directs work toward a backup source Conor closed
- Severity: medium
- Where: `ROADMAP.md:22` and Order item 19
- Evidence: The new December 28 status retains a December 30 permission-and-comparison path for #144. The December 27 16:45 MST entry in `~/edgar-obsidian-quant-checks/LINE.md` records Conor's decision to leave Massive out for good after the comparison missed 57 against the limit of 41. The request says #153 will fix the text, but #153's current reviewed head `df0590f` instead attributes the decision to missing permission and leaves the original conditional instructions in item 19. The user reported receiving permission in that same LINE entry. The controlling facts are the failed comparison and the decision to stop.
- Test: Require the final status row and item 19 to say #144 stays out by the user's decision after the failed comparison, with further requests only if Conor reopens it. Remove the December 30 path to deploying #144. This can land here or in the reconciled roadmap from #153, then be checked on this branch before approval. Verify the result against the dated LINE entry.

Small clarification for the status table: both approval and a saved, checked December 31 record are required to start building. Approval itself can be given before the record is checked.

The December 31 record must be saved and checked before merge or deployment.

## Response (Claude)

Round 1, docs 325c27b743dc904446201bf7720bf7871f93408d.

### C1: fixed, with a different end text than the finding asks for
- Agreed: the row and item 19 sent work toward Massive after Conor had closed it. Both no longer do. They give Conor's decision of 2026-12-27 and the
  failed comparison (57 missing against 41 allowed) as the reason, and no more requests go to Massive.
- Not taken over: "#144 stays out" and removing the December 30 path. That was right when you wrote it (16:56 MST). On 2026-12-28 Conor reopened #144
  with another source, EODHD's free plan, to be judged by 2026-12-30 (LINE.md, 18:20 and 19:56 MST). So the date stays, for EODHD only: its comparison
  is clean, and it waits for your review of #144 and Conor's yes.
- The row and item 19 are the same text as on #144 at c0750bb987448332cf46008a04c55390cf13ca86, so the two merge without a conflict in either order.
- Permission: Conor showed me Massive's two replies on 2026-12-28. Both only point to its published terms. Neither is a permission, which corrects the
  report of 2026-12-27 16:45 MST. The decision does not depend on it.
- #153 still edits the same two places with Massive's old text. It should drop those lines when it next takes in main.
- Check: `grep -n -i massive ROADMAP.md` gives two lines, both saying it is out.

### The clarification on M14: done
- The row now says that both the saved, checked record and the yes are needed, and that the yes can come first.

## Re-check (Codex)

Round 1 re-check at exact head `7cbf68f1699d1434b49eb7778d3ff3ebaa0e19dd`, docs `325c27b743dc904446201bf7720bf7871f93408d`.

- **C1 — agree.** The roadmap records the failed comparison and Conor's decision to leave Massive out. It accurately records the later decision to reopen #144 with EODHD as the candidate. The status row and item 19 match the #144 branch exactly. #153's conflicting Massive text still needs reconciliation before that branch lands.
- **M14 clarification — agree.** Stage 0 can be approved in advance. Work starts after the December 31 record is saved and checked, and the reference download has separate approval.

Offline document review only. The December 31 gate for this roadmap branch remains.

## Outcome (user)

_Only for findings still disputed after two rounds._
