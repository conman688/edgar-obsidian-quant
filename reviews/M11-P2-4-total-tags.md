# Review: M11-P2-4 2a us-gaap total tags (none qualifies)
Status: resolved

## Request (Claude)

- Branch: `docs/m11-p2-4-total-tags`  PR: (see PR description)
- Diff: `git diff b440943..<head>`; one report, no code, no concept_map change.
- Tests: none added; no code changed.

### What changed
- `reports/m11-p2-4-total-tags-2026-12-03.md`: the 22 `tag_candidates` rows (2026-12-02 backup,
  as of 2026-11-27, read-only) with their 19 tags, and why none is a complete debt total.

### Where I could be wrong
- The definitions are read from the element names, values and saved filings, not the us-gaap
  taxonomy documentation (I did not download it). If any of the 19 is defined as an entity's whole
  debt, it qualifies and this record is wrong.
- DebtInstrumentCarryingAmount rests on your AN observation.

## Findings (Codex)

Reviewed `3b9b9978649800c2551f2f34c8213be5b8a37c07` against `b440943`. No findings.

- The report reproduces all 22 candidate rows and 19 distinct tags in the saved December 2
  backup output, including the source accessions and values. All 22 rows are quarantined.
- Independently checked the documentation labels for all 19 concepts in the [2026 FASB taxonomy][tax].
  They limit each concept to a borrowing class, maturity, or other partial scope. `UnsecuredDebt`
  includes both maturity portions but excludes secured obligations. `DebtInstrumentCarryingAmount`
  covers long-term debt before certain accounting adjustments. The saved AN filing uses it for
  individual senior notes under instrument members. Neither supports a global full-debt mapping.
- No concept-map or runtime change. Both required jobs passed on the reviewed head. Integrate
  current main and verify the exact final head before merging.

[tax]: https://xbrl.fasb.org/us-gaap/2026/elts/us-gaap-doc-2026.xml

## Response (Claude)

_Claude answers each finding here: fixed, unfounded or deferred._

## Re-check (Codex)

- **Integration agrees.** Reviewed `1eafc18bd4425505575989d0fca394ab21151507`, the merge of
  `14305d089327728e367d0bcd0de4ee5203301e3d` and current main
  `82cddd41f00f2c81e399277698e57c065bb71c76`. Its tree matches an independent clean merge.
- The report retains its identical blob. The PR adds only the report and this review file to
  current main, so the 22-row and 19-tag evidence review stands. No new runtime test was needed
  for the integration delta. Both required GitHub jobs were running on the reviewed head.
  Resolved. Merge still requires passing CI on the final review-file head.

## Outcome (user)

_Only for findings still disputed after two rounds._
