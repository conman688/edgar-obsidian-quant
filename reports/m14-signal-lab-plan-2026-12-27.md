# M14 plan: a market-wide signal lab (draft 4, 2026-12-27)

Plan only. Nothing here is built, loaded or run. It needs Codex's review, then the user's yes to build, and
nothing starts before the 2026-12-31 forward record is saved and checked. It changes no screen filter, status,
rank, shortlist or forward-record method (AGENTS.md: M12 signals stay informational). The lab never runs inside
`run forward` and never holds its lock.

Asked by the user on 2026-12-27 ("what could we build next to try to find an edge?"); the user chose to have this
drafted as a pull request the same day. Draft 2 answered Codex's round 1 findings C1 to C8; draft 3 answered the
round 1 re-check (C1, C4, C6, C8 and new C9); draft 4 answers C10 from the round 2 re-check, all in
`reviews/M14-signal-lab-plan.md`.

## Why

- M13 step 5 tested its signals only as exclusions on `default`, a list of 2 or 3 picks that held names in 90 of
  178 months. The registered family was `going_concern`, `late_filing`, `8k_red_flag`, `cluster_sell`, `new_13d`
  and `low_insider_stake` (`src/m13.py:40`). The three tested did not help (Holm p 0.92). `going_concern` was not
  known on every month (first 2021-01-31), `late_filing` had 0 positive picks and `new_13d`'s window was
  unproved (`reports/m13-step5-note-2026-12-09.md:32-39`).
- A signal can carry information across the whole universe and still be invisible inside a 2-3 name list. A lab
  that measures one signal at a time across every eligible company asks "does this carry information?" before
  "does it improve `default`?".

## Scope of this plan

This plan fixes Stage 0 in full, the research panel's eligibility rules, and the rules every later hypothesis
must meet. It registers no business-outcome hypothesis and no price test. Those come in a separate dated
registration note, reviewed before any outcome is joined (Stage A below).

## Stage 0: build and calibrate the harness (the only stage this plan authorizes to build)

### Dates and names (Codex C9)

- **Formation month F:** the portfolio is formed at the last trading close of month F.
- **Input cutoff for F:** an input counts for F only if its known-at date is on or before the session before
  F's last trading session. Stored facts carry a filing date, not a time, so a filing dated on F's last session
  is treated as after the close and first counts for F+1. The report states this as a timing difference against
  the reference series.
- **Return month R = F+1:** the portfolio's return runs from F's last close to R's last close (the reference
  series dates it R's last trading day). Lab return month R is joined to reference date R.
- **Momentum for formation F:** the compounded return over return months F-11 to F-1; month F itself is
  skipped. Example: formation December 2020 uses January to November 2020 and joins the January 2021 reference
  return. This matches the pinned `Mom12m.py` (v2.1.0), which compounds lags 1 to 11.

### 0a. Hand-calculated fixtures

About 12 made-up companies over 4 formation months, with facts, splits, dividends and closes. Tests assert the
exact signal values, ranks, quintiles, weights and monthly long-short returns, worked by hand in the test file.
This proves the harness's arithmetic; agreement with a published series alone would not, since a wrong series
such as 2 x reference + 1 point correlates perfectly (C1). Named timing fixtures:

- Momentum offsets: +100% in December 2019 and -50% in November 2020, every other month flat. Formation December
  2020 must give a momentum of -50% (the draft 1 offsets would have given +100%).
- A 10-K dated on F's last trading session leaves F's asset-growth rank unchanged and first counts for F+1.
- Sign before sort (C10): with the lowest-growth quintile returning +2% and the highest-growth quintile -1% in a
  month, `AssetGrowth`'s long-short is +3%, both in the lab and as the reference's signed `05 - 01`.
- Carried assignments (C10): a July change in a company's raw asset growth leaves its June quintile in place for
  the next return; a momentum change between update months leaves the last update's quintile in place.

### 0b. Two predictors

- `AssetGrowth`: total assets (`us-gaap:Assets`) from the latest annual report over the matched prior annual
  report, both within the input cutoff, minus 1. Updated once a year, in June, as the reference's
  `SignalDoc.csv` records (`Portfolio Period` 12, `Start Month` 6). Update formations June 2012 to June 2020
  only, so no fact from a 10-K filed in 2021 to 2025 (item 20's reserved years) is read. Their return months run
  July 2012 to June 2021: 108 months.
- `Mom12m`: as defined above, from stored closes, splits and ex-date dividends, only with all 11 return months
  priced. Updated in March, June, September and December (`Portfolio Period` 3, `Start Month` 6). Prices are not
  reserved by item 20, so update formations run March 2012 to the reference file's last quarter.
  The reference fills a missing month's return with 0; the lab does not, and the report states it.
- Gross profitability, accruals and share issuance are not in Stage 0 (Codex's feasibility notes).

### 0c. External check against Open Source Asset Pricing

Fixed before any download:

- **File:** release `Data-Release-2026.10` (code 2.1.0) on the project's Hugging Face dataset,
  `Portfolios/Full Sets Alt/PredictorAltPorts_QuintilesEW.parquet`. Its sha256 and size are recorded in the
  Stage 0 report when downloaded; the comparison is run only on that file.
- **Rows:** `signalname` in (`AssetGrowth`, `Mom12m`), `port = 'LS'`, one series per predictor. `ret` is in percent;
  it is divided by 100 once. `date` is the return month's last trading day.
- **Rules matched (C10):** the reference multiplies the raw predictor by `SignalDoc.csv`'s `Sign` before sorting
  (`Portfolios/Code/01_PortfolioFunction.R` at v2.1.0), so its `LS` is `05 - 01` of the signed signal for every
  predictor, including `AssetGrowth` with `Sign = -1`. The lab does the same: raw value times `Sign`, then
  quintiles, then `05 - 01`. Before the comparison, the file's `LS` is checked to equal its own `'05' - '01'` in
  every month to within 0.01 percentage points; a mismatch stops the check. The lab's sign is verified separately
  by the 0a fixture above.
- **Update calendar matched (C10):** quintiles are assigned only at the update formations in 0b and carried until
  the next update; each month's return is the equal-weighted return of the carried members that have a return that
  month. The first comparison month is the return month after the first update formation, so every compared month
  has a full assignment.
- **Overlap and tolerances:** `Mom12m` at least 120 return months; `AssetGrowth` at least 100 of its 108. For each:
  correlation of monthly long-short returns at least 0.7; the lab's mean within 0.25 percentage points a month of
  the reference mean and of the same sign; slope of lab on reference between 0.5 and 1.5. The report lists known
  differences (universe, filing-date versus fixed accounting lags, price source, missing-month handling).
- **Not a survivorship measure.** No claim about delisted firms is drawn from the gap (draft 1's claim withdrawn).
- **If it fails:** one corrected rerun is allowed only for a coding defect shown by a new failing fixture test,
  reviewed by Codex, with the file, rows, rules, months and tolerances unchanged. Any other failure, or a second
  failure, ends Stage 0 under this plan; going on needs a new reviewed calibration plan. A failure of 0a stops the
  lab.
- The download is a non-SEC host: generic User-Agent (AGENTS.md), and it needs the user's yes as a live data load.

## The research panel (applies to every stage)

Each month-end's panel is defined as of that date and never revised by later events (Codex C4):

- **Active and priced:** the priced security's latest close is dated within 5 trading sessions before the
  month-end (a stale last close does not qualify) and is at or above `MIN_PRICE` ($1). This quote rule alone
  decides eligibility.
- **Exit filings are flags, not exclusions:** `exit_index` and `exit_events_sql` carry issuer, date and form only,
  with no security class or effective date (`src/db/schema.py`, `src/survivorship.py`). A Form 25 or Form 15 filed
  by the date is counted and reported as an index-only flag and excludes nothing. A company is treated as already
  exited only with proof that the priced class's exit was effective by formation; no stored source gives that
  proof today, so in practice the quote rule decides. Fixtures: a common class still quoting while the issuer files
  a Form 15 for its preferred shares, and a common class quoting after a Form 25 filed before its effective date,
  both stay eligible.
- **Trusted matching inputs:** a row whose market cap, EV/EBIT or price history carries an untrusted issue
  (`MCAP_UNTRUSTED_ISSUES` in `src/screen.py`, `UNTRUSTED_SHARE_ISSUES` in `src/db/queries/holders.py`) is excluded from any match that uses
  that input, and counted.
- **Proved source windows:** a signal is "known false" only where its source has a coverage proof for that
  company and window, as M13 requires (NT/8-K: index and per-issuer accession proof, `src/nt8k_check.py`;
  going concern: the covered FSN window and a readable latest annual filing; Form 144 and 13D: their own
  coverage functions). Otherwise it is unknown, never zero.
- **Counts reported every month:** rows dropped for stale price, unknown SIC, each untrusted input, and each
  unproved source window; proved zeros and unknowns shown separately.
- A company that later stops trading or has no later return stays in the panel for the month it was formed.

## Stage A rules: business outcomes first, no prices (per `## Order` item 23)

Nothing in Stage A runs under this plan. A registration note must fix, for each hypothesis, before any outcome
is joined (Codex C5, C6, C7):

- **Outcome:** endpoint, direction, anchor date, horizon, the as-filed or as-published date used, amendment
  deduplication (an amendment to a counted event is the same event), and the censoring rule (a negative needs
  covered follow-up; a filer that stops filing for an unproved reason is censored, not negative).
- **New events only:** an outcome counts only if it first occurs inside the outcome window; a company already in
  that state at formation (an existing going-concern opinion) is not a new event. A signal and an outcome may
  not be the same source (going concern cannot predict going concern).
- **Exits:** exit categories as `src/survivorship.py` separates them; a merger exit is not an adverse event.
- **Operating-profit endpoints:** which past and future fiscal periods are paired, which filings can supply the
  label, and what happens when the next report is missing. Item 20's written definition may be reused only as a
  definition, adapted to month-end formation in the note, and without reading item 20's reserved filings or
  outcomes.
- **One event, one observation:** a 90-day flag or a quarterly holding that repeats across formation months is
  counted once per issuer-event in the primary test; repeated rows never count as independent positives.
- **Matching (item 23):** the matched controls' dimensions, each read as of formation: industry (SIC as of the
  date), size, cheapness (EV/EBIT bucket) and past price swings, with each bucket's or caliper's width; how many
  controls per event; what happens to an event with no match inside the limits (dropped and counted); and a stop
  limit (the hypothesis is not run if more than a fixed share of events, named in the note, has no match or a
  failed input).
- **Single-stock cap (item 23):** the most any one issuer may contribute to the primary estimate, fixed in the
  note, with the result reported with and without that issuer as the forward criteria's concentration guard does.
- **Inference:** standard errors clustered by issuer and by formation month (or a block bootstrap that resamples
  both); a null simulation with repeated issuers and overlapping windows run first to show the method holds its
  stated error rate.
- **Power:** the meaningful effect, conservative incidence and variance assumptions, the expected usable matched
  events after coverage, and the minimum detectable effect at 80% power after the multiplicity correction. A
  hypothesis below that gate is not run.
- **Family and decision:** one primary contrast per signal; any variants (each 8-K item, Form 144 versus cluster
  selling) named as secondary and exploratory. A hypothesis passes Stage A only if its primary contrast clears
  Holm across the primary family at 0.05, shows the registered meaningful effect, and passes a replication criterion
  fixed in the note before the repeat is read. At minimum: on the repeat data alone, the effect has the same sign
  as in development, at least half its size, and a one-sided p-value below 0.05 under the same inference. A repeat
  with the opposite sign, or that misses any part of the criterion, is a fail, however strong development was.
- **Holdout by formation and by label:** development uses formation dates and label-availability dates both
  before 2021-12-01; any row whose label matures or is first published on or after that date is purged from
  development. The repeat uses formation from 2021-12-01 with labels mature by the repeat's read date; rows whose
  12-month label is not yet mature (late 2026) are left out, not counted as negative. Item 20's reserved 10-Ks
  (filed 2021 to 2025) and their outcomes stay sealed: the lab reads none of them until item 20's frozen plan
  allows it. Stage 0 reads only structured inputs outside that reserve (prices for `Mom12m`; facts from 10-Ks
  filed before 2021 for `AssetGrowth`) and the published reference file; its choices are frozen in this plan.

## Stage B gate: prices (not authorized by this plan)

Stage B stays closed until all of these hold (Codex C8):

- a Stage A pass and its independent repeat, as defined above;
- the approvals the roadmap already requires: item 21's purchase condition (the filing-language pilot and repeat,
  plus the user's yes), item 22's approvals to build and to write live, and the user's yes for Stage B itself;
- a written entry and exit rule inside the lab: the first executable price is the first close strictly after
  the later of the portfolio's formation cutoff and the known-at time of every input it uses. A January 5 notice
  used in a January 31 ranking enters at the first session after January 31, never on January 6 (fixture: a
  January formation whose next session is February 2 enters on February 2). Separately, a filing dated on the
  formation date after its close never buys at that close (its own fixture). Holding period stated; exits only at confirmed payouts by `src/survivorship.py`'s categories,
  with a missing terminal payout left unknown, never the last sale; factor returns aligned to the actual holding
  month.

## Candidate signals (not registered; each needs a registration note and coverage proof first)

| Signal | Source and known-at date | State |
|---|---|---|
| NT 10-K / NT 10-Q | Filing date | Candidate; coverage proof as M13 |
| 8-K items 4.01, 4.02, 2.06, 3.01 | Filing date | Candidate; one primary contrast, items secondary |
| Insider cluster selling and Form 144 | Form 4 / 144 filing date | Candidate; selling only |
| New 13D stake of 5% or more | Filing date | Candidate once its window is proved (M13: unproved); pre/post 2024-12-18 lags differ |
| Going concern | FSN zip publication | Known only from 2021-01-31, inside the repeat window: development data too short; deferred |
| Short interest | FINRA, `known_at` | Deferred (C3): `known_at = max(published_est, fetch date)`, so backfilled cycles are known only from the fetch day, and the match uses today's ticker. Needs dated issuer mapping and usable historical cycles first |
| 13F best ideas | 13F deadline | Deferred (C2): stored positions keep shares only, not reported values, and the source zips are deleted after load, so manager weights cannot be rebuilt; also needs a dated CUSIP map |

Excluded:

- Insider buying in any form. `## Order` item 24 closed it on 2026-12-23 and says it is not to be reopened.
- Filing-language change. That question belongs to item 20's pilot.
- Congressional trades (Idea I1), not planned.

## Acceptance for building Stage 0

- Tests first: 0a's hand-worked fixtures, including the momentum-offset and last-session 10-K fixtures; for each
  input, the sign-before-sort and carried-assignment fixtures, a fixture with a filing dated after the input cutoff that must not be seen; a stale last close, an unknown
  EV and a missing 8-K accession each failing only its own eligibility check; the two exit-filing fixtures
  (preferred-only Form 15, Form 25 before its effective date) staying eligible; the reference file's `LS` versus
  quintile direction check; same inputs, same outputs, including row order.
- `lab calibrate` writes `reports/m14-calibration-<date>.md` with each predictor's tolerances, results, months
  covered, panel drop counts, index-only exit flags, and the pinned file path, size and sha256.
- Runs on a read-only copy of the database, never while `run forward` holds the lock. CI stays inside its
  60-minute limit; full runs are manual, like `backtest`.

## Needs the user's yes, separately

- Building Stage 0, after Codex's review.
- The Open Source Asset Pricing download (a live data load).
- Any Stage A registration note's run, and Stage B, each separately.

## Sources

- Chen and Zimmermann, "Open Source Cross-Sectional Asset Pricing", FEDS 2021-037:
  https://www.federalreserve.gov/econres/feds/open-source-cross-sectional-asset-pricing.htm
- Open Source Asset Pricing data and release notes: https://www.openassetpricing.com/data/ ; timing and sign
  conventions: https://www.openassetpricing.com/faq/
- Reference file: https://huggingface.co/datasets/OpenSourceAP/CrossSection/tree/Data-Release-2026.10/Portfolios/Full%20Sets%20Alt
- Portfolio code at the pinned version: https://github.com/OpenSourceAP/CrossSection/blob/v2.1.0/Portfolios/Code/01_PortfolioFunction.R ,
  https://github.com/OpenSourceAP/CrossSection/blob/v2.1.0/Portfolios/Code/30_PredictorAltPorts.R ,
  https://github.com/OpenSourceAP/CrossSection/blob/v2.1.0/SignalDoc.csv
- Predictor code at the pinned version: https://github.com/OpenSourceAP/CrossSection/blob/v2.1.0/Signals/pyCode/Predictors/Mom12m.py ,
  https://github.com/OpenSourceAP/CrossSection/blob/v2.1.0/Signals/pyCode/Predictors/AssetGrowth.py
- McLean and Pontiff, "Does Academic Research Destroy Stock Return Predictability?" (CFA Institute summary):
  https://rpc.cfainstitute.org/research/cfa-digest/2016/06/does-academic-research-destroy-stock-return-predictability-digest-summary
