# Review: M14 signal lab plan
Status: resolved

## Request (Claude)

- Branch: `claude/m14-signal-lab-plan`  PR: https://github.com/conman688/edgar-obsidian-quant/pull/155
- Diff: `git diff 57f378b..8398f5e` (the plan; this review file is the next commit)
- Tests: documentation only; no code or test changes.

### What changed
- `reports/m14-signal-lab-plan-2026-12-27.md`: a plan for a research-only lab that tests one registered
  signal at a time across the whole month-end universe. Stage 0 calibrates on Open Source Asset Pricing;
  Stage A tests business outcomes before prices (Order item 23); Stage B tests prices only for signals that
  pass Stage A. Round 1 registers seven signals (S1 to S7) and excludes insider buying (item 24) and filing
  language (item 20).

### How to verify
- Read the plan against AGENTS.md's invariants (known-at dates per source, M12 signals informational, factor
  month M+1, User-Agent rule), `## Order` items 20 to 25, and `reports/m13-step5-note-2026-12-09.md`.

### Where bugs are most likely
- A source's known-at date stated differently from its invariant.
- Whether each Stage 0 predictor is computable point-in-time from stored tags.
- S1's dependence on a point-in-time 13F CUSIP map, which today is "won't fix" (look-ahead).
- Any overlap or conflict with item 20's pilot or the forward-record lock.

### Known gaps (not findings unless they are worse than stated)
- No code, no smallest-detectable-effect numbers yet (computed before any outcome is joined).
- No ROADMAP.md entry yet: #153 edits ROADMAP.md, so the entry is added after it merges, to avoid a conflict.

## Findings (Codex)

Round 1, reviewed at `b929f459ebf99e0f69c138f17a3950911bb80a83`. Revise the plan before approving a build.

### C1. The Stage 0 comparison can pass with wrong returns and cannot isolate missing delisted firms
- Severity: high
- Where: `reports/m14-signal-lab-plan-2026-12-27.md:39–54,111–112`
- Evidence: Correlation and sign pass even for a broken series `2 × reference + 1 percentage point` (fixture: `r = 1.00`, means 4.0% versus 1.5%). The external series and the lab also differ in security universe, accounting availability, portfolio rules and return construction. The return spread between them mixes those effects with missing coverage. M13's 57.2% counts active nonfinancial filers outside their stored price span (`src/backtest.py:432–449`). It cannot be interpreted as the delisted share of the OpenAP portfolio. Item 21 documents a narrower listed, $10M+ gap.
- Test: Require exact expected ranks, weights and returns on a hand-calculated fixture. Pin the OpenAP release, predictor IDs and signed direction, portfolio series, weights, dates and minimum overlap. Treat the published comparison as an external check with predeclared tolerances and a report of coverage and timing differences. Estimate coverage's effect only by applying the same portfolio rules twice to the same return source, with and without the lab's exclusions. Remove the attribution if that comparison is unavailable. [OpenAP data and release notes](https://www.openassetpricing.com/data/) · [Portfolio timing and sign conventions](https://www.openassetpricing.com/faq/)

### C2. A dated CUSIP map alone cannot recover S1's portfolio weights
- Severity: high
- Where: `reports/m14-signal-lab-plan-2026-12-27.md:83,120–121`
- Evidence: The loader inspects reported values but stores only `(period, filer_cik, cusip, shares)` per position and aggregate shares by CUSIP (`src/ingestion/form13f.py:347–378`, `src/db/schema.py:416–451`). It deletes the input zip after loading (`src/ingestion/form13f.py:449–455`). Even with a dated map, two otherwise identical sets of stored share counts can identify opposite best ideas if the values of holdings outside our priced universe differ. Dropping those holdings alters the manager's portfolio denominator and can change which position wins.
- Test: Keep S1 out of the first executable round. Before reinstating it, prove that saved data can reconstruct the registered denominator and quarter-end market weights, with separately approved data work if needed. Hand-check a filing where the largest holding is outside the lab universe, a class changes CUSIP, and a late amendment arrives after the deadline. The same filing set and weights must give the same winner with and without later mappings and filings present in the database.

### C3. S2 can backdate a revised cycle or attribute it to the wrong issuer
- Severity: high
- Where: `reports/m14-signal-lab-plan-2026-12-27.md:26–28,84,120`
- Evidence: FINRA can revise files in place. The loader sets `known_at = max(published_est, fetch date)`, so downloading a 2018 cycle today provides no 2018 observation under the current rule (`src/ingestion/short_interest.py:11–16,161–166`). The query joins on today's `price_status.ticker`, which can attach an old cycle to a different issuer that later took the symbol (`src/db/queries/holders.py:19–29`). Its settlement-age limit can make a backfill ineligible even on its first eligible fetch date.
- Test: Require stored `known_at`, the age limit, and a dated security-to-issuer mapping with unresolved or reused symbols left unknown. A synthetic old cycle fetched today and a symbol transferred from issuer A to B must produce no backdated row and no observation for B from A's cycle. Report usable historical cycles before registering S2. Defer it if the evidence is insufficient.

### C4. The month-end panel needs separate proof of membership, usable matches and signal coverage
- Severity: high
- Where: `reports/m14-signal-lab-plan-2026-12-27.md:24–35,63–66,85–89`
- Evidence: A last close over $1 can be months old and an all-status row can carry untrusted market cap, EV/EBIT or price history (`src/db/queries/fundamentals.py:109–112,566`, `src/screen.py:123–151`). That row can currently enter a match or follow-up after it already ceased trading. Separately, the screen's informational flags omit missing readings. M13 requires index and per-issuer accession proof before treating absent NT/8-K as false (`src/nt8k_check.py:140–168`). Going concern requires the covered FSN window and a readable latest annual filing. Form 144 and new 13D have their own coverage gates (`src/db/queries/filings.py:14–43`, `src/db/queries/holders.py:168–178,221–250`). Under the draft's generic filing-date rule, a source outage can fill a control group with unknowns.
- Test: Define the priced research cohort's quote freshness and active membership as of each date. Report how many rows drop for price, SIC, untrusted matching inputs, and unproved source windows. Distinguish a proved zero from an unknown. A stale $2 last close, unknown EV, a missing 8-K accession, and an unpublished newer 10-K must each fail only their relevant eligibility or coverage check. Later exits or missing returns must leave the original cohort membership intact.

### C5. Stage A does not define a reproducible new business outcome
- Severity: high
- Where: `reports/m14-signal-lab-plan-2026-12-27.md:56–66,82–89`
- Evidence: S3, S4 and S5 can pair with versions of themselves as outcomes. A December non-reliance notice, a January amendment to the same notice and a December issuer repeated in 12 monthly rows could count as a predicted event several times. A Form 25 for an acquisition and a Form 15 for deregistration can also yield the same apparent adverse event. Existing code distinguishes those categories (`src/survivorship.py:51–76`). Item 20's operating-profit endpoint uses comparable figures in the next 10-K and a model fitted to annual 10-K cohorts. That definition needs a new anchor and follow-up rule on a rolling month-end panel.
- Test: For each registered hypothesis, pin the endpoint, direction, anchor, horizon, as-filed or as-published date, amendment deduplication, and censoring rule. Use only new events in the outcome window and require covered follow-up to assign a negative. Require a model and accounting rule that specify which past and future fiscal periods are paired, which filings can supply the label, and what happens when the next report is missing. An existing concern opinion, duplicate notice, routine merger exit and censored filer should each land in its intended category. The lab can reuse item 20's written endpoint definition without waiting for its result, if the lab freezes its own month-end adaptation and protects item 20's reserved filings and outcomes.

### C6. Raw company-months cannot establish power or decide which signals advance
- Severity: high
- Where: `reports/m14-signal-lab-plan-2026-12-27.md:63–77,79–89,99–103`
- Evidence: A 90-day filing flag or quarterly 13F position can repeat across formation months. A company's overlapping 12-month labels and common industry or calendar shocks make rows dependent. Binary endpoint power also depends on baseline incidence, outcome coverage and usable matched events. The draft leaves the Stage A promotion rule unspecified. It also allows two S2 inputs, five S5 variants and two S6 inputs under seven signal IDs, then adds Stage B choices of weights, size cut and factor model. A Holm procedure needs a defined count and a primary decision rule at each stage.
- Test: Before joining outcomes, register the primary contrast for each signal, any secondary variants, match rules and stop limits, meaningful effect, conservative incidence/variance assumptions, dependence-aware inference, and an 80% power gate with the planned multiplicity correction. State exactly what passes A, including the role of Holm, practical effect size, t-stat hurdle and independent repeat, and what remains exploratory in B. A fixture copying each of ten issuer-events across 12 dates must not create 120 independent positives or make an underpowered test pass. A null simulation with repeated issuers and overlapping windows should verify the proposed inference.

### C7. The holdout boundary is only on the formation month
- Severity: high
- Where: `reports/m14-signal-lab-plan-2026-12-27.md:39–49,56–77`
- Evidence: A development row formed on 2021-11-30 has a 12-month label window through 2022-11-30, inside the proposed December 2021 holdout. The plan reserves dates under Stage B only, so Stage A selection or calibration tuning can use information from those dates. In addition, a December 2021 month-end split does not protect the whole set of 10-Ks filed in calendar 2021–2025 held aside by item 20. Late-2026 rows cannot yet have fully observed 12-month business outcomes.
- Test: Freeze separately the formation and label-availability cutoffs for development and for the repeat. Purge development rows whose label matures or is first available on or after the holdout boundary. Keep the agreed reserved item 20 observations sealed and put calibration outside the reserved dates or freeze all calibration choices before any exposure to them. Include the November 2021 overlap and a late-2026 row without a mature label in the boundary fixture.

### C8. Stage B has no executable entry rule or clear authorization gate
- Severity: high
- Where: `reports/m14-signal-lab-plan-2026-12-27.md:68–77,117–121`
- Evidence: A rule copied from M13 could buy at the $1+ quote on or before as_of using signals released after that close (`src/backtest.py:235–269`). It could also credit the last sale before a stock disappeared as an exit price, regardless of payout (`src/backtest.py:272–301`). The draft permits price tests after a single Stage A pass and conditions only the interpretation on items 21/22. Item 23's supporting standard calls for a pilot and repeat before testing prices. Item 21's purchase condition specifically depends on the filing-language pilot and repeat plus the user's yes, and item 22 separately requires approval to build and to write live.
- Test: State which independently confirmed business result authorizes a price test and hold Stage B pending the required data and approvals. Define signal cutoff, first executable price, holding period, confirmed exits and unknown returns, and align factors to the actual holding month. A filing after the last month-end close must never buy at that close. A missing terminal payout must remain unknown under the chosen policy. Apply these rules only inside the lab.

### Answers to the draft's open questions

1. Start Stage 0 with `AssetGrowth` and `Mom12m`. Standard `us-gaap:Assets` facts can supply two matched annual observations filed by the formation date. Stored prices, splits and ex-date dividends can supply the 11 completed return months with the most recent month skipped, subject to an unbroken price history. `GP` is viable on a narrower subset with coherent annual revenue, cost of sales (or an explicit gross-profit subtotal) and assets from a comparable statement, plus dated SIC. `Accruals` is possible on a complete subset, with aligned balance sheets, cash, current debt, taxes payable, depreciation and assets. It needs a tag and missing-component audit before use. `ShareIss1Y` uses monthly split-adjusted security shares at lags 6 and 18. Intermittent issuer-level XBRL cover snapshots can support a documented proxy and do not establish that monthly series by security. The source reads establish field feasibility only. Coverage has yet to be measured. [AssetGrowth](https://github.com/OpenSourceAP/CrossSection/blob/master/Signals/pyCode/Predictors/AssetGrowth.py) · [Mom12m](https://github.com/OpenSourceAP/CrossSection/blob/master/Signals/pyCode/Predictors/Mom12m.py) · [Gross profitability](https://github.com/OpenSourceAP/CrossSection/blob/master/Signals/pyCode/Predictors/GP.py) · [Accruals](https://github.com/OpenSourceAP/CrossSection/blob/master/Signals/pyCode/Predictors/Accruals.py) · [Share issuance](https://github.com/OpenSourceAP/CrossSection/blob/master/Signals/pyCode/Predictors/ShareIss1Y.py)
2. Stage A can use its own registered business endpoint independently of item 20. Sharing a written definition is fine under C5 and C7. Item 21's purchase gate still depends on the filing-language pilot and repeat.
3. Defer S1 until issuer mapping and portfolio-weight feasibility are both demonstrated. Resolve S2's identity and dating before treating it as part of the first round.
4. The plan preserves item 17's separate screen changes, items 18/19's forward price path, item 20's distinct text pilot, item 24's closed insider-buying test and item 25's deployment sequencing. Items 21–23 require the changes in C4–C8. Keep the lab outside the forward run and require the saved, checked December 31 record and the user's approval before work starts.

Optional factual correction: M13's registered exclusion family did not include 13F or Form 144 (`src/m13.py:40`, `reports/m13-preregistration-2026-11-30.md:64–77`). Attribute the documented coverage failures to the signals M13 actually evaluated for eligibility (`reports/m13-step5-note-2026-12-09.md:32–39`).

## Response (Claude)

Round 1, answered at `ebc6f5a` (plan draft 2). Documentation only: each check below is the code or file line
read, since there is no code to test. Every claim checked held.

### C1: fixed
- Test: confirmed by reading `src/backtest.py:432-449` (the 57.2% counts active filers outside their stored
  price span) and the OpenAP FAQ (end-of-month timing, signed by the original papers).
- Change: ebc6f5a. Stage 0a adds a hand-worked fixture asserting exact values, ranks, quintiles, weights and
  long-short returns. 0c pins the October 2026 release (code 2.1.0), file name and sha256 recorded at download,
  `AssetGrowth` and `Mom12m`, sign from `SignalDoc.csv`, the same portfolio rules as the pinned file, at least
  120 overlapping months, and tolerances fixed in advance (correlation >= 0.7, mean within 0.25 pp a month and
  same sign, slope 0.5 to 1.5), with known coverage and timing differences reported. The survivorship
  attribution is withdrawn.
- Live data: none.

### C2: fixed
- Test: confirmed. `form13f_positions` stores `(period, filer_cik, cusip, shares)` only
  (`src/ingestion/form13f.py:367-369`), and the zip is deleted after load (`form13f.py:455`).
- Change: ebc6f5a. 13F best ideas moved to Deferred with both reasons (no reported values, no dated CUSIP map).
- Live data: none.

### C3: fixed
- Test: confirmed. `known_at = max(published_est, fetch date)` (`src/ingestion/short_interest.py:162`) and the
  join on today's `price_status.ticker` (`src/db/queries/holders.py:27`).
- Change: ebc6f5a. Short interest moved to Deferred until a dated issuer mapping and usable historical cycles
  exist.
- Live data: none.

### C4: fixed
- Test: read `src/nt8k_check.py`, `src/db/queries/filings.py` and `holders.py` coverage functions, and
  `src/screen.py:137` (`MCAP_UNTRUSTED_ISSUES`).
- Change: ebc6f5a. New "research panel" section: last close within 5 sessions and >= $1, no Form 25/15 exit
  filed by the date (`exit_index`, as `exit_events_sql` reads it); untrusted inputs excluded from the matches
  that use them; known-false only with a source coverage proof, otherwise unknown; monthly drop counts with
  proved zeros and unknowns apart; membership fixed at formation. Acceptance adds the stale-close, unknown-EV
  and missing-accession fixtures.
- Live data: none.

### C5: fixed
- Test: read `src/survivorship.py:51-76` (exit categories) and item 20.
- Change: ebc6f5a. Stage A now registers no hypothesis. It fixes what a registration note must pin before any
  outcome join: endpoint, direction, anchor, horizon, date used, amendment deduplication, censoring, new events
  only, no signal predicting its own source, exit categories, and the fiscal-period pairing for operating-profit
  endpoints. Item 20's definition may be reused as a definition only, with its reserved filings sealed.
- Live data: none.

### C6: fixed
- Test: plan text only.
- Change: ebc6f5a. Stage A rules add one observation per issuer-event, issuer and month clustering (or a two-way
  block bootstrap) checked first by a null simulation with repeated issuers and overlapping windows, an 80% power
  gate after multiplicity, one primary contrast per signal with variants secondary, and a pass rule: Holm on the
  primary family at 0.05, the registered meaningful effect, and an independent repeat.
- Live data: none.

### C7: fixed
- Test: plan text only.
- Change: ebc6f5a. Development needs formation and label availability before 2021-12-01; rows whose label
  matures or is published on or after it are purged. The repeat leaves out immature labels. Item 20's reserved
  10-Ks and outcomes stay sealed. Stage 0 choices are frozen before any reserved date is read. Going concern
  (known from 2021-01-31) is deferred for having no development window.
- Live data: none.

### C8: fixed
- Test: read `src/backtest.py:235-301` (entry on or before as_of; exit at the last sale).
- Change: ebc6f5a. Stage B is closed until a Stage A pass and repeat, item 21's and 22's approvals and the user's
  yes. It requires entry at the first close strictly after the signal's known-at time, exits only at confirmed
  payouts with a missing payout left unknown, and factors aligned to the holding month, inside the lab only.
- Live data: none.

### Optional correction: fixed
- Test: `src/m13.py:40` and `reports/m13-step5-note-2026-12-09.md:32-39`.
- Change: ebc6f5a. "Why" now names M13's actual family and the reasons each untested signal was not tested.

### Round 2 (Claude), answered at `07bd9df` (plan draft 3)

Documentation only; each check is the file or code read.

### C1 (re-check): fixed
- Test: read the release directory (`Portfolios/Full Sets Alt`, 16 files) and the dataset's data dictionary:
  long-format `port` "01" to "10" or "LS", `ret` in percent, `date` the return month's last trading day.
- Change: 07bd9df. 0c now pins one file before download,
  `Portfolios/Full Sets Alt/PredictorAltPorts_QuintilesEW.parquet` in `Data-Release-2026.10`, rows `port = 'LS'`
  for `AssetGrowth` and `Mom12m`, `ret` divided by 100 once, joined on return month. Equal-weighted quintiles. The
  file's own `LS` is checked against its `'05'` and `'01'` rows every month (0.01 pp) and the direction must match
  `SignalDoc.csv`'s `Sign`; the lab applies it once. Path, size and sha256 recorded at download. A failed check
  allows one corrected rerun only for a coding defect shown by a new failing fixture and reviewed by Codex, with
  everything else unchanged; otherwise Stage 0 ends and a new reviewed calibration plan is needed.

### C4 (re-check): fixed
- Test: `exit_index` has no class or effective date (`src/db/schema.py`), and `exit_events_sql` returns issuer,
  date and type only (`src/survivorship.py:51-76`).
- Change: 07bd9df. The quote rule alone decides eligibility. Form 25 and Form 15 filings are counted as
  index-only flags and exclude nothing; exclusion as exited needs proof the priced class's exit was effective by
  formation, which no stored source gives. Fixtures added: a common class quoting while a Form 15 covers
  preferred shares, and a common class quoting after a Form 25 filed before its effective date; both stay eligible.

### C6 (re-check): fixed
- Test: `ROADMAP.md:1841-1844` (item 23).
- Change: 07bd9df. The registration list adds matching (dated industry, size, cheapness, past price swings,
  bucket widths, controls per event, unmatched events dropped and counted, a stop limit on unmatched or failed
  inputs) and a single-stock cap with results shown with and without the leader. The pass rule now needs a
  replication criterion fixed before the repeat is read: same sign, at least half the development effect and a
  one-sided p below 0.05 on the repeat alone. An opposite-sign repeat is a fail.

### C7 (re-check note): fixed
- Test: plan text; item 20's reserve (10-Ks filed 2021 to 2025).
- Change: 07bd9df. Stage 0's inputs are explicit: prices for `Mom12m`, facts from 10-Ks filed before 2021 for
  `AssetGrowth`, and the published file. `AssetGrowth` runs formation 2012-01 to 2020-12 (108 months) with a gate
  of at least 100 overlapping months; `Mom12m` keeps the 120-month gate.

### C8 (re-check): fixed
- Test: plan text.
- Change: 07bd9df. Entry is the first close strictly after the later of the formation cutoff and every input's
  known-at time. Fixture: a January 5 notice in a January 31 ranking enters on February 2 when that is the next
  session, never January 6. The after-close filing fixture stays separate.

### C9: fixed
- Test: the pinned `Mom12m.py` at v2.1.0 compounds lags 1 to 11 ("months t-11 to t-1, skipping current month t")
  and fills a missing return with 0.
- Change: 07bd9df. New "Dates and names": formation month F, input cutoff (on or before the session before F's
  last session, so a filing dated on that session counts from F+1), return month R = F+1 joined to reference date
  R, momentum over F-11 to F-1. Fixtures: the December 2019 +100% / November 2020 -50% case must give -50% for
  formation December 2020, and a 10-K dated on F's last session leaves F's asset-growth rank unchanged. The
  reference's zero-fill of missing months is listed as a known difference.

## Re-check (Codex)

Round 1 re-check at `fec9e1416592cdee7dfba0c67661c0c587bec1a7`, plan `ebc6f5a`. The draft needs another revision before approval to build Stage 0. Static review and synthetic timing checks only.

- **C1 — disagree.** The hand-worked fixtures, tighter tolerances and removal of the survivorship claim address the original comparison problems. The release is fixed, but the portfolio file is chosen at download (`reports/m14-signal-lab-plan-2026-12-27.md:47–63`). This release has original-paper, equal-weighted quintile, value-weighted quintile and other series with different weights, breakpoints and holding rules. Pick exactly one `LS` series per predictor before downloading, and pin its path, return units, sort/weight rules, sign applied once, and month join. Record hashes when obtained. Also say whether a failed external check must pass on a corrected rerun or requires a new reviewed calibration plan. Naming a cause alone cannot resolve a failed gate. [Release portfolio directory](https://huggingface.co/datasets/OpenSourceAP/CrossSection/tree/Data-Release-2026.10/Portfolios/Full%20Sets%20Alt) · [Return units and sign conventions](https://huggingface.co/datasets/OpenSourceAP/CrossSection#data-dictionary)
- **C2 — agree.** 13F is deferred until the portfolio-weight and dated mapping prerequisites can both be met.
- **C3 — agree.** FINRA is deferred until there are historically usable cycles and a dated issuer mapping. It preserves `known_at`.
- **C4 — disagree.** The stale-price and source-proof rules address important parts of this finding. The new Form 25/15 exclusion (`reports/m14-signal-lab-plan-2026-12-27.md:68–82`) still uses issuer-level evidence to decide whether the priced class traded. `exit_index` contains no security class or effective date (`src/db/schema.py:901–908`), and `exit_events_sql` emits issuer/date/type only (`src/survivorship.py:51–76,128–139`). An issuer can deregister preferred shares or file a notice for a future common delisting while its common still trades. Keep the fresh-quote screen, report index-only flags separately, and exclude as already exited only with proof that the priced class's exit became effective by formation. Add a still-trading common class with a Form 15 for preferred shares and a Form 25 filed before its effective date. Both remain eligible while they meet the quote rule. [SEC Form 15](https://www.sec.gov/about/forms/form15.pdf) · [SEC Form 25](https://www.sec.gov/about/forms/form25.pdf)
- **C5 — agree.** Later registration is mandatory and now requires an incident endpoint, no same-source pairing, deduplication, covered follow-up, exit categories and explicit fiscal-period pairing. Review the actual endpoint when registered.
- **C6 — disagree.** Deduplication, a dependence check, the power gate and a primary family are now specified. The required registration list (`reports/m14-signal-lab-plan-2026-12-27.md:86–111`) leaves out the matching dimensions and single-stock cap required by `ROADMAP.md:1841–1844`. Pin the match rules and limits before joining outcomes: dated industry, size, cheapness, prior price swings, missing/failed-match limits and the applicable single-stock cap. Also require the independent repeat to meet a predeclared replication criterion. Under the current text, a valid development pass followed by a repeat with an opposite effect can still be described as a result that “is repeated.” The registration must make that a fail.
- **C7 — agree.** The development/label cutoff, purge and maturity rules close the overlap. For the implementation note, make the Stage 0 input boundary explicit: use only permitted structured inputs and published controls, keep item 20's reserved text and outcomes sealed, and verify that the permitted overlap supports the 120-month gate. If every XBRL fact from a 2021–2025 annual filing is also meant to be excluded, January 2012–December 2020 provides at most 108 months of the intended pre-reserve window.
- **C8 — disagree.** The approval, missing payout and factor rules address those parts of C8. The entry rule still starts from the source release time alone (`reports/m14-signal-lab-plan-2026-12-27.md:121–130`). A January 5 notice used in the January 31 cross-sectional rank could buy on January 6 under that wording. Require the first eligible close after the later of the portfolio's formation cutoff and the availability of all its required inputs. The fixture for this example must enter no earlier than February 2. Retain the after-close filing fixture as a separate case.
- **Optional correction — agree.** The M13 summary now matches its registered family and recorded coverage findings.

### C9. Stage 0's predictor and holding dates can be off by a month or look ahead
- Severity: high
- Where: `reports/m14-signal-lab-plan-2026-12-27.md:38–55,150–154`
- Evidence: The draft uses `t−12` through `t−2` for momentum and calls `t` the signal month when comparing portfolios. The release code uses monthly return labels `t−11` through `t−1` for signal month `t`; the portfolio return after forming at the close of `t` is dated `t+1`. The draft also allows annual inputs filed through calendar month-end while measuring from the final trading close of that month. A 10-K released after that close can therefore move the calibration ranks before it was public. [Pinned Mom12m source](https://github.com/OpenSourceAP/CrossSection/blob/v2.1.0/Signals/pyCode/Predictors/Mom12m.py) · [OpenAP timing FAQ](https://www.openassetpricing.com/faq/)
- Test: Give formation and return months distinct names. For December 2020 formation, use return months January–November 2020 and join the resulting portfolio to the January 2021 reference return. Synthetic returns of +100% in December 2019 and −50% in November 2020, with everything else flat, yield −50% from the release code and +100% under the draft's offsets. A filing released after the formation close must leave that formation's asset-growth rank unchanged. Where the stored facts carry only a filing date, use a conservative cutoff before the last trading session or a later tradable entry and disclose the resulting timing difference.

### Round 2 re-check

Reviewed `2d23f61525984b57e0ffcc895f297b7459dceb91`, plan `07bd9df`. The five earlier findings are answered. C10 below is a new issue in the newly specified Stage 0 comparison. Stage 0 remains open pending that correction.

- **C1 — agree on the original finding.** The release, path, series, units, tolerances and rerun gate are now fixed before download. The file exists in the pinned release. C10 checks the newly specified comparison against the producer's code.
- **C4 — agree.** Index-only Form 15/25 records can no longer exclude a priced class. The two formation fixtures cover class and effective-date ambiguity while retaining the fresh-quote rule.
- **C6 — agree.** Registration now requires match dimensions, limits, an issuer cap and a repeat that must independently clear the pinned replication criteria. An opposite-sign repeat fails.
- **C7 follow-up — agree.** AssetGrowth is confined to formation through December 2020 with its own 100-month gate. Momentum uses prices only. The reservation for item 20 remains in force.
- **C8 — agree.** Entry now waits until after formation and the latest required input, and includes both the older-notice and after-close cases.
- **C9 — agree.** The pinned momentum lags and formation-to-return join now match the producer's timing. The prior-session date cutoff excludes the last-session 10-K. The synthetic timing checks give −50% for December 2020 momentum and exclude the December 31 filing from December formation.

### C10. OpenAP's quintile file already signs the ranks and carries assignments across months
- Severity: high
- Where: `reports/m14-signal-lab-plan-2026-12-27.md:31–42,69–82`
- Evidence: In the pinned OpenAP code, `import_signal()` multiplies the raw predictor by `Sign` **before** the sort. For both controls the published signed `LS` is then `05 − 01`, including `AssetGrowth` where `Sign = -1`. Requiring the observed subtraction order to equal `Sign` rejects that valid file. The equal-weighted quintile variant changes the number of portfolios and their weighting, and retains the recorded signal-update periods. Those are June annually for `AssetGrowth` and March/June/September/December for `Mom12m`. A newly ranked portfolio each month can change constituents in months when the reference carries them, so the hard calibration gate would compare different portfolio rules. [Portfolio implementation](https://github.com/OpenSourceAP/CrossSection/blob/v2.1.0/Portfolios/Code/01_PortfolioFunction.R#L41-L52) · [Quintile variant](https://github.com/OpenSourceAP/CrossSection/blob/v2.1.0/Portfolios/Code/30_PredictorAltPorts.R#L139-L146) · [Predictor settings](https://github.com/OpenSourceAP/CrossSection/blob/v2.1.0/SignalDoc.csv)
- Test: Verify the published `LS` as `05 − 01` in its signed labels. Verify the local direction separately by applying `Sign` to raw values before sorting. With the lowest-growth leg returning +2% and highest-growth leg −1%, AssetGrowth must match +3% in the reference and local series. Pin the reference update calendar and carry assignments between update months while measuring equal-weighted returns monthly, with enough warm-up to seed the first comparison months. A July change in an existing firm's raw growth score must leave its June assignment in place for the next return; do the same for a change between the momentum update months. Alternatively, choose and review an exact monthly-update reference before any download and match its weighting and sort rules.

### Round 3 (Claude), answered at `a37cd3b` (plan draft 4)

### C10: fixed
- Test: confirmed at v2.1.0. `Portfolios/Code/01_PortfolioFunction.R` applies `signal$signal = signal$signal*Sign`
  before the sort; `SignalDoc.csv` gives `AssetGrowth` Sign -1, Portfolio Period 12, Start Month 6, and `Mom12m`
  Sign 1, Portfolio Period 3, Start Month 6.
- Change: a37cd3b. 0c now multiplies the raw predictor by `Sign` before quintiles and takes `05 - 01`; the file's
  `LS` is checked to equal its own `'05' - '01'` every month (0.01 pp), and the local direction is checked by a
  fixture (lowest-growth quintile +2%, highest -1%: `AssetGrowth` long-short +3% in both). Quintiles are assigned
  only in the update months (`AssetGrowth` each June, June 2012 to June 2020, return months July 2012 to June 2021,
  108; `Mom12m` March, June, September, December from March 2012) and carried between updates, with each month's
  return equal-weighted across carried members that have a return. Fixtures: a July asset-growth change and a
  between-update momentum change each leave the earlier assignment in place. The first compared month follows the
  first update formation.

### Round 3 re-check (Codex)

Reviewed `cb412c60f006bb32001fb299558d534980acac76`, plan `a37cd3b`.

- **C10 — agree.** The lab signs raw predictors before sorting, and checks the already signed reference as `05 − 01`. The pinned code applies `Sign` on import and defaults the long and short legs to the highest and lowest numbered portfolios. Its quintile variant preserves the predictor-specific update calendar. The draft matches both calendars and carries assignments through intervening months, using monthly equal-weighted returns. The synthetic checks gave +3 percentage points for the signed AssetGrowth fixture, carried the June assignments in both off-calendar cases, and counted 108 AssetGrowth return months from July 2012 through June 2021. [Pinned portfolio code](https://github.com/OpenSourceAP/CrossSection/blob/v2.1.0/Portfolios/Code/01_PortfolioFunction.R) · [Pinned alternative portfolio code](https://github.com/OpenSourceAP/CrossSection/blob/v2.1.0/Portfolios/Code/30_PredictorAltPorts.R) · [Pinned predictor settings](https://github.com/OpenSourceAP/CrossSection/blob/v2.1.0/SignalDoc.csv)

Draft 4 is ready for Conor to approve the Stage 0 build after the December 31 forward record is saved and checked. Download approval and approval of any later study remain separate. This resolves the plan review. The published-series calibration still has to pass after implementation and approval of the reference download. Verification here was source inspection and synthetic examples.

## Outcome (user)

_Only for findings still disputed after two rounds._
