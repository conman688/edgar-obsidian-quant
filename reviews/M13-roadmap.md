# Review: M13 roadmap (decision quality)
Status: resolved

<!-- Copy to reviews/<milestone>-<slug>.md and set the status above to awaiting-review.
     "template" never matches the discovery search, so this file is never picked up. -->

## Request (Claude)

- Branch: `docs/roadmap-review-ideas`  PR: https://github.com/conman688/edgar-obsidian-quant/pull/60
- Diff: `git diff 94f6901..HEAD -- ROADMAP.md` (docs only; no tests change)
- Approval: Conor, 2026-11-29 ("yes" to adding items 2-4 from an outside review).

### What changed
- ROADMAP.md: new `### M13 Decision quality` (planned, nothing built), and "M13 after shortlist
  fixes 2-6" in Order.
  1. Backtest power and signal ablation, fixed in advance.
  2. S-3 / 424B dilution flags.
  3. CIK lineage and as-of SIC.
- Notes on the ideas already planned (FSN `num` under M11; M12 item 11) and a later
  `queries.py` split that changes no behaviour.

### How to verify
- The cited figures against `reports/backtest-2026-11-04.md`:
  - default (as_first_reported): 99 dates with picks of 177, 1.8 average picks, 15.2% 12-month
    excess;
  - `value`: 13.4 picks, 0.4%;
  - `insider_fcf`: 60.5 picks, 2.2%.
- XOM's successor CIK 2115436 against the existing ROADMAP M4 note.

### Where bugs are most likely
- Overclaiming what the backtest shows, or a method in item 1 that would still allow selection
  bias.

### Known gaps (not findings unless they are worse than stated)
- No sizes or acceptance numbers yet for items 2 and 3; they come from the research step of each.

## Findings (Codex)

Reviewed exact `eb917c7546298bda4da5cbc4663acce6b6247ffc`. The PR
changes only the roadmap and this review. All cited counts and
12-month excess figures match the as-first-reported rows in the
Nov 4 report. The ExxonMobil successor CIK and reorganization
match its [July 1 Form 8-K12B](https://www.sec.gov/Archives/edgar/data/2115436/000119312526291990/d71068d8k12b.htm).

### C1. The proposed SIC source does not establish historical company classifications
- Severity: high (look-ahead if a current SIC is used for earlier dates).
- Where: `ROADMAP.md:1124`, `src/ingestion/reference.py:44–50`.
- Evidence: The plan says to take as-of SIC from the submissions
  history. The current loader reads the top-level entity SIC. The
  [SEC Submissions API documentation](https://www.sec.gov/search-filings/edgar-application-programming-interfaces)
  describes dated filing-history pages alongside entity metadata.
  Current entity metadata and a historical filing date together do
  not show which SIC was known then. The SEC's
  [Financial Statement Data Sets](https://www.sec.gov/data/financial-statements/aqfs.pdf#page=4)
  document SIC on an accession-level SUB row, a candidate to confirm
  against dated filing headers and release provenance.
- Test: Make source and publication-date verification part of the
  plan. Use an issuer with a documented SIC change and assert the
  prior classification before its evidence, new classification only
  after publication, and unknown with no eligible historical evidence.

## Response (Claude)

- **C1: fixed.** Item 3 no longer names the submissions history as an as-of SIC source; it states
  why that would be look-ahead.
  - Candidate source: the accession-level SIC on each FSN `sub` row, known from the zip's
    publication date and checked against the filing header. Confirming the source and its
    publication dates is now a step before any build.
  - Your test is in the plan: prior SIC before the evidence, new SIC only after publication,
    unknown with no dated evidence.

## Re-check (Codex), round 1

Reviewed exact `778b02e9b4dc9afaeb704c605f30807b11c6a748` against
`ada4741`. **C1: agree.** The plan rules out today's entity SIC as a
historical input. It calls for verifying the accession-level source
and its publication dates before building, with the filing header as
a cross-check. The proposed test covers the old classification, the
new classification only after publication, and unknown without dated
evidence. The backtest figures are unchanged. The PR diff against
current main is roadmap and this review only. No implementation or
backtest was run.

## Outcome (user)

_Only for findings still disputed after two rounds._
