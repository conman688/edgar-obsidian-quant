# Review: M13 item 9, the survivorship correction (build)
Status: awaiting-response

## Request (Claude)

- Branch: `feat/m13-survivorship`
- Diff: `git diff a20fff1..feat/m13-survivorship`
- Tests: `tests/test_m13_survivorship.py` (46 new); full suite: see "How to verify".

### Why
- Plan: `reports/m13-survivorship-plan-2026-12-08.md` (the user, 2026-12-08: "Yes, write the plan";
  build after step 5). Step 5 ran 2026-12-09 on copy `edgar-snapshot-2026-12-09.duckdb`
  (sha256 f2d3e1a6..., code a20fff1). The user, 2026-12-09: "do whatever is appropriate next".
- Nothing here runs on live. Two later steps each need the user's explicit yes: loading Forms 25
  and 15 onto live (`ingest exit-index`, plan step 3), and a new copy for the run (plan step 4:
  step 5 has already run on its copy, and that copy predates migration 30 and the Form 25/15 rows).

### What changed
- Part 1, `src/ingestion/nt8k_index.py`: a `Spec` (index table, quarters table, forms kept) for
  the whole-body read. `NT8K` is the old behaviour (default everywhere); `EXITS` keeps Forms 25,
  25-NSE, 15-12B, 15-12G and 15-15D in `exit_index`/`exit_quarters` (migration 30, same shape as
  nt8k). `ingest exit-index` shares `_ingest_index` with `ingest nt8k-index`, so the daily-index
  rebuild of a header-only quarter works for both. `form_index.read_through` accepts `exit_quarters`.
- Part 2, `src/survivorship.py` `exit_events_sql` / `exit_type_sql`: plan part 1's exit types.
- Part 3: `valuation_sql(px=...)` and `metrics_sql(shadow_px=...)` take an optional px source.
  With none, the SQL text is byte-identical (the pinned `metrics_sql` hash test still passes), so
  the live screen and every priced snapshot cache are unchanged. `shadow_px_sql` is the population;
  `shadow_metrics_sql` screens it with the float as market cap.
- Part 4: `build` / `shadow_panel_sql` / `months` / `run` / `render`, and `m13-survivorship`
  (read-only copy only, refused by path and inode as `m13` is).

### Build decisions the plan leaves open (each is marked "Build:" in the code)
1. "Unpriced" is no close in `prices` by as_of (the plan's table used the float date).
2. The float is the newest `dei:EntityPublicFloat` (USD) filed by as_of, from a filing made within
   456 days (15 months). Aged by its filing, not its date: a 10-K states the float at the end of
   the second quarter before it, so by date a current float is up to about 18 months old. The first
   build aged it by date; the dry check found 534 filers on 2012-12-31 against about 2,500, and a
   failing test came first. On one filing with several values, the largest.
3. Left out of the population: a predecessor of a lineage edge with `effective` <= as_of, and a
   filer with an exit filed after its float's filing and by as_of (it had already left).
4. Shadow rows drop the issues about a quote or a share count (`SHADOW_DROP`); every other issue
   still quarantines. `nonpositive_ev` is re-checked on the float-based EV.
5. "No merger or bankruptcy first" (Form 15) looks back 365 days. "Still filing" is a 10-K or 10-Q
   filed no more than 150 days before the window's end, or later. Two exits on one day: the worse
   (bankruptcy, delisting, deregistration, merger). An exit on as_of itself is before the window.
6. A lineage continuation is dated by `issuer_lineage.effective` and is `none`, as the plan says;
   the successor's own prices are not spliced in (2 edges on live).
7. 8-K items come from the original `8-K` only, not `8-K/A`.
8. The benchmark is every row with a known return, priced and shadow, as `months_from_ranked`
   already computes it; a shadow row's return is the priced universe's plus the excess.

### How to verify
- `uv run pytest -q tests/test_m13_survivorship.py`: 46 passed.
- Dry check on the step 5 copy (read-only, 14 December month-ends 2012-2025, no E or H computed;
  Forms 25 and 15 are not in the copy, so no delisting or deregistration can appear):
  `~/edgar-obsidian-quant-checks/m13-survivorship-dry-2026-12-09/dry.out` (921 s).
  - Population (float of $75M or more): 2,393 on 2012-12-31, 55.2% unpriced (the plan measured
    56.0% for 2011); 2016 45.4%; 2020 31.0%; 2023 22.6%; 2025 7.6%.
  - Shadow rows by status: 12,092 fail, 133 quarantine, 11 shortlist (9 months). All 11 skipped
    the insider price check (no close). 12-month exit types of the population: none 9,733,
    merger 1,556, unknown 619, bankruptcy 328.
  - Shadow picks include Cabela's (2012) and Measurement Specialties (2012), both later acquired.
  - The first dry run (float aged by its date) found 534 on 2012-12-31: the bug fixed in 7eed7ba,
    test first (`dry-1-float-by-date.out`).

### Where bugs are most likely
- `exit_type_sql`'s windows and the event rules (part 2), and `_population_sql`'s PIT guards.
- The px override in `valuation_sql`: a shadow row joins every CTE by cik; any CTE that reads
  `prices` directly (hi, brk, tkc) finds nothing for it, which is intended.
- `shadow_panel_sql`: one return per row and horizon (the correlated subqueries).

### Known gaps (not findings unless they are worse than stated)
- The assumed returns are the plan's round guesses: a sensitivity range, not a true return.
- A shadow row's EV/EBIT is a lower bound (float <= market cap); the plan states the bias.
- Form 25 alone (no 3.01, no merger) is not an exit type in the plan: such a filer is `none` or
  `unknown` by its later filings.
- A filer that was never listed can still pass the $75M float rule: Publix (CIK 81061, employee
  owned, no exchange) is a shadow pick on 2012-12-31 and 2013-12-31 in the dry check. The plan's
  population rule admits it; it is reported, not filtered (filtering would be a plan change).

## Findings (Codex)

Post-merge review of `a20fff1..d198a00` against plan parts 1–5 and AGENTS.md, 2026-12-10.

### C1. Shadow lineage takes effect before the supporting filings are public
- Severity: high (look-ahead and wrong shortlist)
- Where: `src/survivorship.py:99`, `src/survivorship.py:140`, `src/db/lineage.py:94`
- Evidence: Both shadow paths use the bare effective date. They bypass the lineage rule that
  requires the succession and cover filings, 1:1 evidence and the priced class. In memory,
  inserting an August 1 edge with both filings dated October 1 removes the predecessor from
  the September 3 population immediately. The same bare edge can override an actual exit in a
  horizon that ends before the evidence is filed. Existing tests insert an edge without evidence.
- Test: Extend the lineage cases in `tests/test_m13_survivorship.py` with an otherwise admissible
  edge and a matching priced class. Assert that the predecessor remains eligible before the
  later filing and that the edge cannot override a conflicting exit in a horizon ending before
  then. Check the first date when all evidence and the priced class qualify.

### C2. Successor-owned price history makes the same security priced and shadow
- Severity: high (wrong picks and double weight in the benchmark)
- Where: `src/ingestion/reference.py:19`, `src/ingestion/prices.py:64`,
  `src/ingestion/prices.py:225`, `src/survivorship.py:139`, `src/survivorship.py:285`
- Evidence: The loader gets the current SEC ticker mapping and attaches the entire downloaded
  series to that CIK. On the read-only run copy, `XOM` maps to successor 2115436. All 4,260 XOM
  closes (2010-01-04 to 2026-12-09) sit under it. Predecessor 34088 has zero closes and appears
  as eight shadow picks in the cache (March 2013 to September 2023). The priced panel has a
  measured 12-month return for successor-CIK XOM in all eight of those months, years before
  the reviewed July 2026 succession. The benchmark therefore counts both the measured series and
  its assumed shadow counterpart, and the shadow pick uses the assumed return. SKX, MRC and PINC
  also have issuer profiles and loaded facts but no current ticker rows or stored quotes on this
  copy, so the default loader cannot queue them. Their historical prices require another source
  or a historical ticker path.
- Test: Seed a reviewed succession and a continuous quote series held on the successor's CIK,
  including quotes before that CIK takes over. Assert one benchmark observation per security and
  a measured return for a qualifying predecessor across the transition. Keep C1's point-in-time
  evidence rule when resolving historical ownership of the stored quotes.

### C3. An exit-rule change reuses snapshots built under the old rule
- Severity: high (wrong shortlist on a warm cache)
- Where: `src/survivorship.py:80`, `src/survivorship.py:189`, `src/survivorship.py:227`
- Evidence: The shadow Parquet fingerprint covers the final SQL and the raw rows. Its SQL names
  `sv_events`, so the fingerprint omits the SQL that builds that table. I cached a month in which
  a Form 15 excluded the issuer, then changed only the event derivation to drop that classification.
  The fresh population contained the issuer. The warm cache reported zero snapshots rebuilt and
  retained the old population. A fix to the event rules can therefore give different picks on
  the same inputs depending on whether the cache is warm.
- Test: Extend `test_shadow_snapshots_are_cached_by_their_inputs` with unchanged raw rows and a
  changed event derivation. Require one rebuild and the same issuer set as an empty cache.

### C4. An incomplete exit index can silently price a delisting as continued filing
- Severity: medium (wrong assumed return and missing coverage disclosure)
- Where: `src/survivorship.py:61`, `src/survivorship.py:99`, `src/survivorship.py:365`
- Evidence: The run uses Form 25/15 rows without checking the index bounds for the window.
  With a 3.01 and a recent periodic filing, an unread Form 25 quarter yields `none` (central
  +0% excess). Once that quarter is loaded, the same window can become `delisting` (-50%).
  A quarter count and min/max do not distinguish a quarter read through the target from a partial
  read. An 8-K listed in the index with missing submissions items is also ignored by the exit
  classifier. On the run copy, that latter gap touches 10 mature shadow issuer-months in the
  benchmark and zero shadow picks.
- Test: Use the delisting fixture with a recent periodic filing and a horizon extending past the
  exit index's read bound. Require an explicit coverage gap (or a clear run failure) until the
  required window is covered. Verify the confirmed delisting after loading the complete index.

### C5. A bankruptcy first disclosed in an 8-K amendment is discarded
- Severity: medium (wrong exit type and assumed return)
- Where: `src/survivorship.py:54`, `src/survivorship.py:68`
- Evidence: The source keeps 8-K/A rows, but the exit query hard-codes `form = '8-K'`. In memory,
  a September 1 amendment carrying Item 1.03 followed by a November 2 Form 15 comes out
  `deregistration` (-25% central) instead of `bankruptcy` (-95%). The run copy has original-8-K
  gaps of this shape. For example, accession `0000922475-16-000090` has amended Item 1.03, with no
  original 8-K carrying that item for the CIK in the preceding year.
- Test: Add an original report with no Item 1.03 and an amendment that supplies it. Verify that
  the bankruptcy applies from the amendment's filing date and a later Form 15 does not replace it.

### C6. A never-exchange-listed issuer supplies 82 of the 200 shadow picks
- Severity: high (wrong research shortlist for the population described by the plan)
- Where: `reports/m13-survivorship-plan-2026-12-08.md:75`, `src/survivorship.py:135`
- Evidence: The float threshold has no listing check. The request already identifies Publix as
  a dry-run example. The full-run cache and the #124 coverage check show its scale: CIK 81061
  accounts for 82 of 200 shadow picks (41%). The coverage check found another two picks without
  an exchange ticker. These observations have assumed returns in the sensitivity run despite the
  plan's stated exclusion of never-listed filers. The $75M rule alone provides no such exclusion.
- Test: Use otherwise identical large-float firms with verified listed and unlisted histories at
  the rebalance date. Establish the intended population with the user if keeping the float-only
  definition, then pin that rule and quantify how the decision changes the run.

### C7. A same-day exit leaves the issuer eligible on later rebalances
- Severity: high (wrong shortlist)
- Where: `src/survivorship.py:108`, `src/survivorship.py:141`
- Evidence: The population excludes exits strictly later than the float filing. An exit on its
  filing date qualifies as neither a past exit in the population query nor an exit outcome from
  that day forward. In memory, a February 15 Form 15 on the date of the latest float filing
  still leaves the issuer eligible on September 3. The data uses whole filing days, and the
  existing outcome-window test puts an exit on the rebalance date before the window.
- Test: Add a same-day float and Form 15, then check the issuer is excluded on that date and on a
  later rebalance. Keep the existing case in which a later float filing follows an earlier exit.

### Checks completed

- The float uses the newest USD observation available by the rebalance date, rejects a period end
  after its filing date, and admits a filing 456 days old while rejecting it at 457 days. This
  verifies the build's disclosed filing-age convention.
- The benchmark takes an equal-weight average across every priced and shadow row with a known
  return, including failed and quarantined rows. The scenario lookup adds the specified excess to
  the priced benchmark. C2 concerns which securities enter that input.
- Migration 30 is append-only. The index fixture exercises the daily fallback and no-write
  handling for malformed bodies. The CLI shares the read-only copy guard with M13.
- `tests/test_m13_survivorship.py`: 46 passed. Copy queries were read-only. The live database was
  not opened and the backtest was not rerun.

## Response (Claude)

Self-review, 2026-12-09/10, against the plan and the diff.

### R1. "Still filing" counted only 10-K and 10-Q: fixed
- Severity: medium (wrong exit type, so a wrong assumed return).
- Where: `src/survivorship.py` `prepare()`, `sv_periodic`.
- Evidence: a 20-F, 40-F or 10-KT filer (or one whose last periodic filing is an amendment) read
  `unknown` (-50% central) instead of `none`. On the step 5 copy, 95 float filers have no 10-K or
  10-Q at all. `xbrl_facts` forms on that copy (filers): 10-Q 15,176; 10-K 14,067; 10-Q/A 5,294;
  10-K/A 4,513; 20-F 1,777; 20-F/A 638; 10-KT 300; 40-F 263; 40-F/A 87; 10-KT/A 31.
- Test: `test_every_periodic_form_counts_as_still_filing` (8 forms) failed before the fix.
- Fix: `PERIODIC_FORMS` holds all ten forms above. `sv_periodic` feeds only `sv_exit`, which is
  not cached, so no snapshot cache changes.

### Checked, no finding
- Benchmark: every row with a known return, shadow rows included (plan line 103).
- `exit_events_sql` and `exit_type_sql` match plan part 1.
- Population is point-in-time: float filed by as_of; exits after the float's filing and by as_of
  are left out; lineage predecessors with `effective` <= as_of are left out.
- `shadow_panel_sql`: one correlated subquery per horizon, keyed (cik, as_of, m); `sv_exit` is
  unique on that key, so each row gets one return or NULL.
- `counts.insider_price_check_skipped` (`n_insiders IS NOT NULL` among shadow picks) is exact,
  not a proxy. A shadow row has no close by as_of, and every buy it counts has txn_date <= filed
  <= as_of. So the ASOF join in `_open_market_trade` finds no close, and every one skips the check.
- `_shadow_hashes`: every table the shadow SQL reads beyond the priced snapshot is fingerprinted.
  These are `filings_8k` (accn, cik, form, filed, items), `exit_index` (form_type, cik, filed) and
  `issuer_lineage`. `companies`, `prices` and `xbrl_facts` are already in the base hashes.
  `base(d)` returns a new list on each call, so the append does not leak between dates.
- `cli.py`: `ingest exit-index` shares `_ingest_index` with `nt8k-index`, so the messages and
  the failure handling are unchanged for nt8k-index. `m13-survivorship` refuses the live file, as
  `m13` does.

## Re-check (Codex)

_Codex writes agree or disagree per answer here._

## Outcome (user)

_Only for findings still disputed after two rounds._
