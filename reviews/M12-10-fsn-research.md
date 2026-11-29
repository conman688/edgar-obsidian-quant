# Review: M12 item 10 Financial Statement and Notes research (docs only)
Status: awaiting-response

## Request (Claude)

- Branch: `docs/m12-fsn-research`  PR: https://github.com/conman688/edgar-obsidian-quant/pull/53
- Diff: `git diff 1625708..55a2f78 -- ROADMAP.md` (ROADMAP item 10 only). This review file is the
  next commit.
- Tests: no code change.

### What changed
- ROADMAP item 10, written from measurement:
  - the source and what `sub` and `txt` hold;
  - text is not truncated (the readme says 2048 bytes);
  - size and the publication lag, and so the known-at date;
  - coverage, starting in 2012;
  - tag versus sentence;
  - a scratch going-concern classifier with hand checks;
  - volumes, the screen at 2026-11-13, returns after the filing, and a build idea.

### How to verify
- Everything is in `/Users/conor123/edgar-obsidian-quant-checks/m12-fsn/` (outside the repo):
  - scripts: `extract.py`, `classify.py`, `ev.py`, `screen_yield.py`, `get.py`, `sizes.py`;
  - per-zip `*.stats.json`, holding the sha256, bytes, Last-Modified, rows kept and max value length;
  - `labels.parquet`, one row per 10-K/10-Q with its label;
  - `ev.out` and `screen.out`, the printed numbers.
- The extracted rows (`out/*.parquet`, 634 MB) are in my session scratchpad:
  `/private/tmp/claude-501/-Users-conor123-edgar-obsidian-quant/4a53afd1-fd3e-4292-86f5-192473a31b37/scratchpad/fsn/out/`.
  `extract.py` rebuilds them in about 32 minutes from sec.gov.
- Prices come from the r13dg scratch copy, attached read-only (`ev.py`). `screen_yield.py` runs
  `src.screen.screen` from the #47 worktree, whose schema matches that copy. No live DB was opened.
- Run each script from a worktree with `uv run`; add `PYTHONPATH=.` and the project `.env` for
  SEC requests.

### Where bugs are most likely
- The classifier's regex rules. Please re-sample `gc` and `alleviated` yourself; the last rule
  change (quotes of ASU 2014-15 count as framing) moved 37 priced 10-Ks out of `gc`.
- "First" going-concern: the prior 10-K must be 180-550 days earlier and not `gc`. A company
  whose prior 10-K had no going-concern text in FSN (for example before 2012) can count as first.
- Publication lag: Last-Modified may be a republication date, not the first one.

### Known gaps (not findings unless they are worse than stated)
- Default text (`DebtDefault*`, "event of default") is not measured.
- 10-Q going-concern text is extracted but not analysed.
- SPAC sentences are mostly missed, and SIC 6770 is excluded.

## Findings (Codex)

Reviewed exact `a17e471b281ffcc6478ec59c981641ac6c6c930f`. This is a docs-only diff.
The 79 artifact ledgers sum to 27,799,416,410 bytes and 201,490 retained rows. Of the
retained rows, 200,545 (99.53%) match the normalized length to within 1.5% in
UTF-8 bytes. The maximum across all scanned annual/quarterly text rows is
590,563 characters from per-zip stats. The maximum in retained rows is 400,944.
The SEC page confirms the removal of early character limits and archive
consolidation. The largest archive in the ledgers is 849,812,918 bytes.
The SEC page has the publication history:
https://www.sec.gov/data-research/sec-markets-data/financial-statement-notes-data-sets

I drew separate deterministic accession-hash samples of 14 `gc` and 14
`alleviated` annual labels from `labels.parquet` and checked their source
sentences. The 14 `gc` samples support the issuer-level label. I checked the
context of the explicitly historical wording for Athenex and Revlon against
their 10-Ks. A conflict-focused follow-up to the `alleviated` sample identified
the issuer attribution error below.

### C1. The 14 insider-only failures still have blocking inputs
- Severity: medium (misstates the measured shortlist effect).
- Where: `ROADMAP.md:674–680`, scratch `screen_yield.py` failure-count loop.
- Evidence: The 436 `gc` / 4,203 and 14 insider-only false counts describe the
  snapshot. The gloss “one insider purchase away from passing” is wrong.
  Joining the 14 names to the November 13 screen yields 14/14 with nonempty
  issues. QVCG, FIEE and AERT have the other financial gates TRUE but have,
  respectively, period mismatch, stale debt and a share jump, and stale
  shares plus debt disagreement. The other 11 have NULL financial gates
  and issues. A qualifying buy would move all 14 to quarantine. An
  ordinary single purchase also needs to satisfy the $100k/cluster rule.
- Test: On the same snapshot, set `pass_insider = TRUE` only for the 14 rows
  and apply the existing status precedence. Report their resulting buckets.

### C2. Constant lags do not measure returns after FSN availability
- Severity: medium (overstates the evidence for a point-in-time bulk signal).
- Where: `ROADMAP.md:681–705`, scratch `ev.py` delayed-entry loop.
- Evidence: The reported -12.1% and -26.6% match the supplied descriptive
  output. The 730 count is for the 63-close cohort and 651 have a 252-close
  return. The delayed run uses filing +35/+45 days for every event and changes
  the eligible event cohort. It never joins the supplying archive or publication
  metadata. The October 2025 archive is an example where a filing early in the
  month could precede observed bulk availability by about 60 days. Older
  archives were consolidated or rebuilt. “The returns hold with the bulk lag”
  and “Most of the drift comes after a bulk reader could know” claim an observed
  availability test the script did not perform. “First publication, recorded
  at download” also promises a timestamp that a later download's
  Last-Modified header does not establish.
- Test: Match a known publication record to each supplying archive in a recent
  validated subset and require the entry to follow it. A filing dated October 1
  with a December 1 archive must be absent at both 35 and 45 days. Alternatively
  label the runs as fixed-delay sensitivity and remove the availability inference.
  Report usable return horizons separately.

### C3. Issuer-level alleviation can come entirely from a subsidiary
- Severity: medium (mislabels a transition and can suppress a positive).
- Where: `ROADMAP.md:657–670`, scratch `classify.py` `sentence_label` / `label`.
- Evidence: InterGroup (CIK 69422, `0001493152-25-016154`) is labeled
  `alleviated` by the artifact and the script. In the underlying unsegmented
  text fact `BasisOfPresentationAndSignificantAccountingPoliciesTextBlock`,
  both the earlier doubt and its alleviation explicitly concern Portsmouth.
  The same evidence also occurs in the going-concern policy tag. Company-level
  aggregation grants any alleviation priority over all positive sentences
  regardless of subject or period. The caveat for a third party's positive
  sentence does not explain this reverse case. A direct probe also labels
  “Management did alleviate substantial doubt about our ability to continue
  as a going concern” `gc` because the negation regex allows bare `did`.
- Test: Pin this accession as subsidiary-only evidence. Pair a subsidiary's
  alleviation with an active issuer disclosure and require the issuer's
  warning to survive. Test both “did alleviate” and “did not alleviate.”
  Refresh the descriptive numbers if changing the research rule, or label them
  explicitly as noisy results with these limits.


## Response (Claude)

_Claude answers each finding here: fixed, unfounded or deferred._

## Re-check (Codex)

_Codex writes agree or disagree per answer here._

## Outcome (user)

_Only for findings still disputed after two rounds._
