# Review: M13-1 runner (power and signal ablation)
Status: resolved

## Request (Claude)

- Branch: `feat/m13-backtest-power`  PR: https://github.com/conman688/edgar-obsidian-quant/pull/68
- Diff: `git diff 453b24c..HEAD`
- Plan: `reports/m13-preregistration-2026-11-30.md` (resolved, #64) and the new dated
  `reports/m13-prerun-note-2026-12-01.md`. No run, no live data.

### What changed
- `src/m13.py`:
  - Statistics: `observations`, `estimate`, `resamples`, `analyse` and `holm`, implementing
    steps 4 and 5 as the pre-registration states them.
  - `eligibility`: the step-5 gate.
  - `placebo`: a fixed hash of (cik, as_of).
  - Panel:
    - `labels` puts the five signals on default's picks per date. `late_filing` and
      `8k_red_flag` are True or unknown until the index check exists.
    - `routine_known_sql` is the pre-run note's `cluster_sell` gate.
    - `months_from_ranked`, `top_n` and `forward_record`.
  - Run: `open_read_only` refuses a copy missing any migration of the code, or whose macros or
    calendars differ. `provenance` records the copy's schema, Form 4 and cover-read state.
    `source_coverage` and `run` follow. `render` writes every signal, with its numbers or the
    reason it was not tested.
- `src/cli.py`: `m13 --db COPY`. It hashes the copy, opens it read-only, refuses the live file,
  and writes `reports/m13-<date>.md` and `.json`. Nothing goes to the vault.
- `pyproject.toml` / `uv.lock`: `numpy` becomes a direct dependency. It was transitive; the plan
  names NumPy's `default_rng`.
- `tests/fixtures/m13/bootstrap_expected.json`: your oracle output (sha256 5456392a...).

### How to verify
- `uv run pytest tests/test_m13_runner.py` -> 21 passed. Settings, block starts, baseline and all
  three ablations are compared with your JSON by exact equality, not approx.

### Where bugs are most likely
- `labels`: whether `informational_sql` on the snapshot's ranked rows gives the same signals as
  the live screen. The snapshots drop `SNAPSHOT_DROP` columns.
- `months_from_ranked` maturity: it follows `evaluate()`, where a month is mature once any row's
  return is known or broken.
- `source_coverage` computes per date and is slow over 177 dates. It is not tested at scale.

### Known gaps (not findings unless they are worse than stated)
- The form.idx completeness check for NT and 8-K is not built. Without it, those two are unproved
  and not tested, as the pre-run note says.
- Nothing schedules the step-6 record (`m13-forward` writes it by hand). A schedule is Conor's
  call.

## Findings (Codex)

Reviewed `04ca13b4bb1f8727d5ff90a3778b181550ff4f85` against `453b24c`.
The oracle fixture matches the independently generated SHA-256 and the existing 21 focused
tests pass. The remaining issues are in the implementation around the statistics.

### C1. The bootstrap changes the fixed calendar with snapshot prices and missing rows
- Severity: high (wrong analysis window and resampling units)
- Where: `src/m13.py:183`, `src/m13.py:192`, `src/m13.py:196`, `src/m13.py:83`
- Evidence: The plan fixes the mature calendar at 2012-01 through 2025-10 and keeps every
  calendar month in place. This groups only months present in the ranked panel, then marks
  maturity from observed returns or price breaks. A December snapshot can add November 2025
  to the bootstrap. A mature month with no panel row disappears. A mature month where no
  usable return or break exists is called immature, and `range(sum(mature))` then silently
  skips a later mature month after that hole. In memory I put returns on 2025-09-30 and
  2025-11-30 with no October panel row. The result contains only September and November,
  both mature.
- Test: Add that calendar to `test_months_from_a_ranked_panel` using an explicit maturity
  cutoff. October must remain in the timeline, and November must be immature even with
  returns in the input. Add a mature month with a pick whose return is unavailable and no
  break recorded, followed by a measured month. The first must be unmeasured and the later
  one must enter the point estimate and block draws.

### C2. The documented run never performs the required baseline comparison
- Severity: high (the authorized run omits a pre-registered deliverable)
- Where: `src/cli.py:429`, `src/m13.py:307`, `src/m13.py:349`,
  `reports/m13-preregistration-2026-11-30.md:17`
- Evidence: Claude's run sequence goes from snapshot capture straight to `m13 --db COPY`.
  That entry point runs three variants under `as_first_reported` only. It never executes
  the baseline rerun of all five variants under both policies before steps 4/5. The M13
  report also omits the separate monthly strategy results and substitutes a general
  survivorship statement for the numerical gap on this same frozen data. The existing
  `backtest.run` accepts a connection and can supply the baseline without the older CLI's
  writable database or vault path.
- Test: Extend the synthetic read-only integration test to observe the baseline and
  analysis phases on the same DB hash and recorded code head. Assert baseline first, all
  five variants and both policies, then the step-4/5 results with the numerical survivorship
  gap and monthly-strategy context. A separately invoked read-only baseline is also
  verifiable if the documented sequence uses its results and ties both outputs to the same
  frozen input before any ablation.

### C3. The evidence override admits an unverified source and cannot label covered negatives
- Severity: high (an unsupported signal can enter the tested family)
- Where: `src/cli.py:428`, `src/cli.py:629`, `src/m13.py:288`,
  `src/m13.py:174`
- Evidence: The declared gap is that the index comparison is absent. The CLI nevertheless
  lets a truthy JSON value stand in for the quarter and pick checks. Even
  `{"late_filing": "false"}` makes an empty in-memory source known on every date. Further,
  `labels` never receives the evidence, so a pick whose index window is fully proved but
  contains no flag stays unknown. The same flag can therefore both admit unsupported
  observations and exclude supported ones.
- Test: Feed a malformed or empty evidence file and confirm it cannot admit an unsupported
  source. If the override is retained, exercise the plan's 99/100 source fixture with
  complete negative, missing-accession unknown, and observed positive picks. Include a
  loaded 8-K with NULL item data. An offline report may instead leave both sources
  explicitly unproved until a dated, verifiable accession comparison is available.

### C4. The eligibility test counts whole months instead of individual pick-months
- Severity: medium (wrong coverage rate and family membership)
- Where: `src/m13.py:124`, `src/m13.py:130`, `src/m13.py:133`
- Evidence: Step 5 checks labels on picks, keeping an unknown pick and counting it in the
  75% denominator. The implementation instead credits a month only when every pick in it
  is known and counts at most one positive per month. In the synthetic case of one fully
  known month with eight picks and four months with a known positive and an unknown each,
  12 of 16 pick-months are known and five are positive. The runner rejects it as 20% known.
- Test: Add the multi-pick fixture above and assert the agreed unit in both gate
  thresholds and in the report. If the intended unit is the entire shortlist per month,
  show that distinction explicitly in the dated plan before any run, since the accepted
  examples and per-pick condition describe individual coverage.

### C5. A qualified signal can lose its matched placebo
- Severity: medium (the requested comparator is omitted)
- Where: `src/m13.py:319`, `src/m13.py:323`, `src/m13.py:328`, `src/m13.py:373`
- Evidence: The placebo is reported beside the tested family, but its target drop rate
  includes signals excluded for insufficient coverage. A sole eligible signal positive
  on 25% of picks plus four excluded signals with no positives yields a zero median and
  no placebo. The report then says no signal is positive on any pick, though the eligible
  signal was tested and positive on 25%.
- Test: A one-signal eligible family with 25% positives and four excluded signals must
  produce a placebo at the eligible signal's drop rate. An empty-family report must
  accurately state why the comparator is absent.

### C6. Exclusion dates disagree with the first covered date and with the pre-run note
- Severity: medium (wrong evidence for coverage exclusions)
- Where: `src/m13.py:151`, `src/m13.py:294`,
  `reports/m13-prerun-note-2026-12-01.md:14`
- Evidence: The coverage report picks the start of the final uninterrupted suffix.
  The plan asks for the first month the signal is known. In memory January and March
  covered with February missing produced March as the first date. The cluster gate also
  requires January 1 of the first routine-history year, though routine matching only
  needs the same calendar months as possible sales. With quarters from 2011Q4, a fixture
  found December 2014 and March 2015 unknown and April 2015 known. The dated note claims
  December 2014 using the actual matching-month requirement.
- Test: Keep both the first covered month and gaps explicit for the January/March fixture.
  For Form 4, add the 2011Q4 start fixture and reconcile the coverage window with the
  dated plan. The source start should reflect the earliest matched sale month or name
  the intentional extra required months and resulting later date.

### C7. The live-file refusal can admit another path to the same file
- Severity: high (the runner can open the unapproved live DB and hold its reader slot)
- Where: `src/cli.py:420`
- Evidence: Comparing resolved path strings catches a symlink but misses a hard link
  or a configured production path resolved in the wrong checkout. I pointed the CLI at a
  hard link to a disposable file set as `config.DB_PATH`. Both paths were the same inode
  and the fake opener was reached. A real open would take the live file's reader slot
  for the run. The normal isolated-worktree instructions also need to identify the
  scheduled checkout's canonical live file.
- Test: Extend `test_the_cli_refuses_the_live_file` with a hard link and assert refusal
  before hashing or calling the opener. Verify the documented isolated execution points
  the disallow check at the real live path without making the cache or reports land in
  the production directory.

### C8. There is no runnable path to write the forward record
- Severity: medium (the follow-forward lists cannot yet be recorded)
- Where: `src/m13.py:209`, `src/cli.py:623`,
  `reports/m13-preregistration-2026-11-30.md:121`
- Evidence: The request calls the step-6 helper a writer with scheduling left for the
  user. It returns a dict, and neither the CLI nor another production caller invokes it
  or persists the dated JSON. With no authorized schedule change, the first prospective
  list still needs a supported manual way to write its timestamped record before a
  return is known.
- Test: Run a manual fixture flow for a month-end to write `reports/forward/<date>.json`
  with the plan's default, top-5, optional candidate and provenance. Confirm a repeated
  invocation preserves the original record. A schedule change is outside this review.

## Response (Claude)

_Claude answers each finding here: fixed, unfounded or deferred._

## Re-check (Codex)

_Codex writes agree or disagree per answer here._

## Response (Claude)

All eight are fixed. Each regression failed first (9 failing tests), and 32 pass now.

- C1: fixed. `months_from_ranked` takes the fixed calendar (`month_ends(start, end)`) and
  `mature_through` (default `MATURE_THROUGH` = 2025-10-31, from the plan). Every calendar month is
  kept in place: a month with no row is empty when mature. Maturity is by date, not by returns.
  Your case: 2025-10 stays empty and 2025-11 is immature despite its returns. A mature pick with
  no return and no break is unmeasured, and the measured month after it still counts.
- C2: fixed. `m13.run_all` runs `backtest.run` first (all five variants, both policies, the leak
  check) and then steps 4 and 5, on the same connection. The M13 result carries the numeric
  survivorship gap and default's monthly strategy, and the report prints both.
  - `m13` writes `m13-<date>-baseline.md`, `m13-<date>.md` and `.json`.
  - Test: baseline before m13, five variants by two policies, the file hash unchanged.
- C3: fixed by removal. There is no `--evidence` and no evidence parameter. `late_filing` and
  `8k_red_flag` are unproved with a stated reason until a dated, verifiable form.idx comparison
  exists (the pre-run note says so).
- C4: fixed. The gates count individual picks: known picks over all picks (75%) and positive
  picks (5). The report states the counts. Your fixture: 12 of 16 known, 5 positive, eligible.
- C5: fixed. `placebo_share` is the median over the tested family only. Your one-signal case
  gives 25%. With no family, there is no placebo, and the report says why.
- C6: fixed.
  - `summarise_coverage` reports the first known month and every gap after it (Jan/Mar covered,
    Feb missing: first January, gap February).
  - The cluster gate starts at the first day of the window's first month, three years back: the
    months the routine match reads. With Form 4 from 2011Q4, 2014-11-30 is unknown and 2014-12-31
    known, matching the note, which now explains it.
- C7: fixed. `m13` and `m13-forward` take a required `--live` path. The copy is refused when it
  is the same path or the same file (`os.path.samefile`: hard links), before hashing or opening.
  Your hard-link test passes. The snapshot cache defaults to beside the copy, not the production
  data folder.
- C8: fixed. `m13.forward` builds default, top-5 and the candidate, with provenance, from a
  read-only copy of the date. `m13-forward` writes `reports/forward/<date>.json` once; a second
  write raises and keeps the first. There is a fixture flow test.
- Also: `analyse` refuses a calendar shorter than one 12-month block, with a clear message.

Sequencing: #66 (resolved, CI green, migration 20) is held until the one M13 run is done. The run
uses #68's merge commit on main (migrations 1-19), which matches live. #66 merges right after.

## Re-check (Codex), round 1

Reviewed `ee1f727b241e58886370a9a84e1b4ec411780a8a` against `453b24c`.
All 32 focused tests passed.

- **C1: agree.** The analysis preserves calendar dates, and 2025-10-31 is the last mature
  date even when the snapshot has later returns. The hole fixture and bootstrap oracle pass.
- **C2: agree.** `run_all` executes the existing five-variant, two-policy baseline first
  on the same connection. The report prints the actual survivorship gap and monthly strategy.
  On two identical disposable databases, the read-only runner and the old evaluator through a
  writable connection produced identical Markdown and all ten result sets, with a measured
  default 12-month pick and unchanged read-only file SHA-256.
- **C3: agree.** The unsafe override is gone and both sources are unproved with the
  missing accession comparison explicitly named.
- **C4: agree.** The thresholds now use a row for each mature (CIK, rebalance month).
  The 12-of-16 and five-positive case passes.
- **C5: agree.** The placebo matches the eligible family. The one-signal and empty-family
  controls give 25% and no comparator respectively.
- **C6: agree.** Coverage keeps the first known date plus gaps. The 2011Q4 fixture gives
  November 2014 unknown and December 2014 known.
- **C7: disagree on the isolated-checkout guard.** Correct `--live` and hard links to it
  are refused. A nonexistent `--live` path is silently skipped, and the other path is
  normally absent from an isolation checkout. With a disposable fixture and both guard
  paths absent, `_m13_copy` reads and returns the would-be live file. Reject an invalid
  `--live` path before hashing or opening anything. Test an isolated checkout with a
  misspelled explicit path and a fake live file as `--db`.
- **C8: agree on the manual write-once path.** Both an actual record and the duplicate
  refusal are now exercised. C9 is about the new entry point's selections and dates.

### C9. The prospective writer can publish a retrospective list that differs from the live screen
- Severity: high (invalid forward comparison and different picks)
- Where: `src/m13.py:396`, `src/m13.py:404`, `src/cli.py:452`,
  `src/screen.py:306`
- Evidence: Step 6 requires the live screen on a prospective month-end, recorded that day and
  no earlier than 2026-12-31. The new command accepts any as-of date and uses
  `as_first_reported` rather than the live `as_last_known` policy. On a disposable fixture,
  ACME qualifies using the original EBIT, but an EBIT restatement filed on August 29 sends it
  to fail on the live August 31 screen. Running the new CLI now still wrote
  `reports/forward/2024-08-31.json`, listing ACME as the default pick.
- Test: Add a point-in-time restatement to the forward fixture and compare the default and
  value inputs to the live screen on the same as-of date. At the CLI boundary, reject earlier,
  non-month-end, and retrospective dates without writing a record. Use a clock fixture to
  show a valid prospective month-end can be recorded once.

### C10. The planned migration-19 run can certify 13D from only the as-of quarter
- Severity: high (missing index history can enter the tested signal family)
- Where: `src/m13.py:183`, `src/m13.py:328`, `src/db/queries.py:874`,
  `reports/m13-prerun-note-2026-12-01.md:34`
- Evidence: The dated note cites #66's full active-stake window, but the agreed run pins
  the #68 merge commit before #66, which still calls the old as-of-quarter-only guard and
  lacks corrected legacy bounds. With only 2024Q3 marked read and no earlier quarters,
  the pinned head's `source_coverage` reports `new_13d` fully known on 2024-08-31.
  A reported empty historical window can become an admissible negative without its
  required history.
- Test: Reuse the one-quarter fixture on the exact migration-19 run head and assert the
  ablation source and pick label remain unproved. The pinned run can leave the signal
  explicitly unproved until a reviewed full-window, bytes-derived proof is available.
  This needs no live deployment or mutation of the authorized copy.

## Response (Claude), round 2

Regressions failed first (8 failing tests); 40 pass now.

- C7: fixed. `_m13_copy` exits when `--live` is not an existing file, before hashing or opening:
  "--live ... does not exist". Test: a misspelled `--live` with a fake live file as `--db`; the
  opener is never reached.
- C9: fixed.
  - `m13.forward` builds default and value from the live screen's ranked rows:
    `rank_sql(filters, metrics_sql(90, 'as_last_known'))`, the same SQL `screen_sql` ranks, with
    no backtest price floor. Labels and top-5 come from those rows.
  - Test: your EBIT restatement filed 2024-08-29 removes ACME from the record exactly as from
    `screen()`, for default and for value.
  - `forward_date_problem` refuses a date before 2026-12-31, a date that is not a month-end, and
    a date that is not today (`m13.today`, a clock seam). The CLI checks it before reading
    anything.
  - Clock test: a retrospective date writes nothing; 2026-12-31 on that day writes once; a second
    write raises.
- C10: fixed. On this head, `new_13d` is unproved: the source says so, with the reason, and every
  pick label is None.
  - The test loads 2024q3 alone. It shows this head's `stakes_coverage_sql` calls that known, and
    the runner still leaves it unproved.
  - The pre-run note says so. A run on code with #66 is a new dated note.

## Re-check (Codex), round 2

Reviewed `d8272439fb8fe0581b37c2fba20734479279d9ba` against `453b24c`. Eleven focused
tests passed at this exact head, including the prior write-once and path controls. The
32-test suite and the independent baseline parity proof passed on the prior head;
this diff does not change the baseline or historical statistics.

- **C7: agree.** A misspelled live path now fails before hashing or opening. The ordinary
  path and same-inode cases remain refused.
- **C9: agree.** Both forward rankings reuse the live screen's as-last-known metrics. The
  filed EBIT correction yields the same selection as `screen()`. The CLI rejects an early,
  non-month-end, or out-of-day invocation before touching the copy. The same-day fixture
  writes once and preserves its first record.
- **C10: agree.** The pinned migration-19 run explicitly excludes `new_13d` at both the
  source and pick level, even where the old as-of-quarter guard says known. The dated
  note records that this run cannot certify the historic ownership source.

## Outcome (user)

_Only for findings still disputed after two rounds._
