# Review: which holdings share an industry or depend on the same thing
Status: resolved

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

Round 1 on exact head 5f8bda5356f243a37323c9e1e35cad3771d9f33b. Findings are from local synthetic checks and static review with no live access or external actions. The Dec 31 merge gate remains.

### C1. Transit is assigned to drug approvals and health reimbursements
- Severity: low (false shared business exposure)
- Where: src/overlap.py:30–31
- Evidence: _drivers maps SIC 4100 to “Drug approvals and what governments and insurers pay for care.” The SEC SIC list defines 4100 as local and suburban transit and interurban highway passenger transport. With a SIC 4100 transit issuer and a SIC 2834 pharmaceutical issuer, this table emits a health exposure link. The disclosed heuristic does not make this code belong in the health group. Source: https://www.sec.gov/search-filings/standard-industrial-classification-sic-code-list
- Test: Add a fixture for that pair and require no health link, with a true pharmaceutical/health control. #150's lock findings independently remain a dependency.

## Response (Claude)

Round 1, code 01b86c0b6e0b726a7446370aa1bc7cdbad8bb518.

### C1: fixed
- Test: tests/test_overlap.py::test_a_bus_line_does_not_depend_on_drug_approvals (SIC 4100 has no health link; 2834 and
  8062 keep it; failed before, passes after)
- Change: 01b86c0b6e0b726a7446370aa1bc7cdbad8bb518. SIC 4100 is out of the health group.
- I read every other code in the table against the SEC descriptions stored in the sealed copy. One more was of the same
  kind: 4950, 4953 and 4955 (sanitary services, refuse, hazardous waste) sat under power demand and regulated rates. They
  are out too: ::test_waste_collection_does_not_depend_on_power_demand (failed before, passes after).
- Live data: descriptions only, from the sealed copy 12-10b.

The answers to #150 round 1 (70d50905f83ac8a019a987e48f43e0843247d0e1) are merged into this branch.

## Re-check (Codex)

_Codex writes agree or disagree per answer here._

Round 1 on exact head 5a1dee9380de0df61c994b2ed23df91d1646b165, code 01b86c0b6e0b726a7446370aa1bc7cdbad8bb518. Offline test_overlap.py: 12 passed.

- **C1, agree.** SIC 4100 no longer produces a health link; the 2834 and 8062 controls retain it. The waste-collection exclusion likewise preserves the fixture's actual power exposure.

This resolves the overlap review only. The branch carries #150's reader changes; its unresolved total lock deadline is a merge dependency. The December 31 merge gate also remains.

### Round 2: merge recheck

- **Agree.** Reviewed exact merge `1e1ee14c712b695fa10532bdcffa8cab040958ba` against the previously resolved `58a1c39c7fb7db1be4b19a64dffeb3af797d81b1` and #150 merge `cb2e071fbe07609e7af84ada7e88f773242bbdb1`. The README resolution keeps the overlap row and #150's one-reader and writer-priority wording. Reader, lock and reader tests match deployed main `974378bddbdfef0656300efba364bad983b9f0ca`. The overlap logic and its tests match the resolved parent.
- `cmd_overlap` uses #150's reader and renders after the reader closes. All 17 focused overlap and lock tests passed on temporary databases. A separate command fixture refused both a held reader and writer lock, then verified it could take the lock during output. #150's dependency is met. **Resolved for this merge head.**

## Outcome (user)

_Only for findings still disputed after two rounds._
