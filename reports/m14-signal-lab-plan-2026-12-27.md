# M14 plan: a market-wide signal lab (draft 1, 2026-12-27)

Plan only. Nothing here is built, loaded or run. It needs Codex's review, then the user's yes to build, and
nothing starts before the 2026-12-31 forward record is saved and checked. It changes no screen filter, status,
rank, shortlist or forward-record method (AGENTS.md: M12 signals stay informational).

Asked by the user on 2026-12-27 ("what could we build next to try to find an edge?"); the user chose to have this
drafted as a pull request the same day.

## Why

- M13 step 5 tested each M12 signal only as an exclusion on `default`, a list of 2 or 3 picks that held names in
  90 of 178 months. No signal helped (`8k_red_flag` and `cluster_sell` Holm p 0.92), and 13F, 13D/G and Form 144
  failed the coverage gate before any test (`reports/m13-step5-note-2026-12-09.md`).
- So the data M12 loads (13F, 13D/G, Form 144, FINRA short interest, NT notices, 8-K items, going concern,
  insider selling) has never been tested on its own. A signal can matter across ~4,000 companies and still be
  invisible inside a 2-3 name list.
- A lab that ranks every screened company each month on one signal at a time gives each test thousands of
  company-months instead of a few hundred pick-months. It answers "does this signal carry information?" before
  anyone asks "does it improve `default`?".

## What it is

A research-only harness (proposed `src/lab/`, command `lab`) that, for one registered signal at a time:

1. builds the signal for every company in the month-end universe, point-in-time by the same rules as the
   screen and each source's own invariant (13F from its deadline, FINRA from publication, NT and 8-K from the
   filing date, going concern from the FSN zip's publication);
2. joins a pre-registered outcome;
3. writes `reports/m14-<signal>-<date>.md` and a JSON twin. Nothing else is written: no vault note other than
   `Reports/`, no screen column, no change to `run forward`.

Universe per month-end: the M13 benchmark membership rule (every row of the screen for `default`, any status,
with a close of at least `MIN_PRICE`, $1, on or before the date), so lab results and M13 describe the same
companies.

## Order of work (follows `## Order` item 23, the standard for new tests)

### Stage 0: calibrate the harness on answers already known

Before any new signal, reproduce a few published predictors that the loaded XBRL facts and prices can compute,
and compare their monthly long-short returns with the free series from Open Source Asset Pricing (Chen and
Zimmermann, FEDS 2021-037: monthly long-short returns for 205 predictors).

- Candidates: asset growth, accruals, net share issuance, gross profitability, 12-1 month momentum. Codex to
  check each one is computable point-in-time from stored tags.
- Proposed pass bar, open for review: correlation of monthly long-short returns of at least 0.7 over the months
  both cover, and the same sign of the mean. A failure stops the lab: a harness that cannot reproduce known
  answers cannot judge new ones.
- Side result: Open Source Asset Pricing is built on data that keeps delisted stocks. The gap between its series
  and ours is a free, direct measure of how much the 57.2% unpriced gap distorts price-based results here. That
  bears on `## Order` items 21 and 22.
- The download is a non-SEC host, so it uses the generic User-Agent (AGENTS.md), and it needs the user's yes as
  a live data load.

### Stage A: business outcomes first, no prices

Per item 23, each signal is first tested against what happens to the business, not the stock:

- Outcomes, fixed before any run: next-12-month fall in operating profit beyond what the financial statements
  predict (the same definition item 20 uses, if item 20's frozen plan allows reuse), a going-concern opinion, an
  NT 10-K or NT 10-Q, an 8-K item 4.02 (non-reliance) or a Form 15 or 25 exit.
- Matching per item 23: industry (SIC as of the date), size, cheapness (EV/EBIT bucket) and past price swings,
  with the single-company cap fixed beforehand.
- The smallest detectable effect for each signal and outcome is computed from the count of eligible
  company-months and written down before any outcome is joined.

### Stage B: prices, only for signals that pass Stage A

- Monthly quintiles, equal weight and cap weight, plus a run without the smallest size tercile, since many
  published effects live in micro-caps.
- Costs 50 bps each way times turnover. Factor alpha on the existing dated snapshots (CAPM, FF5 + momentum,
  q5), strategy month M matched to factor month M+1 as AGENTS.md requires. M13's moving-block bootstrap.
- Holdout: the last five years (2021-12 to 2026-11) are not read until a signal's rules are frozen, matching
  item 20, which leaves 10-Ks filed 2021 to 2025 unread.
- Stage B inherits the survivorship gap. Its results are reported with the Stage 0 gap measure beside them, and
  no Stage B result is read as an edge before items 21 and 22 are settled.

## Round 1 signals (registered here; nothing outside this list is tested in round 1)

| # | Signal | Source and known-at date | Notes |
|---|---|---|---|
| S1 | 13F best ideas: count of filers whose largest overweight (portfolio weight minus market-cap weight) is the company (Cohen, Polk and Silli, "Best Ideas") | 13F data sets, from the filing deadline | Prerequisite: a point-in-time CUSIP-to-ticker map. The current map uses later sightings (ROADMAP, "13F CUSIP mapping: won't fix"; META 2021-12-31 example), which is look-ahead for a test |
| S2 | Short interest and days to cover | FINRA, from publication date | Twice-monthly; cadence may change (SR-FINRA-2026-012) |
| S3 | Going concern | FSN zip publication | Already loaded |
| S4 | NT 10-K / NT 10-Q | Filing date | Already loaded |
| S5 | 8-K items 4.01, 4.02, 2.06, 3.01, one at a time and as the M13 union | Filing date | Already loaded |
| S6 | Insider cluster selling and Form 144 notices | Form 4 / 144 filing date | Selling only (see Excluded) |
| S7 | New 13D stake of 5% or more | Filing date | Pre/post 2024-12-18 lag differs |

Excluded from round 1:

- Insider buying in any form, including the routine versus opportunistic split (Cohen, Malloy and Pomorski).
  `## Order` item 24 closed it on 2026-12-23 and says it is not to be reopened.
- Filing-language change (Lazy Prices). That question belongs to item 20's pilot; the lab adds no second test of
  it. If item 20 passes, its frozen definitions can be registered in a later round.
- Congressional trades (Idea I1), not planned.

## Multiple testing

- Every signal and outcome pair above is the family. All are logged before the first run (item 23).
- Holm across the family at 0.05, and the t-statistic shown beside each result against a 3.0 hurdle (Harvey, Liu
  and Zhu, "...and the Cross-Section of Expected Returns", 2016).
- Expect smaller effects than the papers: McLean and Pontiff found predictor returns about 58% lower after
  publication across 97 predictors.

## Acceptance for building Stage 0

- Tests first, in the style of `tests/`: for each source, a fixture with a filing dated after as_of that the
  signal must not see; same inputs, same outputs, including row order.
- `lab calibrate` writes `reports/m14-calibration-<date>.md` with each predictor's correlation, means and months
  covered, and the Stage 0 gap measure.
- Runs on a read-only copy of the database (PR #150's read-only access, if merged), never while `run forward`
  holds the lock.
- CI stays inside its 60-minute limit; heavy runs are manual, like `backtest`.

## Needs the user's yes, separately

- Building it, after Codex's review.
- Each live data load: the Open Source Asset Pricing download, and any older FINRA or 13F history.
- Building the point-in-time 13F CUSIP map (S1), since it changes a "won't fix" decision.

## Open questions for review

1. Is the Stage 0 pass bar (0.7 correlation, same sign) right, and which predictors are cleanly computable?
2. Should Stage A wait for item 20's pilot, so both share one outcome definition?
3. Is S1 worth the CUSIP-map work, or should round 1 drop it?
4. Does anything here conflict with items 17 to 25 or the forward-record lock?

## Sources

- Chen and Zimmermann, "Open Source Cross-Sectional Asset Pricing", FEDS 2021-037:
  https://www.federalreserve.gov/econres/feds/open-source-cross-sectional-asset-pricing.htm
- Cohen, Polk and Silli, "Best Ideas": https://personal.lse.ac.uk/polk/research/BestIdeas.pdf
- McLean and Pontiff, "Does Academic Research Destroy Stock Return Predictability?" (CFA Institute summary):
  https://rpc.cfainstitute.org/research/cfa-digest/2016/06/does-academic-research-destroy-stock-return-predictability-digest-summary
- Cohen, Malloy and Nguyen, "Lazy Prices": https://www.nber.org/papers/w25084 (for item 20, not tested here)
- Cohen, Malloy and Pomorski, "Decoding Inside Information": https://www.nber.org/papers/w16454 (excluded by item 24)
