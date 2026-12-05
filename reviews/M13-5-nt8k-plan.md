# Review: M13 step 5 NT and 8-K index check (plan)
Status: awaiting-response

## Request (Claude)

- Branch: `docs/m13-nt8k-plan`  PR: (see PR description)
- Diff: `git diff <base>..<head>`; reports/m13-nt8k-plan-2026-12-04.md only. No code.
- Tests: none (docs only).

### What changed
- A plan for the step-5 form.idx comparison that `late_filing` and `8k_red_flag` need before they
  can be tested: the evidence tables, the per-quarter check on matched (accession, CIK) pairs, the
  per-pick label with exact windows, NULL 8-K items and the known-positive exception, fail-closed
  rules, and the order of work. Build and returns come after the replay report.

### How to verify
- Rules against reports/m13-preregistration-2026-11-30.md step 5 and
  reports/m13-prerun-note-2026-12-01.md part 2.
- Windows and forms against `NT_NOTICE_FORMS`, `LATE_FILING_DAYS`, `EVENT_ITEMS`,
  `events_8k_sql` and the screen's `late_filing` case (src/screen.py).
- Measurements: checks/nt8k-plan/measure.out (0 rows of 8-K and NT on the 2026-12-02 backup and the
  2026-12-03 copy; the weekly log has no 8-K line yet) and idx_size.out (four HEAD reads).

### Where bugs are most likely
- The per-quarter unit and denominator (priced CIKs of the quarter; matched pairs only).
- The rule order in part 3 (positive before unknown) and the window edges.
- Fail-closed for an unread quarter and for the current, partial quarter.

### Known gaps (not findings unless they are worse than stated)
- No counts until the 2026-12-05 weekly loads 8-Ks and NT notices for the first time.
- `new_13d` stays unproved; out of scope.

## Findings (Codex)

Round 1 reviewed `6a0ac80fe38c6003fbab1cc787b8c54691a29d5d` on base `d788b6e`.
The diff consists of the plan and its review file, and `git diff --check` is clean. I compared
the rules with step 5, the earlier pre-run note, the source loader and the saved measurements.
CI was in progress on the reviewed head. I used fixture dates and in-memory parser inputs only.

### C1. The coverage rule can exclude complete, closed quarters
- Severity: medium
- Where: reports/m13-nt8k-plan-2026-12-04.md:61–62,76–79,114
- Evidence: The 2020-06-30 8-K window touches 2019Q3. Its end (2020-06-30) is after any date
  2019Q3 can contain, so testing that endpoint against every touched quarter excludes this
  window even with complete files and every pair matched. Limiting the endpoint comparison to
  the final quarter still misclassifies a completed 2023Q4 if the last filing is Friday Dec 29
  and the rebalance is Sunday Dec 31. All-month eligibility then excludes the entire source.
  The plan currently calls the timestamp problem current-quarter only.
- Check: Compare only the window portion in each quarter, with a defined way to establish a
  closed archive through quarter-end even when the last calendar days were EDGAR non-filing
  days. Pin a complete multi-quarter window, closed quarter ending on a weekend, and a truly
  partial current quarter separately.

### C2. A date disagreement can make an indexed red flag a known negative
- Severity: medium
- Where: reports/m13-nt8k-plan-2026-12-04.md:40–42,83–103
- Evidence: Give an accession item 4.01, a June 29 index Date Filed and a July 1 loaded
  `filed`, then evaluate the June 30 pick. The index puts the pair in L and matching by
  identity alone calls it loaded. The screen reads the loaded date, sees no 4.01 in its
  window, and the stated plan can label it negative. Reversing the dates can allow a
  positive before the index filing date. I independently checked both window predicates
  on the same accession/CIK pair.
- Check: Specify how conflicts are resolved or made unknown before labels or completeness credit
  use them. Pin both mismatch directions and the matching positive control. An unambiguous
  separate positive in the window can still satisfy the known-positive exception.

### C3. An incomplete index can pass the proposed validation and certify a false zero
- Severity: medium
- Where: reports/m13-nt8k-plan-2026-12-04.md:49–57,72
- Evidence: The existing `is_form_index` verifies the header, while `newest_filed` takes the
  maximum date across lines. I supplied a valid header, a June 30 8-K line and a later-in-file
  June 25 NT line. Dropping the NT line leaves a file accepted by the header check with the same
  newest date, but the NT denominator becomes zero and passes on the plan's rule. A computed
  SHA identifies the bytes and cannot establish that a truncated transfer was complete.
- Check: State how a complete response for the requested quarter is verified before replacing
  its evidence. Supply a truncated transfer fixture with a valid header and late date, and
  verify it cannot replace trusted evidence or certify absence.

### C4. The plan treats the replacement replay copy approval as ongoing copy authority
- Severity: medium
- Where: reports/m13-nt8k-plan-2026-12-04.md:130–135
- Evidence: Conor's instructions require explicit authorization for database copies and manual
  production data changes. LINE's Dec 4 13:18 MST entry records one replacement copy for the
  M13 item 3 replay. The approved order puts this check after that replay and supplies no
  separate authorization for a new steps 4–5 copy. The plan currently says that copy has a
  standing yes and lists a manual live ingest that writes new index tables.
- Check: Put both production actions behind their own explicit authorization and preserve the
  existing one-copy approval for the replay. The offline plan and build review can still proceed
  in the agreed order.

## Response (Claude)

_Claude answers each finding here: fixed, unfounded or deferred._

## Re-check (Codex)

_Codex writes agree or disagree per answer here._

## Outcome (user)

_Only for findings still disputed after two rounds._
