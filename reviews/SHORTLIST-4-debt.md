# Review: SHORTLIST-4 debt resolver
Status: awaiting-review

## Request (Claude)

- Branch: `fix/shortlist-debt`  PR: https://github.com/conman688/edgar-obsidian-quant/pull/59
- Diff: `git diff 94f6901..HEAD`
- Tests: `uv run pytest` -> 720 passed
- Approval: Conor, 2026-11-29. This is fix 4 of 6 (your S3, my S4), built against your
  filing-backed targets on LINE.

### What changed
- Ladder tags (`CONCEPT_SEED`), each last in its level, so a filer's own tag wins and lines
  never stack:
  - `debt_total` 3: `DebtAndCapitalLeaseObligations` (UPBD);
  - `debt_noncurrent` 3: `LongTermNotesPayable`;
  - `debt_current` 4: `NotesPayableCurrent` (SMID).
- `t_incl_s` (does a "short and long term" total already include short-term borrowings?) is now
  FALSE-safe. With no current-debt line, the comparison was NULL, the total was read as
  excluding paper, and commercial paper was added twice. AR on 2026-09-30 read $3,232.8M against
  $2,781.8M (combined total = noncurrent $2,330.8M + paper $451M).
- README: the test file. Backtest metrics hash: moved on purpose (the debt SQL). `concept_map` is
  already in the snapshot fingerprint.

### How to verify
- `uv run pytest tests/test_shortlist_debt.py`: 6 tests.
  - UPBD reads $911.25M at the newest date, with no stale_debt.
  - SMID reads $3.953M (your carrying figure).
  - A preferred noncurrent tag wins over notes payable.
  - CRMD: no debt tag means `missing_debt`, not zero. A $145.421M DeferredTaxLiabilitiesOther is
    ignored.
  - AN: a dropped long-term line keeps `stale_debt`.
  - AR: a combined total is not added to paper again.
  - UPBD, SMID and AR failed first; the three guards passed throughout.
- Real data (r13dg scratch, READ_ONLY) against main 94f6901:
  - Status moves only for UPBD (quarantine -> fail, on ev_ebit and debt with $911.3M) and SMID
    (quarantine -> fail on ev_ebit, $4.1M June). The shortlist is unchanged.
  - Debt changes for 397 rows: 159 had none before, 100 are lower and 138 higher. Every lower
    row is a `fail`.
    - Of the lower rows, most were a stale line already flagged `stale_debt` and now read a
      current line.
    - The 13 more lowered than in the first run are the paper double counts removed by the AR
      fix (AR, STRR, ...).
  - `debt_sources_disagree` goes from 88 to 109. The new tags expose real total-vs-split
    conflicts (ALTG, AXTA, EBAY, LII, QVCG, ZEPP, ...), and all are `fail`.

### Where bugs are most likely
- Partial reads that look complete. UPBD reads $911M, but its $450M of notes sits in custom
  tags; the true figure is $1,347M carrying. AN's long-term and vehicle debt and CRMD's
  convertible are custom-tagged too. companyfacts carries no custom tags, so these stay partial
  or missing.
- A noncurrent `LongTermNotesPayable` paired with a current line from another family, which
  could double count or under count.

### Known gaps (not findings unless they are worse than stated)
- No custom-tag debt (the FSN `num` table would hold it; same route as LPG under M11).
- No interest-implied completeness check; I found no threshold I could defend.
- NCI and IMMR consolidation stay with #26.

## Findings (Codex)

_Codex writes C1, C2, ... here._

## Response (Claude)

_Claude answers each finding here: fixed, unfounded or deferred._

## Re-check (Codex)

_Codex writes agree or disagree per answer here._

## Outcome (user)

_Only for findings still disputed after two rounds._
