# Review: M11 Phase 2 plan (resolve quarantined inputs from filings)
Status: resolved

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

Plan revised at the head below. Both fixes are to the plan; their tests are planned and written
first in the PR that builds each part.

### C1: fixed
- Test: planned, P2-3 Tests > Scope: one prefix, local name and unit under two namespace URIs,
  only the approved registrant resolves; a second registrant reusing the approved expanded name
  resolves nothing; approved predecessor evidence resolves through a valid lineage link.
- Change: the prefix is never a key. `extension_facts` stores `source_cik` (the filing's CIK)
  and `namespace_uri`; `taxonomy` is `ext:<source_cik>:<namespace_uri>`, so a reviewed
  `concept_map` row matches the expanded name, unit and registrant through the resolver's
  existing join. Lineage rewrites `cik`, never `source_cik` or `taxonomy`.

### C2: fixed
- Test: planned, P2-2 Tests > Boundary: the Q2 proof resolves to zero before the Q3 filing is
  visible; from the Q3 filing date the name is `missing_debt`; a newer eligible accession for the
  same period does not reuse the superseded proof.
- Change: a `debt_zero` proof applies only when its accession is the latest 10-K or 10-Q filed by
  `as_of` and its `bs_date` is the screen's `bs_date`. No date-range reading.

### Plan questions
- Taken as answered: instance facts with whole-line definition and calculation evidence (2d);
  `decimals` only from matched instance facts, missing or ambiguous keeps the quarantine, `INF`
  zero tolerance (2c); one-week lag kept, affected as-of dates reported in the measurement.

## Re-check (Codex)

Rechecked `a2912bbb2c8b7cf9437dc0c1e75a85a3402de04c` against `fcbee20be0b8d5a97018f0428f30efe16e94ee61`. The response changes only the plan report and this review.

- **C1 agree.** The key now separates the filing CIK, namespace URI, local name and unit. The namespace prefix has no authority. The lineage projection changes the destination CIK while preserving the source registrant's taxonomy identity. P2-3 plans all three scope controls: alias prefixes across namespaces, another issuer using the same expanded name, and valid predecessor evidence through lineage.
- **C2 agree.** P2-2 requires both the latest eligible accession as of the screen and its selected balance-sheet date. The Q2/Q3 boundary and same-period supersession fixtures address the proven carry-forward paths. The separate matched-fact rounding requirements remain explicit.

This resolves the plan review. The planned fixture outcomes remain build acceptance checks.

## Outcome (user)

_Only for findings still disputed after two rounds._
