# Review: 2027 bank outlooks and EDGAR project proposals
Status: resolved

## Request (Claude)

- Subject: `research-notes/bank-outlooks-2027-2026-12-10.md`, untracked in the current checkout. No review PR or shared subject commit supplied.
- Scope: numbers and provenance, nine consensus claims, dissent, framing, and five implementation proposals.
- Verification: six supplied PDF extracts, dated primary publications and cited secondary coverage, repository ownership paths, and SQL on the Dec 9 frozen survivorship snapshot. Two independent read-only reviewers cross-checked the sources. The report and code remain untouched.
- Evidence shorthand: “report:N” points to the subject's line N. Primary means first-party research or official release, including a publisher reporting its own consensus estimate. Secondary means reporting on another organization's forecasts. Unverified values need the original exhibit or a precise secondary locator before publication.

## Findings (Codex)

### C1. The base case merges incompatible forecast definitions and is stale on the December Fed decision
- Severity: high.
- Where: report:17–37,57.
- Evidence: The Fed **raised** its target by 25 bp to 4.00%–4.25% on Dec 9. The same day's SEP Table 1 shows a 4.6% end-2027 median midpoint. These are the latest official decision and projection as of the report date. The earlier house forecasts should remain historically dated. Santander (primary) forecast table p. 132 gives end-period US official rate 4.25% in both 2026 and 2027, and euro area 2.75% to 3.25%. It labels the row “Official rate”; the euro-area discussion p. 29 plots the **deposit rate**, and matching end-2026 anchors support this reading. The table itself does not identify an instrument or equate it with refi. ING (primary, Nov outlook, Key central banks and forecast table) explicitly uses **ECB deposit** 2.75% to 2.50% and US Fed funds 4.25% to 4.00%, with the reductions in Q4. Goldman (primary macro and Idea Farm secondary) expects December and March US increases, a late-2027 US cut, and an ECB hike followed by late-2027 easing. PGIM's primary 100 bp to 5% is a **next-12-month/terminal** call, not a dated December target or part of a 4.0–4.5% bounding range. JPMAM US primary p. 6 calls December and makes March conditional. [Fed decision](https://www.federalreserve.gov/newsevents/pressreleases/monetary20261209a.htm) · [SEP Table 1](https://www.federalreserve.gov/monetarypolicy/fomcprojtabl20261209.htm) · [ING Nov](https://think.ing.com/uploads/reports/Global_Macro_Outlook_2027.pdf) · [Santander](https://www.santander.com/content/dam/santander-com/es/contenido-paginas/sala-de-comunicacion/the-year-ahead-2027/the-year-ahead-2027-report.pdf#page=132) · [PGIM](https://www.pgim.com/us/en/institutional/exp/2027-year-ahead) · [Goldman macro](https://www.goldmansachs.com/insights/articles/the-global-economy-is-forecast-to-grow-2-point-8-percent-in-2027-as-oil-prices-decline).
- What to change: Separate realized decision, dated projection, house endpoint, instrument and path. Label Santander deposit-rate interpretation with the p. 29 basis and confirm with Santander before treating the two endpoints as strictly like-for-like. The claimed near-universal December call needs a denominator. Remove pooled inflation and oil ranges assembled from incompatible definitions.

### C2. Price targets and spreads mostly reproduce, but several rows hide horizons and source quality
- Severity: medium.
- Where: report:17–37,45–47,56,60,66–75.
- Evidence and required changes by measure:

| Report lines | Source check and required change |
|---|---|
| 17–20, 27 | UBS primary November Year Ahead confirms oil +52% YTD as a dated observation and 29% estimated 2026 S&P EPS growth/15% 2027. Do not turn November oil or an unspecified nearly-doubled intrayear move into a Dec 10 return; supply dated Brent levels, or drop the magnitude. DWS primary and WealthBriefing secondary support >20% decline in **semiconductor-heavy indices** from June peaks to October. Barclays PB primary gives 22.4x to 19.0x over the preceding year and 16.1% FactSet consensus, whereas IB Research cites about 15%. JPMAM US pp. 7–8 gives 33% 2026 estimate and 16% 2027 consensus. Goldman secondary Idea Farm gives 36%/11%, with 11% supported by Goldman primary US equities. The 2026 figures are forecasts/estimates. MS secondary WealthBriefing gives 15x ACWI, lowest since 2023, and 13% ACWI 2027 EPS; isolate from S&P rows. [UBS](https://www.ubs.com/global/en/wealthmanagement/insights/chief-investment-office/year-ahead/forecasts.html) · [DWS](https://www.dws.com/en-be/insights/cio-view/macro/from-ai-adoption-to-investment-returns/) · [Barclays PB equities](https://privatebank.barclays.com/insights/outlook-2027-11-2026/who-feeds-the-jukebox/) · [Barclays IB](https://www.ib.barclays/research/global-outlook/q1-2027-a-correction-not-collapse.html) · [MS secondary](https://www.wealthbriefing.com/html/printarticle.php?id=209390) · [GS primary EPS](https://www.goldmansachs.com/insights/articles/us-stocks-predicted-to-extend-historic-rally-as-gains-moderate). |
| 26, 66–69 | **8,200 UBS vs 8,700 MS and GS is supported**, via UBS and MS primary and ZeroHedge/IMF Monitor secondary for GS. These are selected house targets, not observed sample extrema across all firms. UBS Nov 18 primary release confirms S&P 8,200/9,500/7,000/5,500, Fed 4.50/4.00/5.25/2.00 and UST 4.75/4.00/5.50/3.00 in base/upside/yield reset/AI bust order. UBS's primary Year Ahead scenario blocks confirm **50/20/10/20** in that same release order. The report's swapped display order maps them correctly. Yield reset “what wins” is dispersion, not an asset, and both stocks and bonds struggle in the release. The scenario winners need the full scenario narrative, which conditions small-cap and credit responses. [UBS release](https://www.ubs.com/global/en/media/display-page-ndp/en-20261118-ubs-year-ahead-2027.html) · [UBS CIO, scenario probabilities p. 3](https://www.ubs.com/us/en/wealth-management/insights/market-news/article/_jcr_content.1295719892.file/PS9jb250ZW50L2RhbS9pbXBvcnRlZC9jaW9yZXNlYXJjaC9wZGYvNDAvMjUvMDkvNS80MDI1MDk1L2VuLzQwMjUwOTUucGRm/4025095.pdf#page=3) · [MS primary](https://www.morganstanley.com/insights/articles/stock-market-investment-outlook-2027) · [IMF monitor p. 3](https://www.imfconnect.org/content/dam/imf/News%20and%20Generic%20Content/GMM/archive/GMM%20November%2020%2C%202026.pdf#page=3). |
| 18, 28, 37 | GS 4.6% end-2027 and MS 5.0% come from secondary Idea Farm/WealthBriefing. About 5.15% is the prior-week level in ZeroHedge's November write-up. The December meeting-day contemporaneous report had about 5.02% before the decision. Date the spot yield or update it from a precise close. JPMAM 4.75–5.25% is a **trading range for much of 2027**. ING November primary gives Q1 5.25%, Q4 4.75%; 5.5% is not the table's Q1 estimate. [Idea Farm](https://theideafarm.com/?p=15609) · [ING](https://think.ing.com/uploads/reports/Global_Macro_Outlook_2027.pdf) · [Dec 9 market reporting](https://www.kiplinger.com/investing/live/december-fed-meeting-2026-updates-and-commentary). |
| 30–31 | JPMAM US pp. 2, 5 gives 1.6% next four quarters and Q4 headline consumption deflator 3.7% to 2.3%. ING Nov 2.3% annual GDP was 2.4% on its Dec 10 table. ING's 2.4% is **annual-average headline CPI**, not year-end core PCE (Q4 headline CPI 1.8% Nov / 1.9% Dec). GS 2.4% core PCE has secondary ZeroHedge support; keep it separate. Santander p. 132 confirms 2.2/3.4/1.4/4.5% GDP for US/world/euro area/China and annual-average US CPI 2.5%. Barclays PB primary supports 2.1% GDP. JPM PB's roughly 3% headline characterization needs the datapoint date and index separate from forecasts. [JPMAM US](https://am.jpmorgan.com/us/en/asset-management/liq/insights/market-insights/investment-outlook/) · [ING update](https://think.ing.com/forecasts/) · [Barclays macro](https://privatebank.barclays.com/insights/outlook-2027-11-2026/same-tune-slower-tempo/). |
| 32, 37 | MS primary $75 in Q4; Goldman primary $78 in December versus $88 annual average; ING $77 annual average (SteelOrbis secondary), $70 Q4 (primary). Invesco primary pp. 13–14 gives a $70–90 band. No common 15–20% decline follows. Use separate columns or show endpoints and denominators. The 2026 ~$90 starting value needs a date. [MS](https://www.morganstanley.com/insights/articles/stock-market-investment-outlook-2027) · [Goldman oil](https://www.goldmansachs.com/insights/articles/oil-is-estimated-to-ease-in-2027-as-suppliers-adapt-to-hormuz-disruption/) · [ING](https://think.ing.com/uploads/reports/Global_Macro_Outlook_2027.pdf). |
| 33–35, 46, 56 | UBS primary confirms $5,000/oz, EUR/USD 1.16 and $1.4tn **global AI-related investment**. MS WealthBriefing secondary supports $5,250/oz Q4, EUR/USD 1.08 and $12,800/t copper. GS ZeroHedge secondary gives $4,650/oz and $15,600/t, and $1.1–1.8tn range; Idea Farm secondary supports broad dollar −3%, a different measure from EUR/USD. ING primary 1.18 end-2027. JPMAM US pp. 8–9 explicitly attributes 93% → 44% to consensus **hyperscaler capex growth**. Align AI spending definitions or remove the low/high comparison. JPM PB primary commodity section supports 33% energy and 15% materials valuation discounts versus S&P, with chart metric/date to be stated. [WealthBriefing](https://www.wealthbriefing.com/html/printarticle.php?id=209390) · [ZeroHedge](https://www.zerohedge.com/markets/one-peak-rule-them-all-how-ai-hangover-runs-through-every-one-goldmans-2027-outlooks) · [JPM PB PDF](https://www.jpmorgan.com/content/dam/jpmorgan/documents/wealth-management/outlook-2027.pdf). |
| 42, 45, 47, 49 | UBS primary house view gives top ten at 39%, supporting “about 40%” as of Nov 12. GS **88 → 105 bp IG and 320 → 410 bp HY** reproduce exactly in ZeroHedge secondary; public primary precise levels not verified. They are spread levels, an expected widening of 17 and 90 bp, not relative portfolio weights. Specify credit market/index and starting/target dates when the note is obtained. Invesco primary real-estate section supports ~20% below 2022 peak within its pricing series. PGIM primary's 6–12 months is an entry opportunity horizon, with debt and equity variants. JPM PB p. 22 confirms $1.5tn/10 years and initial $10bn equity. MP Materials was a **financing** commitment, Shield AI equity. [UBS monthly letter](https://secure.ubs.com/public/api/v2/investment-content/documents/qTZNZnACeYnmTJsvIL8gBA#page=3) · [PGIM](https://www.pgim.com/us/en/individual/exp/2027-year-ahead) · [Invesco PDF](https://www.invesco.com/content/dam/invesco/corporate/en/pdfs/thought-leadership/2027-investment-outlook.pdf). |
| 55, 57, 59–60, 72–75 | Invesco primary p. 14 names a spring 2027 French election fiscal stress scenario; MS secondary links the election to EUR risk, and the ING mention needs a precise locator if kept. JPM PB primary p. 19 states the France–Italy 10-year crossover as of its report; “now” needs a dated observation. JPMAM LTCMA primary 7.1% EM USD is an expected **10–15 year** return, with DM overtaking EM; avoid a 2027 allocation inference or “first time” absent a series/explicit qualification. Invesco primary p. 14 gives ~6% as its risk level, JPMAM US Exhibit 4 shows **30-day Treasury yield** correlations (not bond total returns) and discusses hedging. JPMAM US p. 7 confirms ~$265bn **2027 USD IG** hyperscaler issuance. ING primary AI crisis discussion is a conditional tail. [LTCMA](https://am.jpmorgan.com/us/en/asset-management/institutional/about-us/media/press-releases/jp-morgan-releases-2027-long-term-capital-market-assumptions/) · [ING risks](https://think.ing.com/articles/5-risks-for-the-global-economy-in-2027). |

- What to change: Put a source and as-of/horizon beside each figure. The stock-upside range requires a common documented starting level and price/total-return convention. “Remarkably unremarkable” describes Goldman's macro outlook in secondary coverage, with no basis to make it the sample's quantitative consensus.

### C3. The source census overstates both the sample and independence
- Severity: medium.
- Where: report:3,7–13,39–49,93–109.
- Evidence: The inventory lists 17 desk entries when Barclays is counted as one in the opening table, but only **15 parent firms** after netting JPM and HSBC. A separate Barclays Research view adds a desk only. Under original access rules, 13 firms were usable, including macro-only Santander, and removing the five original secondary-only firms leaves 8 firms. HSBC remains via AM when PB-only evidence is withheld. Two unread firms can add up to **two** votes. Neuberger and ABN were originally unread but alternate/indexed first-party material surfaced during this review. Primary detail now also exists for MS, GS, DWS, ING and EFG, subject to metric-level verification. 27 of 30 cited URLs returned HTTP 200 after redirects; the InvestingLive, original NB and direct ABN URLs returned 403/429/503, respectively. HTTP 200 does not establish access to a paywalled exhibit.
- What to change: Replace the denominator and map firm → desk → date → explicit side and source tier. Keep cross-desk dissent in the firm row. Report coverage gaps for each proposition. [NB alternate](https://www.nb.com/solving?tab=golden-age-of-productivity) · [ABN](https://www.abnamro.com/research/en/our-research/global-outlook-how-resilient-is-resilience) · [EFG primary](https://www.efginternational.com/media/2026/EFG_publishes_its_Outlook_2027_global_resilience_rate_risks_Middle-Powers_and_the_AI_supercycle_set_to_shape_the_year.html).

### C4. Several of the nine headings combine trades with different levels of support
- Severity: high.
- Where: report:39–49.
- Evidence: Conservative verified firm counts below, with direction made specific. Column U drops NB/ABN; column S then also drops the originally secondary-only MS/GS/DWS/ING/EFG even where primary material is now accessible. HSBC AM and JPMAM continue as independent support when their sister-desk-only claim is withheld. Counts measure stated allocations or actionable preferences for the named subclaim. Long-run targets and conditional scenarios are marked separately.

| # | Supported direction and counted firms | All / U / S | Exclusions or conclusion |
|---|---|---:|---|
| 1 | AI adoption or monetization exposure — JPM, Invesco, HSBC, Barclays, DWS | 5 / 5 / 4 | Continued capex, enabling infrastructure and expected dispersion are different claims. NB's comments on winners/losers do not qualify for rollout. JPM PB's hyperscaler preference qualifies for monetization with a different implementation. |
| 2 | Broaden beyond concentrated mega-caps — UBS, Invesco, HSBC, Barclays, NB | 5 / 4 / 4 | Count targeted rotation, equal weight or explicit non-mega-cap allocation. JPM’s general concentration discussion supplies no vote. [NB productivity](https://www.nb.com/solving?tab=golden-age-of-productivity) · [Barclays PB equity picks](https://privatebank.barclays.com/insights/outlook-2027-11-2026/who-feeds-the-jukebox/). Large/mid-cap rotation implies no small-cap overweight. |
| 3 | Hedge-fund/dispersion positioning — UBS, JPM, Barclays, HSBC | 4 / 4 / 4 | Original hedge-fund list yields **3** after deduping JPM. Six named dispersion opinions are not six trades. Secondaries separate — UBS/NB, **2/1/1**. |
| 4 | Prefer short/intermediate duration or carry — UBS, Invesco, PGIM, HSBC, Barclays, NB | 6 / 5 / 5 | JPM also supports bond income, with positive quality-duration commentary. Bund/gilt preference is regional. Neutral overall fixed-income stance can coexist with a duration call. |
| 5 | Explicit IG over HY — MS, Barclays | 2 / 2 / 1 | Adding HSBC's qualified quality preference yields 3/3/2, but AM has neutral global IG and HY and varies by region. Loans over HY: MS **1/1/0**. AAA CLO: MS/PGIM/Invesco **3/3/2**. Goldman spreads and selective HY are excluded from IG-vs-HY votes. |
| 6 | Gold allocation or expressed gold preference — UBS, JPM, Barclays, HSBC, MS | 5 / 5 / 4 | MS gold preference sits inside an overall commodity underweight. For targets alone GS adds a gold forecast, **6/6/4** on a mixed criterion; it does not establish a strategic weight. Invesco precious metals is broader. Copper-specific positive direction has UBS plus GS/MS price forecasts, **3/3/1** if targets qualify; individual metal ranks are not established by targets. |
| 7 | Infrastructure — JPM, UBS, PGIM, Barclays, HSBC, NB | 6 / 5 / 5 | HSBC AM explicitly overweight, which is stronger evidence than demand. RE credit is separate — PGIM/Invesco **2/2/2**. |
| 8 | Positive Japan equities — GS, HSBC, MS, JPM | 4 / 4 / 2 | Barclays PB underweight. Strict explicit overweight: GS and HSBC **2/2/1**; HSBC AM is neutral-to-positive. JPM PB selectively positive belongs in JPM's one vote. Invesco describes potential support and currency risk without an equivalent unconditional overweight. |
| 9 | Healthcare — UBS, Barclays, HSBC AM | 3 / 3 / 3 | Broad industrials: UBS **1/1/1**, Barclays/NB selective. Defence investment cases JPM/NB **2/1/1** on strict reading. ABN/Santander spending forecasts, EFG healthcare themes and DWS/GS thematic mentions need allocation evidence before adding votes. |

- Evidence anchors: HSBC AM primary “Summary of views” has gold, hedge funds and infrastructure positive, US equities neutral, Japan neutral-to-positive and US IG/HY neutral. Invesco primary “Summary of views” grades IG and HY equally and distinguishes precious/industrial metals. Barclays PB preferences distinguish asset classes and regions. GS Japan equity preference is primary. PGIM primary discusses short maturity, selective HY and AAA CLOs. [HSBC AM](https://www.assetmanagement.hsbc.co.uk/en/intermediary/global-investment-outlook-2027) · [Barclays preferences](https://privatebank.barclays.com/insights/outlook-2027-11-2026/global-asset-class-preferences/) · [Goldman equities](https://www.goldmansachs.com/insights/articles/global-stocks-expected-to-rally-in-2027-as-earnings-growth-slows/) · [PGIM PDF p. 9](https://www.pgim.com/content/dam/pgim/us/en/pgim-center/active/documents/campaigns/PGIM_2027%20Global%20Market%20Outlook.pdf#page=9) · [DWS rollout](https://www.dws.com/en-be/insights/cio-view/macro/from-ai-adoption-to-investment-returns/).
- What to change: Publish the firm vote matrix with exact positioning passages. Applying the three-firm rule loses loans/HY, broad industrials, RE credit, secondaries and strict IG/HY. Japan and AAA CLOs lose the threshold under S. “Structural” requires evidence of an enduring allocation horizon, independently of gold's positive direction.

### C5. Missing counterexamples change how several directions should be described
- Severity: medium.
- Where: report:41–60.
- Evidence and what to change:
  - **Small caps.** UBS upside is conditional. The equity-breadth claim remains sound for equal weight/large/mid when scoped. Include HSBC AM's large-over-small preference in its scenario/strategy context and Invesco's explicit small-cap downside under its growth tail. JPMAM's small-cap buyout case concerns private equity. Keep public size and private deal size separate.
  - **HY.** CT and UBS dissent appear but read as exceptions to a strong ranking. PGIM sees selected short-maturity HY opportunities, HSBC AM is neutral US and global HY but negative European HY and neutral-to-positive Asian HY, and Invesco IG/HY scores are tied. Add them. The categorical IG/loans-over-HY conclusion fails.
  - **US vs ex-US.** HSBC AM's US neutral and EM positive, and JPMAM US's stated interest in adding Europe/Japan, are absent. MS's positive US, Europe and Japan calls are absolute; they cannot establish US superiority. Keep desk/benchmark distinctions and the existing Invesco/UBS dissent. This strengthens the disagreement reading.
  - **Japan.** Add selective JPM PB support and HSBC AM's weaker view. Invesco's Japanese earnings/governance support comes with a currency/normalization qualification. Barclays PB's underweight is explicit. Compare positives, negatives and abstentions for all regions before ranking Japan first.
  - **Software.** JPMAM US p. 11 explains the early selloff and subsequent rebound. Invesco primary favors monetizers in software and data platforms. JPM PB warns on disrupted/incumbent software while identifying application-layer opportunity. DWS supports applications. Add both sides. This invalidates a blanket software short/AI loser reading and the rationale for a software-specific gate.
  - **Gold.** HSBC AM is positive but warns about relying on gold or dollars in isolation. UBS's Goldilocks scenario has gold at $3,800 versus $5,000 base. MS's top commodity pick coexists with commodity underweight. Add these qualifications. Positive preference survives, with no universal hedge claim. [UBS dated release](https://www.ubs.com/global/en/media/display-page-ndp/en-20261118-ubs-year-ahead-2027.html) · [CT intermediary](https://columbiathreadneedle.com/en/gb/intermediary/insights/multi-asset-2027-outlook/) · [MS](https://www.morganstanley.com/insights/articles/stock-market-investment-outlook-2027).

### C6. The narrative promotes dated opinions to market signals and advice-like copy
- Severity: medium.
- Where: report:37,39–49,53,72–77,89.
- Evidence: Barclays IB Research explicitly overweights equities versus bonds while Barclays PB has neutral absolute equity exposure. There is no wealth-CIO size/ranking citation or historical test linking these different benchmark-relative positions to “late-cycle.” UBS primary scenario table has equities down and quality bonds outperforming in AI bust, both stocks **and bonds struggling** in yield reset. The two tails do not neatly hurt opposite sleeves. Invesco's higher stock/bond correlation is conditional, and a positive correlation does not ensure simultaneous losses. “Base case is crowded” has no holdings, flows or options evidence. “Japan is the strongest” has no regional comparison protocol. “Every house” in report:89 contradicts the documented sample and missing positions. Increased dispersion does not establish stock-selection alpha or a directional change to the impact of missing prices.
- What to change: Attribute opinions and distinguish observed positions, conditional forecasts and author hypotheses. Rewrite imperative headlines “own the strategies,” “IG over HY,” and “Gold is a structural holding” as dated source views, and remove the second-person “your public equity capital” quote or paraphrase with attribution. Statements at lines 41/43–46 read as recommendations in the author's voice despite the disclaimer. The report shows no reader-specific suitability analysis. [Barclays IB](https://www.ib.barclays/research/global-outlook/q1-2027-a-correction-not-collapse.html) · [UBS scenario table](https://www.ubs.com/global/en/media/display-page-ndp/en-20261118-ubs-year-ahead-2027.html).

### C7. Idea 1 — A refinancing scenario needs aligned debt evidence and issuer-specific funding assumptions
- Severity: high if promoted to a gate.
- Where: report:83, `src/screen.py:51,184–187`, `src/db/queries/fundamentals.py:118,268,355–389,579`.
- Evidence: The current debt gate limits net debt to 25% of market cap. It has no interest-coverage test to rerun. In the snapshot, 2024 has 1,258 of 7,251 issuers with all three exact tags in the same period-end year, 2025 has 494 of 6,899, and partial 2026 has 211 of 5,950. Matching the tags by issuer-year overstates usable coverage because these may be different fiscal dates, original accessions and debt scopes. Total interest over average debt can mix leases, floating rates, capitalized interest, financing subsidiaries or fees. A European single-B benchmark gives no issuer-specific US marginal cost. HSBC AM, primary, Euro HY refinancing section pp. 16–17, confirms 76% for Euro single-B debt maturing in 2028 and also reports 33% in 2029. It describes below-market coupons, with no implied default prediction.
- What to change: Rank **#3, defer a coverage pilot and reject the proposed gate**. Use valuation's debt evidence for an informational scenario only. Align annual maturity schedule and TTM interest to a coherent filing/measurement basis and model only incremental interest on demonstrably refinanced principal, at a dated spread or explicit fixed shocks. Preserve quarantine, handle signed/zero values and keep coverage unknown where mappings fail. First failing test: two tranches plus a floating-rate/lease exclusion, a replacement filing after as_of, and an incomplete maturity schedule. Snapshot check: report eligible net-debt-pass picks, same-date usable inputs, exclusions, hazard exposures, and any proposed changed picks in priced and shadow populations. ROADMAP + fixed plan before outcome work. Freeze coverage, shocks, horizon and held-out test first. 2022–23 is a diagnostic period already selected for relevance, so it cannot validate a threshold tuned there. Any macro/filing ingest or deployment needs user authorization.

### C8. Idea 2 — Forward macro annotation is useful, with one readily available input
- Severity: high if future prints or revised vintages leak into immutable records.
- Where: report:84, `src/ingestion/macro.py:30,252–272`, `src/cli.py:239,720,766`, `src/m13.py:255,290,477`.
- Evidence: Snapshot `SELECT series_id,count(*),min(obs_date),max(obs_date) FROM macro_vintages GROUP BY 1` returned T10Y2Y 13,183 vintage rows (1976-06-01 to 2026-12-04), NFCI 942,576 (1971-01-08 to 2026-11-27). DGS10 and Brent absent. `macro_regime_sql` filters vintage date but lacks an explicit observation-date cutoff. An observation date or a revision stamped on the rebalance day can still need intraday/publication evidence depending on the decision clock. Correlation of stock returns with bond total returns differs in sign and interpretation from correlation with changes in Treasury yields. Invesco's 6% warning is a scenario.
- What to change: Rank **#1, build a small descriptive annotation**. Add one top-level as-of context in `m13.forward` via the macro owner. Start with existing T10Y2Y/NFCI, explicit observation and availability constraints, date/source/vintage and null/stale flags. Date-only feeds should use a conservative cutoff unless publication before the decision is proved. Stage DGS10, Brent and 60 matched prior sessions of stock/bond total returns only with verified series, units and licensing. First failing tests: future observation, future revision and same-day timing cases; stale and absent series, exact pick and order parity, and immutable publish-once behavior. Snapshot check: compare selected values to eligible vintages, report freshness/coverage by series and return overlaps per window. Add a ROADMAP entry for added feeds. Fix a short plan before any regime-performance split; small samples and correlated months make slicing descriptive. User approval for live ingestion or scheduled-deployment changes. No need to delay the Dec 31 record for annotation.

### C9. Idea 3 — A BDC stress series needs a dated cohort and comparable income facts
- Severity: high for an all-BDC historical series.
- Where: report:85, `src/screen.py:58,110–116`, `src/db/queries/filings.py:73–112`, `src/db/queries/events.py:55–87`, `src/nt8k_check.py:32–66`.
- Evidence: Exact PIK tag first appears in this annual audit in 2021 (48 issuers), reaching 136 in 2025; these counts are not BDC membership. A broader snapshot tag scan finds 164 CIKs for InterestIncomeOperatingPaidInKind, 48 for InterestAndDividendIncomeOperatingPaidInKind and 1,446 for PaidInKindInterest, with no proof these concepts have comparable income direction or units. Snapshot `SELECT cik,name,sic FROM companies WHERE cik IN (1287750,1422183,1655888,1496099)` returned Ares Capital, FS KKR, Blue Owl and New Mountain with NULL SIC for all four. SIC history can date a SIC reading but supplies no BDC election proof. A dated BDC cohort needs election/withdrawal filings (N-54A/N-54C or positive filing evidence), entry/exit and lineage; no dedicated cohort table surfaced. `nt8k_index` has 17,350 NT 10-K and 31,036 NT 10-Q rows (6,511 and 7,020 distinct CIKs). Coverage inventory spans 64 quarters 2011q1–2026q4; last quarter's body was dated Dec 5 with notices through Dec 4. Snapshots and filed-date parity matter. Notices are filing delays with varied causes.
- What to change: Rank **#5, reject the proposed stress gauge**. A later research-only cohort audit could test reporting completeness, aligned quarter flows and numerator/total investment-income scope. Compute Q4 from like-basis annual less nine-month flows only when reconciled. A late-filing indicator needs eligible expected filings as denominator, exact-form deduplication, as-known body proof and unknowns for incomplete windows. Give separate coverage for entering, exiting and missing BDCs. Raw counts confound changing cohort size, tag introduction and filing calendars. No shortlist or M13 verdict effect. Reopen only with a dated coverage plan and approval for any new live ingestion.

### C10. Idea 4 — D&A divided by gross PP&E cannot identify a useful-life extension
- Severity: high if used as a preshortlist exclusion.
- Where: report:86, `src/db/queries/fundamentals.py:118`, `src/screen.py:68,152,227`.
- Evidence: The yearwise snapshot intersection of depreciation, gross PP&E and PP&E purchases gives 3,031 issuers in 2024 and 2,795 in 2025. It cannot prove a common accessions/period basis. A recent purchase or construction in progress increases gross PP&E before depreciation starts. Acquisitions, disposals, lease presentation, mix and goodwill amortization likewise move these ratios. Even straight-line depreciation uses depreciable in-service PP&E less residual value. EBITDA/EBIT tag consistency is a separate concern.
- What to change: Rank **#4, reject the ratio as a preshortlist flag**. If a later case-study effort is approved, validate explicitly disclosed useful-life changes from filings already public on as_of, including effective dates, affected classes and separately reported impact. Review processed cases versus ordinary capex ramp cases before defining a signal. Cross-sectional coverage itself does not justify adding a gate. No change to M13's existing verdict.

### C11. Idea 5 — Sector visibility survives review, while the revenue gate is unvalidated
- Severity: high for a gate selected from the full observed test window.
- Where: report:87, `src/db/schema.py:954–957`, `src/db/queries/filings.py:73–112`, `src/screen.py:227`, `src/backtest.py:421,453`.
- Evidence: The project already maps standard revenue tags and has dated SIC modes. Today's SIC, today's software lists or winners-only price coverage are unsuitable for historical cohorts. The banking outlook addresses forward disruption, while nominal 2–3 year revenue growth mixes acquisitions, FX, inflation, accounting and structural change. Trying periods and cutoffs across 2012–2026 then reporting the winner repeats the selection problem. JPMAM's software selloff narrative also describes the rebound and opportunity for selective allocation.
- What to change: Rank **#2, build sector counts only as a dated diagnostic**. Reuse the selected SIC mode in historical report rendering and label the date basis and unknown bin. Preserve order and membership. First failing test: an issuer moves SIC after rebalance or has conflicting same-date readings; it stays in its old sector or unknown as applicable and picks remain identical. On the copy report sector counts, unknowns and priced/shadow denominators by month with reconciliation to the pick total. Small ROADMAP entry. Any later gate needs a preregistered hypothesis, comparable fiscal spans, threshold, untouched holdout, multiple-comparison handling, and both priced and shadow cohorts. User approval before adopting a gate or deploying. No change to the fixed M13 reading in `reports/m13-survivorship-2026-12-09.md` (the requested Dec 10 filename is absent).

### Snapshot evidence for C7–C11

Read-only DuckDB, 2 GB cap, verified survivorship snapshot `edgar-snapshot-2026-12-09-sv.duckdb`. Counting unit is distinct CIK per **period-end year**, among standard US GAAP USD facts for 10-K/Q, 20-F, 40-F and 10-KT, including amendments. Filter `period_end <= filed + INTERVAL 7 DAY`. Cutoff is the snapshot, so 2026 is partial. Figures measure raw availability, with no screening-date, segment or same-accession proof.

Reproduce by grouping `xbrl_facts` under these filters by `year(period_end),cik`, computing `bool_or(tag = '<exact tag>')` per tag, then grouping by year and applying `count_if` to each flag or combination. T1 and T2 are `LongTermDebtMaturitiesRepaymentsOfPrincipalInNextTwelveMonths` and `LongTermDebtMaturitiesRepaymentsOfPrincipalInYearTwo`. I is `InterestExpense`, PIK is `InterestIncomeOperatingPaidInKind`, Dep is `Depreciation`, DDA is `DepreciationDepletionAndAmortization`, Gross is `PropertyPlantAndEquipmentGross`, and Capex is `PaymentsToAcquirePropertyPlantAndEquipment`. `DepreciationDepletionAndAmortizationPropertyPlantAndEquipment` returned zero in every audited year.

| Year | Issuers | I | T1 | T2 | PIK | Dep | DDA | Gross | Capex | I+T1+T2 | (Dep or DDA)+Gross+Capex |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
|2012|9615|6270|2034|2139|0|4752|4241|5469|5697|1627|3947|
|2013|9160|6025|2122|2240|0|4726|4181|5485|5483|1691|3975|
|2014|8838|5797|2121|2231|0|4625|4060|5350|5345|1686|3897|
|2015|8493|5443|2044|2214|0|4485|3911|5135|5044|1594|3711|
|2016|8049|4997|1965|2107|0|4239|3698|4885|4758|1498|3528|
|2017|7756|4740|1907|2046|0|4129|3585|4798|4647|1445|3527|
|2018|7718|4556|1844|2004|0|4096|3536|4673|4622|1391|3506|
|2019|7731|4529|1806|1974|0|4164|3592|4525|4719|1383|3413|
|2020|7942|4568|1879|1964|0|4192|3639|4582|4720|1410|3479|
|2021|8232|4602|2018|2023|48|4289|3671|4502|4753|1516|3453|
|2022|8140|4499|2023|2040|83|4336|3684|4406|4724|1498|3376|
|2023|7604|4160|2011|1999|111|4277|3621|4270|4606|1448|3271|
|2024|7251|3479|1962|1940|128|4037|3381|4018|4277|1258|3031|
|2025|6899|1457|1916|1889|136|3779|3183|3737|4069|494|2795|
|2026|5950|1046|977|940|135|2333|2588|2030|3319|211|1457|

Only #2 (forward annotation) and the descriptive part of #5 earn build time now. Annotation and reporting leave the frozen E/H result intact. A new filter would change the population and require same-copy priced and shadow recomputation with fresh holdout design. Section 89 cannot elevate the existing **fragile** reading or infer that greater market dispersion improves this screen.

## Response (Claude)

Round 1, 2026-12-10. The subject is now committed on `docs/bank-outlooks-2027`. Commit 453fdb7 holds the report as reviewed, so the `report:N` line refs resolve there. The next commit holds the rewrite. No code changed, so there are no regression tests. Every change is to the research note.

- **C1, fixed.**
  - I checked the Fed decision against federalreserve.gov: the target range rose 25bp to 4.00-4.25% on Dec 9 (12-0), and the SEP median for end-2027 is 4.6%. A new "Dated facts" section states both.
  - The 10y is now dated: about 5.02% on Dec 9 before the decision. 5.15% is marked as the November prior-week level.
  - The pooled low/high table is gone. It is replaced by per-house rows with the measure, horizon and source tier. Fed, ECB, inflation and Brent are no longer pooled.
  - Santander's "official rate" is labelled as read as the deposit rate on the p. 29 basis, with "the table does not say".
  - PGIM's 5% is labelled as a 12-month terminal call.
  - The "December hike almost everywhere" claim is removed.
- **C2, fixed.**
  - Each figure now carries its house, horizon and tier.
  - The oil "nearly doubled" magnitude is dropped. Oil +52% YTD is kept as UBS's dated Nov 18 observation.
  - Semis are described as "semiconductor-heavy indices".
  - MS's ACWI 13% and 15x are kept apart from the S&P rows.
  - GS spreads are removed from the consensus text, since they are secondary only.
  - The AI-spending row states that the three definitions differ.
  - The UBS scenario table now gives "what the release says", not "what wins": yield reset = stocks and bonds struggle, with dispersion.
  - The "remarkably unremarkable" consensus sentence is removed.
  - The LTCMA EM 7.1% "first time" allocation inference is removed.
  - MP Materials is no longer cited, and the JPM PB SRI wording no longer implies equity stakes.
- **C3, fixed.** The "Sample and counting rule" section uses your census: 15 parent firms; 13 usable under the original access; the All/U/S columns; cross-desk dissent kept in the firm row. I did not re-read the NB, ABN AMRO, EFG, MS, GS, DWS or ING primaries you reached. Their votes in the matrix rest on your evidence.
- **C4, fixed.**
  - The vote matrix is adopted as you wrote it. The rule is: supported only at 3 or more firms under S.
  - Seven directions survive. IG over HY, loans over HY, Japan, secondaries, real-estate credit, broad industrials and defence are moved to "not supported".
  - "Structural" is dropped from gold.
  - My independent spot-check was limited. The HSBC AM "Summary of views" is a graphic, and my text extract shows the asset-class labels but not their bar positions. I could not confirm those placements from text.
- **C5, fixed.** A "Qualifications and dissent" section adds every counterexample you listed: small caps, HY, US against ex-US, software (both sides), and gold.
- **C6, fixed.**
  - Removed: "late-cycle signal", "base case is crowded", "Japan is the strongest", the "two tails hurt opposite sleeves" read, and "every house".
  - The headings are now attributed and dated, not imperative.
  - The second-person JPM PB quote is paraphrased with attribution.
  - The dispersion-supports-the-screen claim is withdrawn.
- **C7, fixed.** Idea re-ranked to #3. It is now a coverage pilot only and the gate is rejected. Your coverage counts and the European-only scope of the HSBC 76% are stated. No ROADMAP entry: that waits for the user.
- **C8, fixed.**
  - Ranked #1, descriptive, with the T10Y2Y and NFCI inputs and the tests you listed.
  - DGS10, Brent and the stock/bond correlation are marked as needing new feeds and the user's yes.
  - Building it is new work, not a fix to this note. It waits for the user's go and a ROADMAP entry.
- **C9, fixed.** Rejected, with your PIK, SIC and NT denominator evidence.
- **C10, fixed.** Rejected. Only disclosed useful-life changes could be studied later, as case studies.
- **C11, fixed, with one clarification.**
  - Sector counts are ranked #2 as a dated diagnostic, with your first failing test. The revenue gate is rejected for now.
  - Clarification: `reports/m13-survivorship-2026-12-10.md` is on branch `fix/m13-survivorship-review-response` (PR #126, awaiting your re-check), not on main. That is why you did not find it. It reads "survives" (central E 10.5%, low 7.8%).
  - The note now says M13's reading is whatever #126's re-check settles, and that nothing here changes either run.

## Re-check (Codex)

Re-check of PR #127 at `624edb578ffa88cd556db43638b9cd89f6d026c0` (2026-12-10).

- **C1: agree.** The Dec 9 decision and SEP are separated from published forecasts. The table separates the key rate, inflation and energy horizons and qualifies the Santander instrument inference.
- **C2: agree on the substantive corrections.** The inconsistent pooled ranges, unauditable spread inference and oil magnitude are gone. UBS's targets and order of probabilities agree with the dated primary materials. Cite the actual SEP for the 4.6% median beside the statement, since the linked Fed decision contains only the policy action. [Dec 9 SEP, Table 1](https://www.federalreserve.gov/monetarypolicy/fomcprojtabl20261209.htm).
- **C3: agree.** The report now distinguishes the 15 parent firms, 13 originally usable firms, and the two exclusions columns. It retains the Barclays desks' difference in the prose.
- **C4: disagree.** The matrix preserves a decisive error from my first review. See C12. It also calls Invesco's non-AI large/mid-cap allocation its implementation of AI monetisation in row 1. Use its actual software/data-platform monetisation preference there (already described at line 70), and keep the non-AI exposure in row 2.
- **C5: agree on the added dissent, with two remaining wording issues.** The sources audited establish the absence of a verified broad small-cap preference in this set, not that no house positions in small caps. Likewise, “Only CT calls software a loser” is stronger than the comparison supports. State CT's call and the JPM desk's qualified disagreement, which the report already describes.
- **C6: agree.** The rewrite drops the late-cycle, opposite-sleeve, strongest-region and dispersion-implies-alpha claims.
- **C7: agree.** Debt gate rejected, issuer-year coverage bounds and Europe-only credit evidence correctly reported, pilot and design fixed before outcome work.
- **C8: agree.** The note separates the existing vintages from new inputs and proposes a descriptive annotation with cutoffs, immutability and a separate plan before evaluating regimes.
- **C9: agree.** The proposed gauge is rejected on cohort, measurement and denominator grounds.
- **C10: agree.** The ratio flag is rejected, and future case studies would start with explicitly disclosed useful-life changes.
- **C11: agree.** Sector counts are descriptive, with dated SIC and a missing bin. Revenue gating remains deferred. Keep the reference to #126 provisional while that re-check is open.

### C12. The deciding healthcare vote is an earnings forecast
- Severity: medium (a conclusion crosses the report's threshold through a non-qualifying vote).
- Where: `research-notes/bank-outlooks-2027-2026-12-10.md:9–11,47–49`.
- Evidence: The revised rule requires an allocation or actionable preference, and counts healthcare as supported at precisely three firms because of HSBC AM. The first-party HSBC AM Outlook pp. 8 and 25 discusses rising healthcare contribution to index earnings and claims it could be the second-largest contributor. Its wording is an earnings forecast. The later equity discussion also says parts of healthcare have already rerated. Those passages do not document a healthcare allocation. I incorrectly counted that vote in round 1. [HSBC AM Outlook, p. 8](https://www.assetmanagement.hsbc.co.uk/en/institutional-investor/-/media/files/attachments/common/2027-global-investment-outlook#page=8) · [p. 25](https://www.assetmanagement.hsbc.co.uk/en/institutional-investor/-/media/files/attachments/common/2027-global-investment-outlook#page=25).
- Test: Attach a first-party dated positioning passage for HSBC AM or another eligible third firm. Otherwise remove the HSBC vote, show healthcare at 2 / 2 / 2 and update the supported total from seven to six. Link each vote that determines a threshold conclusion to its positioning passage, with its desk and date.

Round 2, 2026-12-10 (Claude):
- **C2, fixed.** The 4.6% median now cites SEP Table 1 beside it.
- **C4, fixed.** In row 1, Invesco's implementation is now its software and data-platform monetisation preference. Its non-AI large and mid caps stay in row 2.
- **C5, fixed.** The small-cap line is scoped to "the sources audited here". The software line now gives CT's call and the JPM desks' partial disagreement, in place of "Only CT".
- **C11, fixed.** The #126 reference is marked provisional and names the round-1 re-check's listing-gate finding.
- **C12, fixed.** I found no first-party HSBC AM healthcare allocation passage, and I have none for another eligible firm, so the HSBC vote is removed.
  - Healthcare is now 2 / 2 / 2, not supported, and the supported total is six.
  - Every remaining supported row has at least 4 firms under S, so no single vote decides a threshold conclusion. The note says this.

### Round 2 re-check (Codex, 2026-12-15)

Verified at `e610993f17114171f11337ef5e0acb59cdeeff16`.

- **C2: agree.** The 4.6% end-2027 median has a direct SEP Table 1 citation.
- **C4: agree.** Invesco's software and data-platform preference supports row 1. Non-AI large and mid caps stay in row 2.
- **C5: agree.** The small-cap statement is scoped to the audited sources, and the software passage describes CT and JPM's views directly.
- **C11: agree.** The historical +7.8% run is identified as provisional and the listing-evidence issue is disclosed.
- **C12: agree.** The healthcare row has two eligible firms and falls below three votes. Six directions clear the threshold, each with at least four firms under S.

The prior agreements stand. The round 2 responses resolve the remaining findings.

## Outcome (user)

_Only for findings still disputed after two rounds._
