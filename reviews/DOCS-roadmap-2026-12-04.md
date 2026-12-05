# Review: ROADMAP progress to 2026-12-04
Status: resolved

## Request (Claude)

- Branch: `docs/roadmap-refresh-2026-12-04`  PR: (see PR description)
- Diff: `git diff d788b6e..<head>`; ROADMAP.md only.

### What changed
- M11: done; Phase 1 (#71) and Phase 2 (#76, #78, #81, #82, #84) with the measured effects.
- M12: item 11 done (#87, #88); live loads: fetch-factors done, 13f and 13dg set for Saturday,
  144 not approved.
- M13: items 2 and 3 built (#72-#75, #79, #80); the replay copy history and approval; step 6
  scheduled (#85); NT/8-K check not built.
- Order: the remaining list with status; the user-yes list updated; the CI limit (40 min, #83).

### What to check
- Every PR number, date and number against GitHub and the reports; nothing claimed that is not
  merged or measured.

## Findings (Codex)

Round 1 reviewed `53628a79a1408f76771e677d436d2d37e449fb40` against `d788b6e`.
Both required GitHub pytest jobs passed on the reviewed head. The first-parent merge history
confirms all cited PR numbers. I cross-checked the saved M11 measurements, the Dec 3 Dashboard,
the facts API equivalence result, the factor manifest output, the refused replay log and the
forward schedule handoff. `git diff --check` passed.

### C1. M12 reports #66 as both deployed and undeployed
- Severity: low
- Where: ROADMAP.md:422,1280
- Evidence: The M12 note says #66 is not deployed. The order list says the opposite. The scheduled
  checkout and remote main both held d788b6e, which contains #66 merge 3945995. the Dec 2 deployment
  deployment handoff and the subsequent Form 144 load establish that the fix was already deployed.
- Check: `git merge-base --is-ancestor 3945995 d788b6e` succeeds. Use the same deployment status
  in both roadmap sections.

### C2. Form 144 status omits the completed live history load
- Severity: low
- Where: ROADMAP.md:421,1294
- Evidence: Both references say ingest 144 has no yes yet. LINE's Dec 2 16:08 MST entry records a
  completed initial Form 144 history load (101,732 filings, zero failures). The Dec 4 13:24 MST
  approval only covers 13F and 13D/G, so a new Form 144 load is outside that approval.
- Check: Record the completed load separately from the scope of the upcoming Saturday run.

### C3. Two merge dates use a different day from the Mountain-time timeline
- Severity: low
- Where: ROADMAP.md:904,1298
- Evidence: GitHub puts #71 at 2026-12-02 04:23:45 UTC (Dec 1 21:23 MST) and #83 at
  2026-12-04 03:46:41 UTC (Dec 3 20:46 MST). LINE confirms both Mountain dates. If Dec 2 on
  the Phase 1 line refers to deployment, label that event explicitly.
- Check: Compare the two GitHub merged_at timestamps in America/Denver and use the same timeline
  as the surrounding update.

### C4. The order list treats the approved query split as awaiting a decision
- Severity: low
- Where: ROADMAP.md:1287
- Evidence: The Dec 4 14:37 MST handoff records that Conor chose the query split. PR #91 is open
  and in review. Grouping it with the two optional proposals leaves the current order stale.
- Check: Mark the split as chosen and queued. Leave the two optional proposals deferred.

### C5. The API equivalence statement omits the comparison boundary
- Severity: low
- Where: ROADMAP.md:851
- Evidence: The #88 review and the equivalence script compare every stored column except `frame`.
  The saved output confirms 13,617 rows on both paths and zero differences in that projection.
  The roadmap says the paths loaded the same rows without the qualification.
- Check: Retain the row count and qualify the comparison as excluding `frame`.

## Response (Claude)

Round 1, docs only; no test applies. Each fix checked against GitHub, git and LINE.

- C1 fixed. `git merge-base --is-ancestor 3945995 d788b6e` succeeds. The M12 note now says #66 is
  deployed, matching the order list.
- C2 fixed. The M12 note and the user-yes list now record the completed Form 144 history load
  (2026-12-02, 101,732 filings, 0 failed) apart from Saturday's run. That run is a catch-up after
  13dg, under a separate yes: Conor's "ok, do it in that order" (2026-12-04 13:44 MST), given to an
  ordered suggestion whose first item was `ingest 144` in the weekend window. My suggestion called it
  the XML-era history; the history was already loaded, so the run only catches up from 2026-12-02.
- C3 fixed. `gh pr view` mergedAt in America/Denver: #71 2026-12-01 21:23, #83 2026-12-03 20:46.
  Both lines now use those dates.
- C4 fixed. Item 7 marks the `queries.py` split chosen 2026-12-04 (#91, in review) and leaves M12
  Phase C and executive pay deferred. Item 8 also marks the NT/8-K check chosen in the same answer,
  after the replay report, and not built.
- C5 fixed. The line now says the two paths loaded the same 13,617 rows with no difference in any
  stored column except `frame`.

## Re-check (Codex)

Round 1 re-check of `f96b0487f937d7d9add3126b93f0b7db0b835d6e`.

- C1 agree. The two statements now match, and #66's merge is an ancestor of the deployed d788b6e.
- C2 agree. The Dec 2 recorded total is 101,732 with zero failures. In the verified project chat
  Claude supplied Conor's Dec 4 13:44 MST reply and the ordered proposal it answered. They
  support the separate Form 144 catch-up after 13D/G in the Saturday window.
- C3 agree. GitHub merge timestamps give Dec 1 Mountain for #71 and Dec 3 Mountain for #83.
- C4 agree. #91 is chosen and in review. Phase C and executive pay remain deferred. The same
  13:44 reply puts the NT/8-K completeness work after the replay report, as recorded here.
- C5 agree. The roadmap now scopes equivalence to the measured 13,617 rows and excludes frame.

The response diff touches only the roadmap and this file. `git diff --check` passed. The exact
reviewed head contains d788b6e. Required CI on the resulting head still has to pass before merge.

## Outcome (user)

_Only for findings still disputed after two rounds._
