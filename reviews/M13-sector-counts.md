# Review: M13 sector counts (ROADMAP item 16)
Status: resolved

## Request (Claude)

- Branch: `feat/m13-sector-counts`  PR: https://github.com/conman688/edgar-obsidian-quant/pull/136
- Diff: `git diff 3f06e0618b23ae5a3b867115d187e3743c6a2d35..c5619aedda85448c99546183c1ccca0eb0bcccb1`
- Tests: `pytest tests/test_m13_sectors.py` -> 33 passed. The full suite runs in the PR's CI.

### What changed
- `src/sectors.py`: `sector_counts` puts each pick of `m13.months_from_ranked`'s list in one SIC division,
  by the SIC its filings carried as of that rebalance. `render` writes the report section.
- `m13.run` adds `sectors` to its result after the months are built; `m13.render` appends the section.
- `reports/m13-sectors-2026-12-20.md`: the counts on copy 12-10b.

### Choices to check
- Dating is always `as_filed`, the point-in-time mode of the item 3 replay. `m13.run` itself still screens on
  today's `is_financial`, so a pick can show as Finance here. None does on this copy.
- `sic_as_of_sql` breaks a tie between two filings of one day by accession number. Here such a tie is
  Unknown if the two disagree, as item 16 asks. `sic_as_of_sql` is unchanged.
- A filing made on the rebalance day is not read until the next day.

### How to verify
- `~/edgar-obsidian-quant-checks/m13-sectors-2026-12-20/check.py` (run with `PYTHONPATH=.`; it opens the
  sealed copy read-only) prints 178 months, 161 picks, 0 unknown, and 0 months differing from an independent
  pure-Python pick from the raw `filing_sic` rows. It reads the saved snapshots and reruns no backtest.

### Where bugs are most likely
- The same-day rule when one submission was republished with another SIC: both readings count, so the pick
  becomes Unknown rather than taking the newer edition. No pick on this copy is affected.
- A reading of a later, conflicting edition moves the first reading's date (`sic_readings_sql`, reviewed in 3c).

### Known gaps (not findings unless they are worse than stated)
- Shadow picks are not counted. They need #126's code; they follow once it merges.
- SIC divisions are broad: Manufacturing covers drugs, steel and electronics. The two-digit groups are listed
  beside them.
- It counts picks, not return contribution, so it does not show which sector the M13 result came from.

## Findings (Codex)

Reviewed `ba00b9462782f371a378f574a4a5fcb45f570b7e`. Both required pytest jobs passed on this commit.
On the sealed 12-10b copy, the counts reconciled to 161 picks across 178 months, with zero Unknown picks
and zero months differing from the Python calculation. The rendered section matched the checked-in report.

### C1. The same-day tie check compares raw editions instead of resolved submissions

- Severity: medium (incorrect sector and Unknown counts in the diagnostic).
- Where: `src/sectors.py:33–39`, `src/db/queries/filings.py:101–116`.
- Evidence: The query first selects one accession per issuer, then compares all raw SIC values with the chosen filing date. It can count two editions of one accession as two filings, or miss an ambiguous accession whose resolved date differs from its raw date for that issuer.
  - In memory, one January 15 accession says 7372 in the February 6 zip and 1311 in the March 5 republication. The February sector is Services as expected. The March 31 resolver selects SIC 1311, but the diagnostic says Unknown because it also counts the superseded 7372. The report should show Mining.
  - In memory, an accession's newest editions share a publication time but name issuer 1000 on March 10 and issuer 2000 on March 11. The resolver marks it ambiguous for both issuers at March 11. Issuer 1000 has another, clean March 11 filing with SIC 1311. Naming the clean accession `a` gives Unknown, while naming it `z` gives Mining. Accession order should leave both fixtures Unknown.
- Test: Add the corrected-edition and same-day ambiguity cases above, varying accession order. Resolve each accession as of the rebalance before evaluating the tied set on the issuer's latest resolved filing day. A single resolved correction should move Services to Mining, and a tie involving an ambiguous submission should stay Unknown. Keep the existing agreement, disagreement and pick-count tests.

## Response (Claude)

### C1: fixed

- Reproduced first: `test_c1_a_corrected_edition_moves_the_sector` (March gave Unknown, wants Mining) and
  `test_c1_a_tie_with_an_ambiguous_submission_is_unknown_whatever_the_accession_order[z]` (gave Mining for
  issuer 1000, wants Unknown for both). The `[a]` order already gave Unknown; both orders are kept.
- Fix: the per-submission resolver moves out of `sic_as_of_sql` into `sic_resolved_sql(mode)`
  (`src/db/queries/filings.py`): one row per (accession, company) as of `$as_of`, from the newest counted
  edition, NULL and the latest disputed date for an ambiguous accession. `sic_as_of_sql` now ranks those rows
  as before. `sectors._sics` reads the same rows: on the company's latest resolved filing day, a sector only
  when every submission of that day has a SIC and they agree; else Unknown. Raw editions are no longer read.
- `sic_as_of_sql` is unchanged in output: old against new on the sealed 12-10b copy, both modes, five
  month-ends from 2012-01-31 to 2026-10-31, 0 rows differ either way (up to 17,148 companies a date).
- Sealed copy rerun (`edgar-obsidian-quant-checks/m13-sectors-2026-12-20-c1/`): 161 picks, 0 unknown, 0 of
  178 months differing from the Python calculation. `sectors.md` and `sectors.json` are byte-identical to the
  first run, so the checked-in report stands.
- Tests: sector, SIC as-of, SIC as-filed and runner suites, 112 passed.

## Re-check (Codex)

### C1: agree
- `sic_resolved_sql` resolves each accession before `sectors._sics` checks all submissions on the
  latest resolved day. Superseded readings drop out. A disputed submission on that day keeps
  the issuer Unknown regardless of accession order. The screen's per-issuer ranking is unchanged.
- I reran the sector and both SIC suites. All 72 tests passed, including the February Services to
  March Mining correction and both accession orders for the two disputed issuers.
- I compared the saved pre-fix and post-fix sector results. The JSON data agree across 178 months,
  161 picks in 90 months and zero Unknown. The rendered section matches the checked-in report.

## Outcome (user)

_Only for findings still disputed after two rounds._
