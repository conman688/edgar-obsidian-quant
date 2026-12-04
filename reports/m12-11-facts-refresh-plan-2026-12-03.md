# M12 item 11: faster facts refresh (plan, before building)

ROADMAP M12 item 11: SEC republishes the bulk zips nightly; the weekly refresh can be days stale.
This note fixes what is built and how it is checked. Nothing here changes the screen yet.

## Today

- `ingest facts` (weekly, Saturday 07:00) downloads `companyfacts.zip` and loads every filing not in
  `loaded_filings`; a known filing whose facts changed is replaced (fingerprint). Point-in-time
  reads use each fact's own `filed` date, so lateness never leaks the future: it only hides facts.
- A 10-Q filed on a Monday reaches the screen the next Saturday: up to 5 trading days late. The
  daily run (Form 4, prices, sync-vault) publishes on facts up to 6 days old.

## Size of the daily delta (measured, 2026-12-02 backup, read-only)

Every form the loader keeps (`companyfacts.KEEP_FORMS`: 10-K, 10-K/A, 10-Q, 10-Q/A, 20-F, 20-F/A,
40-F, 40-F/A, 10-KT, 10-KT/A), by filing date, 2026-10-01 to 2026-11-30 (39 days with filings):
median 41 companies a day, 90th percentile 490, maximum 646. Accessions by form: 10-Q 4,996,
10-K 204, 20-F 64, 10-Q/A 53, 10-K/A 38, 20-F/A 9, 40-F/A 2, 10-KT 1.

## Proposal (revised after Codex round 1)

1. Discover (C1, C4). A ledger `facts_index_days(day, status, fetched_at, n_filings)`. Each run
   reads the EDGAR daily form index (`daily-index/<year>/QTR<n>/form.YYYYMMDD.idx`, the quarter
   and year taken from the day itself) for every business day from the oldest open day through
   today. A day is open until a read succeeds on a run dated after it, so a Friday index that is
   missing, invalid or still being built at 21:00 MT (23:00 ET) is read again on Monday. A 404, a
   bad response or a parse failure leaves the day open. Discovery keeps exactly `KEEP_FORMS` (one
   shared constant). Each discovered (cik, accession) is a row of a pending ledger until loaded.
2. Fetch. For each CIK with a pending accession, one GET of
   `data.sec.gov/api/xbrl/companyfacts/CIK##########.json`, project User-Agent, SEC host.
3. Load only what is pending (C2). The daily path keeps from each payload only the rows of its
   pending accessions, and only if that accession is not in `loaded_filings`. It never replaces a
   known accession, so an API payload carrying an older copy of an earlier filing changes nothing.
   `loaded_filings` gains `source` (`api`, `bulk` or NULL), `source_sha256` and `ordered_at`, the
   last trusted instant of the accession's facts (UTC). The daily path sets `api` and its own fetch
   time; a NULL `ordered_at` means no ordering history (C5, C6 below).
4a. Bulk replacement (C2, C5, C6). Only rows with ordering history are guarded; every other row
   keeps today's rule, so existing weekly corrections are unchanged:
   - Rows without ordering history (`ordered_at` NULL: every row loaded before this change, and
     rows only ever loaded by an undated bulk): the weekly bulk replaces a changed accession
     exactly as today. No date is read or needed.
   - Rows with ordering history (`ordered_at` set: loaded by the API, or since confirmed or
     replaced by a dated bulk). A bulk is *trusted* for such a row only if its publication instant
     is known and strictly later than the row's `ordered_at` (both UTC). The bulk's instant is the
     HTTP Last-Modified of the `companyfacts.zip` it downloaded. The API side uses our own fetch
     time, always present and never earlier than the payload's content, so "later than our fetch"
     is the conservative comparison; the API's own Last-Modified is not used.
   - A trusted bulk always advances the row's `ordered_at` to its Last-Modified and sets `source`
     to `bulk`, whether its fingerprint differs (it replaces the facts) or matches (it confirms
     them, facts unchanged). So a 02:00 bulk (110), then a 04:00 bulk that confirms 110, leaves
     `ordered_at` at 04:00, and a previously unseen 03:00 bulk (90) is not trusted.
   - A bulk that is not trusted for a row (no Last-Modified, a Last-Modified equal to or earlier
     than `ordered_at`, or a local `--zip` with a hash only) neither replaces nor confirms it:
     `ordered_at` and the facts stay. It still loads new accessions and replaces rows without
     ordering history as today. Each row with ordering history that it would have changed (a
     differing fingerprint) is a warning in the run (cik, accn, both sha256s) and waits for the
     next trusted bulk.
   - Ordering history is never cleared; only a later trusted bulk moves it, and only forward.
4. A pending accession absent from its company's JSON (API lag) stays pending and is retried on
   later runs until it appears or a bulk load records it.
5. Budget (C3). The facts step has a wall-clock budget (10 minutes) and its own client policy: no
   long backoff; after 3 consecutive 403/429/503 it stops. Whatever is not fetched stays pending.
   The step never fails the daily: it reports attempted, loaded, still-pending and deferred counts
   as a health warning, and sync-vault runs after it as today.
6. Schedule: a step in `run daily` after prices and before sync-vault. The weekly bulk load stays.

## Acceptance cases for the implementation

- C1: a Friday index that 404s at the Friday run and is complete on Monday is discovered on Monday
  and its accessions are loaded once; the same across a quarter and a year boundary
  (2026-12-31 to 2027-01-04); a malformed index leaves the day open; a skipped daily run's days are
  read on the next run.
- C2: an API payload for a pending new accession that also carries an older, different copy of a
  loaded accession leaves the loaded one unchanged; a bulk snapshot older than a daily API load
  leaves it unchanged; a bulk newer than it with a corrected value replaces it. The compared
  payloads are saved with their dates and sha256.
- C5: with `loaded_filings` rows from before the migration (`source` NULL), a weekly bulk with a
  changed fingerprint replaces them as today (the in-memory (NULL, NULL, false) case must not block
  it). An API-loaded row is replaced by a bulk whose Last-Modified is after its `ordered_at`; not
  by a bulk with no Last-Modified, an equal or earlier one, or a local `--zip`; each refusal is one
  warning with both sha256s; a later dated bulk then replaces it.
- C6: API load at 23:00 (debt 100), replaced by a bulk dated 02:00 (110): `source` bulk,
  `ordered_at` 02:00. A previously unseen bulk dated 21:00 (90), an undated bulk and a local
  `--zip` then leave 110 and `ordered_at` 02:00; a bulk dated 03:00 with 120 replaces it. A legacy
  row (no history) is still replaced by an undated bulk, as today.
- C6 confirmation: a 02:00 bulk installs 110; a 04:00 bulk with the same fingerprint replaces
  nothing and moves `ordered_at` to 04:00; a previously unseen 03:00 bulk (90) then changes
  nothing and is one warning; a 05:00 bulk with 120 replaces it.
- C3: a 650-CIK day with injected latency, and an outage from the 20th request, end the step within
  the budget; the counts are honest; the deferred accessions are loaded by the next run; sync-vault
  runs in the same daily and the run's status reflects only the warning.
- C4: discovery reads a 20-F/A and a 10-KT from a fixture index, from the same constant the loader
  uses.
- Equivalence: for one past week, daily path on one scratch copy and the bulk zip on another give
  identical `xbrl_facts` for those accessions, with publication lag reported apart (payload dates).
- Point-in-time: a daily-loaded fact is invisible before its `filed` date.
- Measured before building: companyfacts JSON size for a sample of the day's CIKs (median and
  largest) and the end-to-end step duration on a large day.

## Not in scope

- Submissions and other bulk sets (`companies`, `fsn`): weekly as today.
- Any change to the resolver, the ladder or the screen's rules.
