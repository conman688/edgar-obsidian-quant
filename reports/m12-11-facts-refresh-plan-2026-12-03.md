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

10-K, 10-Q, 10-K/A, 10-Q/A, 20-F, 40-F filings by filing date, 2026-10-01 to 2026-11-30 (39 days
with filings): median 41 companies a day, 90th percentile 490, maximum 646 (2026-11 earnings).

## Proposal

1. Discover: the day's EDGAR daily form index (one GET, `daily-index/.../form.YYYYMMDD.idx`)
   lists the periodic filings above, by CIK and accession.
2. Fetch: for each such CIK not yet loaded for that accession, one GET of
   `data.sec.gov/api/xbrl/companyfacts/CIK##########.json` (project User-Agent, SEC host, the
   existing 8 req/s client). 41 GETs on a median day, ~650 on the worst day seen (about 80 s of
   requests at 8/s; transfer size to be measured, see below).
3. Load: the existing `load_docs` path, unchanged: `loaded_filings` anti-join, fingerprint
   replacement, one transaction per batch. Same rows the weekly bulk would load.
4. Ledger: a filing seen in the index whose accession is not in the company's JSON yet (the API
   can lag the filing) is retried on later runs until it appears or the weekly bulk loads it.
5. Schedule: a new step in `run daily`, after prices and before sync-vault, so the published
   screen uses it. The weekly bulk load stays as the full reconciliation.

## Checks before it counts as done

- Equivalence: for one past week, load the daily path into a scratch copy and the bulk zip into
  another; `xbrl_facts` and `loaded_filings` for those CIKs must be identical.
- Point-in-time: a fact loaded by the daily path is invisible before its `filed` date (existing
  resolver; one test).
- Health: request failures and still-missing accessions are warnings in the daily report; a
  failure never stops the publish (the screen then uses what it has, as today).
- Measured before building: the size of a companyfacts JSON for a sample of the day's CIKs
  (median and largest), and the API's lag behind the filing for one week of filings.

## Not in scope

- Submissions and other bulk sets (`companies`, `fsn`): weekly as today.
- Any change to the resolver, the ladder or the screen's rules.
