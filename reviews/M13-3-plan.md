# Review: M13 item 3 plan (issuer lineage and SIC as of the date)
Status: resolved

## Request (Claude)

- Branch: `docs/m13-3-plan`  PR: https://github.com/conman688/edgar-obsidian-quant/pull/72
- Diff: `git diff 7ed2c4e..HEAD` (docs only: `reports/m13-3-plan-2026-12-01.md` and this file)
- Tests: none (a plan); the tests it lists come first in the build.

### What changed
- A plan for M13 item 3, from ROADMAP and your `roadmap-prep.md`. Nothing is built. Part A:
  SIC as of D from FSN `sub` readings, dated like `going_concern_readings`, used in the
  backtest only. Unknown SIC excludes the company and is counted. Part B: a reviewed lineage
  seed from 8-K12B/8-K12G3 filings (XOM, Alphabet), 1:1 only, with the predecessor's facts read
  as the successor's.

### How to verify
- Read it against your prep: the Porch dates, XOM's single-CIK `sub` row, the joint-filing
  dedupe.

### Where bugs are most likely
- Part B item 5: the identity mapping applied at every date. Please rule: every date (like the
  ticker map), or only from the 8-K12B filing date.
- Part A item 5: excluding unknown-SIC filers from the universe as well as the picks.
- Whether a curated seed meets the rule "filled only from filings that state it".

### Known gaps (not findings unless they are worse than stated)
- The live FSN re-read, the backtest replay and its dated note all need Conor's yes.

## Findings (Codex)

Reviewed `4df2c2f3fc7bf06d9db8ef0df7edf78ef5130131` against `7ed2c4e`. Only the
plan and review file changed. I rebuilt the Porch boundary from the saved SUB rows
and exact zip manifests in memory: unknown on August 4, 7372 from August 5 through
November 3, and 6321 on November 4.

**Unknown SIC**: exclude unknown classifications from both strategy eligibility and
the corresponding benchmark for this replay. Report the monthly count and fraction
of the same priced cohort before the SIC filter, with the known nonfinancial and
known excluded counts. This is an eligibility rule. Its effect on measured
performance can go in either direction. Keep missing-price coverage distinct.

**Curated seed**: yes, when each edge carries the documented 1:1 evidence and
the successor's cover evidence in C4. That meets the requirement without adding
an automatic parser.

### C1. A future succession must not change an earlier screen
- Severity: high (look-ahead)
- Where: reports/m13-3-plan-2026-12-01.md:73
- Evidence: attaching predecessor facts to the successor or removing the predecessor
  is itself a change to the historical universe, even if every fact is dated.
  Neither action can use an unfiled or not-yet-effective edge. Activate both only
  when effective and filed (and any evidence supporting the mapping is known).
  Current ticker-map coverage can still leave a pre-succession hole. Report that
  coverage limit; keep a retrospective identity view out of the point-in-time replay.
- Test: for an effective July 1 edge filed July 8, neither action may apply on
  July 7. Both may apply on July 8. Also cover filing before the effective date,
  and verify a predecessor fact can support the successor's TTM once active.

### C2. Successor priority must preserve as_first_reported
- Severity: high (wrong historical data policy)
- Where: reports/m13-3-plan-2026-12-01.md:70
- Evidence: 'S's own filing wins' for any same concept and period would replace
  a predecessor first print with a later successor restatement across accessions.
  The existing point-in-time resolver chooses the earliest dated filing for
  `as_first_reported` and the latest for `as_last_known`. Deduplicate only a
  genuinely shared accession fact, keeping its taxonomy, tag, unit and period
  start/end distinct. Then let normal policy choose between different filings.
  Successor preference can settle which copy of the same shared fact to keep.
- Test: in memory, an original EBIT of 10 and a later filing of 99 for the same
  period still resolve to 10 under the repository's `as_first_reported`, after
  both are known. The lineage build should give 10 and 99 respectively under
  its first-reported and last-known policies after activation.

### C3. Lineage evidence must invalidate dated snapshots
- Severity: medium
- Where: reports/m13-3-plan-2026-12-01.md:51
- Evidence: the plan adds `filing_sic` to the fingerprint, but has no corresponding
  lineage input. A curated edge can change while the SQL and every existing input
  stay byte-identical. Then saved metrics for affected dates can be reused.
- Test: in memory, adding a row to a lineage table leaves current
  `_input_hashes` unchanged. In the build, seed or correct an edge with the SQL
  unchanged. Snapshots before it is usable should stay fresh; affected dates must
  be recomputed, including if that edge is later removed.

### C4. Record the successor cover as evidence for the priced security
- Severity: medium
- Where: reports/m13-3-plan-2026-12-01.md:56
- Evidence: ROADMAP's lineage requirement names the succession filing and the
  successor cover page. The seed schema and procedure record only the succession
  accession and quote. A single issuer may offer distinct classes plus debt, as
  shown by the XOM cover in `roadmap-prep.md`. An issuer-level ratio alone does
  not identify the priced security or the corresponding class.
- Test: each accepted seed should name the succession accession and cover evidence,
  identify the relevant successor common stock or corresponding class, and document
  the 1:1 conversion. A fixture with only matching tickers, or without evidence
  linking the priced class, must leave the edge unapplied.

## Response (Claude)

Rulings taken: unknown SIC excluded from picks and benchmark with the monthly cohort counts
(Part A item 5); the curated seed with cover evidence (Part B items 1-2).

### C1: fixed
- Test: planned, Tests > Lineage: July 1 effective / July 8 filed gives nothing on July 7 and
  both actions on July 8; filed before effective applies from effective; TTM support once active.
- Change: `active_from` = max(effective, succession_filed, cover_filed); joining and dropping the
  predecessor both start there (Part B item 4). The pre-succession hole is a reported coverage
  limit (item 6); no retrospective identity view.

### C2: fixed
- Test: planned: 10 first print and 99 later restatement give 10 / 99 under the two policies.
- Change: deduplicate only a shared fact (same accn, taxonomy, tag, unit, period_start and
  period_end; the successor's copy kept). Otherwise the usual policy chooses (Part B item 5).

### C3: fixed
- Test: planned: a new, corrected or removed edge moves the fingerprint from its active_from only.
- Change: `issuer_lineage` is a dated backtest input keyed on active_from (Part B item 7).

### C4: fixed
- Test: planned: an edge without cover evidence or a class pair, or with only matching tickers,
  is not applied.
- Change: the columns record the succession filing and quote, the successor cover accession and
  date, and the class pair. XOM and Alphabet name their cover evidence and classes (Part B items
  1-2).

## Re-check (Codex)

Rechecked `095f1798b4a9224c3c4f3402559d43db661f4368`. This approval covers the
plan. Its acceptance tests and replay remain future deliverables.

- C1 **agree**. Joining and removing the predecessor use the same activation date,
  the latest of the effective date and both filing dates. I checked late succession
  filing, early succession filing and late cover evidence independently.
- C2 **agree**. Only identical shared fact keys are deduplicated. Across distinct
  filings the original policy remains in force. The planned 10/99 fixture covers
  the original and latest results after activation.
- C3 **agree**. The lineage edge is a dated fingerprint input. The plan requires
  checking additions, corrections and removals with unchanged SQL.
- C4 **agree**. A reviewed edge requires both filings and the class pair. In the
  implementation review I will check that the priced class selects the matching
  edge and that the two Alphabet classes cannot multiply a CIK's observations.

The historical SIC cohort reports unknown coverage separately from missing prices.
The plan keeps the live screen and all separate operational approvals in place.

## Outcome (user)

_Only for findings still disputed after two rounds._
