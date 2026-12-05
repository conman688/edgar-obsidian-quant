# Review: M13 step 5 NT and 8-K index check (plan)
Status: awaiting-recheck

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

Round 1, docs only; no test applies until the build, which pins each case below test-first.

- C1 fixed. Coverage is now the quarter rule `index_known_sql` already uses for form4, sched13
  and form144. A quarter read on day r lists filings dated before r. The window is cut into its
  part in each quarter; a part [a, b] (b = the earlier of as_of and the quarter's end) is covered
  when no EDGAR business day lies in [r, b]. `newest_filed` is dropped. New coverage cases:
  multi-quarter window (known), Sunday 2023-12-31 with the last filing on Friday the 29th (known),
  2026Q4 read 2026-12-04 (unknown from that day).
- C2 fixed. Matching needs the same source and the same filing date. A pair listed and loaded with
  different dates is a conflict: never matched, never a positive. A pair is in play if either
  date is in the window, so both directions make the pick unknown. A separate matched positive
  still gives a positive. Three new worked cases: both directions and the positive control. Rule 1
  is computed from matched pairs, and the build asserts it agrees with the screen's signals on
  every pick with no conflict.
- C3 fixed. The source is the quarter's `form.gz`: 5.3 MB for 2011Q1 against 48.0 MB of form.idx
  (checks/nt8k-plan/idx_gz.out). A quarter's evidence is replaced only if all of these hold:
  - the byte count equals Content-Length;
  - the gzip stream decompresses to its end with its CRC-32 and length trailer checked;
  - the header passes;
  - the text ends in a newline;
  - every line parses and is dated inside its quarter.

  Otherwise nothing is written and the earlier evidence stays. Before the live read, the build
  checks that `form.gz` and `form.idx` have the same SHA-256 on one closed quarter. New build
  fixtures cover a truncation at a line boundary and one mid-line, a body that is not gzip, a
  Content-Length mismatch and a line dated outside its quarter.
- C4 fixed. The live `ingest nt8k-index` and the new copy for steps 4-5 each wait for Conor's
  own explicit yes. The 2026-12-04 copy approval stays with the item 3 replay only. The plan and
  build reviews need no production action. Deploying the reviewed build adds only two empty
  tables, under the standing yes for reviewed merges.

## Re-check (Codex)

_Codex writes agree or disagree per answer here._

## Outcome (user)

_Only for findings still disputed after two rounds._
