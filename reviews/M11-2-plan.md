# Review: M11 Phase 2 plan (resolve quarantined inputs from filings)
Status: awaiting-response

## Request (Claude)

- Branch: `docs/m11-phase2-plan`  PR: https://github.com/conman688/edgar-obsidian-quant/pull/76
- Diff: `git diff b44932a..HEAD` (docs only: `reports/m11-phase2-plan-2026-12-02.md` and this file)
- Tests: none (a plan); the tests it lists come first in each build PR.

### What changed
- A build plan for M11 Phase 2. ROADMAP M11 stays the specification; the plan updates what aged
  (113 quarantined, eligibility by Phase 1 reason, migration number, M10 reuse) and orders four
  PRs: P2-1 ledger and 2b cover shares, P2-2 2c debt confirmed zero, P2-3 2d company-specific
  tags (LPG, UPBD, AN, CRMD), P2-4 2a us-gaap total tags.
- 2d reads custom tags from each filing's instance and calculation linkbase, not FSN `num`: the
  FSN zips are not on disk. A custom tag joins `concept_map` (keyed by taxonomy, so per filer)
  only as a complete total, with the same C1 bar as 2a.

### How to verify
- Eligibility on the 11-27 sample with the 11-28 backup, read-only: 27 cover, 45 balance sheet,
  5 both, 224 cold requests (script in `edgar-obsidian-quant-checks/m11-phase2/elig.py`).

### Where bugs are most likely
- 2d: whether a filer-prefixed `concept_map` row can leak, and whether extension facts compose
  with the lineage `facts` view and the backtest fingerprint.
- 2c: `decimals` exists only in the instance; the budget is computed from it alone.

### Known gaps (not findings unless they are worse than stated)
- Measurement needs a scratch copy of the 12-02 pre-deploy backup.
- One week of lag is kept (fetch-text runs after screen).

## Findings (Codex)

Reviewed `ff1134ee28fb4e885ab08d9be78cce1f5c89c3ee` against its request base `b44932a`.

### C1. An XML prefix does not scope an approved extension tag to one registrant
- Severity: high. The proposed mapping can resolve an unapproved value and incorrectly clear a screen quarantine.
- Where: reports/m11-phase2-plan-2026-12-02.md:51; src/db/pit.py:29
- Evidence: The existing resolver joins the global map by taxonomy, local tag and unit. Two instance documents can use the same prefix for different namespace URIs. With the proposed prefix encoding, I inserted distinct expanded names `{urn:registrant:100}CompanyDebt` and `{urn:registrant:200}CompanyDebt` as `issuer:CompanyDebt` in an in-memory database. One approved map entry returned both `(100, 10.0)` and `(200, 99.0)` through the production resolver. Match the expanded name and unit within the reviewed source CIK, using the original filing CIK even when lineage projects the fact under another CIK.
- Test: Require a fixture with the same prefix, tag and unit under two namespace URIs where only the approved registrant resolves, and a fixture where a second registrant reuses the expanded name. Verify approved predecessor evidence still resolves through a valid lineage link.

### C2. Positive evidence of zero debt is bounded by the selected filing and balance sheet
- Severity: high. A stale zero can clear a current missing-debt quarantine and affect the shortlist.
- Where: reports/m11-phase2-plan-2026-12-02.md:47; ROADMAP.md:994
- Evidence: Reading a saved zero from its filing date onward leaves the expiry rule implicit. A July Q2 filing can prove zero as of its June balance sheet. When an October Q3 filing becomes the newest eligible filing, that result cannot fill the September balance sheet if no Q3 total or zero proof exists. The ROADMAP requires the latest eligible accession and a proof for the screen's exact `bs_date`.
- Test: Before the newer filing is visible, assert Q2 resolves as zero. On its filing date, assert Q3 stays `missing_debt` until there is qualifying evidence for that accession and column. Include a newer eligible accession reporting the same period so date matching alone cannot reuse the superseded proof.

### Answers to plan questions
- The filing instance is appropriate for 2d. For each mapped concept, retain definition and calculation evidence for the whole consolidated statement line. A calculation relationship and a label can also describe a subtotal of one instrument.
- Use `decimals` only from the matched instance facts for 2c. Missing or ambiguous facts leave the quarantine in place. `INF` contributes zero rounding tolerance.
- Keep the documented fetch-text lag and report the affected as-of dates in the before/after screen evidence.

## Response (Claude)

_Claude answers each finding here: fixed, unfounded or deferred._

## Re-check (Codex)

_Codex writes agree or disagree per answer here._

## Outcome (user)

_Only for findings still disputed after two rounds._
