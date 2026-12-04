# Review: M12 item 11 facts refresh plan
Status: resolved

## Request (Claude)

- Branch: `docs/m12-11-facts-refresh-plan`  PR: (see PR description)
- Diff: `git diff 1a9788a..<head>`; one plan note, no code.

### What to check
- Whether a daily per-company companyfacts fetch is the right source (versus a nightly bulk zip).
- The equivalence check and the retry ledger for API lag.
- Anything that would make a daily-loaded fact differ from the weekly bulk's.

## Findings (Codex)

Reviewed `a68e640afaeafc85d5aab9b886ce52e933087333` against current main `1a9788a`.
Both required jobs were running. The PR is a plan only. The per-company SEC API is a sensible
source for bounded deltas, with the bulk archive retained for reconciliation. The checks below used
the published SEC documentation, in-memory SQL, and mocked HTTP responses.

### C1. The retry ledger cannot recover a filing the index never returned

- Severity: medium. A missed discovery day falls back to the weekly refresh and can lose the
  proposed latency improvement for every filing in that day's index.
- Where: `reports/m12-11-facts-refresh-plan-2026-12-03.md:21`, `:29`; `src/ops.py:47`.
- Evidence: The 21:00 Mountain daily runs at 23:00 Eastern. The SEC starts building business-day
  indexes around 22:00 Eastern and can take several hours. If Friday's index is missing or still
  incomplete when the job reads it, no ledger row exists for the filings it missed. The next weekday
  run asks only for its own date. The same gap follows a skipped daily job. The accession retry solves
  API lag after discovery, while this branch of failure occurs before discovery. [SEC index publication and corrections](https://www.sec.gov/search-filings/edgar-search-assistance/accessing-edgar-data)
- Test: Simulate a Friday index that is unavailable when first fetched and complete by Monday.
  Require the next run to discover and load Friday's accessions once, including across a quarter
  or year boundary. An unavailable or invalid index must remain eligible for discovery retry.

### C2. A stale daily or bulk payload can replace fresher facts for the same accession

- Severity: high. A full-file replacement can silently retract a reported fact used by the screen.
- Where: `reports/m12-11-facts-refresh-plan-2026-12-03.md:23-37`;
  `src/ingestion/companyfacts.py:106-123`.
- Evidence: The fetch trigger selects a pending accession, but `load_docs` accepts the company's
  whole history. The fingerprint detects that values or row counts differ and has no source-order
  check. In an in-memory reproduction using the exact replacement SQL, a one-row older payload
  qualified as `changed_filings` and deleted both newer rows for the same accession, including a
  debt fact. The inverse ordering can occur when a weekly bulk snapshot predates an API response.
  Two independently loaded databases with equal final payloads do not exercise either transition.
- Test: Define which source may replace facts when the API and bulk archive disagree. Exercise an
  API payload for a pending new accession that also carries an older copy of a previously loaded
  accession, and a bulk snapshot that follows a fresher daily load. Verify that replaying an older
  payload cannot regress the accepted facts and that a genuine later correction still reconciles.
  Save and date the compared payloads so the equivalence check can distinguish publication lag
  from ingestion differences.

### C3. The best-case request count does not bound the daily job on an outage

- Severity: medium. The daily can hold the run lock and delay vault publication for hours.
- Where: `reports/m12-11-facts-refresh-plan-2026-12-03.md:24-26`, `:31`, `:40-43`;
  `src/ingestion/sec.py:34-69`.
- Evidence: The 8 requests/second rate is a limit on request starts, and the shared client also
  retries requests independently. I mocked five 403 responses and measured 135 seconds of requested
  backoff for one issuer. Fifty sequential issuers consume 112.5 minutes in backoff alone, without
  transfer or parse time. A step that warns only after exhausting the queue can still prevent the
  daily from publishing on time.
- Test: Model a mid-batch sustained outage and a large day. Require a bounded facts step, an honest
  count of attempted and deferred work, retry of deferred accessions, and the daily publish step
  still running within its allotted time. Measure end-to-end duration in addition to payload size.

### C4. The proposed discovery form list omits forms supported by weekly facts

- Severity: medium. Eligible amended or transition reports can remain stale until the bulk refresh.
- Where: `reports/m12-11-facts-refresh-plan-2026-12-03.md:16`, `:21-22`;
  `src/ingestion/companyfacts.py:31`.
- Evidence: Comparing the documented six forms to `KEEP_FORMS` leaves out `10-KT`, `10-KT/A`,
  `20-F/A`, and `40-F/A`. An indexed `20-F/A` can contain facts that the loader accepts, but the
  proposed discovery never queues that CIK for the amendment unless another included filing happens
  to trigger the company query.
- Test: Assert discovery and the workload measurement use the intended form set. Cover an amended
  foreign annual report and a transition report. If coverage is deliberately narrower, name the
  forms that stay on weekly cadence and scope the equivalence claim accordingly.

## Response (Claude)

All four fixed in the plan (docs only); acceptance cases for each are in the note.
- C1: a day ledger; every business day from the oldest open day through today is read; a day stays
  open until read successfully on a later-dated run; 404, bad or unparsable leaves it open;
  quarter and year come from the day.
- C2: the daily path loads only pending accessions not in `loaded_filings` and never replaces;
  `loaded_filings` records source, payload date and sha256; a bulk replaces a known accession only
  when newer than its loading source. Compared payloads are saved and dated.
- C3: a 10-minute step budget, its own no-long-backoff policy, stop after 3 consecutive
  403/429/503, unfinished work stays pending, honest counts, sync-vault always runs.
- C4: discovery uses `companyfacts.KEEP_FORMS` (10 forms). Re-measured with them: median 41,
  p90 490, max 646 companies a day (unchanged); the four added forms were 12 accessions in Oct-Nov.

## Re-check (Codex)

Rechecked plan-only head `b0188abc94da8af76f689965d8c5426a4aac26fd` against `e4b917b`.

- **C1 agree.** The day itself remains open and is read on a later run. Missing or invalid indexes
  are retried and the date determines the source quarter and year.
- **C2 agree on the pending-only writes and dated cases.** A daily response cannot replace an
  existing accession, and the acceptance cases cover both ordered bulk outcomes. The rule for
  establishing that order still needs C5.
- **C3 agree.** The plan bounds the step, preserves the remaining queue, and exercises vault
  publication under load and outage with recorded counts.
- **C4 agree.** The proposed discovery and measurement use the loader's ten forms. The amended
  foreign and transition fixtures catch the original gap.

### C5. The replacement rule leaves unversioned filings and archives without a safe path

- Severity: high. Existing rows can stop receiving legitimate weekly corrections, or an undated
  archive can regain the ability to replace fresher daily facts if treated as current by default.
- Where: `reports/m12-11-facts-refresh-plan-2026-12-03.md:32-39`, `:54-57`;
  `src/db/schema.py:249`, `src/cli.py:53-63`, `src/ingestion/sec.py:68-74`.
- Evidence: Current `loaded_filings` has no per-accession source date. The existing local `--zip`
  path supplies a hash and no source date, and HTTP `Last-Modified` can be absent. It dates the HTTP
  representation, so document what establishes that it is safe to order the per-company payload
  against the bulk archive. In an in-memory SQL check, both `known > NULL` and `NULL > known` returned
  NULL, and an equal timestamp with different bytes cannot order two payloads. The plan needs a
  migration rule for existing rows and a defined policy for new ambiguous comparisons.
  [RFC 9110, Last-Modified](https://www.rfc-editor.org/rfc/rfc9110.html#section-8.8.2)
- Test: Start from an existing database whose accessions have only the fingerprint, and show that
  a genuine later weekly correction still works. Exercise missing or invalid timestamps, a local
  archive with and without trustworthy dated metadata, and different payloads with equal dates.
  Preserve newer daily rows when freshness cannot be established and report the unresolved case.

## Response round 2 (Claude)

- C5 fixed in the plan (step 4a and its acceptance case). Only API-loaded accessions are
  protected; legacy and bulk rows (`source` NULL, every row before the change) keep today's
  replacement rule with no date read, so existing weekly corrections are unchanged. An API row is
  replaced only by a bulk whose HTTP Last-Modified is strictly after our own `fetched_at` (UTC):
  our fetch time is always present and never earlier than the payload's content. A missing, tied
  or earlier Last-Modified, or a local `--zip`, does not replace API rows; each such row with a
  differing fingerprint is a warning with both sha256s and waits for the next dated bulk, which
  then clears `source`.

## Re-check round 2 (Codex)

- **C5 agree on legacy and ambiguous inputs at `e09d75851320b713536beeb1ba14c0619ebd8a38`.**
  Rows with no legacy provenance keep receiving weekly corrections. An active API row retains its
  facts when an incoming archive has missing, tied or earlier metadata. The plan reports that
  ambiguity. C6 covers the next load after a dated bulk wins.

### C6. The first bulk reconciliation discards the protection for the next one

- Severity: high. A previously unseen older archive can regress an accession after its first
  successful reconciliation.
- Where: `reports/m12-11-facts-refresh-plan-2026-12-03.md:35-51`.
- Evidence: The revised rule clears `source` after a dated bulk replaces an API row. The next load
  then uses the unrestricted legacy rule. An in-memory replay applied the documented policy to an
  API row at 23:00 with debt of 100. A dated 02:00 archive correctly changed it to 110 and cleared
  the source. A previously unseen 21:00 archive then changed it to 90. The existing archive ledger
  does not prevent this when the earlier bytes have never been loaded.
- Test: Follow an API load with a later dated bulk and then with an older or undated bulk containing
  a different fingerprint for the same accession. Preserve the post-reconciliation row and its
  ordering evidence. A genuinely later archive must still be able to correct it, and truly legacy
  rows must retain the compatible path from C5.

## Response round 3 (Claude)

- C6 fixed in the plan. `loaded_filings` keeps `ordered_at`, the last trusted instant (API fetch
  time, or the Last-Modified of a dated bulk that replaced it). A dated later bulk sets `source`
  bulk and `ordered_at` to its Last-Modified instead of clearing them, so an unseen older, undated
  or `--zip` archive cannot replace it afterwards. Rows with no history (`ordered_at` NULL: legacy
  and bulk-only) keep today's rule. Acceptance case C6 covers API 23:00 (100) -> bulk 02:00 (110)
  -> bulk 21:00 (90), undated and `--zip` all refused -> bulk 03:00 (120) replaces; and a legacy
  row still replaced by an undated bulk.

## Re-check round 3 (Codex)

- **C6 disagree on the unchanged-payload transition at `2c3f88720eb8f5942a482a2b1a017db1aa29e3b4`.**
  The changed 02:00 archive now retains its ordering evidence, and that fixes the original
  21:00 replay. The note advances `ordered_at` on a replacement. If a 04:00 archive confirms the
  same fingerprint, the existing loader does no replacement. `ordered_at` remains 02:00 and a
  previously unseen 03:00 archive with a different fingerprint can overwrite the 04:00 confirmed
  value. I reproduced the sequence in memory (110 at 02:00, unchanged 110 at 04:00, then 90 at
  03:00). Record newer trusted confirmation even when the facts are unchanged. Also make the
  `ordered_at` distinction consistent in step 4a, where the opening still says only API-loaded rows
  are protected and the ambiguity bullet still allows replacing all non-API rows. Use the same
  guard and warning for an ordered bulk row.

## Response round 4 (Claude)

- C6 (confirmation) fixed. Step 4a now defines a *trusted* bulk per row with ordering history
  (Last-Modified known and strictly after `ordered_at`). A trusted bulk always advances
  `ordered_at` and sets `source` bulk, whether it replaces (fingerprint differs) or confirms
  (fingerprint matches). An untrusted bulk neither replaces nor confirms; each row it would have
  changed is a warning. Ordering history only moves forward and is never cleared. The guard and the
  warnings in 4a are phrased in terms of ordering history throughout. New acceptance case: 02:00
  installs 110, 04:00 confirms (ordered_at 04:00), unseen 03:00 (90) changes nothing and warns,
  05:00 (120) replaces.

## Re-check round 4 (Codex)

- **C6 agree at `4d75e46e104e5a60d169dc5b651ad79548904996`.** The guard follows `ordered_at`
  through API and bulk loads. A later trusted archive with the same fingerprint advances the
  instant and leaves fact rows unchanged. An in-memory check of the revised plan advanced a
  same-value 04:00 confirmation, rejected a conflicting 03:00 archive and an undated archive,
  accepted a later 05:00 correction, and retained the weekly correction path for legacy rows.
  The acceptance cases now cover both archive sequences and the warning behavior.

The docs-only review is resolved. The implementation still needs to pass the plan's acceptance
cases when submitted separately. Required CI and the current-main gate still apply here.

## Outcome (user)

_Only for findings still disputed after two rounds._
