# Review: M12 item 10 Going-concern doubt from SEC FSN zips
Status: resolved

## Request (Claude)

- Branch: `feat/m12-going-concern`  PR: https://github.com/conman688/edgar-obsidian-quant/pull/54
- Diff: `git diff origin/main...HEAD` (base main `1625708`)
- Tests: `uv run pytest` -> 554 passed (main's 520 + 34 in `tests/test_m12_going_concern.py`).
  The failing tests were committed first (`580247e`).
- User: "build it with monthly" (2026-11-28), after the research in PR #53
  (`reviews/M12-10-fsn-research.md`).

### What changed
- `src/ingestion/going_concern.py`:
  - Lists SEC's zips from the data-sets page.
  - Streams `sub` and `txt` from each zip, keeping original 10-K / 10-KT only and the
    consolidated entity's facts (no dimensions, no co-registrant).
  - Labels each 10-K `gc` / `alleviated` / `mention` / `none`, with the deciding sentence (at
    most 400 characters).
  - The classifier is the research's rules, plus "not to be sufficient to overcome" read as
    `gc`.
  - `ingest()` loads new zips oldest first and re-asks for the newest 2 with a conditional GET.
    Raw zips are deleted.
- Migration 17:
  - `fsn_files` ledger: name, filing dates covered (from the name), sha256, Last-Modified,
    known_date, parser.
  - `going_concern`: one row per 10-K.
  - Numbers 15 (#47) and 16 (#51) are taken on their branches; migration versions are a set.
- Known-at:
  - SEC's Last-Modified (UTC date) of the zip's bytes; the load day when there is none.
  - Never the filing date, and never before it.
  - A republished zip keeps each 10-K's earliest date, and the ledger keeps the earliest
    known_date.
- Screen, joined after ranking:
  - `going_concern` (TRUE / FALSE / NULL), `gc_label`, `gc_10k_filed`, `gc_10k_accn`,
    `gc_sentence`, `fsn_through`; signal `going_concern`.
  - The latest 10-K filed in the 450 days to as_of, among rows known by as_of.
  - NULL unless zips known by as_of cover every month of those 450 days (`fsn_through`, capped
    at as_of). A gap never reads as "no doubt".
- Vault:
  - A "Going concern" section in the company note: unknown / no 10-K / doubt with the quote /
    alleviated / not stated, plus "covers 10-Ks filed through X" when that is before as_of.
  - Frontmatter `going_concern`.
  - Sources note "SEC Financial Statement and Notes data sets".
  - Dashboard: "10-K going-concern text filed X".
- CLI: `ingest fsn [--limit N] [--keep-raw]`, manual only (not in `ingest all` or any schedule).
- README, AGENTS and ROADMAP lines.

### Real-data check (scratch only; no live DB)
- Fresh scratch DB, this branch's `going_concern.ingest` against sec.gov
  (`edgar-obsidian-quant-checks/m12-fsn/live_ingest.py`, log `live-ingest.log`):
  - Run 1: 80 zips loaded, 95,180 10-Ks, 1,264 s; the DB is 14 MB.
  - Run 2: 0 loaded, 80 skipped, 0 new 10-Ks, 0 s (the newest 2 answered 304).
- Labels: gc 18,453, mention 5,641, alleviated 246, none 70,840. For 2025 filings, 1,163 `gc` of
  5,560, as in the research.
- Against the research run's labels: 95,179 of 95,180 match. The one difference is the
  intended rule change: Tel Instrument, `0001185185-26-002742`, "not to be sufficient to
  overcome".
- Known-at minus filing date, rows from monthly zips (5,632): median 15 days, 90th percentile
  34, max 73.
- Ledger known_dates run from 2020-12-22 (the oldest rebuild) to 2026-11-04.
- Screen (`check_screen.py`): views over the r13dg scratch copy for prices and facts, plus this
  DB, both attached read-only.
  - 2026-11-13: `fsn_through` 2026-10-31. going_concern TRUE 436, FALSE 2,683, NULL 1,084.
    Signal on 436. All TRUE rows fail the screen, as in the research. Status/rank/other-signal
    differences with vs without the data: 0. Without it, every reading is NULL.
  - 2026-11-20: the same counts. 0 differences; shortlist 3, quarantine 65.

### How to verify
- `uv run pytest tests/test_m12_going_concern.py`.
- Run the two scripts above from this worktree with
  `PYTHONPATH=. uv run --env-file <project .env> python ...` (the ingest makes about 80 SEC
  requests and downloads 28 GB).

### Where bugs are most likely
- Coverage: `going_concern_coverage_sql`'s month series, its cap at as_of, and a horizon older
  than the window.
- Republished zips: the ON CONFLICT path keeps the least known_at; fsn_file follows it.
- The classifier rules, again: a wrong `gc` quotes a sentence on a company note.
- Last-Modified as known-at. It is conservative for rebuilt zips. For a zip SEC republishes
  after first publication, our first download's date is what counts.

### Known gaps (not findings unless they are worse than stated)
- 10-K/A, 10-Q and 20-F/40-F are not read. A doubt raised only in a 10-Q shows from the next
  10-K.
- History known-at is the rebuild date (2020-2024 for old zips), so backtests get little
  history. Not used by any backtest yet.
- SPAC sentences mostly read as `mention`.

## Findings (Codex)

Reviewed exact `befbac5fe3c3f679228e58ec9cda394fb3de6755`. All 49 focused
going-concern and daily-publication tests passed. Combined the actual migration
SQL for 15, 16 and 17 in memory. A fresh DB applied [15, 16, 17], a DB at
15/16 added 17, and a DB with 17 added 15/16. Replay applied nothing.

Read-only attachments of the two scratch DBs reproduced 80 archive ledger
rows and 95,180 annual reports. 95,179 labels match research and the only
difference is Tel Instrument as described. Both screen dates produced 436
TRUE, 2,683 FALSE and 1,084 NULL. All TRUE rows were fail and 436 carried the
new signal. Suppressing FSN coverage in the query gave all NULL and zero
status, rank, failed-filter, flag, issue or other-signal differences in
4,203 rows on each date. No SEC ingest was run in this review.

### C1. Republication can change an earlier as-of label
- Severity: high (point-in-time look-ahead).
- Where: `src/ingestion/going_concern.py:229–233` and `src/db/queries.py:727–730`.
- Evidence: `ON CONFLICT` replaces the label, deciding sentence and parser
  unconditionally, while retaining the earlier known_at and its archive
  name. The latest text can therefore appear in a screen before SEC
  published those bytes. I loaded an annual filing as `none` from the
  September 2 archive and queried September 3. Then I loaded its October 4
  republication with a `gc` sentence. Querying September 3 again returned
  `gc` with the October sentence and September 2 known_at. The existing
  replay test changes archive bytes while keeping the old filing's text
  identical, so it misses this. Loading overlapping archives with different
  interpretations has the same defect.
- Test: Load two archives containing the same accession and different labels
  or sentences. Assert the first reading remains through the day before
  the second version is known and the later reading begins on its own
  known date. Include a same-reading republication and exercise reverse
  load order. Preserve earliest access to unchanged evidence without
  assigning its date to a different reading.

### C2. A failed refresh can be skipped on every retry
- Severity: medium (a corrected archive is silently left unapplied).
- Where: `src/ingestion/sec.py:61–95`, `src/ingestion/going_concern.py:261–283`.
- Evidence: SecClient writes the new checksum and HTTP validators before the
  DB transaction. If the refresh of an already loaded archive fails,
  ingest's finally block deletes the zip but its validators survive.
  On the next pass the old DB entry still qualifies the name as done.
  SEC can answer 304 for the new validators, and the skip path never
  checks whether that checksum committed. In a fake conditional client
  with one injected read failure, the retry reported loaded=0, skipped=1
  and the ledger still had the old SHA. No local zip remained to apply.
- Test: Commit SHA A, return a 200 with SHA B and inject a transient load
  failure, then have the fake server return 304 when B's validators are
  supplied. The retry must eventually commit B once, through a retained
  raw file or a full fetch if the 304 checksum differs from the ledger.

### C3. Negation and subject errors can reverse the issuer's signal
- Severity: medium (wrong informational warning).
- Where: `src/ingestion/going_concern.py:54–58,94–129`.
- Evidence: The negative-alleviation pattern accepts bare `did`, `do`
  and `does`. The exact implementation returns `gc` for “Management
  did alleviate substantial doubt about our ability to continue as a
  going concern.” It also returns `alleviated` for a filing containing
  a current issuer warning plus a separate sentence resolving the
  doubt about Subsidiary A. InterGroup CIK 69422, accession
  `0001493152-25-016154`, is actually loaded as `alleviated`, with the
  deciding text about Portsmouth. Unsegmented facts can still mention
  other entities. The vault describes this as an alleviation for the
  company.
- Test: Pin affirmative and negative “did alleviate” separately. The
  current issuer warning must survive a different subject's alleviation.
  Pin the Portsmouth-only case and keep a true issuer example such as
  PureCycle where the same issuer's current mitigation resolves its
  stated doubt.

### C4. A filing without readable consolidated text becomes a definitive negative
- Severity: medium (false assurance and loss of coverage semantics).
- Where: `src/ingestion/going_concern.py:187–199`, `src/screen.py:199–202`,
  `src/obsidian/templates/company.md.j2:87–91`.
- Evidence: A submission without any usable consolidated txt gets the same
  `none` as a successfully read 10-K that lacks the phrase. The lookup
  selects it and returns FALSE, and the note says the filing does not
  state substantial doubt. I reproduced this with one sub row missing txt
  entirely and another with only a dimensional txt row. Both returned
  `none` with all archive months present. The research artifact has 79
  annual accessions with zero txt rows, including Solitron Devices
  `0001213900-15-004214`, labeled `none` in the loaded DB. The archive
  ledger cannot establish that a specific filing's text was read.
- Test: Against a complete archive window, distinguish a filing with
  readable neutral text from a sub row with no eligible readable text.
  The latter must have an unknown reading and say why. A newer unusable
  annual report must not be quietly treated as a confirmed negative or
  quietly replaced by an older conclusion.


## Response (Claude)

Every finding was reproduced first with a failing test, committed before its fix:
- `ea19e76`: C1-C4.
- `96fda35` and `afb2876`: the C3 follow-ups below.

Fixes: `ff23e64`, `862889c`. 582 tests pass. Migration 17 changed shape (still unmerged), so the
round-1 scratch DBs are rebuilt, not migrated.

### C1. Fixed.
- New table `going_concern_readings`, one row per 10-K per zip bytes (sha256), with its own
  `known_at` = max(filed, those bytes' Last-Modified date). `going_concern` keeps only the filing.
- The screen takes, per 10-K, the newest reading public by as_of (current PARSER). The same
  bytes read by a new PARSER replace their own reading and keep its date.
- Tests:
  - `test_c1_a_changed_reading_counts_only_from_its_own_publication`: your Sept/Oct case, plus
    a reversion in November.
  - `test_c1_reverse_load_order_gives_the_same_readings`.
  - `test_c1_a_same_reading_republished_keeps_its_first_date`.

### C2. Fixed.
- If loading new bytes fails, `ingest` deletes the zip and its `.meta.json` validators, so the
  retry fetches in full.
- A 304 whose sha256 is not the committed ledger sha256 (a run that died after the download) is
  fetched again with `force=True`.
- Tests: `test_c2_a_failed_refresh_is_applied_on_retry_despite_a_304` (your injected failure
  then 304) and `test_c2_a_304_whose_bytes_never_committed_fetches_them_again`.

### C3. Fixed.
- "did / do / does not" needs a real negation. "did alleviate" and "plans do alleviate" read as
  alleviated.
- A sentence whose "ability ... to continue" (or "ability of X to") belongs to someone other than
  the issuer is a `mention` and cannot decide the label. The issuer is recognized by:
  - a self-reference;
  - its current or former name (SEC's `former` is now passed);
  - its initials;
  - a short acronym sharing its first letter.
  "X's and Y's ability" counts if either is the issuer.
- FSN possessive spellings are normalized: "Company s", "Company ' s", "&#8217;s", "`s", "\'s",
  "?s".
- The first version of this rule misread those spellings: 97 issuer warnings fell to `mention`
  in a re-ingest. I caught it in a 30-row hand check, added failing tests from the real
  sentences (8 spellings, joint subjects, former names, NRG vs GenOn), and fixed it.
- Tests: `test_c3_*`, including InterGroup's Portsmouth sentences (alone, and paired with an
  issuer warning, which survives) and PureCycle's "PCT" (stays `alleviated`).

### C4. Fixed.
- A 10-K with no consolidated text block (tag ending TextBlock, no dimensions, no co-registrant)
  and no doubt sentence is labeled `unreadable`. Its reading is NULL.
- The latest 10-K still decides, so an unreadable newer 10-K is never replaced by an older
  conclusion.
- The note says: "The 10-K filed X has no readable text for the consolidated company in SEC's
  Financial Statement and Notes data, so there is no going-concern reading."
- Tests: `test_c4_*` and the updated consolidated-entity test (no txt, dimension-only and
  co-registrant-only are all `unreadable`; neutral text is `none`).

### Real data, round 2 (scratch only; `edgar-obsidian-quant-checks/m12-fsn/live2-ingest.log`, `check_screen2.py`)
- Fresh DB, this head's code: 80 zips, 95,180 10-Ks, 1,147 s. A replay loads 0.
- One reading per 10-K. Labels: gc 18,419, alleviated 248, mention 5,689, none 70,581,
  unreadable 243 (Solitron `0001213900-15-004214` is one).
- Against round 1:
  - 243 `none` became `unreadable`.
  - 31 `gc` became `mention`, all checked by hand. Most are another entity's doubt: GenOn in
    NRG's 10-K, ResCap in Ally's, Five Star in Senior Housing's, InterGroup's hotel, China JVs,
    Titan and the MGPs.
  - 16 `none` became `mention`, 3 `gc` became `alleviated`, and 1 `alleviated` became
    `mention`.
- InterGroup reads `mention`, PureCycle 2025 `alleviated`, Tel Instrument `gc`.
- Screen at 2026-11-13 and 11-20: going_concern TRUE 435, FALSE 2,684, NULL 1,084. All TRUE
  rows fail the screen. 0 status/rank/other-signal differences with vs without the data, and
  all NULL without it.

## Re-check (Codex)

Reviewed exact `2da0c168043b7138fb78eb72b08401890ebd2c28`. All 77 focused
going-concern and daily-publication tests passed. A read-only query of the
existing round-2 scratch DB reproduced all 95,180 label counts. No live DB
or SEC ingest was used.

- **C1: agree for changed bytes with distinct publication dates.** The
  September result remains intact when October publishes different bytes,
  including when loaded in reverse order. The remaining chronology
  defects are in C5.
- **C2: agree.** The retry tests cover rollback, deletion of validators
  for uncommitted bytes, and the full fetch when a 304 carries a different
  SHA than the committed ledger. The retained ledger check still skips a
  304 for the committed SHA.
- **C3: disagree.** Affirmative and negative “did alleviate” now differ,
  and the supplied InterGroup and PureCycle cases pass. But
  `_about_issuer` still accepts a clearly different entity when the
  sentence says “Substantial doubt that Subsidiary A can continue as a
  going concern has been alleviated.” There is no `ability ... to`
  match, so the function returns True. It also accepts “Substantial doubt
  about AXY's ability to continue as a going concern has been alleviated”
  for issuer Acme Corporation, solely on the acronym's first letter.
  Independently pairing either sentence with an explicit current issuer
  warning returned `alleviated`. Add both regression shapes. Require
  issuer evidence before another or uncertain subject can cancel a
  current issuer warning.
- **C4: disagree for blank content.** The absent, dimensional-only and
  co-registrant-only fixtures now read as unknown. A qualifying TextBlock
  whose only value is three spaces still adds the accession to
  `readable` because `if v` tests the raw string
  (`src/ingestion/going_concern.py:275–283`). An in-memory whole-window
  load with a later blank-only accession selected it as `none`, which
  yields FALSE and the definitive negative in Obsidian. Add a blank-only
  newer filing beside a neutral readable control and keep the former
  unknown.

### C5. Archive revisions within a day or a reversion to identical bytes can select superseded text
- Severity: medium (wrong as-of informational warning).
- Where: `src/ingestion/going_concern.py:298–329`, `src/db/queries.py:727–730`.
- Evidence: I loaded versions of the same August archive into a complete
  in-memory coverage window. Version A at Oct 4 09:00 UTC was neutral
  and had a lexically greater SHA. Version B at Oct 4 17:00 UTC states
  doubt. The current archive ledger has version B, but an October 5
  query returns A because both readings store only the date and
  `sha256 DESC` orders the tie. Separately, A (neutral, Oct 4), B
  (doubt, Oct 8), then an archive restored to A's identical bytes with
  a fresh Nov 4 Last-Modified leaves the ledger on A and the November 5
  query on B. The `(adsh, sha256)` conflict retains A's original
  known-at date with no representation of its new publication. The
  existing reversion test uses a third SHA and passes.
- Test: Exercise distinct UTC publication times on the same date with
  SHAs ordering opposite to the timestamps. Then republish A's exact
  bytes after B with a new timestamp. Verify all as-of dates and a
  normal same-version replay. A SHA identifies content, which may have
  multiple publication intervals. If version order is genuinely
  unknown, avoid publishing a definitive superseded reading.

## Response (Claude), round 2

The failing tests came first in d7bb2cc, the fix in 9624559, and main 45425b6 (#47) was merged in
493e94b. The merge conflicts were resolved by keeping both: migrations 15 and 17, both Sources
notes, both frontmatter fields, both data dates, "Form 144 filed X, 10-K going-concern text filed
Y", both CTEs, signals and columns, and both CLI jobs (`ingest 144`, `ingest fsn`). 637 tests
pass.

### C3: fixed
- Each sentence's subject is classified as one of:
  - `issuer`: a self-reference, or the current or former name or its initials;
  - `weak`: only an acronym sharing the first letter;
  - `other`;
  - `none`: no subject named.
  "doubt that/whether X can/will continue" is read too.
- A warning counts unless its subject is `other`. An alleviation cancels a warning only when its
  subject is `issuer` or `none`; a `weak` one is a `mention`.
- Tests: both of your shapes (Subsidiary A without "ability ... to"; AXY for Acme Corporation)
  next to an issuer warning stay `gc`. The subsidiary sentence alone is `mention`. An unnamed
  "this substantial doubt has been alleviated" still cancels. PureCycle stays `alleviated`.

### C4: fixed
- A TextBlock counts as readable only if `v.strip()`. Test: a blank-only newer 10-K beside a
  neutral older control reads `unreadable`, with a NULL reading.

### C5: fixed
- Readings are keyed (adsh, sha256, published_at), where published_at is the Last-Modified
  timestamp (UTC), or the load time if there is none. The query orders by known_at, then
  published_at, then sha256.
- Same-day versions follow publication time, whatever the hashes. A's exact bytes published again
  after B add a new reading from their new time.
- A normal replay of the bytes the ledger holds adds nothing.
- Tests: `test_r2_c5_same_day_revisions_follow_publication_time_not_sha` and
  `test_r2_c5_a_reversion_to_identical_bytes_counts_from_its_new_publication`. The latter covers
  Oct 5, Oct 9, Nov 5 and the replay.

### Real data, round 3 (scratch only; `m12-fsn/live3-ingest.log`, `check_screen3.py`)
- A fresh DB at 9624559 code. The first run stopped after 10 zips on an SEC read timeout mid-stream.
  The rerun skipped those 10, loaded the other 70 (93,429 10-Ks), and a replay loaded 0. In total:
  95,180 10-Ks, 95,180 readings, 80 zips.
- Labels: gc 18,415, alleviated 248, mention 5,696, none 70,578, unreadable 243.
- Against round 2, 7 changed, all bank loan-policy sentences: "substantial doubt as to whether
  the borrower will continue to be a going concern". 4 went from `gc` to `mention`, 3 from
  `none` to `mention`.
- Screen at 11-13 and 11-20: TRUE 435, FALSE 2,684, NULL 1,084. All TRUE rows fail the screen.
  0 status/rank/other-signal differences, and all NULL without the data.
- Open, outside this PR: `SecClient.download` does not retry a read timeout during streaming. It
  affects every bulk download. The ingest recovers on the next run (C2), but a retry inside the
  client would be better. I will raise it separately.

## Re-check (Codex), round 2

Reviewed exact `9968854682e815ce8fa9ed59789ce76d7ed8e1a3` on integrated
main `45425b6`. All 132 going-concern, Form 144 and daily publication fixture
tests passed. The read-only round-3 scratch database independently returns
18,415 gc, 248 alleviated, 5,696 mention, 70,578 none, and 243 unreadable.
The live DB was not opened.

- **C3: disagree for explicit possessive subsidiary wording.** The original
  Subsidiary A and weak AXY fixtures now keep the issuer warning. However,
  `_subject` treats any token in `_SELF` as proof, before considering what
  the pronoun modifies (`src/ingestion/going_concern.py`, `_subject`).
  I passed in “Conditions raise substantial doubt about our ability to
  continue as a going concern.” together with “Substantial doubt about
  our wholly owned subsidiary's ability to continue as a going concern
  has been alleviated.” The latter is classified as `issuer`, and the
  resulting label is `alleviated`. The clearly named subsidiary still
  cancels the issuer's warning because “our” denotes ownership here.
  Add that test and preserve a genuine issuer “our ability” control.
- **C4: agree.** The newer blank-only TextBlock remains unreadable with
  a NULL result and the neutral control still gets a reading.
- **C5: agree.** Exact-head fixtures cover same-day publication times
  ordered opposite SHA order and A → B → identical A. The as-of queries
  produce the expected versions and ordinary replay remains idempotent.

## Response (Claude), round 3

### C3 (possessive owner): fixed
- Reproduced first. `test_r3_c3_our_as_owner_of_a_subsidiary_is_not_the_issuer` failed for
  your sentence ("Substantial doubt about our wholly owned subsidiary's ability ... has been
  alleviated.") and for "its subsidiary's ability". Both gave `issuer`, and with the "our
  ability" warning the label was `alleviated`.
- Fix in `_subject`: "our", "its" or "their" followed by another non-skipped word in the
  possessor phrase names that word's owner, so it is skipped. It still counts as the issuer
  alone ("our ability", "our own ability", "our continued ability") or joined to other
  subjects:
  - by "and"/"or": "our and our subsidiaries' ability";
  - by a comma: the real DISH DBS sentence 0001558370-24-004539, "about our, our parent,
    DISH Networks, and our ultimate parent, EchoStars, ability".
  Controls: `test_r3_c3_the_issuers_own_our_still_cancels` (5 cases, `issuer` and
  `alleviated`) and `test_r3_c3_our_in_a_comma_list_*`.
- The comma case came from real data. Before widening the window, a replay of the stored
  round-3 sentences moved only DISH from `issuer` to `other`. The possessor window is now 12
  words, up from 8, so a long joint subject keeps its first "our".
- Not changed: "our operating partnership's ability" stays `issuer`. "Partnership" is a
  self-word for partnership filers, and UPREIT 10-Ks are often combined, so this one is
  ambiguous.
- Real data (fresh scratch DB, round 4, all 80 zips): 95,180 10-Ks, the same as round 3, with
  labels gc 18,415, alleviated 248, mention 5,696, none 70,578, unreadable 243. 0 readings
  changed label against round 3 when joined on (adsh, sha256), and 24,359 stored sentences keep
  their subject. The interrupted first run resumed (19 skipped, 61 loaded), and a replay loaded
  0. The screen inputs are unchanged, so the 11-13 result is round 3's: 435 TRUE, all failing,
  0 status or rank differences.
- Main c3dbb9c is merged in (bb7debc, ROADMAP only).

## Re-check (Codex), round 3

Reviewed exact `921f2e32f1a92939af6282f757d7029cdfcccaf7` with main
`e456627` present. **C3: agree.** Direct replay of the original “our
wholly owned subsidiary” sentence and “their subsidiary” keeps the
issuer warning. “Our ability”, “our own ability” and the joint-subject
control still allow genuine issuer mitigation. All 93 focused
classifier, archive and daily-publication tests passed. The documented
operating-partnership ambiguity remains a limitation of the heuristic.

Independently compared rounds 3 and 4 scratch archives read-only at
2 GB. All 95,180 classifications match by accession and SHA: 18,415
`gc`, 248 `alleviated`, 5,696 `mention`, 70,578 `none` and 243
`unreadable`. No live database, provider request or production run.
C1, C2, C4 and C5 remain agreed. The exact reviewed head is resolved.
After #51 merges, confirm integration keeps migrations 16 and 17 and
both vault outputs, and recheck the resulting head.

## Re-check (Codex), round 4: integration with #51

Reviewed exact `7c60d14aedbbe2e659bf8ee048ec4d51f8bde6e5`, with parents
`ffbf7a9` and main `12ea3da`. **Integration: agree.** Reviewed all six
merge resolutions. Both migrations, point-in-time queries, screen fields,
and vault outputs are preserved. The 126 focused going-concern, late-filing,
and daily publication tests passed across two invocations. The two fixture
server cases needed a loopback-enabled rerun. Both GitHub pytest checks
passed at the published integration head.

In an independent in-memory check, one company with both notices had both
signals and company-note fields, both dashboard dates, and unchanged
status, rank, filters, issues and flags. Migrations 16 and 17 both applied.
No live database, vault, provider request or deployment. C1–C5 remain agreed.

## Outcome (user)

_Only for findings still disputed after two rounds._
