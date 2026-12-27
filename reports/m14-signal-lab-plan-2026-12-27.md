# M14 plan: a market-wide signal lab (draft 2, 2026-12-27)

Plan only. Nothing here is built, loaded or run. It needs Codex's review, then the user's yes to build, and
nothing starts before the 2026-12-31 forward record is saved and checked. It changes no screen filter, status,
rank, shortlist or forward-record method (AGENTS.md: M12 signals stay informational). The lab never runs inside
`run forward` and never holds its lock.

Asked by the user on 2026-12-27 ("what could we build next to try to find an edge?"); the user chose to have this
drafted as a pull request the same day. Draft 2 answers Codex's round 1 findings C1 to C8
(`reviews/M14-signal-lab-plan.md`).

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

### 0a. Hand-calculated fixture

A fixture of about 12 companies over 4 month-ends with made-up facts, splits, dividends and closes. Tests assert
the exact signal values, ranks, quintile membership, weights and monthly long-short returns, worked by hand in the
test file. This proves the harness's arithmetic. Agreement with a published series alone would not, since a
wrong series such as 2 × reference + 1 point correlates perfectly (Codex C1).

### 0b. Two predictors, pinned

- `AssetGrowth`: change in `us-gaap:Assets` between two matched annual observations, both filed on or before
  the formation date.
- `Mom12m`: cumulative return over months t-12 to t-2 (most recent month skipped) from stored closes, splits and
  ex-date dividends, only with an unbroken price history over those 11 months.
- Gross profitability, accruals and share issuance are not in Stage 0 (Codex's feasibility notes: narrower or
  unaudited coverage, or a monthly security share series the stored cover snapshots do not provide).

### 0c. External check against Open Source Asset Pricing

- Release pinned: the October 2026 data release (code 2.1.0) from the project's Hugging Face dataset, with the
  exact file name and sha256 recorded in the Stage 0 report at download. Predictor IDs `AssetGrowth` and
  `Mom12m`, the sign from that release's `SignalDoc.csv`, and its own portfolio series and weighting as
  documented there. Timing as its FAQ states: a signal dated month t predicts returns from that month's last
  close onward.
- The lab builds its series with the same portfolio rules as the pinned file (quantiles, weighting, sign). The
  comparison covers the overlapping months from 2012-01 to the release's last month, at least 120 months.
- Tolerances, fixed before the download: correlation of monthly long-short returns of at least 0.7; the lab's
  mean within 0.25 percentage points a month of the reference mean and of the same sign; slope of lab on
  reference between 0.5 and 1.5. The report also states the coverage and timing differences it knows of
  (security universe, accounting availability lags, price source, return construction).
- This is an external check, not a measure of survivorship. The return gap between the two series mixes coverage
  with construction differences, so the plan makes no claim about delisted firms from it. (Draft 1's "side
  result" is withdrawn.)
- A failure of 0a stops the lab. A failure of 0c stops it until the cause is named in a dated note.
- The download is a non-SEC host: generic User-Agent (AGENTS.md), and it needs the user's yes as a live data load.

## The research panel (applies to every stage)

Each month-end's panel is defined as of that date and never revised by later events (Codex C4):

- **Active and priced:** the company's latest close is dated within 5 trading sessions before the month-end (a
  stale last close does not qualify), at or above `MIN_PRICE` ($1), and no Form 25 or Form 15 exit (`exit_index`, as `src/survivorship.py`'s
  `exit_events_sql` reads it) is filed on or before the date.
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
- **Inference:** standard errors clustered by issuer and by formation month (or a block bootstrap that resamples
  both); a null simulation with repeated issuers and overlapping windows run first to show the method holds its
  stated error rate.
- **Power:** the meaningful effect, conservative incidence and variance assumptions, the expected usable matched
  events after coverage, and the minimum detectable effect at 80% power after the multiplicity correction. A
  hypothesis below that gate is not run.
- **Family and decision:** one primary contrast per signal; any variants (each 8-K item, Form 144 versus cluster
  selling) named as secondary and exploratory. A hypothesis passes Stage A only if its primary contrast clears
  Holm across the primary family at 0.05, shows the registered meaningful effect, and is repeated on independent
  data (the repeat window below) under the frozen rules.
- **Holdout by formation and by label:** development uses formation dates and label-availability dates both
  before 2021-12-01; any row whose label matures or is first published on or after that date is purged from
  development. The repeat uses formation from 2021-12-01 with labels mature by the repeat's read date; rows whose
  12-month label is not yet mature (late 2026) are left out, not counted as negative. Item 20's reserved 10-Ks
  (filed 2021 to 2025) and their outcomes stay sealed: the lab reads none of them until item 20's frozen plan
  allows it. Stage 0 choices are frozen before any reserved date is read.

## Stage B gate: prices (not authorized by this plan)

Stage B stays closed until all of these hold (Codex C8):

- a Stage A pass and its independent repeat, as defined above;
- the approvals the roadmap already requires: item 21's purchase condition (the filing-language pilot and repeat,
  plus the user's yes), item 22's approvals to build and to write live, and the user's yes for Stage B itself;
- a written entry and exit rule inside the lab: the signal's cutoff is its source's known-at time; the first
  executable price is the first close strictly after that time (a filing after the month-end close never buys
  at that close); holding period stated; exits only at confirmed payouts by `src/survivorship.py`'s categories,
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

- Tests first: 0a's hand-worked fixture; for each input, a fixture with a filing dated after the formation date
  that must not be seen; a stale last close, an unknown EV and a missing 8-K accession each failing only its own
  eligibility check; same inputs, same outputs, including row order.
- `lab calibrate` writes `reports/m14-calibration-<date>.md` with each predictor's tolerances, results, months
  covered, panel drop counts, and the pinned release and sha256.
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
- Predictor code: https://github.com/OpenSourceAP/CrossSection/blob/master/Signals/pyCode/Predictors/AssetGrowth.py ,
  https://github.com/OpenSourceAP/CrossSection/blob/master/Signals/pyCode/Predictors/Mom12m.py
- McLean and Pontiff, "Does Academic Research Destroy Stock Return Predictability?" (CFA Institute summary):
  https://rpc.cfainstitute.org/research/cfa-digest/2016/06/does-academic-research-destroy-stock-return-predictability-digest-summary
