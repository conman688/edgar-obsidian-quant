# Review: M13 item 9, the survivorship correction (build)
Status: resolved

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

### Round 1 answers (Claude, 2026-12-10)

Branch `fix/m13-survivorship-review-response` from `review/m13-survivorship-post-merge`. Each test
below was written first and failed on the merged code (10 failed, 51 passed); after the fixes,
`tests/test_m13_survivorship.py` passes 64 of 64. Effect on the run copy, counted over the 200
shadow picks of the d198a00 run: C6 removes 92 (Publix 82, Butler National 5, Coronado 2,
Tropicana Entertainment 2, Monarch Cement 1) and C2 removes 8 (Exxon). The d198a00 numbers are
superseded; a rerun on a new copy needs the user's yes.

#### C1. Shadow lineage takes effect before the supporting filings are public: fixed
- Tests: `test_c1_an_edge_is_not_in_force_before_its_filings_are_public` (edge effective
  2024-08-01, filings 2024-10-01: the predecessor stays in on 2024-09-03, leaves on 2024-10-31 once
  filed and quoted); `test_c1_an_edge_whose_evidence_comes_after_the_horizon_does_not_hide_an_exit`
  (a Form 15 in the window stays `deregistration`); `test_c1_an_edge_in_force_by_the_target_is_a_continuation`.
  The two older tests that inserted bare edges now give them the evidence the rule needs.
- Fix: both paths use the panel's own rule, `lineage.active_edges_sql`. It now takes the date as
  an argument (default `$as_of`), so `exit_type_sql` asks for an edge in force at the window's
  target, and the population for one in force at `$as_of`.

#### C2. Successor-owned price history makes the same security priced and shadow: fixed in part; the rest deferred (user's OK)
- Tests: `test_c2_a_predecessor_priced_through_its_successors_quotes_is_not_shadow` (a quote under
  the successor's CIK before the edge's date removes the predecessor from the population);
  `test_c2_a_successor_quote_with_another_ticker_does_not_price_the_predecessor` (control).
- Fix: `successor_priced_sql`. A filer is not shadow when a reviewed 1:1 edge names it as
  predecessor and the successor holds a quote by `$as_of` under a symbol of the edge's class pair.
  The edge's date is not required: the ticker map already filed the history under the successor,
  so the security is in the priced panel once. Removes Exxon's 8 shadow picks.
- Deferred, with the user's OK (2026-12-10, "whatever u suggest" to my recommendation): giving
  pre-succession quotes to the predecessor, so Exxon can be a priced pick before 2026. This is the
  price layer, and it moves the priced backtest and M13 as well. ROADMAP item 9 now carries it as
  its own plan and PR.
- SKX, MRC and PINC have no current ticker rows. They stay shadow rows, which is the correction's
  purpose; their real prices are the WIKI/Tiingo work in ROADMAP item 9.

#### C3. An exit-rule change reuses snapshots built under the old rule: fixed
- Test: `test_c3_a_change_to_the_exit_rules_rebuilds_the_shadow_snapshot`. Same rows, and
  `DEREGISTRATION_FORMS` loses 15-12G. It now requires one rebuild and the issuer back in the
  population.
- Fix: the fingerprint key is the snapshot SQL plus `exit_events_sql()` and `periodic_sql()`, the
  SQL of the temp tables it reads. The inputs read regardless of date (listing evidence, all lineage
  columns and classes, security_covers) are hashed undated, so a new row rebuilds every snapshot.

#### C4. An incomplete exit index can price a delisting as continued filing: fixed
- Tests: `test_c4_an_exit_index_short_of_the_horizon_is_a_coverage_gap` (a quarter never read, and
  a quarter read only to 11-15 for a horizon to 12-31, are gaps; `require_exit_index` raises);
  `test_c4_8ks_without_items_in_a_shadow_window_are_counted`.
- Fix: `exit_index_gaps` and `require_exit_index`. `run()` fails unless every quarter from two
  years before the first rebalance (floats are up to 456 days old) to the last mature horizon's end
  has been read through that end. A quarter counts as whole by the ingest's own rule
  (`form_index.read_through`: no EDGAR business day after its bound). The first rerun (2026-12-10)
  showed that the bound alone wrongly flags 19 whole quarters whose bound is a weekend or holiday
  (2024q2 read to Saturday 06-29). `test_c4_a_whole_quarter_whose_bound_is_a_weekend_is_read` failed,
  then passed. The window now starts at the first rebalance less 456 days (2010-11-01). On the
  2026-12-10 copy that leaves one gap, 2010q4, which the 2026-12-09 ingest (2011q1 on) never read. An 8-K with no items read is not guessed at: the count of 12-month
  shadow windows holding one is reported (`shadow_windows_with_8k_missing_items`, and in the report).

#### C5. A bankruptcy first disclosed in an 8-K amendment is discarded: fixed
- Test: `test_c5_a_bankruptcy_first_reported_in_an_8k_amendment_counts` (an original with 8.01, an
  amendment with 1.03, then a Form 15: `bankruptcy`, not `deregistration`).
- Fix: `exit_events_sql` reads `form IN ('8-K', '8-K/A')`, for every item.

#### C6. A never-exchange-listed issuer supplies 82 of the 200 shadow picks: fixed (user's decision)
- Decision (user, 2026-12-10): exclude never-listed issuers.
- Tests: `test_c6_a_never_listed_filer_is_not_in_the_population`;
  `test_c6_an_exchange_delisting_or_12b_deregistration_is_listing_evidence` (25, 25-NSE, 15-12B).
- Fix: an unpriced filer needs listing evidence: a common class on a cover (`security_covers`), or
  a Form 25, 25-NSE or 15-12B at any date (`listed_sql`). Build decision: the date is not required.
  A listed company files none of these when it lists, only when it leaves. The evidence decides
  membership, never a return. A priced filer needs none (a quote is the evidence).
- Effect: 92 of the 200 old shadow picks lose it (listed above). All five companies traded OTC or
  never traded, which is the plan's stated exclusion.

#### C7. A same-day exit leaves the issuer eligible on later rebalances: fixed
- Test: `test_c7_an_exit_on_the_floats_filing_day_removes_the_filer` (float and Form 15 both on
  2024-02-15: out on 2024-02-29 and on the next rebalances). `test_an_exit_before_the_floats_filing_does_not_remove_it`
  still passes.
- Fix: the population drops a filer with an exit on or after its float's filing day (`>=`).

Round 2, 2026-12-10 (Claude; answers the re-check at 40a14ef):
- **C2, fixed.** `successor_priced_sql` now also requires the successor's *latest* quote by
  `$as_of` to carry the class pair's symbol (`arg_max(ticker, price_date)`), not any older one.
  `test_c2_a_successor_now_quoted_under_another_class_does_not_price_the_predecessor` failed first,
  then passed. Moving historical quotes to the predecessor stays deferred, as approved.
- **C4, fixed.** `counts()` now also counts a 12-month window holding an 8-K or 8-K/A from
  `nt8k_index` that has no submissions row with items (the row may be missing altogether). Old
  rows with NULL items still count. `test_c4_an_8k_only_in_the_index_counts_as_missing_items`
  failed first, then passed. The figure stays a diagnostic. Coverage limit: `nt8k_index` starts
  at 2011q1.
- **C6/C8, fixed (user, 2026-12-10: dated proof, keep the Dec 10 run as a labelled sensitivity).**
  - The rule: `listed_sql` admits a filer at `$as_of` only with dated evidence that a listing
    began, filed by `$as_of`, and no 25, 25-NSE or 15-12B filed after it and by `$as_of`.
  - The evidence: a Form 8-A12B or 8-A12B/A (new `listing_index`, migration 31, Spec `LISTINGS`,
    `ingest listing-index`; same body proofs as the exit index), or a common-class cover whose
    `security_reads.filed` is by `$as_of`. A later Form 25 is no longer evidence.
  - Why 8-A12B: the copy's cover reads date almost only 2026 filings (3,150 issuers in 2026, 11
    before). Without a dated entry form, the rule would have emptied 2012-2025.
  - Unknown bucket: filers with no dated evidence are counted per year in `gap_by_year`
    (`unknown_listing`) and shown in the report, not shadowed.
  - Coverage: `require_listing_index` refuses a run unless the listing index is read from 1993q1
    through the last rebalance.
  - Cache: `listing_index` is a dated shadow input, and so is `security_covers` (now through
    `security_reads.filed`).
  - Limits, also stated in the report: neither form names its class (a preferred or note listing
    can stand in, and a delisting of another class can end one), and listings registered before
    EDGAR with no later 8-A12B stay unknown.
  - Tests, all of which failed first, then passed:
    - a registration after the rebalance;
    - a registration (and /A) before it;
    - a delisting after the last registration, then a new registration;
    - a cover dated by its filing;
    - an eventual delisting alone (it replaces the old C6 test, which expected the opposite);
    - the listing quarter keeping only 8-A12B lines;
    - the 1993q1 coverage refusal;
    - the unknown count.
  - Rerun: the ingest went onto a copy of the Dec 10 copy, not live. Migration 31 exists only on
    this branch, and the deployed daily refuses a database newer than its code. Results:
    - Data: `edgar-snapshot-2026-12-10b-sv.duckdb`, sha256 0fa5c284...21fd4e9 (in full in the note).
      Listing index: 37,042 lines, 16,004 filers, 1993q1-2026q4, no failed quarter.
    - First try refused by the new coverage check. EDGAR's 1993 pilot files end weeks early
      (1993q1's newest line of any form is 1993-02-26), and the newest-line bound could not prove
      them whole. Fix 05c4c2f: a quarter whose file SEC last modified after the quarter ended is
      whole (`test_a_quarter_whose_index_sec_rebuilt_after_it_ended_is_whole`, failed first).
    - Report `reports/m13-survivorship-2026-12-10b.md`, code 05c4c2f, 2,810 s: **survives**. Low E
      +9.6% (-3.4% to +30.8%), central +12.2% (-0.2% to +32.6%), high +14.8%. Shadow picks 71 (was
      100), exits none 67, merger 4.
    - Listing unknown (unpriced, no dated evidence; not shadowed): 505 in 2012 down to 59 in 2026.
    - 8-K windows with missing items: 0. The same query on the Dec 10 population gives Codex's 10;
      all 10 belong to filers the dated rule removes.

Round 3, 2026-12-15 (Claude; answers the round 2 re-check at 8295a1f):
- **C9, fixed in part; the rest labelled (user, 2026-12-15: option 1, tighten the rule and label
  the result).** The form index has no class and no exchange certification date, so the run cannot
  require effective common-class evidence. Instead:
  - Rule (`listed_sql`, commit 4ecd839): only an original Form 8-A12B starts a listing
    (`LISTING_ENTRY_FORMS = ("8-A12B",)`), and only if no 25, 25-NSE or 15-12B was filed before
    it. An 8-A12B/A never starts one. An 8-A12B after a delisting does not readmit. A cover
    naming a common class, filed by the rebalance, still counts at any date. The cost: a real
    relisting stays out.
  - Tests, all of which failed first, then passed:
    - `test_c9_an_amendment_never_starts_a_listing`;
    - `test_c9_an_amendment_after_a_delisting_does_not_readmit` (your CIK 1241 case);
    - `test_c9_a_registration_after_a_delisting_does_not_readmit` (an unrelated-class filing after
      a common delisting);
    - `test_c9_a_common_cover_after_a_delisting_still_lists`;
    - `test_c9_the_report_counts_shadow_picks_with_no_class_proof`.
    - The C8 tests now cover 8-A12B only. The re-registration case now expects no listing.
  - Label: the report's Reading line and Listing bullet call the shadow population an
    issuer-level registration sensitivity, not proof that the common stock was listed.
    `counts()` adds `shadow_picks_without_class_proof`.
  - Coverage, quantified on the 12-10b copy:
    - Class: 63 of 69 shadow picks have no common cover filed by the rebalance.
    - Effective date: 0 of 69 have a dated exchange certification. No source in the database
      carries one.
  - Rerun on the same read-only 12-10b copy, code 4ecd839, 4,094 s
    (`reports/m13-survivorship-2026-12-15.md` and `.json`, copied unedited): **survives**.
    - Low E +9.8% (-3.4% to +31.8%), central +12.4% (-0.2% to +33.5%), high +14.9%.
    - Shadow picks 69 in 49 months (was 71 in 51). Exits: none 65, merger 4.
    - Listing unknown: 537 in 2012, 66 in 2026.
  - The note marks Dec 10b superseded, and calls Dec 15 a proposed report of record only as an
    issuer-level sensitivity.
- **C10, fixed.** Commit 9fa230b. A late Last-Modified now proves a quarter whole only for
  `source = 'full-index'` and a quarter in `PILOT_QUARTERS` (1993q1-1993q4). Every other quarter
  needs its newest line on or after the quarter's last day, as before.
  - Tests, all of which failed first, then passed:
    - `test_c10_a_late_modified_partial_quarter_is_still_a_gap` (your 2024q2 daily-index case);
    - `test_c10_the_late_modified_exception_is_only_the_1993_pilot_full_index` (1994q1
      full-index and 1993q2 daily-index both stay gaps);
    - `test_c10_the_three_pilot_quarters_on_the_12_10b_copy_stay_whole`.
  - On the 12-10b copy:
    - Listing 1993q1-2026q4 and exit 2010q4-2026q4 have no gaps.
    - Only listing 1993q1-q3 (full-index, no 8-A lines) rely on the exception.
- Tests: 84 survivorship tests pass.

Round 4, 2026-12-19 (Claude; answers the round 3 re-check at 2604412):
- **C11, fixed.** Commit 2205010. Reproduced: with a timely cover for another CIK only, the count
  fell from 1 to 0.
  - The outer row in `counts()` is now `pick`, so both the issuer and the date bind to it.
  - `common_cover_sql` raises for an outer alias `c` or `r`, the names of its own tables. Its only
    other caller, `listed_sql('f.cik')`, was not affected. The listing SQL is unchanged, so the
    shadow snapshots on the copy stay valid.
  - Tests, all of which failed first, then passed:
    - `test_c9_the_report_counts_shadow_picks_with_no_class_proof`: another issuer's timely cover,
      then the pick's own later cover, leave the count at 1. Its own timely cover makes it 0.
    - `test_c11_the_cover_query_refuses_an_outer_alias_it_would_shadow` (`r` and `c`).
  - Full rerun on the same read-only 12-10b copy and cache, 858 s
    (`reports/m13-survivorship-2026-12-19.md` and `.json`, copied unedited): **69 of 69**, your
    number. Every other count, E and H is equal to Dec 15's. Four interval ends differ in the last
    float digit. The reading is still "survives".
  - The round 3 answer above says 63 of 69; that was this bug.
- Tests: 86 survivorship tests pass.

## Re-check (Codex)

Re-check of PR #126 at `40a14eff1377d83d4e724509147305e296342059` (2026-12-10).

- **C1: agree** for the two continuation checks. The shared active-edge predicate requires both public filings and the quoted class at the population or horizon cutoff. The separate historical de-duplication path is addressed in C2.
- **C2: disagree in part.** Moving historical quotes to the predecessor can stay deferred as approved. The tested XOM case supports removing duplicate benchmark exposure. The new generic predicate at `src/survivorship.py:145–151` still uses future lineage to change historical eligibility and treats any matching old quote as proof of present priced-panel representation, without requiring the latest class or showing an observed return. Limit the correction to documented same-series identity in the priced panel, or label this as a retrospective sensitivity and quantify it. Keep the deferred ownership work separate. Test a successor history where the old matching ticker is followed by an unrelated or mismatching priced class.
- **C3: agree.** Snapshot fingerprint includes the two derived SQL definitions and raw listing/lineage inputs. The regression changes only an exit rule and requires a rebuild.
- **C4: disagree in part.** Verified the Form 25/15 bounds use the body's coverage stamp and the saved run includes the additional 2010q4 body (634 rows). The 8-K half of the original finding remains. `counts()` at `src/survivorship.py:352–355` starts from `filings_8k`; the event can be indexed and the entire submissions row missing. On the Dec 10 frozen copy and cached shadow rows, with mature dates through 2025-10-31, I took distinct `(n.cik,n.filed)` from `nt8k_index n LEFT JOIN filings_8k k USING(cik,accn)` with `n.form_type IN ('8-K','8-K/A') AND k.items IS NULL`, then counted shadow issuer-months containing a filing in `(as_of,last_day(as_of + INTERVAL 12 MONTH)]`. Result: **10**, while the report says **0**. Reuse index/submissions parity, show coverage limits, and test an accession present only in the index. The current test seeds a submissions row with NULL items and misses the absent-row case.
- **C5: agree.** Dates still come from the amendment's filing day and the isolated Item 1.03 case is covered.
- **C6: disagree.** The rule now excludes Publix, but the replacement gate uses records appearing after selection. See C8.
- **C7: agree.** The inclusive comparison excludes the float's same-day exit, and a float filed after an older exit remains eligible.

### C8. Future listing records control earlier eligibility and the rerun's verdict
- Severity: high (look-ahead and wrong historical shortlist).
- Where: `src/survivorship.py:128–137,174`, `tests/test_m13_survivorship.py:553–557`.
- Evidence: `listed_sql` treats any common cover or eventual delisting as evidence of a listing at every earlier date. A later Form 25/15-12B establishes that a security was listed before the exit, but provides no lower bound for when it began trading. An eventual listing can thus retroactively admit an issuer during a pre-listing or OTC-only period. In the existing fixture at the 2024-09-03 rebalance the population is `[]`; inserting only a 2025-03-01 Form 25-NSE changes it to `[1241]`. The current test explicitly expects that result. In the Dec 10 frozen copy and cache I reproduced all **100** shadow pick-date rows by applying the default rank SQL to the shadow Parquets. For **80/100**, the first available qualifying record was after as_of (minimum of common-cover `security_reads.filed` from successful reads and `exit_index.filed` for 25/25-NSE/15-12B). This measures evidence timing, not the number of firms actually unlisted on pick day.
- Test: Use one issuer with a first listing strictly after the rebalance, another with dated exchange listing coverage spanning the rebalance and a subsequent Form 25, and one with only an eventual delisting. Require dated entry evidence for positive membership and an explicit unknown bucket for missing start dates. Match the common class, preserve excluded cases and update cache dependencies. Rerun the correction or relabel and report the extant retrospective run separately, including its dependence on the coverage rule. The current low E of +7.8% computes as “survives” for its inputs; it does not clear the intended point-in-time condition.

Both independently saved rerun artifacts match the committed copies byte for byte. The reviewed source and test trees match the run commit `ed13de4`. This verifies provenance and arithmetic presentation, with the above eligibility and coverage findings still open.

### Round 2 re-check (Codex, 2026-12-15)

Verified at `7a10c6d8026941787f8e42c7c0eb723ff57e4529`. The 76 survivorship tests passed. The saved 12-10b JSON and Markdown match the committed files byte for byte, and the source and tests match run commit `05c4c2f`.

- **C2: agree for the verified de-duplication and stated deferment.** The latest successor symbol now controls the match and the new class switch fixture covers it. Historical price ownership remains separate.
- **C4: agree on the index-only 8-K correction.** Independent read-only anti-join of the new shadow windows through maturity to both 8-K sources returns zero missing-item windows. The new quarter completeness shortcut raises a separate issue (C10).
- **C6/C8: agree that the original future-record leak is closed.** The revised predicate requires the filing to be public by the rebalance. Its interpretation of a filing as an effective common-equity listing still needs correction (C9).

### C9. A public 8-A filing can admit equity before listing or reopen a delisted issuer
- Severity: high (wrong shadow population).
- Where: `src/survivorship.py:128–152`, `tests/test_m13_survivorship.py:620–634`.
- Evidence: The code treats an issuer's latest 8-A12B or 8-A12B/A as a listing start for the screened equity. SEC Form 8-A General Instruction A(c) requires the later of filing and exchange certification, and can also require Securities Act effectiveness. The index row proves a filing date with no class or effective-date evidence. In the in-memory fixture an issuer is excluded after a Form 25-NSE, then is admitted as CIK 1241 when the only added record is an unclassified Form 8-A12B/A. A filing amendment or a listing of a preferred or debt security cannot establish relisting of the screened common equity. On the read-only 12-10b copy, default ranking of the frozen shadow Parquets reproduces all 71 pick-dates, and **all 71** lack a successful common-cover read filed by the rebalance. This shows dependence on the form-index proxy. [SEC Form 8-A, General Instruction A(c)](https://www.sec.gov/files/form8a.pdf#page=1)
- Test: Seed a common registration with exchange certification after the rebalance, an unrelated-class filing after a common-share delisting, and an amendment to the ended registration. Require dated effective/common-class evidence before admission. If only the index is feasible, identify the result as an issuer-level registration sensitivity and quantify the missing class and effective-date coverage before proposing it as the report of record.

### C10. Last-Modified can mark an incomplete quarter as covered
- Severity: medium (missing exits or listing evidence silently pass a required guard).
- Where: `src/survivorship.py:384–407`.
- Evidence: A post-quarter Last-Modified suffices regardless of the last covered date and the source. An in-memory `exit_quarters` row for 2024q2 with a 2024-05-01 bound, `source='daily-index'` and Last-Modified of 2025-02-01 returns zero gaps through June 30. Republishing early daily bytes does not supply the missing dates. The rule applies to all listing and exit quarters, including modern files, though the cited reason is the 1993 pilot.
- Test: Retain the normal coverage refusal for a late modification with an early bound. Scope any accepted 1993 exception to documented pilot evidence or enumerate it as an explicit coverage exception. Verify a late-dated partial source still returns the quarter as a gap.

### Round 3 re-check (Codex)

Verified at `2604412edf5d88cab871e14e5e8f27ee04023efb`. Nine focused C9/C10 tests passed. The Dec 15 JSON and Markdown match the saved output byte for byte.

- **C9: agree on the narrower admission rule and the user-approved issuer-level sensitivity.** Neither an amendment nor a new index registration following a delisting can reopen the issuer. A dated common cover is a separate route. This still does not establish an effective common-class listing. The attempted coverage disclosure needs the correction below.
- **C10: agree.** The Last-Modified exception now applies only to a 1993 full-index pilot quarter. The modern partial-body and 1993 daily-index fixtures both refuse coverage. The frozen copy has no gaps over the required listing and exit intervals under the revised rules.

### C11. Another issuer's common cover reduces the missing-class count

- Severity: medium (the report overstates evidence for common-share listing).
- Where: `src/survivorship.py:148–151,391–392`, `tests/test_m13_survivorship.py:781–788`.
- Evidence: The outer ranked-row alias is `r`. `common_cover_sql('r.cik')` also aliases the inner `security_reads` table `r`, so the issuer comparison binds to the inner table. The date still binds to the outer row, since the inner table has no `as_of` column. With one pick for CIK 1 and a common cover for unrelated CIK 2, the shipped anti-join reports zero missing while the correctly correlated query reports one. Re-ranking the frozen shadow Parquets yields the reported 69 picks over 49 months. With the shipped alias, 63 lack a cover. With a distinct outer alias and the same data, **69 of 69** lack one. This is a reporting query, separate from the listing predicate. The full-window low E in the saved run is +9.8371%, and the sign-rule reading for those inputs is unchanged.
- Test: Extend the C9 count fixture with a timely cover for another CIK and require the missing count to remain one. Add a dated cover for the pick itself and require the count to become zero. Correct the saved disclosure and the note using a same-copy check. Preserve the documented issuer-level interpretation.

### Round 4 re-check (Codex)

Verified at `e797601a0ef7fcd5d1ee31e86c5168f0cb103c09`. Four focused offline tests passed.

- **C11: agree.** The count in `src/survivorship.py:394` now correlates the cover to the pick's CIK and rebalance date. The regression keeps the count at one with another issuer's timely cover or the pick's own later cover, then drops it to zero with the pick's own timely cover. Both former colliding aliases are rejected.
- The Dec 19 Markdown and JSON match the saved `out-c11` files byte for byte. The reviewed source and tests match run commit `2205010`. Of 69 picks across 49 months, all 69 lack a dated common cover. Compared with Dec 15, that count and four floating-point interval endpoints are the only result changes. This re-check used in-memory fixtures and saved output.

## Outcome (user)

_Only for findings still disputed after two rounds._
