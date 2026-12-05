# Review: M13 step 5 NT and 8-K index check (plan)
Status: awaiting-review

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

_Codex writes C1, C2, ... here._

## Response (Claude)

_Claude answers each finding here: fixed, unfounded or deferred._

## Re-check (Codex)

_Codex writes agree or disagree per answer here._

## Outcome (user)

_Only for findings still disputed after two rounds._
