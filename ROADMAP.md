# Roadmap

## Status (2026-12-28, Mountain time)

**Running.** Main `57f378b` is deployed (#154, 2026-12-27; #155 after it changes documents only).
The 12-24 daily was ok: 4,157 of 4,166 covered companies have that session's close. Milestones M0 to M12 are built
except the parts marked deferred, and so are M13's three items.

**No edge is proven.** The backtest's 12-month excess (E) is 16.8% (95% interval -0.1% to 44.1%), and 12.4%
(-0.2% to 33.5%) after the survivorship correction (`## Order`, item 9). Both intervals include zero. A later
diagnostic with real closes for 26 of 29 unpriced picks did not show one either (item 9, 2026-12-21). The picks
stay a research list. Only the forward record can change that, and it is read no earlier than 2030-11-30.

**Next date: Thursday 2026-12-31**, slot 1 of the 36 in the forward record. That night at most 1% of the
covered companies may lack the session's close: 41 of the 4,166 covered on 12-24, and the count can change by then.
Yahoo left out more than 1% on 4 of the 8 sessions from 12-15 to 12-24.
A missed month-end is never filled in later.

| Open work (`## Order` item) | State | Waits for |
|---|---|---|
| Same-night price retry (18) | Live since 12-24; not yet needed, so untried on a thin night | A thin night |
| Second source for missing closes (19) | Draft #144, off. EODHD's free plan replaces Massive as the candidate (user, 2026-12-28). It can fill at most 15 closes a night, so it cannot save a really thin one | The comparison with Yahoo over five sessions was clean on 12-28 (100 of 100 closes agree). By 12-30: Codex's review and the user's yes. Otherwise it stays out |
| Two small Yahoo tests (18) | Approved, waiting | The nights of 12-28 to 12-30 |
| Three screen data fixes (17) | Planned | The 12-31 record; (b) and (c) also need the user's yes before deploy |
| Filing-language pilot (20) | Plan and scripts written, download approved | The 12-31 record, saved and checked |
| Price history of companies that left (21) | Source chosen, not bought | Both filing-language tests passing |
| Record of why a company left (22) | Plan only | The 12-31 record and the user's yes |
| Standard for new tests (23) | Written | The next new test |
| Fewer names in quarantine (25) | (a) and (b) in build; (c) to (g) planned | The 12-31 record; (e) and (f) also need the user's yes before deploy |
| Market-wide signal lab, M14 (26) | Plan reviewed by Codex (resolved) and merged in #155 (2026-12-27). Nothing built, and nothing approved to build | Both the 12-31 record, saved and checked, and the user's yes to build Stage 0. The yes can come first. The reference-data download needs its own yes |

**Closed.** The insider-buying test (2026-12-23, item 24): not to be reopened.

**Open PRs.** #144 (item 19), #146 (item 25 (a) and (b)), #148 to #152, #153 (item 25 (g)), #157 (closes from Yahoo's reply
headers), this update, and #52 (Codex's startup brief).

## Outcome

One weekly command turns every US SEC filer into a short list of 2-3 cheap (user, 2026-12-08;
first planned as about 20),
out-of-favour companies with insiders buying their own stock. Each name lands in
Obsidian with its numbers, insider history, footnote changes and a decision journal.
Everything runs locally, is deterministic, and costs $0/month. No LLM API.

The post's real edge is the decision, not the data. So the tool must also prove the
screens worked in the past (honest backtest) and record each decision so you can
learn from it later.

## Goals

| ID | Goal | Measured by |
|---|---|---|
| G1 | Point-in-time screen of all SEC filers | Full screen runs in < 30 s on the local DB; no data with `filed > as_of` is ever read |
| G2 | Insider conviction-buy alerts | Cluster buys known within 1 day of filing; grants, plan trades and duplicates excluded |
| G3 | Obsidian second brain | Re-sync makes zero changes when the data is unchanged; one note per person; manual notes never lost |
| G4 | $0/month, deterministic | No paid API keys in the code path; the same inputs always give the same outputs |
| G5 | Evidence the screens work | Backtest report: excess return, hit rate, drawdown, turnover vs equal-weight universe |
| G6 | Decision discipline | Every shortlisted name you act on has a thesis, kill criteria and a review date |

## Non-goals

- Placing trades or connecting to a broker.
- Intraday or real-time prices.
- Investment advice. The tool ranks; you decide.
- Valuing banks, insurers and REITs in v1. EV/EBIT is meaningless for them, so they are tagged and excluded.
- Non-US filers without XBRL.

## Milestones

Each milestone ends with checks you can run. A milestone is done only when its checks pass.

### M0 Foundation (done)

DuckDB schema, point-in-time layer, screens, Form 4 parser, Obsidian writer, 10 failure-mode tests.

### M1 Fundamentals ingestion (size: M)

- `cli.py ingest facts`: download `companyfacts.zip` with conditional GET (skip if unchanged), load all filers.
- Ticker to CIK map from `company_tickers.json`, refreshed each run.
- Industry tag (SIC code from `submissions` API) to exclude financials.
- Ledger row per bulk file version so a crash resumes without reloading.

Checks:
- Re-running the load inserts 0 rows.
- Spot-check 5 companies (one June FY, one 52/53-week, one multi-class, one recent reverse split, one bank) against their 10-K by hand.
- Full load time recorded in the README.

### M2 Prices and splits (size: M)

- Daily closes and split history for the universe.
- yfinance `Close` is split-adjusted back in time. Rebuild the raw close as
  `adjusted x product(split ratios after that date)` before storing `close_raw`.
- Survivorship: yfinance drops delisted tickers. Record which names have no price
  history so the backtest can report the gap instead of hiding it.

Checks:
- NVDA close on 2024-06-07 (day before its 10-for-1 split) stored as about $1,209, not about $121.
- Market cap for 5 names within 2% of the cover-page figure times that day's close.

### M3 Insider ingestion (size: L)

- List Form 4 filings from EDGAR quarterly `form.idx` and daily indexes; keep only issuers in the universe.
- Fetch and parse XML through `SecClient` (8 req/s), ledger per accession.
- Backfill 2 years, then run daily. Backfill is an overnight job; measure its rate and log it.
- Confirm the 10b5-1 checkbox element name on a real post-April-2023 filing and pin it in a test.
- Handle Form 4/A: amended rows supersede the original for the same transaction.

Checks:
- Replay of a day inserts 0 rows.
- 3 known cluster buys from the news reproduced by `cluster_buys`.
- No row with `txn_code = 'A'` ever counted as a buy.

### M4 Screener and shortlist (size: S, done)

- `cli.py screen --as-of DATE`: joins valuation, share trend and cluster buys into one ranked table.
- Default filters: drawdown > 50%, FCF > 0, EV/EBIT < 6, net cash or low debt, insider buying in 90 days.
- Quarantined names (missing split, stale shares, missing debt) listed separately, never ranked.
- Output: terminal table plus a dated Parquet file for history.

Checks:
- Screen finishes in < 30 s.
- Each shortlisted row traces back to the accession numbers it used.

Result (2026-11-03): full screen 8-10 s (valuation alone 6 s, was 22 s: one scan of the facts
table instead of eleven); runs under a 600 MB DuckDB cap. `--trace` and the Parquet
`sources` / `form4_accns` columns give the accessions. As of 2026-11-02 the defaults
shortlist 0 of 4,182 companies (14 quarantined); as of 2025-06-30, 1 (WFRD). Only 118
companies have EV/EBIT < 6 and 323 have an insider cluster buy; none of the clean ones is
also down 50%. M5 tested the defaults; see M5.

Open data gaps found by the quarantine:
- Debt-free companies have no debt tag, so they cannot be told from untagged debt (1,213
  `missing_debt`). Convertibles, notes and credit lines on their own lines are not summed.
- Capex split across several tags takes only one (FCF errs high).
- ADRs that file 10-Ks (AKTX) get an ADS price times ordinary shares; only 20-F/40-F filers
  are flagged. The usual 1 ADS = n shares makes them look dearer, so they are missed, not
  wrongly shortlisted.
- XOM moved to a new holding-company CIK (2115436) that has 10-Qs only; its history is under
  the old CIK, so EBIT and FCF are missing. Successor CIKs are not linked.
- Companies table (SIC, financial exclusion) and tickers are current snapshots, not as of the date.

### M5 Backtest harness (size: L, done)

- Monthly rebalance from 2012 to today using `as_first_reported` and `filed <= rebalance date`.
- Forward 3, 6 and 12-month returns vs equal-weight universe, with costs.
- Report hit rate, excess return, max drawdown, turnover and the survivorship gap from M2.
- Splits the history into halves; a screen that only works in one half is flagged.

Checks:
- A deliberately leaky version (using `period_end` instead of `filed`) scores better than the real one. This proves the harness can detect look-ahead.
- Report written to `reports/backtest-YYYY-MM-DD.md` and to the vault.

Result (2026-11-04, `reports/backtest-2026-11-04.md`): 177 month ends, 2012-01 to 2026-10.
First run 40-44 min, reruns under 1 min from the snapshot cache. Equal-weight universe
(close >= $1): 10.0% a year, max drawdown 35%. Reviewed by Codex (reviews/M5-backtest.md,
8 findings, all fixed).

| variant | months with picks | avg picks | 3m excess | 12m excess | 3m hit rate | both halves |
|---|---|---|---|---|---|---|
| default (value + insider buying) | 99 | 1.8 | +4.0% | +15.2% | 56% | yes (3m +3.8% / +4.2%) |
| drawdown_50 (the M4 default) | 27 | 1.2 | +6.8% | +35.7% | 45% | no (3m -7.3% / +19.9%) |
| value (no insider rule) | 177 | 13.4 | +0.1% | +0.4% | 48% | no |
| insider_fcf (insider buying, FCF > 0) | 177 | 60.5 | +0.2% | +2.2% | 47% | no |

Checks: leak check passes (value variant, 3m excess: real +0.1%, leaky +1.9%), but narrowly,
and for the default variant the leaky run scored worse, a sign of how few picks there are
(about 180). Report written to `reports/` and the vault.

Decision: the drawdown rule is off by default (`--min-drawdown 0.5` restores it); it only
worked after 2020. The default variant is the only one positive in both halves. Its one-month
strategy still returns 7.0% a year against the universe's 10.0%, because it holds cash in 78 of
177 months; the edge is per pick, not as a fully invested portfolio. With these filters the
live screen shortlists 3 names (2026-11-03), not the 20 the outcome asks for.

Open:
- Few picks: about 180 over 15 years. Treat the excess as a hint, not proof.
- Survivorship gap 57%; delisted names are missing from both picks and universe.
- Insider data before 2023 has no 10b5-1 checkbox; only plan footnotes exclude plan trades.

### M6 Obsidian vault sync (size: M, done)

- Jinja templates: `company.md.j2`, `executive.md.j2`, `filing.md.j2`, `event.md.j2`.
- Folders: `Companies/`, `Executives/`, `Filings/`, `Events/`, `Journal/`.
- Frontmatter keys fixed for Dataview: `ticker`, `cik`, `ev_ebit`, `net_cash_to_mcap`, `share_cagr_3y`, `insider_buy_90d_usd`, `drawdown_52w`, `as_of`.
- `Dashboard.md` with Dataview tables: shortlist, new insider buys, reviews due.
- `cli.py sync-vault` only writes notes whose content changed.

Checks:
- Second sync reports 0 files written.
- Edit a note by hand, re-sync, edit survives.
- 3 name variants of one Form 4 filer produce one Executive note.

Result (2026-11-04): first sync as of 2026-11-03 wrote 762 notes (52 companies, 156 insiders,
239 purchases, 314 filings, dashboard) in 10 s; the second wrote 0. A hand edit to a live note
(frontmatter key with a comment, text below the block) survived a re-sync. 156 insider notes for
156 owner CIKs, including CIKs filed under several spellings ("Perdue George Ervin III" and
"Perdue Sonny": one note, both as aliases). Also fixed: YAML comments in frontmatter were lost
on re-sync (now round-tripped with ruamel.yaml), and Form 4 names in the bulk data sets are
mixed case, so "Oliver George" was not turned into "George Oliver".

### M7 Text forensics (size: M, done except the deferred items below)

- Shortlist only, so request volume stays small.
- YoY redline of Risk Factors and key footnote text blocks: sentence split, numbers and dates
  replaced with placeholders, a sentence counts as new below 0.8 similarity.
- Loughran-McDonald word lists for negative, litigious and uncertainty tone change. Check its licence terms before use.
- Executive pay from DEF 14A pay-versus-performance tags (`ecd:` via edgartools), plus the company-selected measure.
- Impairments, acquisitions, buybacks and debt maturity walls from facts already loaded in M1.

Checks:
- A 10-K diffed against itself yields 0 new sentences.
- A changed number alone does not mark a sentence as new.

Result (2026-11-05): `fetch-text` as of 2026-11-03 stored Item 1A of 38 10-Ks (19 companies, the
latest two each, 4.5 MB of text) in 21 s; a second run downloads no documents. The other 33 vault
companies file 20-F/40-F or no 10-K yet. Each live 10-K diffed against itself gives 0 new
sentences. New sentences, latest 10-K against the prior one: median 9%, HRL 52% (rewritten
economic-conditions risks and a $163.7M impairment), DINO 85 of 686 (CEO and CFO leave in
February 2026, review of disclosure controls), GIII 57 removed (Calvin Klein and Tommy Hilfiger
licences ending). Forensics (latest fiscal year from facts): 20 companies; flags `debt_wall`,
`acquisitive`, `impairment` (1 acquisitive on 2026-11-03). Fixed on live data: sentences broken
across lines and page breaks (page numbers, "Table of Contents") are rejoined; a risk summary
repeating a sentence lists it once.

Tone (2026-11-05, user approved the licence: free for academic research): the 2026 Master
Dictionary (1993-2025, 86,553 words; 2,345 negative, 903 litigious, 297 uncertainty currently
listed). Risk Factors negative share 3.0-5.1% across the 18 companies with text; largest rise
HRL +0.32 points (4.73% to 5.05%).

Deferred:
- Executive pay: the `ecd:` tags are not in companyfacts.zip; needs each DEF 14A's XBRL.
- Footnote text blocks: companyfacts.zip has numbers only; needs each filing's XBRL instance.

Decision (user, 2026-11-05): build nothing while the M9 two-week check runs (to about
2026-11-19), since a merge into main changes what the scheduled jobs run. Then footnotes first,
narrow: going-concern, related-party and debt-default text blocks for the vault companies only.
Executive pay last or not at all: it says little about whether a cheap stock is a buy, and
insider buying is already tracked.

### M8 Decision journal (size: S, done)

- `cli.py journal TICKER` creates `Journal/TICKER-YYYY-MM-DD.md` from a template:
  thesis, what the market believes, why it is wrong, kill criteria, position size, review date.
- Snapshot of the screen metrics frozen into the note at decision time.
- Dashboard lists reviews due and compares then-vs-now metrics.

Checks:
- Journal snapshot does not change when the underlying data later updates.

Result (2026-11-05): `journal TICKER` takes 17 s (one screen). Trial on a copy of the vault:
DINO as of 2026-08-03 (status fail, EV/EBIT 6.3, close 88.65) against the screen on 2026-11-03
(shortlist, EV/EBIT 4.0, close 113.36): price +27.9%, total return +28.5% with the $0.525
dividend of 2026-08-11, both matching a hand calculation from raw prices. A second `journal`
for the same date is refused; JPM (a bank) is refused. Syncing the real vault wrote only
`Dashboard.md` (new table, no decisions yet), then 0 of 781 files.

### M9 Operations (size: S, done)

- Weekly `launchd` job: ingest, screen, sync. Daily job: Form 4 only.
- Health report: row-count drift, failed ledger entries, stale prices, SEC throttling events.
- DuckDB backup before each weekly run; keep the last 4.
- GitHub Actions runs the tests on every push.

Checks:
- Two unattended weeks with no manual fixes.
- A forced crash mid-run resumes without duplicates or wasted refetches.

Result (2026-11-05): `run`, `backup`, `schedule`, `run_log` (migration 8), health report,
GitHub Actions. Backups go to an external USB drive (`/Volumes/External`, 500 GB, exFAT,
446.5 GB free), folder `edgar-obsidian-quant-backups`: 4.7 GB in 54 s; the copy opens and has
the same counts as the database (123,556,824 facts, 424,435 filings, 5,929,257 Form 4 rows).
Daily run: 807 new Form 4 filings (2,088 rows) in 160 s, then 0 refetched in 24 s; a run started
alongside is refused by the lock. First weekly run: backup, tickers, profiles, 231,400 new facts
and 4,184 companies priced, then it stopped at Form 4 on one dropped SEC connection
(`RemoteDisconnected`). Fixed: the SEC client now retries dropped connections and timeouts.
The rerun finished in 276 s with no warnings: both zips and all 8 Form 4 data sets answered
"not modified" (no refetch), 8 new Risk Factors sections, 144 vault notes written, shortlist
DINO, GIII, LRN. Forced crash: a `SIGKILL`ed Form 4 fetch resumes with no duplicates and
refetches at most the one uncommitted batch (`tests/test_m9_ops.py`).

Installed 2026-11-05: `EOQ_BACKUP_DIR=/Volumes/External/edgar-obsidian-quant-backups` in `.env`,
both launchd agents bootstrapped (weekly Saturday 07:00, daily weekdays 21:00). The jobs run the
code checked out in the repository folder, so keep `main` checked out there. The "two
unattended weeks" check ran from 2026-11-06; its last window ended 2026-11-22 20:26:59 MST, the
gate M10 (merged 2026-11-22) and M11 (done 2026-12-04) were deployed after. `run_log` and
`Reports/Health.md` show each run.

### M10 Footnote checks: related-party only (size: S; merged 2026-11-22; live and checked 2026-11-28)

Status (2026-11-28):
- Built test-first in PR #34; review `reviews/M10-footnote-checks.md` resolved (C1-C10).
  Merged on the user's yes at the Codex-checked head `8775380`, as `7145698`. 280 tests pass.
- Live check, Part A (SEC requests only, in-memory DB, the frozen 59 companies of the 11-07
  vault, as_of 2026-11-07; corroborated by Codex). Evidence:
  `edgar-obsidian-quant-checks/m10-live-2026-11-22/` (`ASSESSMENT.md`, SHA256SUMS).
  - Every plan check reproduces: 13 latest blocks; the 9 new-sentence counts below exactly;
    stored text equals the 11-07 blocks 25 of 25; GIII parity 1,484 = 1,484 characters.
    Throttled 0.
  - The script exited 1 on two of its own criteria, not M10 behaviour. CAVA's prior 10-K has a
    block outside the saved 11-07 sample (latest: none tagged). The FLOC and INR prior 10-Ks
    (no `*_htm.xml`) are `error` rows, retried by design; the repeat fetch downloaded 0
    instances and 0 documents.
- Vault backed up before the first live run: `/Volumes/External/edgar-obsidian-quant-backups/vault-2026-11-22`.
  1,390 of 1,390 files match by SHA-256; Codex checked it independently.
- Live: the scheduled checkout runs `3b467c4`, which includes M10. The first M10 weekly ran on
  Sat 2026-11-28.
- Part B (Codex, 2026-11-28), done. Evidence: `edgar-obsidian-quant-checks/m10-part-b-2026-11-28-db.json`
  (sha256 `26cd340c…89fe39`) and Codex's vault check on LINE (2026-11-28 08:02).
  - Weekly: ok in 856 s, all four steps ok, throttled 0. Warnings: 5 related-party instances
    unreadable (retried next run) and 1 SEC connection dropped and retried.
  - DB (sole read-only slot, plain DuckDB, file unchanged): 73 `fn_related_party` rows, all
    written by that run. 34 ok (19 companies), 34 not_found (19), 5 error (5). The 5 errors are
    the 5 warned accessions.
  - Against Part A: 24 of the 25 company accessions and statuses match. TSN moved to its newer
    10-K (2026-11-16, ok). GIII's block is still 1,484 non-space characters.
  - Vault: 92 company notes for 2026-11-28; 18 with a latest block, 18 latest untagged, 3 latest
    errors. All 12 positive `related_party_new` counts agree between frontmatter and body.
    TSN shows 1 new sentence instead of 3, because it uses the newer filing. Both Journal folders are
    empty. Shortlist DINO, NTWK, GIII.
  - Open, not M10 defects: AMRC, APC and OFRM's latest 10-Ks have no `*_htm.xml` instance (queued
    for retry), as FLOC and INR's prior 10-Ks before.

Decision (user, 2026-11-05 and R1): footnotes first, narrow. Plan written 2026-11-07, revised
after review round 1 (`reviews/M10-footnote-checks.md`). **Scope cut to related-party only by the
user on 2026-11-10**, after a read-only yield test on the 2026-11-07 vault
(`edgar-obsidian-quant-checks/m10-yield-2026-11-07.md`, outside the repo). Of the 59 vault
companies, 25 file 10-Ks. Results for those 25:

| Planned check | Flagged on 11-07 |
|---|---|
| Going-concern (tag or phrase) | 0 (the phrase scan finds 3 sentences in DarkPulse, the positive control) |
| Reported default amounts | 0 |
| Debt wording for review | 3 candidates, none an actual default |
| Related-party new sentences | 9 companies; by hand, SDHC, IMMR and TSN are substantive, about 5 are routine |

Tightening the redline normalization did not separate routine updates from substantive ones:
collapsed comparative-year lists and a 0.7 threshold still flag 8 to 9 companies. The routine
cases are rewordings ("de minimis"), not changed numbers. So M7's `redline` is used as is, and
the sentences are shown for the user to read.

Ground rules:
- Informational only: M10 never changes screen status, rank or shortlist membership.
- Annual only: the latest 10-K/10-KT filed by `as_of`, and the one before it for comparison.
  Every result shows that 10-K's report date, filing date and accession, and says "10-K only".
  10-K/A and 20-F/40-F filers are not covered and are shown as "not covered".
- A missing block is never shown as "no related-party dealings". It is "no related-party note
  tagged in this 10-K".
- New sentences are **candidates for manual review**, not findings. No language classifier.
- The full current text stays readable in the vault, with its accession and URL.

What it adds, per vault company that files 10-Ks:
- **Source:** `us-gaap:RelatedPartyTransactionsDisclosureTextBlock` in the 10-K's XBRL instance.
- **Shown as:** the current text when tagged. Then the new and removed sentences against the
  prior 10-K, or "no comparison" when the prior 10-K has no such block, its instance is not
  found, or there is no prior 10-K.

How (reusing M7, no new dependency):
- Per new 10-K: `index.json` of the filing folder to find the one `*_htm.xml` instance. Its name
  does not always follow the primary document (`darkpulse_i10k-123125_htm.xml`). Then fetch the
  instance and read the text block with the stdlib XML parser. Its HTML becomes text through
  the existing `html_text`. That is two requests per new 10-K through `SecClient`; raw files
  are not kept.
- Which block is current (review C5): a block counts only when its context belongs to the filer
  (entity identifier = its CIK), has no dimensions (no segment or scenario, so no subsidiary or
  legal-entity member), and ends on the instance's `dei:DocumentPeriodEndDate`. Identical
  repeats count once. Length never decides. If there is no block at all, the result is
  `not_found`. Otherwise the result is `ambiguous`, with one of two reasons, each with its
  own message (review C6). Neither is ever shown as absent or as the current note:
  - `elsewhere`: blocks exist only in other contexts (a prior period, a subsidiary, another
    entity). Shown as "related-party note found only for another period or entity; not
    compared".
  - `conflict`: two different current company-wide texts exist. Shown as "related-party note
    could not be uniquely identified: two different current company-wide notes; not
    compared".
  On 11-07, each of the 25 instances behind the
  related-party test has exactly one block, in the filer's own non-dimensional context ending
  on its DocumentPeriodEndDate, so this rule changes no result there.
- Storage: section `fn_related_party` in `filing_sections` (no migration), with its own parser
  version. It is written in one transaction per filing, separately from `risk_factors`.
  `risk_factors` being complete never skips a missing `fn_related_party`, and the other way
  round.
- Status per row:
  - `ok`: the block was found.
  - `not_found`: the instance parsed and the tag is absent in every context. This is final,
    and the filing is not fetched again.
  - `ambiguous`: the instance parsed, but no unique current block exists (see above). This is
    final for the parser version, never shown as absent, and not compared. A parser bump
    fetches it again.
  - `error`: the request failed, the index has no or several `*_htm.xml`, or the XML does not
    parse. The row is retried on the next run and listed in the health report's warnings. An
    `error` row is never shown as "not found".
  - Review round 4: a response that is not a DTD-free XBRL instance (an HTML error page, a
    UTF-16 entity declaration) is `error` (C8, C10). A tagged current block that is nil or has
    no text is `ambiguous`, reason `empty`: final for the parser version, shown as "tagged ...
    but has no text", never as untagged (C9). The two 10-Ks shown are the latest two known from
    either text family by `as_of`; one without a related-party row (or whose row fails the
    same cutoff, CIK and form) is `pending`, "not read yet", never replaced by an older note
    and never compared (C7).
- If the selected 10-K's report date is more than 470 days before `as_of` (forensics'
  `STALE_FY_DAYS`), the company's M10 result is marked stale.
- Runs inside `fetch-text`, so the weekly job's steps do not change.
- Vault: the company note gets a "Related parties" section (report date, filing, "10-K only",
  the new and removed sentences, the full text folded below with provenance). Frontmatter gets
  `related_party_new: <count>`, which is empty when there is no comparison. Journal notes are
  never touched.

Checks:
- GIII 10-K 0001104659-26-033891: the stored text equals the inline 10-K's related-party text,
  continuation parts joined, compared with **all whitespace removed**: 1,484 characters.
- On the 11-07 vault, read-only: 13 companies have a block. 9 show new sentences against the
  prior 10-K: CXM 3, GIII 2, IMMR 6, LIEN 18, LRN 3, MIR 1, RSI 2, SDHC 6 and TSN 3. GLIBA has
  no comparison. NSLR, OFLX and SMID show 0. The live run reproduces this with the same
  as_of, or explains each difference.
- Context (review C5), with synthetic instances:
  - A short current consolidated block beside a longer prior-period, subsidiary-dimension or
    other-entity block selects the current block.
  - Identical repeats are one block.
  - Blocks only for a prior period or only for a subsidiary give `ambiguous` (`elsewhere`),
    with the "only for another period or entity" message.
  - Two different current texts give `ambiguous` (`conflict`), with the "could not be uniquely
    identified" message, never the "another period or entity" one.
  - None of these is ever `not_found`, and an `ambiguous` prior 10-K means "no comparison".
- A block present only in the current 10-K shows its text with "no comparison". An instance
  with no tag stores `not_found`, is shown as "no related-party note tagged in this 10-K", and
  is not fetched again.
- A failed instance request, an index with zero or two `*_htm.xml` files, and malformed XML
  each leave an `error` row that is retried next run and reported.
- A crash after the `risk_factors` row commits and before `fn_related_party` commits fills
  `fn_related_party` on the next run without refetching the document.
- Point-in-time: a 10-K filed after `as_of` is never read. Comparisons use the latest two 10-Ks
  filed by `as_of`.
- A second `fetch-text` downloads 0 documents; a second `sync-vault` writes 0 files.
- Screen output (status, rank, shortlist) is identical with and without M10 data.
- Live run on the vault companies, with the vault backed up first: requests made, 10-Ks read,
  counts per status, the companies with new sentences.

Not in scope:
- Dropped on 2026-11-10 for zero yield on the 11-07 vault (the yield note above has the
  numbers): going-concern (tag and phrase scan), reported default amounts
  (`DebtDefault*Amount`) and debt-note wording. Revisit if the vault starts to hold distressed
  filers.
- Also out: executive pay, 10-Q footnotes, 10-K/A, 20-F/40-F (IFRS) filers, other text blocks,
  classifying language automatically, and events after the latest balance sheet.

### M12 Data expansion (size: L; Phases A and B done, Phase C deferred)

Progress (2026-12-01, Mountain time): the code of items 1-10 is in the scheduled checkout (f22e890
since 2026-11-30 21:55). The first scheduled run with items 9 (NT notices, #51) and 10 (going
concern, #54) was 2026-11-30 21:00: status ok, 397 s, no warnings. Item 10's source load (`ingest
fsn`) is manual, not part of the scheduled run. Phase C is optional.

Progress (2026-12-04): item 11 is done. Plan #87, build #88 (merged as d788b6e, deployed): `ingest
facts-daily`, a step of `run daily` before sync-vault (see item 11). Its first live run is the
2026-12-04 21:00 daily. Live loads: `fetch-factors` ran 2026-12-04 (snapshot
`data/factors/2026-12-04`; ff3, ff5, mom, bab and qmj to 2026-09, q5 to 2025-12). `ingest 13f` and
`ingest 13dg` (first full history, about 80-90k 13D/G filings estimated) are set for Saturday
2026-12-05 after the weekly run, with Conor's yes. `ingest 144`: the first history load finished
2026-12-02 (101,732 filings, 0 failed); a catch-up run follows 13dg on Saturday (Conor's yes,
2026-12-04 13:44 MST).

Progress (2026-12-06): the weekend loads are done, all on live.
- `ingest 13f` (2026-12-05 08:02-08:08, rc 0): 415 FTD files, 54 windows, 4,485,565 CUSIP-symbol
  pairs.
- `ingest 13dg` (2026-12-05, 43,603 s, rc 0): 75,476 filings loaded, 95 skipped, 320 failed, all on
  SEC 502/504. After #99 (5xx retry, deployed 2026-12-06), two retries loaded 313 and then 6 more;
  1 more skipped (no schedule document). sched13_filings: 75,795 done, 96 skipped, 0 failed. The
  retries end rc 1 only because SEC serves 2012q2-q4 header only (see `## Order`, item 8).
- `ingest 144` catch-up (2026-12-05, rc 0): 499 loaded, 1 failed on SEC 504; that one loaded on
  2026-12-06. form144_filings: 102,232 done, 0 failed.
- `ingest nt8k-index` (2026-12-05 20:38-20:42, rc 0): 64 quarters, 1,169,255 lines.
- Follow-up to item 7 (13D/G) and item 8 (Form 144), #66 (merged 2026-12-01 as 3945995,
  deployed):
  - index coverage now comes from the bytes' newest line, not the fetch clock;
  - 13D/G counts need the whole 3-year stake window;
  - legacy quarters are re-read.

Request (user, 2026-11-25): add the findings of the data-source research as soon as possible.
Source: [reviews/R2-data-sources.md](reviews/R2-data-sources.md) (deep-research report,
2026-11-25). **Claude and Codex: read the full report before building or reviewing any M12 item.**
It holds the sources, URLs, known-at dates, licence terms and the unverified items behind each
line below. Value and effort are judgments from that report; no signal below has been backtested
yet.

Why first. The screen's likely weak spots are value traps and returns that are really factor
exposure. Phase A targets exactly those, mostly from free SEC data the repo already knows how to
fetch, so it makes the existing screen more trustworthy before it makes it broader.

Ground rules (same discipline as M1-M11):
- Every new source records its own **known-at date** at ingest time, and a screen reads a value only
  when that date is `<= as_of`. The known-at date is never the period the value describes:
  - Form 4, 8-K, 13F, 13D/13G, Form 144, NT 10-K: SEC filing/acceptance date (13F is *not* the
    quarter end; using it leaks up to ~6 weeks).
  - FINRA short interest: FINRA publication date (~7 business days after settlement), not the
    settlement date.
  - FRED revised series: ALFRED vintage (`realtime_start` / `vintage_dates`).
  - Factor files (French, AQR, q-factors) and GDELT: dated snapshot taken at download, because the
    full histories are recomputed or re-queried.
- Informational first: a new signal shows in the vault and screen output before it may change status,
  rank or shortlist. Changing the screen needs a backtest variant (M5 harness) that is positive in
  both halves.
- $0/month (G4) holds. Each source's licence, rate limit and key requirement is written into a
  `Sources/` vault note. SEC calls stay on `SecClient` (8 req/s, User-Agent).
- Verify before building: each item marked **unverified** below is checked against the primary source
  and pinned in a test fixture before code depends on it.

Phase A: high value, low effort (do first, in this order)
1. **Insider sells, option exercises and 10b5-1 sell flags.** Rows with codes `S`, `M`, `F`, `G` and
   `is_10b5_1` are already in `form4_transactions` but unused. Query only: cluster selling outside
   10b5-1 plans, net insider dollar flow over 90 days, "buy while peers sell". Forms 3 and 5 from the
   same SEC data sets. Caveat: no 10b5-1 flag before April 2023.
   Status (2026-11-25): built on `feat/m12-insider-sells`, review `reviews/M12-A1-insider-sells.md`.
   Routine sellers (Cohen, Malloy and Pomorski 2012) are kept apart, which also covers the
   pre-2023 gap. Forms 3 and 5 are not loaded yet: left for A1b.
   Review C1 kept the backtest SQL byte-identical: M12 columns join after ranking, live screen only.
2. **8-K red-flag events.** Item 4.01 auditor change, 4.02 non-reliance, 2.06 impairment, 3.01
   delisting notice, 5.02 officer departure (2.02 results as context). Source: submissions JSON /
   filing index. **Unverified:** the item list and whether submissions carries per-filing `items`
   across full history; pull a sample first.
   Verified 2026-11-25 (Codex, 15 SEC responses, fixture in `tests/test_m12_8k_events.py`): `items`
   is present on recent and paged files; dotted items from 2004-08-23, legacy integers before;
   5.02 also covers appointments, so it is labelled neutrally. Status: built on
   `feat/m12-8k-events` (stacked on A1), review `reviews/M12-A2-8k-events.md`.
3. **FINRA short interest and days-to-cover.** Twice-monthly CSVs; key to publication date. Files are
   for non-commercial use. Do not hard-code the cadence: SR-FINRA-2026-012 proposes weekly reporting
   (SEC approval **unverified**).
   Verified 2026-11-25: files from 2017-12-29 only (214 cycles; earlier names 403); FINRA's
   2026-27 schedule is still twice monthly and publishes 7 business days after settlement; rows
   are revised in place. Cadence comes from FINRA's date list, never hard-coded. Status: built on
   `feat/m12-short-interest` (stacked on A2), review `reviews/M12-A3-short-interest.md`.
4. **Macro-regime overlay.** FRED `T10Y2Y` (10y-2y spread) and `NFCI` (weekly), via the FRED REST API
   directly (fredapi is unmaintained since 2024-05), ALFRED vintages for revised series; Cboe VIX,
   VIX9D, VVIX CSVs (VIX9D/VIX as a free term-structure proxy). Do **not** store `BAMLH0A0HYM2` (HY
   OAS) history: 3 years only on FRED since April 2026 and ICE prohibits reproduction; live display
   only. Other FRED IDs **unverified** until checked.
   Verified 2026-11-26: NFCI vintages from 2011-05-25 (806, revised weekly); T10Y2Y vintages from
   2014-01-27 (3 of 13,172 dates ever revised); FRED caps a request at 2,000 vintages. Cboe CSVs at
   cdn-api.cboe.com: VIX from 1990, VIX9D from 2011, VVIX from 2006; Cboe backdated the modern
   VIX to 1990, so closes are known from the first fetch. Status: built on `feat/m12-macro`
   (stacked on A3), review `reviews/M12-A4-macro.md`.
5. **Factor attribution in the backtest.** Fama-French 3/5-factor plus momentum, AQR QMJ and BAB,
   q-factors (global-q.org). Regress M5 variant returns on factors and report alpha alongside raw
   excess return. Snapshot every download with its date.
   Verified 2026-11-26: French files to 2026-09 (percent), q5 to 2025-12 (percent; `R_MKT` is an
   excess return, mean 0.607% vs French 0.608% over 1967-2025), AQR QMJ and BAB USA to 2026-08
   (decimals). All recompute full histories. Status: built on `feat/m12-factors`, review
   `reviews/M12-A5-factors.md`. Snapshots in `data/factors/YYYY-MM-DD/` (sha256 manifest), no
   database table; `fetch-factors` is manual.

Phase B: medium effort (after Phase A)
6. 13F institutional holdings and quarterly changes (SEC 13F data sets). Verified 2026-11-27: 54
   zips by filing window (2013q2..2023q4, 01jan2024-29feb2024, then three months ending Feb/May/
   Aug/Nov), one TSV layout 2013-2026, all re-posted 2024-03-12 or later. CUSIPs map to tickers
   through SEC fails-to-deliver files (2009-07 on). Status: built on `feat/m12-13f`, review
   `reviews/M12-B6-13f.md`.
   - A quarter counts the reports filed by its deadline (end + 45 days), known from it.
   - Mapped at 2026-06-30: 4,140 of 4,154 trading priced companies.
   - Informational only; manual `ingest 13f`, not scheduled.
7. Schedule 13D/13G stakes and amendments (deadlines changed with the 2023 amendments; structured
   XML from 2024-12-18, so pre/post filings have different lags).
   Verified 2026-11-27 (Claude; 22 quarterly `form.gz` indexes, 893 sampled submissions, SEC
   press release 2023-219, fact sheet 33-11253, XML technical specification v2.3):
   - **Rules.** Initial 13D: 5 business days (was 10 days); 13D amendments: 2 business days.
     13G for qualified institutions and exempt investors: 45 days after the quarter end (was 45
     days after the year end). 13G for passive investors: 5 business days (was 10 days). 13G
     amendments: 45 days after the quarter of a material change. The new 13G deadlines apply from
     2024-09-30. The filing cut-off is 10 p.m. ET.
   - **Form types.** Legacy `SC 13D`, `SC 13D/A`, `SC 13G` and `SC 13G/A`. XML `SCHEDULE 13D`,
     `SCHEDULE 13D/A`, `SCHEDULE 13G` and `SCHEDULE 13G/A`: first seen 2023Q4 (2 filings), the
     main form from 2025Q1.
     - A few `SC 13D/A` rows continue after 2025 (7 in 2025Q1, 19 in 2026Q2). These are combined
       filings, for example `SC TO-T/A`.
     - No SEC bulk data set for 13D/13G was found on the data-research pages, so filings are
       fetched one by one through `form.idx`.
   - **Volume.**
     - 13D plus 13D/A: about 1,250-1,650 a quarter in 2023-2026, and 2,271 in 2001Q1.
     - 13G plus 13G/A: 17,000-20,000 each Q1 (the year-end deadline), 1,300-1,600 in other
       quarters before the rule change, and 5,600-8,600 a quarter in 2025-2026.
     - `form.idx` lists each filing twice, once under the subject company and once under the
       filer. Only the submission header (`SUBJECT COMPANY` / `FILED BY`) says which is which.
   - **XML fields** (namespaced; `issuerCik` in 13G, `issuerCIK` in 13D; some 13D files use
     `issuerCUSIP`). Each file carries the issuer CIK and CUSIPs, the event date and
     `amendmentNo`, with `previousAccessionNumber` on some amendments. Each reporting person has
     aggregate shares and percent of class. 13G also gives the rule: 13d-1(b), (c) or (d).
     - Parsed with an XML parser, 399 of 399 sampled XML filings gave an event date, percent and
       CUSIP. The issuer CIK equals the header subject CIK in 399 of 399.
     - Group members repeat the same shares: 141 of 399 filings have 2 persons, and 111 have 5 or
       more. A filing's stake is the largest person's, never the sum.
   - **Legacy text parsing** (cover page, 2023 sample): event date 61-94%, percent 89-95%,
     CUSIP 79-90%. It is worse for older filings: in 2001 13D, the event date parsed for 14 of 33.
   - **Lags** (business days from event to filing; median):
     - Initial 13D: 6 in legacy 2023 and 5 in XML.
     - 13D/A: 2 in both.
     - 13G/A: 29-30 (quarter-end events).
     - Late filings are common. 23 of 99 initial XML 13Ds and 12 of 122 legacy ones came more than
       20 business days after the event. So the known-at date is the filing date, never the event
       date.
     - 91 of 399 XML-era filings were accepted after 17:30 ET but still dated that day.
   - **Exits.** An amendment below 5% ends a stake: 14 of 100 XML 13D/A, 49 of 100 XML 13G/A.
   - **Coverage.** In the last four quarters, 1,336 of 4,203 priced CIKs appear on a 13D row and
     3,402 on a 13G row. This is an upper bound, because a row's CIK may be the filer.
   - **Fetch cost** at 8 req/s:
     - XML era (2024-12-18 on): about 60,000 filings, about 2 hours once, then about 100 a day.
     - Legacy 13D and 13D/A for 2001-2024: about 150,000 filings, about 5 hours.
     - Legacy 13G: about 550,000 filings for 2001-2024, about 19 hours. Not planned. Most 13G(b) stakes repeat
       13F.
   - **Scope (user, 2026-11-27):** the XML era plus legacy 13D and 13D/A text. Legacy 13G is not
     loaded.
   - Status: built on `feat/m12-13dg` (stacked on B6), review `reviews/M12-B7-13dg.md`.
     Informational only; manual `ingest 13dg`, not scheduled.
8. Form 144 notices of proposed insider sales, paired with the Phase A sell signal.
   Verified 2026-11-28. Sources: EDGAR `form.idx` for 2022Q1-2026Q4 (partial) and sample
   quarters back to 2005; 340 sampled filings; SEC Form 144 PDF; Form 4 rows in a scratch copy of
   the DB (filed up to 2026-11-20).
   - **Form types.** `144` and `144/A`. The SEC form says it "must be filed in electronic
     format" on EDGAR. Electronic filing became the norm in 2023Q2: 621 accessions in 2023Q1,
     then 7,329 in 2023Q2.
     - Before that EDGAR holds about 40-100 a quarter. Sampled 2005-2020 filings were HTML; the
       2022Q4 and 2023Q1 samples were XML.
   - **No bulk data set.** The SEC data pages list none for Form 144. The Insider Transactions
     Data Sets cover Section 16 filings (Forms 3, 4 and 5) only. Filings are fetched one by one
     through `form.idx`.
   - **Volume.**
     - 2023Q2-2026Q4: 130,824 accessions, of which 101,293 list a priced CIK.
     - About 8,000-11,000 a quarter; 144/A is about 1%.
     - Each filing is listed twice in `form.idx`, under the issuer and the seller.
   - **XML fields** (`primary_doc.xml`; 280 sampled XML-era filings).
     - Issuer CIK, the seller's name and their relationship to the issuer (officer, director,
       10% holder, affiliate, former officer).
     - Securities to be sold: class, broker, units, aggregate market value, units outstanding,
       approximate sale date and exchange.
     - How the securities were acquired, for example RSU vesting, option exercise or gift.
     - Sales in the past 3 months.
     - 10b5-1 plan adoption date(s), when the sale relies on a plan.
     - Parse rate: units, value and sale date parsed in 280 of 280.
     - The issuer CIK equals the header subject CIK in 280 of 280. One file drops the leading
       zeros, so compare as integers.
     - A filing has 1 securities block in 277 of 280.
     - 116 of 280 give a plan adoption date.
   - **Size.** Proposed value per filing: median $360,000, 10th percentile $27,600, 90th
     percentile $5.3M. Units are a median 0.008% of shares outstanding, and the 99th percentile
     is 1.2%.
   - **Timing.**
     - The approximate sale date equals the filing date in 268 of 280.
     - The notice date equals the filing date in 271 of 280.
     - 50 of 280 were accepted after 17:30 ET but still dated that day. So the known-at date is
       the filing date.
   - **Overlap with Form 4** (217 sampled notices with a priced issuer; owner CIK, issuer and an
     open-market sale `S` dated from 3 days before to 30 days after the proposed sale date).
     - 176 (81%) have a matching Form 4 sale.
     - That Form 4 was filed a median 1 calendar day after the notice, and within 2 days for 141 of
       176. Form 4 shares equal the notice's units at the median.
     - 24 (11%) come from Form 4 filers with no matching sale: the sale did not happen, or was
       reported outside the window.
     - 17 (8%) come from sellers who never file Form 4, for example former officers and
       affiliates.
     - 10b5-1 agreement: the notice has a plan date and the Form 4 sale is flagged 10b5-1 in 93 of
       176. Neither has one in 77. Only the Form 4 is flagged in 6.
     - So Form 144 mostly repeats the A1 sell signal one or two days early.
     - What only Form 144 adds:
       - the plan adoption date (plan age at sale: median 171 days; 10% at 91 days or less);
       - sellers outside Section 16;
       - notices with no sale;
       - how the shares were acquired.
   - **Fetch cost** at 8 req/s: about 101,000 priced filings, about 3.5 hours once, then about
     110 a business day.
   - **Electronic from 2023-05-01.** Weekly notices were about 250 in late April 2023, then 645
     in the week of 2023-05-01, and about 400-1,050 after. So a 90-day sum is known from 2023-07-30.
   - **Scope (user, 2026-11-28):** the XML era only (from 2023q2). Older notices are not loaded.
   - Status: built on `docs/m12-form144-research` (PR #47), review `reviews/M12-B8-form144.md`.
     Migration 15; manual `ingest 144`, not scheduled. Informational only: 90-day sums per company,
     and signal `form144_pending` for a notice filed in the last 10 days, outside a plan, with no
     Form 4 sale yet. The form.idx index, fetch and coverage code is shared with 13D/13G
     (`src/ingestion/form_index.py`).
   - **Filer typos in the value (review C4).** In the full load (101,293 notices), stated value
     over units x the last close has median 1.000 (p1 0.816, p99 1.135), but 89 notices are above
     10x and hold 17.5% of all notice dollars (TENB: $4.1B for 12,000 shares). A value counts only
     within 10x either way of units x a close in the 30 days to the filing; the rest are left out
     of the sums and named.
9. NT 10-K / NT 10-Q late-filing flags.
   Verified 2026-11-28. Sources:
   - `submissions.zip` of 2026-11-28 (sha256 `ea44648f…`, the snapshot the weekly loaded), read in
     scratch for the 75,316 profiled companies;
   - EDGAR `form.idx` for 2022Q1-2026Q4 and sample quarters back to 2005;
   - 40 sampled 2025-2026 filings;
   - the SEC Form 12b-25 PDF;
   - prices in a scratch copy of the DB.
   - **The rule (Form 12b-25; SEC C&DI 135.02-135.04).** A company files NT 10-K or NT 10-Q for any
     periodic report filed after its due date, even when it expects to miss the extension too. A
     notice filed no later than one business day after the due date, with the Part II
     representations, makes the report count as timely if the report follows within 15 calendar
     days of the due date (10-K) or 5 (10-Q). A deadline on a weekend or federal holiday moves to
     the next business day. So the extension is conditional and runs from the report's due date,
     not from the notice. The lags below are observed days from the notice: they say nothing about
     whether an extension was met. Part III gives the reason as free text. Part IV(3) asks whether
     results will change significantly from the prior year (Yes or No).
   - **No new fetch.** `submissions.zip`, which the weekly already downloads for 8-Ks, lists every
     NT form with its filing and report dates: 48,147 NT 10-K and 80,280 NT 10-Q, from 1994. All but
     3 and 6 rows have a report date. Later 10-K and 10-Q filings in the same file show whether and
     when the late report came.
   - **Form types.** `NT 10-K`, `NT 10-Q`, and their `/A`. Also `NT 20-F` and `NT 11-K`, which are
     out of scope for a 10-K screener.
   - **Volume** (profiled companies, a year):
     - NT 10-K: 2,527 in 2005; 712 in 2020, 991 in 2022, 967 in 2023, 968 in 2024, 732 in 2025.
     - NT 10-Q: 4,331 in 2005; 1,068 in 2020, 1,629 in 2022, 1,939 in 2023, 1,674 in 2024,
       1,151 in 2025 (2021 not counted).
     - For priced companies, 189 NT 10-K and 274 NT 10-Q in 2025.
     - 267 of the 4,115 priced CIKs in the extracted filing history filed one in the 365 days to
       2026-11-20 (the scratch snapshot has 4,203 CIKs with a price status).
   - **The late report** (filings 2015 to Oct 2025, priced companies). Each notice is matched to
     the first 10-K or 10-KT (10-Q or 10-QT) for the same report date, filed from 3 days before the
     notice on. Days are counted from the notice (an observed lag, not the extension). Re-counted
     by Codex on 2026-11-28.
     - NT 10-K (1,356): 3 reports were filed 1-3 days before the notice. Then 887 came 0-15 days
       after it, 277 in 16-60 days, 113 in 61-365 days and 5 after more than a year. 71 (5%) have
       no matching report in this snapshot under the report-date join. Median 14 days.
     - NT 10-Q (2,118): 13 reports were filed before the notice. Then 979 came 0-5 days after it,
       632 in 6-15 days, 399 in 16-365 days and 3 after more than a year. 92 (4%) have no matching
       report. Median 6 days.
     - The report date in `submissions.zip` can be wrong. 44 of the 1,356 NT 10-Ks and 45 of the
       2,118 NT 10-Qs give a report date on or after their own filing date. Two Spire Global bodies
       confirm it (Codex): NT 10-K `0000950170-25-048060` says 2025-04-01 but covers 2024-12-31, and
       will correct an already filed 10-K with a 10-K/A; NT 10-Q `0000950170-25-108068` says
       2025-08-13 but covers 2025-06-30. So the join can miss a report and can also match a wrong
       one, and a notice can concern a corrective filing rather than a missing one. The 71 and 92
       are unmatched under this method only: they are no bound on reports never filed, and a match
       does not show that the report the notice covers was filed in full.
     - Repeat filers: 519 of 869 priced NT 10-Ks of 2020 to Oct 2025 had another NT in the prior
       2 years.
   - **Filing format.** HTML only: 40 of 40 sampled filings, with no XML. The Part IV(3) checkbox
     can be read, but filers mark it in many ways (☒ ☑ ⌧ x [X] against ☐ ¨ o [ ]), with the mark
     before the label in some filings and after it in others. Part III names a restatement in 6 of
     40, the auditor in 4 and a material weakness in 2.
   - **Returns after the filing** (priced companies 2011 to Jul 2026; split-adjusted price only).
     Entry is the first close after the filing date. The excess is over the median priced stock
     from the same start date, each stock over its own next 21 or 63 observed closes, so exit
     dates can differ when closes are missing. Not a backtest, and it has the price layer's
     survivorship gap.
     - NT 10-K (1,628 events): median excess -2.1% at 21 trading days and -6.3% at 63; 60% are
       negative. The mean at 63 days is -0.9% (with |excess| < 500%): a few large winners.
     - NT 10-Q (2,377 events): -2.7% and -7.7%, 61% negative; the mean is -4.4%.
     - Both halves agree: NT 10-K -6.0% (2011-2018) and -6.5% (2019-2026); NT 10-Q -7.2% and
       -7.8%.
     - Sensitivity (Codex, 2026-11-28): with exact price rows at common market-session endpoints
       (1,626 annual and 2,374 quarterly events), the 63-session median excess is -6.42% (NT 10-K)
       and -7.80% (NT 10-Q) entering at the first session after filing, and -6.28% and -7.53% at the
       second. Against an equal-weight mean from the same start, it is -9.94% and -13.20%. The sign
       holds; the size depends on the benchmark.
   - **Known-at.** The NT filing date. The late report counts as filed from its own filing date.
     Both come from the weekly `submissions.zip`, so a weekday screen sees NT filings up to the
     last Saturday, as for 8-Ks.
   - **Build idea** (not started; scope waits on the user): add NT 10-K and NT 10-Q to the
     `submissions.zip` loader that reads 8-Ks. Show signal `late_filing` for an NT notice filed in
     the last 90 days (known from its filing date), plus a 2-year count of NT notices.
     Informational first. A "report still missing" or days-late flag would rest on the report-date
     join above, which the metadata errors make unreliable, so it is left out at first. Part IV(3)
     and Part III text need per-filing fetches (about 460 a year for priced companies); leave
     them for later.
   - Status: research recorded in PR #50, review `reviews/M12-9-nt-research.md`. Built and merged in
     PR #51 (2026-11-29 19:45 MST); in the scheduled checkout (588b9f4).
   - Built (user, 2026-11-28: "Yes, build it") on `feat/m12-nt-late`, review
     `reviews/M12-B9-nt-late.md`. Migration 16 (`filings_nt`, `filings_nt_snapshots`). `ingest
     companies` loads the notices from the same `submissions.zip` archive as the 8-Ks (a second
     walk of it), under their own ledger stage. Signal `late_filing` for a notice filed in the last
     90 days, and a 2-year count that runs only to the day the loaded snapshots are complete through
     (review C1). Informational only.
     Scratch check (2026-11-28 snapshot): 129,892 notices loaded in 50-53 s, replay 0; complete
     through 2026-11-26. At as_of 2026-11-13: 57 of 4,203 screened companies flagged, none on the
     shortlist; status, rank and the other signals identical with and without the notices. At
     2026-11-27: 108 flagged, counts through 2026-11-26.
10. **Financial Statement and Notes data sets: going-concern text at scale.** Research only
   (2026-11-28); nothing is built. Scripts, per-file stats and labels:
   `edgar-obsidian-quant-checks/m12-fsn/` (outside the repo).
   - **Source.** SEC DERA, [Financial Statement and Notes data sets](https://www.sec.gov/data-research/sec-markets-data/financial-statement-notes-data-sets),
     readme `aqfsn_1.pdf`. One zip per quarter from 2009q1 to 2025q3, then one per month from
     2025-10. Each holds eight tab-separated tables; `sub` (one row per XBRL submission, with
     `filed` and `accepted`) and `txt` (one row per non-numeric fact) are the ones needed. Free,
     no key, sec.gov, so `SecClient` applies. The 2009q1 zip is empty by design.
   - **Contents, verified** (the R2 report had them as inferred). `txt.value` is the fact's text
     with markup removed and whitespace collapsed, including whole text blocks. The readme says
     values are truncated "to a maximum number of bytes" (field size 2048), but the files hold
     full blocks: values up to 590,563 characters, and across 201,490 kept rows the stored length
     is within 1.5% of the original `txtlen` for 99% of rows, with no pile-up at 2048 or 8192.
   - **Size.** 79 zips with data, up to 0.66 GB each (27.8 GB in all). A streaming pass over `sub`
     and `txt` that keeps only 10-K and 10-Q rows mentioning "going concern" or "substantial
     doubt" took 32 minutes for all of them (download included, at most 50 s a zip) and leaves
     634 MB. Old zips are rebuilt: 2012q1 was last modified 2024-09-24, so a file's date is not when its
     data first became public.
   - **Lag.** By Last-Modified (the first publication may be earlier), the 2026-01 to 2026-10 zips
     appeared 3 to 13 days after their month ended; 2025-10, 2025-11 and 2025-12 appeared on
     2025-12-01, 2026-01-15 and 2026-01-14. So a 10-K filed on the 1st is usually in the bulk
     file 4 to 6 weeks later, and once (October 2025) 2 months later. The known-at date for a
     bulk-file reading is therefore the zip's publication, not `sub.filed`; using `filed` would
     leak that much. A later download's Last-Modified does not prove when SEC first published, so
     it is an upper bound on the publication date (conservative). The filing's own XBRL instance is
     public at once (M10 reads it with two requests per 10-K).
   - **Coverage.** Nearly every priced 10-K or 10-KT has `txt` rows (1,420 of 1,422 in 2012; 2,933
     of 2,933 in 2026), but going-concern text starts in 2012: 2 hits in 2011 and none before, because smaller
     companies began detailed XBRL tagging in mid-2011. Usable history: 2012 on.
   - **Tag or text.** Only 636 of 2,878 priced going-concern 10-Ks (22%) use the standard
     `us-gaap:SubstantialDoubtAboutGoingConcernTextBlock`; the rest put the sentence in the
     organization, basis-of-presentation or liquidity note, under dozens of custom tags. A tag
     check misses most of them, so the reading has to scan the sentence.
   - **Classifier** (scratch rules, `classify.py`). A 10-K is `gc` when a sentence with "substantial
     doubt" and "going concern" says the doubt exists ("raise(s) substantial doubt", "there is
     substantial doubt", "doubt ... exists/remains", "not alleviated"), with no hedge just before
     the verb (not, whether, if, could, may) and no framing anywhere before it (whether, if,
     required to, or a quote of the standard: "the entity's", "principal conditions").
     `alleviated` when a sentence says the doubt was alleviated or no longer exists, outside such
     framing. Hand checks, one sentence per filing:
     - Before the last rule: 29 of 30 `gc` right (the miss: a tenant's going concern, National
       Health Investors) and 8 of 10 `alleviated` (both misses quoted ASU 2014-15, which the last
       rule now treats as framing; it moved 37 priced 10-Ks out of `gc`).
     - After it, fresh samples: 30 of 30 `gc` and 10 of 10 `alleviated` right.
     - Misses seen: SPAC sentences ("should a business combination not occur ... raises
       substantial doubt") fall to `mention`. Blank-check companies (SIC 6770) are left out below.
     - Review #53 C3 (Codex): another entity's doubt could decide the issuer's label. InterGroup
       `0001493152-25-016154` read `alleviated` from sentences about its subsidiary Portsmouth, and
       a bare "did alleviate" read as `gc`. The #54 build fixes both: a sentence whose
       "ability ... to continue" belongs to someone other than the issuer (by self-reference,
       current or former name, initials) is a `mention`; "did not" needs a real negation. Its
       labels also mark a 10-K with no consolidated text block `unreadable` (243 10-Ks).
     - Refreshed on the #54 labels: 18,419 `gc`, 248 `alleviated`, 5,689 `mention`, 70,581 `none`,
       243 `unreadable` across all 95,180 10-Ks. Against the research labels, 31 moved `gc` to
       `mention` (another entity's doubt: GenOn in NRG's 10-K, ResCap in Ally's, Five Star in
       Senior Housing's, InterGroup's hotel, and others) and 3 `gc` to `alleviated`. The figures
       below use the #54 labels where marked; the rest keep the research labels.
   - **Volume.** 10-K and 10-KT filings of all filers in 2025: 1,163 `gc` of 5,560 (1,162 on the
     #54 labels). Priced,
     non-SPAC 10-Ks: 58 `gc` in 2012, 193 in 2020, 410 in 2025 (13.7%) and 412 in 2026 to
     Oct (14.0%).
   - **Screen at 2026-11-13** (scratch copy): 436 of the 4,203 screened companies have a `gc`
     latest 10-K (within 450 days; 435 on the #54 labels, read only from zips public by then); all
     already fail the screen, as do the 28 `alleviated`. Filters they fail: EV/EBIT 420, insider
     405, FCF 347, debt 76. 20 fail only one filter: 14 only the insider filter and 6 only EV/EBIT.
     All 14 insider-only rows also carry issues (review #53 C1): AERT, FIEE and QVCG pass the other
     filters but have stale shares, stale debt, a share jump or an FCF period mismatch; the other 11
     have missing inputs. Forcing their insider filter to pass sends all 14 to quarantine, none to
     the shortlist. 1,084 screened companies have no 10-K in the bulk files within 450 days (20-F
     and 40-F filers, late or missing filers). So, as M10 found for the vault, the flag would
     almost never change today's shortlist.
   - **Returns after the filing** (priced, non-SPAC 10-Ks, 2012 to Oct 2026; split-adjusted
     price only; same method as item 9: entry at the first close after the filing date, excess
     over the median priced stock from that date, each stock over its own next 21, 63 or 252
     observed closes). Not a backtest; the price layer's survivorship gap applies.
     - First going-concern 10-K (prior 10-K 180-550 days earlier and not `gc`): median excess
       -5.3% at 21 days, -12.1% at 63 (730 events with 63 closes; 62% negative) and -26.6% at 252
       (651 with 252 closes). On the #54 labels: -5.4% (733), -12.1% (726) and -27.1% (648).
     - Repeat (`gc` again; 1,617): -4.7%, -12.2% and -36.8%.
     - Doubt dropped (prior `gc`, now not; 681): -3.5%, -4.6% and -24.6%; in 2012-2018 alone it
       is +0.7% and +0.3%, so this one is not stable.
     - Control (no going-concern text in this or the prior 10-K; 24,347): +0.4%, +1.2%, +4.7%.
     - Halves: first `gc` -11.9% / -31.3% (filed 2012-2018, 175 events) and -12.4% / -25.6%
       (2019-2026, 555) at 63 / 252 days. Repeat -9.3% / -28.2% and -13.1% / -39.7%.
     - Means are far smaller than medians (first `gc` at 252 days: -1.6% with |excess| < 500%): a
       few large winners, as for NT filings.
     - Fixed-delay sensitivity (first close after filed + 35 or + 45 days, every event; not a test
       of when the data was available; review #53 C2): first `gc` -9.8% / -25.0% and -10.4% /
       -25.7% at 63 / 252 days; repeat -12.3% / -37.8% and -12.3% / -37.5%.
     - Availability, monthly zips only (2025-10 to 2026-10; labels of the #54 build at 2da0c16,
       whose classifier is still under review; `edgar-obsidian-quant-checks/m12-fsn/ev3.py`, `ev3.out`).
       Events are paired by accession: both entries within 7 days of their dates and both returns
       present (review #53 C4).
       - First `gc`, entered after the filing vs after the Last-Modified of the zip that first held
         it: -6.8% vs -1.8% at 21 closes (85 events); -17.6% vs -12.9% at 63 (79).
       - Repeat: -3.5% vs -4.0% (301); -14.8% vs -13.7% (284). Control: +2.5% vs +1.9% at 63 (2,245).
       - The two entries have different endpoints, so their difference does not split the drift.
         Measured directly, the interval from the first close after filing to the first close
         after the zip (median 15 days) has a median excess of -3.1% for first `gc` (87 events,
         70% negative), -2.9% for repeat and +0.8% for the control.
       - So a bulk reader enters after a fall of about 3% and still sees -12.9% over the next 63
         closes. There are no 252-close returns in this era yet. The older zips' Last-Modified is
         a 2020-2024 rebuild date, so they cannot test this.
   - **Build idea** (not started; scope waits on the user). Signal `going_concern` on a company whose
     latest 10-K (by `as_of`) says substantial doubt exists, informational first. Two ways to read it:
     - Bulk: one monthly zip, stream `sub` + `txt`, keep only matching rows; history from 2012 in
       one pass. Known-at = SEC's Last-Modified for the bytes loaded (an upper bound on first
       publication), never `filed`; a ledger row per zip with its sha256. Lag: a median 15 days from filing
       to the zip in the monthly era (above).
     - Per filing: extend M10's instance reader to all text blocks of each new 10-K of a priced
       company (about 3,000 a year, two requests each). Known-at = `filed`. Same classifier.
     In the monthly era a bulk reader enters about 15 days after the filing, after a median fall
     of about 3% for a first `gc` (above), and the median excess over the next 63 closes is still
     -12.9%. So bulk alone is enough to start; the per-filing read would add the interval before
     the zip. Default text ("event of default", `DebtDefault*`) was not measured here; it is left
     out.
   - Status: research recorded in PR #53, review `reviews/M12-10-fsn-research.md`; built from the
     monthly zips in PR #54 (user: "build it with monthly") on `feat/m12-going-concern`, review
     `reviews/M12-10-going-concern.md`. Merged 2026-11-29 20:09 MST (main c8cbab0); in the scheduled
     checkout (588b9f4). Its source load, `ingest fsn`, is manual.
11. Faster facts refresh: SEC republishes the bulk zips nightly; the weekly refresh can be days stale.
   Done 2026-12-04 (plan `reports/m12-11-facts-refresh-plan-2026-12-03.md`, #87; build #88).
   Each weekday the EDGAR daily form index of every open business day (EDGAR holidays skipped)
   lists the periodic filings (the loader's forms, under the listed CIK). Each company with a
   filing not yet loaded gets one companyfacts API request, and only those accessions are loaded,
   never replacing one; a payload must name the requested CIK. One 10-minute deadline covers
   discovery and fetch, each request included; 3 consecutive SEC refusals stop the step; what is
   left stays pending and is a health warning, and the step never stops the publish. The weekly bulk
   replaces or confirms a daily-loaded accession only when its Last-Modified is strictly later than
   its last trusted instant (migration 27). Measured: median 41 companies a day (p90 490, max 646,
   Oct-Nov 2026); on 2026-11-24's 35 accessions the API path and the bulk loaded the same 13,617 rows, with no difference in any stored
   column except `frame`.

12. **Largest insider stake (informational; user, 2026-12-06).** Taken from a review of a Motley
   Fool "Double Down" promo, which buys founder-led growth winners. The full variant (founder stake,
   12-1 momentum, revenue growth, small cap) was not built. It is mostly momentum, it works against
   the value thesis, and with a 57% survivorship gap the backtest flatters winner strategies most.
   The one piece that fits the thesis is kept: `top_insider_stake`, the officer or director holding
   the most shares, from their newest Form 4 filing day. Built on `feat/insider-stake`.
   - Live 2026-12-05: 3,472 of 4,164 rows have a holder and 2,124 a stake (324 at 10% or more);
     567 are one share class and 756 have an untrusted share count; 3 are above 100%.
   - Status: merged 2026-12-06 (PR #103), self-review `reviews/M12-12-insider-stake.md`.
   - Spot checks: AMZN Bezos 8.2%, NVDA Huang 3.4%, ORCL Ellison 38.3%, GIII Goldfarb 12.1%.
   - Gaps: Form 3 is not loaded (A1b), so a holder who has not traded since the IPO is unknown.
     Skipped (user, 2026-12-06). Of the 686 live rows with no holder, 527 are foreign filers,
     which never file Forms 3 or 4. That leaves at most 159 rows, all failing the screen.
   - Next: `low_insider_stake` as a sixth M13 step-5 signal, pre-registered in
     `reports/m13-stake-plan-2026-12-06.md`. Before the load below, it was first known 2013-10-31.
     Loaded 2026-12-06 15:20 MST (`ingest form4 --since 2008q4`, under the run lock, after backup
     `edgar-2026-12-06.duckdb`): 12 quarters, 1,286,043 rows; Form 4 now 2008q4-2026q4 (73).
     Both `low_insider_stake` and `cluster_sell` are now known on 178 of 178 rebalance months.
     Built (`feat/m13-low-stake`): `m13.SIGNALS` gains `low_insider_stake` (`LOW_STAKE` 0.10),
     its label in `m13.labels` and its coverage in `m13.source_coverage` (`stake_known_sql`).
     Live, read-only: known on 178 of 178 months; shortlist 2026-10-31 GIII negative, DINO
     positive. No return computed. Next: steps 4 and 5 re-run in full (plan, Order of work 4).

Phase C: optional, low value for this screener
- FINRA Reg SHO daily short-sale volume (from 2018-08; volume, not open positions).
- CFTC COT positioning (market-level, never revised).
- SEC fails-to-deliver (noisy; not evidence of abusive shorting).
- Wikipedia pageviews (CC0, from mid-2015), GDELT news tone (from 2017, snapshot required).
- USAspending awards (government contractors only).

Avoid: Reddit, StockTwits, pytrends (terms restrict use, access ending or archived, not reproducible).

Decision (user, 2026-11-25): no paid price data. G4 ($0/month) stands. The price layer stays the
biggest limit (57% of filers have no price history; yfinance data is personal-use only), so
backtests keep reporting the survivorship gap. (2026-12-24: paid history is considered only if both
filing-language tests pass; `## Order`, item 21.) The picks and the benchmark both lack the unpriced
names, so the bias can go either way and the gap bounds no result (corrected 2026-12-20; M13 item 9,
`reports/m13-survivorship-2026-12-19.md`).

Checks:
- Each Phase A item: a PIT test where a value whose known-at date is after `as_of` is never read.
- Replay of an ingest inserts 0 rows; a second `sync-vault` writes 0 files.
- Screen status, rank and shortlist are identical with and without M12 data until a backtest variant
  is approved.
- Factor regression on the M5 default variant reported in `reports/` with the factor file dates.
- Every unverified item above is either confirmed with a fixture or dropped.

### Shortlist correctness fixes (2026-11-28 review; approved by the user 2026-11-29)

Source: `edgar-obsidian-quant-checks/claude-vs-codex-shortlist-2026-11-28.md`, from two sealed
adversarial reviews (Claude and Codex) of the shortlist and quarantine logic. Each fix is its own
PR, with failing tests first, a Codex review, and a real-data screen of the 11-13/11-20 scratch
copy or the 11-28 weekly backup (read-only).

| Fix | What | PR | State (2026-11-30, Mountain time) |
|---|---|---|---|
| 1 | FCF deducts capitalized software; generic asset purchases are never capex; an old capex leg is never used (NTWK left the 11-20 shortlist) | #56 | merged 11-29; in the scheduled checkout |
| 2 | `implausible_shares`, `one_class_shares`, `nonpositive_ev` (binary32 quotes read as printed) | #57 | merged 11-30; in the scheduled checkout |
| 3 | Per-gate trust: a failure on its own suspect input quarantines (`suspect_failed_filters`) | #58 | merged 11-30; in the scheduled checkout |
| 4 | Debt ladder tags, no double count of paper, `debt_scope_unproved` (UPBD, SMID, AR, NXPI) | #59 | merged 11-30; in the scheduled checkout |
| 5 | Form 4 coverage makes insider unknown, not failed; `price_feed_stale` and per-issuer session staleness | #61 | merged 11-30 (f22e890); in the scheduled checkout |
| 6a | No-SIC investment companies (BDCs) are financials | #62 | merged 11-30 (e7950b0); in the scheduled checkout |
| 6b | Security identity from the cover page: `priced_security_not_common` (CHSCP, HTZWW) | #63 | merged 11-30 (9bc01b7); in the scheduled checkout |

All six fixes are merged and deployed. The scheduled checkout went to f22e890 at 2026-11-30 21:55,
on the user's go: "Deploy everything youre waiting for my go on". The 11-30 21:00 run (fixes 1-4)
was ok, with shortlist DINO and GIII and 121 quarantined. The first scheduled run with fixes 5 and
6 is 2026-12-01 21:00.
- `ingest securities` (fix 6b's cover pages) is manual. It ran on live on 2026-11-30 at 22:23, on
  the user's yes: ok 3,167, incomplete 75, not_found 12, error 9. Of the covers, 57 are preferred
  and 2 are a conflict (APTV, MSFT).
- CI: the pytest job's limit went from 15 to 30 minutes (#67), because the suite had reached 14
  minutes. Deferred to M11: LPG's capex and UPBD/AN/CRMD debt that exist only in company-specific tags.

### M11 Quarantine checks (size: M; done 2026-12-04)

Progress (2026-12-04): Phases 1 and 2 are merged and deployed.
- Phase 1 (#71, 2026-12-01): a reason per quarantine issue, from stored facts. No status change.
- Phase 2 (plan #76), each part measured read-only on the 2026-12-02 backup as of 2026-11-27:
  - P2-1 (#78): the `quarantine_checks` ledger and 2b cover shares per class.
  - P2-2 (#81): 2c debt confirmed zero from the filing's own balance sheet (migration 25). 43
    targets: THM and RTSN proved; CAVA stays quarantined ("Accrued expenses and other" is an
    aggregate); no other row changed; the shortlist unchanged.
  - P2-3 (#82): 2d company-specific capex, scoped to reviewed filing/period pairs (migration 26,
    `EXTENSION_FACT_SEED`): LPG's four. LPG moved from quarantine to the shortlist (FCF TTM
    263,492,418); the 2026-12-03 daily published DINO, GIII and LPG.
  - P2-4 (#84): 2a us-gaap total tags. None of the 19 candidate tags (22 names) is a complete
    debt total; nothing added (`reports/m11-p2-4-total-tags-2026-12-03.md`).
- Open: pricing secondary class tickers (question 2 below). UPBD, CRMD and AN stay unresolved.

Earlier progress (2026-12-01): not started. Codex's offline prep regrouped two quarantine samples from
different code states: 113 on the 11-27 backup screen, run with all of fixes 1-6, and 121 on the
11-30 live vault, from the 21:00 run with fixes 1-4, before the 21:55 deploy of fixes 5 and 6 and
the 22:23 cover-page import. 111 names are in both. TSN, MIR and RSI, and CAVA,
OFLX and HUBS, still fit the Phase 1 groups below, as do GRAB and LPG
(`edgar-obsidian-quant-checks/m13-offline-review-2026-12-01/roadmap-prep.md`).

Request (user, 2026-11-08): make the program check the issues that quarantine a company, so that
fewer of them are left for manual reading. This is a plan only. No code is written before the M9
two-week check passes (no earlier than 2026-11-22 20:26:59 MST) and M10 is done.

Why. The 2026-11-07 screen (`data/screens/screen-2026-11-07.parquet`) has 3 shortlisted names
and 51 quarantined ones. A quarantined name fails no filter, and all 51 pass the insider-buying
filter. These are the candidates nearest to the shortlist. Today the only way to clear one is to
read its filings by hand. 12 names were quarantined on all four saved screens (11-02, 11-03,
11-05, 11-07).

What is in the quarantine on 11-07. Counts are from the parquet file; a name can be in several
groups. The causes are hypotheses, to be confirmed against SEC at build time:

| Group | Names | Likely cause |
|---|---|---|
| Foreign filer | 21 flagged `foreign_filer`. FMX and GRAB are not flagged and may also be 20-F filers (to confirm) | IFRS statements and annual covers; the concept map is us-gaap only. FMX and GRAB have no shares or cash facts at all, and `foreign_filer` reads the form only from those facts |
| No DEI cover shares (`multi_class_risk`) | 11: CXM, MIR, HRL, TSN, FMX, RSI, LUCK, GRAB, INR, FLOC, GLIBA | Possibly cover counts tagged per share class, which companyfacts drops (comment in `queries.py`). A missing DEI count alone does not confirm this; 8 have `missing_shares` and 3 fall back to a stale balance-sheet count (`stale_shares`) |
| No EBIT and no FCF, US filer | 10: MFP, NVRI, SBMT, BLSM, CNXU, LTGO, MOBI, LIEN, NSLR, FBDT | TTM needs an annual value (`ttm_flow_sql`), and the stored facts may have no annual base (why is unknown: incomplete snapshot, recent listing, or tags outside the map) |
| `missing_debt`, US filer | 14: BLSM, CAVA, CNXU, EPSN, FBDT, HUBS, LIEN, LTGO, MOBI, NSLR, OFLX, RSI, SEZL, SMID | No debt at all (CAVA, OFLX?), or debt under tags outside the map (convertible notes: HUBS?) |
| `stale_debt` | 5: AN, IMMR, UPBD, CXM, INR | A debt line reported in the last 400 days is missing at the newest date |
| `share_jump` | 3: SEZL, RSI, LIEN | Listing, reorganisation or a missed split |
| `penny_price` | 3: FBDT, EVGN, SYNX | Correct as it is |
| `fcf_period_mismatch` from capex in company-specific tags (added 2026-11-29, shortlist fix 1) | LPG: vessel spend in custom tags since 2025-06, so the us-gaap capex ladder ends at 2023 | companyfacts has no custom tags. The FSN `num` table (zips already fetched for M12 item 10) does; mapping a custom tag to capex is a per-filer decision, checked against the cash-flow statement |

Ground rules:
- Missing stays missing. A value is filled only from a filing that states it. That filing is
  filed on or before `as_of`, and its accession and method go in `sources`. Absence of tags is
  never read as zero.
- Point-in-time. A historical screen or backtest sees a resolved value only from its filing date.
  Journal snapshots are never rewritten.
- Phase 1 changes no status, rank or shortlist. Phase 2 can change status in either direction:
  a resolved input may fail a filter.
- Every Phase 2 rule is test-first, and is measured on live data before and after. The measure
  is the status changes, each with the input and the filing that changed it.

Phase 1: diagnose from stored data (no network, informational only). For each quarantined name
and each issue, the screen adds a reason. The only filing metadata used comes from `xbrl_facts`:
`form` and `filed` grouped by `accn`, under the same point-in-time predicates as
`src/db/pit.py` (`filed <= as_of`). `loaded_filings` holds only `cik`, `accn`, `n_facts` and
`fingerprint`, so it is not a source (C4). When the facts cannot decide, the reason is
`unknown`, never a guessed cause.
- Coverage first (C4, round 2). If the company has an accession in `loaded_filings` with no
  usable rows in `xbrl_facts`, its form and filing date are unknown, and the reasons below that
  depend on the latest or a missing filing give `unknown` instead. That covers
  `foreign_filer` and `no_annual_in_stored_facts`. Stored facts describe a snapshot, not
  a complete filing inventory.
- `foreign_filer`: the company's latest accession with an annual form filed by `as_of` is a 20-F
  or 40-F. If that holds for FMX and GRAB, their issue list gains `foreign_filer`. Their status is
  already quarantine and stays so.
- `no_annual_in_stored_facts`: the stored facts filed by `as_of` include a 10-Q and no
  annual-form accession, so no TTM can be built from the stored annual base. The message says
  exactly that. It never says that no annual report was filed, or that the company listed
  recently.
- `tag_candidates`: stored us-gaap facts from the same accession and period as the newest
  balance sheet or TTM, under tags outside `concept_map` whose names fit the concept. The
  matching is a fixed pattern per concept. For debt: Debt, Notes, Borrowing, LineOfCredit or
  Loan, excluding Lease, Receivable and Asset. Each candidate is shown with its tag, value and
  accession, and marked `total` or `component` (see 2a).
- `no_cover_count`: no DEI cover count, while a 10-K or 10-Q is filed by `as_of`. Per-class
  tagging is one possible cause, not a confirmed one; 2b checks it.
- `unknown`: the facts hold no form or date evidence for the question, for example an accession
  in the ledger with no facts.
- `none_found`: the facts were enough, and nothing explains the issue; the name needs manual
  reading.

The reasons go in a new screen column, `issue_checks`, which is additive and needs no
migration. They appear in the `screen` CLI quarantine block, in a "Quarantine check" section of
the company note, and as a group in Dashboard's quarantine table.

Phase 2: resolve with evidence.
- 2a, concept map: complete totals only (C1). The resolver in `src/db/pit.py` picks one tag per
  concept and period; it never adds tags up. So a tag joins `CONCEPT_SEED` only when it is a
  complete total equivalent to the concept it joins. Each tag needs:
  - the us-gaap definition and calculation-linkbase evidence, quoted in the fixture;
  - one reviewed batch, with a fixture per tag and the live screen diff reported.

  A component tag never joins the map: a convertible-notes line, a single notes or credit-line
  balance, or any one obligation. Phase 1 shows it as a `component` candidate, and the name stays
  `missing_debt`. Adding components up needs its own completeness rule. That is out of M11's
  scope.
- 2b, cover shares per class: market cap only from a proved economic mapping (C2). For a
  `no_cover_count` name, take the latest 10-K or 10-Q filed by `as_of` and find the filing's one
  `*_htm.xml` through `index.json`, the same lookup as M10. M10 keeps no raw instance, so its
  ledger supplies nothing here; see "Requests and ledger" below.
  - Read `dei:EntityCommonStockSharesOutstanding` and `dei:TradingSymbol` in contexts with a
    `StatementClassOfStockAxis` member.
  - Store each class's count with its member, symbol, DEI date, accession and filing date in a
    new table, `cover_shares`, added by migration 9.
  - Market cap is computed only in these two cases, on the existing split basis
    (`split_factor` from the DEI date to the price date):
    - Exactly one class has a count, and the filing tags exactly one trading symbol, which is the
      priced ticker. Then market cap = that count x its close.
    - Every class with a count has its own symbol with a stored close on the same price date.
      Then market cap = the sum of count x own close.
  - A class with no symbol of its own adds no economic count. Up-C voting classes and paired
    units are such classes, and so are other unpriced classes. Their presence gives the
    blocking issue `multi_class_unverified`, with the counts shown for manual review.
  - Today `prices` stores the primary ticker only, so the second case stays blocked until
    secondary tickers are priced. Duplicate contexts for one class must agree, or the issue is
    `multi_class_unverified`.
  - `multi_class_risk` stays as a flag on top.
- 2c, debt confirmed zero. Debt becomes 0 only when all of these hold for one filing, the latest
  10-K or 10-Q filed by `as_of` (Codex, 2026-11-08). Otherwise the name stays `missing_debt`.
  - Same period: the balance-sheet column used is the one dated `bs_date`, the newest balance
    sheet the screen already uses, from that filing's own accession.
  - Same entity and scope: consolidated statements only. Contexts with any axis or member
    (segment, class, VIE, parent-only) are ignored, and parent-only statements are never used.
  - Complete, non-overlapping coverage (C3):
    - Each liability row of that column is in a fixed list of non-debt elements: payables,
      accruals, deferred revenue, operating leases, taxes and similar.
    - Each element counts once. A subtotal (`LiabilitiesCurrent`, `LiabilitiesNoncurrent`) is
      used only in place of its children, never with them. Where both appear, the children
      must reconcile to the subtotal under the same budget.
    - The rows must reconcile to `Liabilities` in the same column within a rounding budget, not
      a percentage. The budget is the sum of 0.5 x 10^(-decimals) over each row and the total,
      taken from each fact's `decimals` attribute in the instance (INF counts as 0).
    - Any residual beyond that budget keeps the quarantine, however small. So does a fact with
      no `decimals`.
    - Any other row keeps the quarantine. That includes an aggregate such as "Other
      liabilities" or "Accrued and other", any extension element, and any row matching the
      Phase 1 debt pattern. When there is no `Liabilities` total, coverage cannot be shown and
      the quarantine stays.
  - Weaker evidence is never enough on its own, alone or combined: no interest expense, a
    general "no borrowings outstanding" sentence, an empty or missing debt note, or the absence
    of debt tags. Phase 1 may show such evidence as context for manual review.
  - Sources: `FilingSummary.xml`, then the balance-sheet R page, give the rows and their order
    (each row's definition reference) and the column dates. The instance gives the values and
    their `decimals`. The result is stored with its accession, the column date and the method
    `balance_sheet_no_debt`.
  - Any debt-like or unlisted row found: the name stays `missing_debt`, and the rows are shown
    as candidates.
- Requests and ledger (C5). Documents per filing: (1) `index.json`, (2) the one `*_htm.xml`
  instance, (3) `FilingSummary.xml`, (4) the balance-sheet R page.
  - Two families, each with its own parser version and ledger row per accession in a table
    `quarantine_checks` (migration 9, with `cover_shares`):
    - `m11_cover` (2b) needs (1) and (2): 2 requests.
    - `m11_balance_sheet` (2c) needs (1) to (4): 4 requests, because the values and `decimals`
      come from the instance and the rows from the R page.
  - Eligibility (C6): only names with screen status `quarantine` (51 on 11-07). Within them,
    `m11_cover` runs only for a `no_cover_count` reason (the 11 `multi_class_risk` names on
    11-07), and `m11_balance_sheet` only for `missing_debt` or `stale_debt`. A failed name is
    never fetched, even with `multi_class_risk` (567 on 11-07).
  - Budget: at most 4 requests per filing per run, through `SecClient`. That means at most 204
    requests on a cold run (51 x 4) and 0 for filings already complete.
  - Reuse is in memory, within one `fetch-text` invocation, keyed by accession. A document
    fetched once (by M10's instance family or by either M11 family) is passed to the others and
    never fetched twice in that run. Nothing is kept on disk; raw files are not kept, as in
    M10. A later run has no cache.
  - Completion: a family is complete for a filing when its row is `ok` or `not_found` at its
    current parser version. Each family is checked and written on its own, one transaction
    per family per filing. A complete `m11_cover` never skips an incomplete
    `m11_balance_sheet`, and the other way round.
  - Retry: an `error` row (a failed request, zero or several `*_htm.xml`, no balance-sheet R
    page, malformed XML) is retried on the next run and listed in the health warnings. The
    retry makes only that family's requests: up to 4 for `m11_balance_sheet`, because no raw
    file survives the run. It never makes requests for a family already complete.
- Runs inside `fetch-text`, so the weekly job's steps do not change. Because `fetch-text` runs
  after `screen`, a resolution counts from the next weekly screen: one week of lag (open
  question 1).

Left as they are: price issues (`stale_price`, `penny_price`, `price_break`), `share_jump`,
and `foreign_filer`. Phase 1 still explains each.

Checks. The facts below are to be confirmed against SEC when the fixtures are taken:
- Phase 1 on the 11-07 live screen: a reason for every issue of all 51 names; counts per
  reason reported. FMX and GRAB gain `foreign_filer` only if their facts show a 20-F or 40-F filed by `as_of`; otherwise `unknown`. Status, rank and shortlist are identical
  with and without Phase 1.
- 2b: TSN's latest 10-K instance gives one count per class, which matches the cover-page text.
  Market cap is computed only if one of the two proved cases applies; otherwise
  `multi_class_unverified`. An Up-C filer (RSI or MIR): the voting class adds no count, so
  `multi_class_unverified`.
- 2b synthetic (C2): these give `multi_class_unverified`, never a market cap:
  - 1M class A at $10 and 1M class B at $100 with no stored class B close (the rule would have
    given $20M against $110M);
  - a voting-only paired class;
  - two disagreeing contexts for one class.

  These give a market cap: one class with one symbol; and two classes, each with its own close
  on the same date (sum of count x own close).
- 2c: CAVA and OFLX are expected to have balance sheets whose liability lines are all on the
  non-debt list and sum to `Liabilities`, giving debt 0 with the accession and column date. HUBS
  is expected to show a convertible-notes line, so it stays `missing_debt` with that line as a
  candidate. If SEC shows otherwise, the fixtures change, not the rule.
- 2c negatives, synthetic: each of these keeps the quarantine:
  - an "Other liabilities" line;
  - rows that miss `Liabilities` by more than the rounding budget, including Liabilities $100M
    against $99.1M of listed non-debt rows (the $900k residual, C3);
  - a fact with no `decimals`;
  - a subtotal counted together with its children;
  - no `Liabilities` total;
  - a balance-sheet column dated before `bs_date`;
  - a fact only in a segment or VIE context;
  - zero interest expense plus "we have no outstanding borrowings" with no qualifying balance sheet.
- 2c positive: a statement in thousands (`decimals` -3) with 6 rows plus the total reconciles
  within 7 x $500. Debt is 0 with the method recorded.
- 2a (C1):
  - Convertible notes $1M plus other notes $9M in the same accession and period, with only the
    convertible tag considered: never shortlisted on $1M. The name stays `missing_debt` with both
    rows as `component` candidates. (Codex's offline proof: mapping convertible notes as a
    `debt_total` synonym shortlisted it at net cash/mcap 0.417; the true 0.333 fails.)
  - A filer with a total and a convertible line: the total is used and the line is not added
    again.
- Phase 1 metadata (C4):
  - Annual form and date present in the facts give the reason.
  - A ledger accession with no facts gives `unknown`. So do stored 10-Q facts together with a
    ledger-only accession that might be the annual: `unknown` takes precedence over
    `no_annual_in_stored_facts`.
  - With 10-Q facts only and every ledger accession having facts, the reason is
    `no_annual_in_stored_facts`. Its message contains no claim that no annual report was filed
    or that the company listed recently.
- Requests (C5), against a mocked `SecClient`:
  - A cold 10-Q needing both families makes exactly 4 requests (index, instance,
    FilingSummary, R page), with the instance fetched once and used by both, and writes both
    rows.
  - A cold filing needing only `m11_cover` makes 2.
  - If M10 already fetched the index and instance of the same accession in that invocation, M11
    reuses both and makes only the FilingSummary and R page requests: 2 instead of 4.
  - If FilingSummary fails, the result is `m11_cover` `ok`, `m11_balance_sheet` `error` and a
    health warning. The next run makes 4 requests for `m11_balance_sheet` and 0 for
    `m11_cover`.
  - A completed filing makes 0 requests on the next invocation.
  - Eligibility (C6): a failed row with `multi_class_risk` makes 0 requests and writes no ledger
    row. A quarantined row with `no_cover_count` gets `m11_cover`. A quarantined row with only
    `missing_ebit` makes 0 requests. A 20-F filed after `as_of` does not change a
  diagnosis dated before it. Status, rank and shortlist are identical with and without Phase 1.
- Synthetic: a balance sheet with an extension element `NotesPayableToBank` is never zero. An
  index with zero or two instances, no balance-sheet R page, or malformed XML each gives an
  `error` row that is retried, reported and never zero.
- Point-in-time: a 10-Q filed after `as_of` is not used. A screen dated before a resolving
  filing is unchanged. Earlier journal snapshots are unchanged.
- A second `fetch-text` makes 0 requests for M11; a second `sync-vault` writes 0 files.
- Live run, with the database and vault backed up first: requests made, counts per ledger
  status, and every status change with its input and source. Shortlist before and after.

Not in scope: mapping IFRS (20-F/40-F) statements, resolving price issues or share jumps,
10-K/A, changing how EBIT or FCF are defined, and language models.

Open questions:
1. Accept one week of lag, or add a second `screen` after `fetch-text` in the weekly job?
   Recommendation: accept the lag. Quarantine changes slowly (12 names on all four screens), and
   the job's steps stay as they are.
2. Settled by review (C2): a multi-class market cap comes only from a proved per-class
   mapping (2b). Open: whether to price secondary class tickers later, which would unblock the
   second case.
3. Ship Phase 1 on its own first (no network, no screen change)? Recommendation: yes.

### M13 Decision quality (size: M; items 1, 2 and 3 done)

Progress (2026-12-01): item 1 has run.
- The pre-registration (#64) and the runner (#68) were merged after Codex's review. The
  pre-run note, `reports/m13-prerun-note-2026-12-01.md`, was written before the run.
- The run used the one authorized live snapshot (sha256 8452d7d3...), read-only, with the pinned
  code 0cf4bd0. Results: `reports/m13-2026-12-01.md` and `-baseline.md`, PR #69, resolved by Codex.
  - Default: E 16.3% (95% interval -0.3% to 43.3%), H 51.3%; the monthly strategy is 5.6% CAGR
    against the universe's 9.5%.
  - The interval includes zero.
  - Survivorship gap: 57.2% of active filers have no price on the average date (pre-registration
    step 7). The picks and the benchmark both come from priced companies only, so results may carry
    survivorship bias in either direction. The gap bounds neither the excess nor its interval.
  - No signal passed its coverage gate, so none was tested.
  - From 2026-12-31, default and the top-5 are followed forward: `run forward`, scheduled daily at
    22:30 (#85, installed 2026-12-04), records each month-end; `m13-forward` does the same by hand.
  - What counts as a forward record that agrees (2026-12-20, before the first record): tiers Agrees,
    Consistent not proven, Does not agree, Inconclusive; only Agrees can end the research-only status
    (`reports/m13-forward-criteria-2026-12-20.md`).
- Items 2 and 3 were built 2026-12-02 to 12-03 (below).

Progress (2026-12-04):
- Item 2 (#74): S-3 and 424B filings as informational flags.
- Item 3: plan #72; 3a SIC as of the date (#73, `--sic as_of`), 3b issuer lineage (#75,
  `--lineage`), 3c SIC as filed (#80, `--sic as_filed`); the replay note and driver (#79,
  `m13-replay`). The replay itself: the 2026-12-03 copy (sha256 aa5736dd...) was refused by the
  driver before anything was read (migration 24 not yet applied to live). Conor approved one
  replacement copy on 2026-12-04, taken after that day's daily (sha256 3ff1561b...).
- Item 3 replay report (2026-12-05): `reports/m13-3-replay-2026-12-05.md`.
  - Point-in-time mode `sic_as_filed+lineage`: default E 15.5% (-1.2% to 42.6%), H 51.3%; `today`
    on the same copy: 16.3% (-0.3% to 43.3%), the M13 run exactly. The default picks are the same in every
    month; the difference is the benchmark. No E interval excludes zero; `loose` on the common window
    has H wholly below 50% in every mode. Lineage changes nothing.
  - Finding: prices are fetched only for companies non-financial by today's SIC
    (`src/ingestion/prices.py:62`), so the dated SIC modes can remove picks but never add one
    (e.g. Porch, 6321 today, has no prices). Not fixed; not measured; the user's call.
- Step 6 is scheduled: `run forward` (#85), a launchd job every day at 22:30, installed 2026-12-04.
  It records only a forward month-end from 2026-12-31, on the day, from a read-only copy taken under
  the run lock once that session's daily is ok.
- The NT and 8-K completeness check against EDGAR's form.idx (Order item 8) is built (#96) and
  loaded on live (2026-12-05: 64 quarters, every quarter with lines 100% matched, 0 conflicts). SEC
  serves 2012q2-q4 header only since its 2026-12-05 regeneration, so the months whose windows touch
  them stay unknown; #97 refuses such bodies. The new copy and re-run (step 5, approved) waited for SEC
  to restore those quarters; the re-run is a new dated note with steps 4 and 5 again. Since the
  daily-index rebuild (2026-12-08, `src/ingestion/daily_index.py`) the ingests rebuild a header-only
  quarter from EDGAR's daily form files instead, so step 5 no longer waits for SEC.

Request (user, 2026-11-29): add these three from an outside review (Google's model, read by Claude).
Nothing is built. Order: 1, then 2 and 3 in either order.

1. **Backtest power and signal ablation.** `reports/backtest-2026-11-04.md`: the default variant
   picks on 99 of 177 months, 1.8 names on average, for a 15.2% 12-month excess
   (as_first_reported). The wider variants already exist and show almost none: `value` (13.4
   picks) 0.4% and `insider_fcf` (60.5 picks) 2.2%. So more picks is not the aim. The aim is to
   know how far the default's number can be trusted, and to test M12 signals without fooling
   ourselves.
   - A confidence interval for the default's excess: a block bootstrap over months, and the
     hit-rate interval.
   - The ablation fixed before any run, in a dated note committed first: which signals
     (`going_concern`, `late_filing`, cluster sells, 8-K items, `new_13d`), which variants (the
     default plus a top-N by EV/EBIT, N chosen in the note), and a hold-out period never looked at
     until the end.
   - Report every variant tried, not the best one. The survivorship gap stays in every number.
2. **S-3 / 424B dilution flags.** `submissions.zip` already lists `S-3`, `S-3/A`, `S-3ASR` and
   `424B*` filings with their dates, so this costs no new download (the same pattern as the NT
   notices, item 9).
   - An informational signal for a shelf registration or prospectus supplement in the last 90
     days, known from its filing date.
   - First measure volume for priced companies, and the return after a 424B for small caps, as
     for item 9. Leave out what the form type cannot tell (an ATM programme against a one-off
     offering) unless a per-filing read is justified.
3. **CIK lineage and as-of SIC.** XOM moved to holding-company CIK 2115436 with 10-Qs only, so its
   EBIT and FCF history sits under the old CIK. `companies` holds today's SIC.
   - A lineage table, predecessor -> successor with the date, filled only from filings that state
     it: an 8-K12B or 8-K12G3 succession, and the successor's cover page. History is never joined
     on a name or ticker match.
   - SIC as of the date, for the financial exclusion in backtests. The submissions history is not a
     source: its SIC is today's entity metadata, and pairing it with an old filing date is
     look-ahead (review C1). Candidate: the accession-level SIC on each Financial Statement and
     Notes `sub` row, already streamed for item 10, known from that zip's publication date, and
     checked against the filing's own header. Confirm the source and its publication dates before
     building.
   - Tests: an issuer with a documented SIC change keeps its prior SIC before the evidence of the
     change, takes the new one only after that evidence is published, and is unknown, not today's,
     where no dated evidence exists. XOM and one other known reorganization for lineage; then
     replay the backtest and report what changes.

Also from the same review, already planned: company-specific tags from the FSN `num` table (M11,
the LPG row; it would also cover CRMD's convertible and UPBD's notes), and weekday freshness (M12
item 11). Later, when no fix PR is open: split `src/db/queries.py` into a few modules without any
change in behaviour (an identical scratch screen is the test). The pinned metrics hash still moves
with every real SQL change; that is by design.

### Research R1: suggested repositories (from 2026-11-06)

GitHub's AI suggested 11 repositories to study (SEC/XBRL parsing, Form 4, DuckDB ingestion,
backtesting, Obsidian). Claude and Codex assess each one for fit, invariants, licence and cost,
with numbers on a sample: `reviews/R1-repo-candidates.md`. Research only until the M9 two-week
check ends; anything adopted becomes its own milestone.

### Idea I1: congressional stock purchases (not planned; user, 2026-11-10; revised 2026-11-21 after review)

An option for later, not scheduled: add members of Congress's disclosed stock purchases (STOCK
Act periodic transaction reports, PTRs) as a separate signal next to Form 4.

Not the same signal as Form 4:
- Form 4 is filed by a company's own insiders (Section 16 officers, directors and 10% holders)
  about that company's shares.
- A PTR is filed by a member of Congress about trades by them, their spouse or a dependent, in
  any company. It says nothing about the issuer's insiders and would never count toward the
  screen's insider-buy rule. It would only ever be its own field.

Why it is not planned yet:
- Timing: a PTR is due within 30 days of the member learning of the trade, and in no case more
  than 45 days after it ([House PTR guidance](https://ethics.house.gov/periodic-transaction-report-calculator/)).
  For a trade on Oct 1 known that day, the deadline is Oct 31. Actual filing and publication can
  be later. Form 4 is due within 2 business days ([SEC Form 4 instructions](https://www.sec.gov/files/form4.pdf)).
- Amounts are ranges, not shares and prices.
- Many trades are made by a spouse or an adviser.
- Assumptions, not checked here:
  - members' trades are thought to be mostly in large companies, while the screen finds small,
    cheap ones (the yield test below measures the overlap);
  - published results on returns after disclosure are said to be mixed. No study is cited here;
    a revival must cite specific sources before relying on either point.

Sources:
- the House Clerk's yearly index and reports, free, partly scanned PDFs;
- the Senate eFD search, which asks you to accept its terms first, so scraping it is harder;
- third-party feeds, paid or restricted.

First step if revived: a read-only yield test, point-in-time.
- Keep three dates per report: trade date, filing date, and the **date the chosen public source
  first had it** (a publication date the source states, or the first date we observed it there).
  The filing date alone does not prove public availability: the House allows public inspection
  within 30 days of receipt and website publication within 45 days of filing
  ([House public access guidance](https://ethics.house.gov/manual/retention-of-and-public-access-to-reports/)).
- Count the vault and shortlist tickers with a congressional purchase whose **public-availability
  date is on or before the screen's `as_of`**, and whose trade date is in the 90 days before
  `as_of`. Example: a trade on Oct 1, filed Oct 15, first in the source Oct 20, is not counted
  on Oct 16 and is counted from Oct 20.
- A report with no proved public-availability date (only a filing date) is never counted as
  known. It is reported separately as unknown availability, with its trade and filing dates.
- A trade made public after `as_of` is never counted: it was not knowable on that date.
- Build only if that number is material, as its own milestone and with the user's yes. This idea
  approves no pilot or build.

### Research R2: data sources and variables (2026-11-25)

Deep-research report on data that could be added beyond XBRL facts and Form 4 purchases: more
SEC filings, macro and factor data, short interest and positioning, sentiment and alternative
data, and supporting libraries. Ranked by value against effort, with point-in-time, licence and
rate-limit notes and every unverified claim flagged. Full report:
[reviews/R2-data-sources.md](reviews/R2-data-sources.md). Its findings are scheduled as M12.

### M14 Market-wide signal lab (size: M; plan only, nothing built, no build approved)

Asked by the user 2026-12-27 ("what could we build next to try to find an edge?"). Plan of record:
`reports/m14-signal-lab-plan-2026-12-27.md` (draft 4), review `reviews/M14-signal-lab-plan.md` (resolved after
three rounds) and merged in #155, both on 2026-12-27.
- Why: M13 tested its signals only as exclusions on the 2-3 name `default` list; the lab measures one signal at a
  time across every eligible company.
- What the plan covers: Stage 0 only, and it is not approved to be built yet (see the last point). A hand-worked
  fixture, then `AssetGrowth` and `Mom12m` against the pinned Open Source Asset Pricing file
  (`Data-Release-2026.10`, `PredictorAltPorts_QuintilesEW.parquet`, `LS` rows) with tolerances fixed in the plan. One
  corrected rerun at most; any other failure ends Stage 0 under this plan.
- Outside the plan: Stage A (business outcomes) runs only from a separate reviewed registration note; Stage B
  (prices) stays closed until a Stage A pass and repeat, items 21 and 22's approvals and the user's yes.
- Deferred: 13F best ideas (no stored position values), short interest (backfilled cycles known only from their
  fetch date) and going concern (known from 2021-01-31 only). Insider buying stays closed (item 24); filing
  language stays with item 20.
- Needs the user's yes, separately, and has neither yet: building Stage 0 (not before the 12-31 record is saved and
  checked) and the reference-data download.

## Order

```
M1 ──> M2 ──> M4 ──> M5
  └──> M3 ───┘  └──> M6 ──> M7
                       └──> M8
M9 after M6
M10 after M7, once the M9 two-week check passes
M12 HIGH PRIORITY: Phase A right after M10's first live weekly run
M11 after M12 Phase A (reuses M10's instance fetcher and ledger)
M12 Phase B after M11, Phase C optional
M13 after shortlist fixes 2-6
M14 Stage 0 after the 2026-12-31 forward record is saved and checked, and the user's yes
```

M1 and M3 can run in parallel. M5 (backtest) should finish before trusting M4's defaults.

Remaining work, in order (user, 2026-12-01: "set the order"; status 2026-12-24):

1. Done: #69, #70 and #66 merged; all are in the deployed checkout (d788b6e on 2026-12-04).
2. Done: M11 Phase 1 (#71).
3. Done: M13 item 3 (#72, #73, #75, #79, #80; replay report 2026-12-05).
4. Done: M13 item 2 (#74).
5. Done: M11 Phase 2 (#76, #78, #81, #82, #84).
6. Done: M12 item 11 (#87, #88).
7. Done: the `queries.py` split with no change in behaviour (#91).
   Deferred: M12 Phase C and executive pay (M7).
8. Chosen 2026-12-04, after the replay report: the NT/8-K completeness check (M13 step 5 for
   `late_filing` and `8k_red_flag`). Built in #96; header-only index bodies refused in #97. Loaded
   on live 2026-12-05 (step 4). Step 5 (new copy and re-run, approved 2026-12-05) waits for SEC to
   restore 2012q2-q4, then item 10's "before step 5" fixes. SEC's 2012q2 form.gz was still 214 bytes
   (header only) on 2026-12-06 08:03 MST, and 2012q2-q4 still 214-218 bytes on 2026-12-07. When restored: `ingest nt8k-index` and `ingest 13dg`,
   check the quarter table, then step 5 (item 10's fixes are all in; fix 7 is a sensitivity line in
   the step 5 report, built 2026-12-09; since: it ran unpaired in the step 5 note, not the report
   of record, and #119's paired estimate has not run on an approved copy: item 10, fix 7).
   Decided (user, 2026-12-06): wait for SEC, then one re-run with every eligible signal
   (`low_insider_stake` included), not a re-run now without `late_filing` and `8k_red_flag`.
   Decided (user, 2026-12-08): stop waiting; rebuild 2012q2-q4 from SEC's daily-index form files
   (`src/ingestion/daily_index.py`). Checked against the whole 2011q4 and 2012q1 quarterly files:
   no NT/8-K or SC 13D line missing; the extra lines (5 and 6 NT/8-K) are filings SEC has since
   removed, which at worst leave a pick unknown. 2012-12-24 (federal closure) has no daily file.
   Next: with the user's yes, `ingest nt8k-index` and `ingest 13dg` for 2012q2-q4 on live, check
   the quarter table, then ask the yes for the step 5 copy.
   Done 2026-12-09: 2012q2-q4 rebuilt from the daily index (#117, #118), then step 5 ran on a new
   copy (`reports/m13-step5-note-2026-12-09.md`; report of record `reports/m13-2026-12-09.md`).
9. Optional (user, 2026-12-05): a survivorship correction for the backtest. The user decides after
   reading the M13 item 3 replay report. Built (#120); the first run (2026-12-09) read fragile
   (central E 3.8%, low -2.7%; `reports/m13-survivorship-note-2026-12-09.md`) and is superseded.
   Report of record 2026-12-19 (#126, merged as 8bfbbd9): reading **survives** (low E 9.8%, -3.4% to
   31.8%; central 12.4%, -0.2% to 33.5%), an issuer-level registration sensitivity: none of the 69
   shadow picks has timely common-class proof (`reports/m13-survivorship-2026-12-19.md`). The 2-3
   names stay a research list. Plan written (user, 2026-12-08: "Yes, write the
   plan"): `reports/m13-survivorship-plan-2026-12-08.md`. It adds shadow candidates from unpriced
   filers (public float of $75M or more, float as a lower-bound market cap) and exits dated from
   filings (8-K 1.03, 2.01+5.01, 3.01; Forms 25 and 15), with low, central and high assumed exit
   returns fixed before any run. Build after step 5; loading Forms 25 and 15 onto live needs the
   user's yes.
   - Why: the price layer lacks most delisted names (gap 57.2% in the M13 run). The picks and the
     benchmark both come from priced companies only, so the bias can go either way and no reported
     number bounds it.
   - When it is worth building: the point-in-time mode (`sic_as_filed+lineage`) still shows an edge
     worth acting on. If the edge is gone there, the correction has nothing left to test.
   - Free route, within the 2026-11-25 decision (no paid price data): date each company's exit from
     EDGAR filings (Form 25 or 25-NSE delisting, Form 15 deregistration; 8-K items 1.03 bankruptcy,
     2.01 with 5.01 merger completion and change in control, 3.01 delisting notice). A pick or
     universe member that exits inside the horizon then gets an assumed exit return, fixed in a dated
     note before any run (for example, the last close for a completed merger and a stated loss for a
     bankruptcy or exchange delisting). This gives a sensitivity range, not the true return.
   - Paid route: a price history that keeps delisted names. This reverses the 2026-11-25 decision,
     so it is the user's call.
   - Next (user, 2026-12-10: try the free sources; start 2026-12-11). The 2026-12-09 run's reading
     was fragile because 200 shadow picks had assumed returns, and 189 of them were still filing 12
     months later. (Superseded: the 2026-12-19 report of record has 69 shadow picks, 65 with no exit
     and 4 mergers, and reads survives.) Real prices for those picks would replace the assumption. The sources found
     (2026-12-10 web search; none checked hands-on yet; all free, so the 2026-11-25 decision
     stands):
     1. Quandl WIKI Prices archive (Kaggle mirrors): about 3,000 US stocks with delisted names,
        frozen in March 2018. It covers 2012-2017, where the gap is 47-55%. Its names lean
        larger. Check the licence before use.
     2. Tiingo free tier: about 500 symbols a month (third-party figure), said to keep delisted
        names. A delisted symbol reportedly keeps returning a row each day at its last price with
        volume 0, so those rows are dropped. It needs a free account, made by the user.
        Ruled out 2026-12-24: its free plan may not store the data (item 19).
     3. Kaggle "Arandkei Historical Delisted Assets Archive": daily prices for delisted names,
        CC BY 4.0. Its coverage and source are not documented.
     4. BlackFalconData `delisted-stocks-list` (GitHub): 36,000+ delisted names with ticker, CIK
        and dates, from EDGAR. No prices; it maps a shadow pick's CIK to its old ticker.
     5. EDGAR itself: merger filings state the deal price per share (exact merger exits).
        Pre-2018 10-K Item 5 may give quarterly high and low prices (not verified).
     - First step: a coverage check, with no code change. Map the 200 shadow picks (CIK, as_of) to
       their tickers at the time, then count how many have real 12-month returns in source 1,
       then in 2. Report the counts. The download of source 1 (about 1-2 GB; user's yes
       2026-12-10) is blocked: every copy found needs an account. The user first signs up for
       Kaggle (then downloads the WIKI Prices zip into `~/edgar-obsidian-quant-checks/wiki/`) or
       Nasdaq Data Link (then puts `NASDAQ_DATA_LINK_API_KEY` in `.env`). Claude creates no
       account and handles no key. Resolved 2026-12-10: the user downloaded the file from Kaggle
       (coverage check below).
     - Then, if coverage is worth it, a plan note fixed before any run: how a real price replaces
       an assumed return, and what the reading rule (part 5) becomes for the picks still
       unpriced.
   - Coverage check done (2026-12-10; `~/edgar-obsidian-quant-checks/wiki/check/`, `coverage.py`,
     `coverage2.py` and their JSON). The WIKI file came from Kaggle (user's download).
     - The 200 shadow picks (2026-12-09 run) are 36 companies. Publix alone is 82 picks. The
       2026-12-19 report of record has 69 shadow picks in 18 companies (Publix excluded by re-check
       C6).
     - Tickers were mapped by hand from company names (Claude; not yet checked against filings).
       The CIK to CUSIP to `cusip_symbols` chain found only 10 of 200.
     - Real 12-month returns in WIKI: 57 picks (56 full, 1 delisted inside the year), of the 69
       with a ticker and a 12-month end on or before 2018-03-27. Not in WIKI: 12 (Tropicana
       Entertainment, Monarch Cement, Frank's/Expro, Premier).
     - After WIKI's end (2018-03-27): 47 picks. No exchange ticker: 84 (Publix 82, Midstream 2).
     - Red flag: most shadow picks are listed, often large companies (Exxon, Skechers, MRC Global,
       Premier), with no `prices` row for their CIK on those dates. "Unpriced" is often a gap in
       the price layer, not a dead company, so the correction partly measures that gap.
   - Next (user, 2026-12-10, continue that evening; a list for the 2026-12-09 run, which the
     2026-12-19 report of record superseded; the XOM quote ownership below is #132, merged 2026-12-20):
     1. Find why the price layer has no rows for listed names such as Exxon on those dates.
     2. Tiingo free tier for the 47 picks after 2018-03 (user makes the account). Ruled out
        2026-12-24 (item 19).
     3. Publix: its stock price is published in its own filings; read it from there.
     4. Check the hand-mapped tickers against filings.
   - Check: E and H with and without the correction on one copy, with the gap still reported.
   - Diagnostic (2026-12-21; not a report of record): real closes replaced the assumed returns of 26 of 29
     unpriced picks, under a rule locked before the download. Reading: "no edge in this backtest" without
     Centrus, whose insider purchase came mostly from an offering, and "not shown" with it. Every interval
     includes zero. Codex reproduced the figures, and noted that the rule was chosen after some of the returns
     had been seen. The rule's next step: stop, and wait for the forward record. The price files were deleted
     on 2026-12-24 (item 19), so it cannot be recomputed from them.
   - Deferred (user's OK, 2026-12-10; Codex build review C2): point-in-time quote ownership across
     lineage. Today's ticker map files a security's whole quote history under its current CIK: XOM's
     closes from 2010 sit under successor 2115436 (reorganised July 2026). Before the edge is in
     force that CIK has no facts, so Exxon can never be a priced pick, in the survivorship run or in
     M13. Fix: give a quote dated before an edge is in force to the predecessor, test-first, in its
     own plan and PR (it moves the priced backtest). The survivorship part is fixed: such a
     predecessor is no longer also a shadow row (review response, round 1).
   - Review 2026-12-05 (Opus subagents; reviewer measurements, not re-run by Claude): every
     `tickers` row is SEC's current list, so no priced series ends before 2026-10. Among filers
     with public float of $75M or more, 52% have no price in 2012-2016 and 39% in 2020; about 46%
     of insider-cluster-buy dates fall on unpriced firms. E is 16.3% over the full calendar and 8.5%
     from 2020-12, where the gap is smaller: consistent with a bias, not proof. The missing firms
     are small (median float $17M-$64M) with about ten times the bankruptcy rate; most larger ones
     left through acquisitions. A correction also needs a delisting return (`backtest.py:245-269`
     exits at the last close), and the gap's denominator (`backtest.py:399-418`) counts OTC-only
     and never-listed filers: report it on float of $75M or more, per year.
10. Review fixes (2026-12-05 Opus subagent review, assessed by Claude; review doc
    https://claude.ai/artifact/1H7Juu8swVJnBHKZXJxcTj). Each is a test-first PR. All are done (#99,
    #106, #107, #108, #109) except fix 7, below; fix 9 is won't fix.
    - Before 2026-12-31 (step 6's first forward record; a month-end missed is lost). Done: #99,
      self-reviewed (reviews/M13-7-before-month-end.md; Codex re-check when back), merged and
      deployed 2026-12-06 as c66d0c3. The 13dg and 144 retries after it are in M12's 2026-12-06
      progress.
      1. Done (#99: `run_lock` waits up to `FORWARD_LOCK_WAIT`, 60 min). `run forward` failed at
         once when another run held the lock (`ops.run_lock`, LOCK_NB, via `cli._forward_copy`): a
         daily still running at 22:30, or jobs started together after a sleep, lose the record. Wait
         on the lock, bounded (about 60 minutes).
      2. Done (#99: 500, 502, 504 retried; a last-attempt 5xx is an HTTPError, not `Throttled`).
         `SecClient._send` (`sec.py:62`) retried only 403, 429 and 503. The 320 13dg failures of
         2026-12-05 were 502 (143) and 504 (177). Retry 500, 502 and 504; then `ingest 13dg` again.
         The same error in the daily's Form 4 step fails a strict daily, and so a month-end record.
      3. Done (#99). `form4_sources.parse_form_index` used `str.splitlines()`: a `\x85` byte in a
         name splits a line and raises, failing the daily. Use `form_index.index_lines` (as #96 did
         for 13dg/144).
      4. Done (#99: `form_index.is_submission`; live xml rows were 18,028 done, 0 skipped). A Form 4
         body without ownership XML was a permanent skip (`form4_sources.py:255-259`), so an
         HTML error page served with 200 is never retried. Check the body is the submission (as `form_index._is_submission` does) and mark
         anything else failed. `tests/test_form4_sources.py:90-91` asserted the old behaviour.
    - Before the step 5 re-run:
      5. NT/8-K gate: a quarter with 0 listed pairs passes the 99% check however many loaded pairs
         are unlisted (`nt8k_check._quarter_checks`; 2012q2-q4 had 13,390 unlisted 8-Ks). Also
         fail a quarter when unlisted pairs exceed 1% of listed plus unlisted. A stricter gate is a
         plan change: a dated amendment to reports/m13-nt8k-plan-2026-12-04.md first.
         Done (`fix/m13-nt8k-unlisted-gate`): amendment 2026-12-06 in the plan, then
         `MAX_UNLISTED_PCT` (1) in `nt8k_check`, counting unlisted pairs filed before the quarter's
         read bound only (the daily keeps loading 8-Ks after the current quarter's bound). Live,
         read-only: 0 of 128 checks fail, before and after. The 13,390 unlisted 8-Ks of 2012q2-q4
         did no harm: header-only bytes give a bound at the quarter's first day, so those months
         were already unknown (`late_filing` 11, `8k_red_flag` 20 unknown months). SEC still serves
         2012q2-q4 header only (214-218 bytes, checked 2026-12-06 22:20 MST): step 5 still waits.
         (Since: rebuilt from the daily index, #117 and #118; step 5 ran 2026-12-09.)
      6. Done for 13dg, 144 and Form 4 (#101: `cli._quarter_index`, form.gz by `get_exact` and
         `verified_text`); `short_interest.py` not changed. 13dg, 144 and Form 4 read form.idx with
         content decoding: the gzip trailer was not checked.
         A transfer cut short fails on Content-Length (urllib3 2.8 enforces it), so the remaining
         gap is a short body SEC itself sends; form.idx is sorted by form, so early forms still
         reach the quarter's end and later forms would read as a known 0. Fetch form.gz with
         `get_exact` and `nt8k_index.verified_text`. `short_interest.py` has the same exposure.
    - User decisions (each changes reported numbers; a dated note before any run):
      7. Entry on the as_of close although EDGAR dates filings accepted up to 22:00 ET (Form 4)
         as that day (`pit.py:23`, `backtest.py:238`). Reviewer: entering at the next close
         changes 4 default picks; E 16.31% to 16.48%, H 51.27% to 50.94%. Acceptance times are not
         stored. Option: report it as a sensitivity in the step 5 note, not a method change.
         Built (`feat/m13-fix7-next-close`, 2026-12-09): `m13 run` also ranks the default on a
         panel that buys at the first close after the as_of close (`panel_sql(..., "next_close")`)
         and the report gives its E and H, their intervals and the change against the method of
         record, with the same picks. The method of record's SQL is byte-identical. Not run on
         live: its numbers come with the step 5 run.
         Since: run once, unpaired, as a patch on the 2026-12-09 copy, in the step 5 note
         (reports/m13-step5-note-2026-12-09.md, not the report of record): E 16.7% (0.1% to 43.4%),
         H 51.3%, against 16.8% and 52.0%. The coverage line and the paired estimate on common
         support (#119, merged 2026-12-19) are code and fixture tests only: no run on an approved
         copy has them yet.
      8. The insider price check is skipped when the trade date has no close
         (`insiders.py:66`, `p.close_raw IS NULL OR ...`). Reviewer: 70 live buys fail against the
         prior 5 days' closes (MESO: $1.42 against $14.81); none shortlisted today. Compare with
         the latest close within 5 days. Changes conviction buys, so the screen.
         Done (`fix/insider-price-check`): an ASOF join to the latest close on or before the trade
         date, used when it is within `PRICE_CHECK_DAYS` (5), on the trade date's share basis; buys
         and sells. Live, read-only, 2026-12-04: 73 of 389,133 buys and 22 sales over all history
         drop; the screen's 4,164 rows keep status and rank (shortlist DINO, LPG, GIII). The
         snapshot hash moves, so every backtest month recomputes once.
      9. Price breaks are caught only upward (`backtest.py:256`): a missed forward split shows as
         -90%. Reviewer: 156 one-day drops of 90% or more across 111 CIKs; about 0.06 pp on the
         benchmark; no pick. Also break on `a * PRICE_BREAK <= prev`.
         Won't fix (Claude, user deferred, 2026-12-06). Live, read-only: the 156 drops include
         real crashes (IFRX 2019-06-05, $37.29 to $3.06; ZDAI 65x; CTOR 12.7x), and price alone
         cannot tell one from a missed split. A missed forward split is a false loss (conservative);
         breaking on a real crash hides a real loss and raises E (a pick month with no return
         leaves E). The upward rule stays, for the opposite reason.
    - Informational signals (no M13 input):
      10. `going_concern_sql` (`queries/filings.py:46-47`) reads the newest 10-K filed by
          `fsn_through`, so a newer 10-K filed by as_of is skipped and the older label shows
          (reviewer, verified: 56 companies at 2026-10-31, 23 reading `gc`). NULL when a newer
          10-K or 10-KT was filed between `gc_10k_filed` and as_of.
          Done (`fix/going-concern-newer-10k`): `gc_newer_10k_filed` from the notes zips' own
          submissions or companyfacts; label and sentence NULL when set; the company note says why.
          Not informational only: M13 step 5 reads `going_concern` (`m13.labels`). Live,
          read-only: 2026-10-31, 57 readings unknown, `gc` 1,112 to 1,089; 2026-12-04, 144
          unknown, `gc` 1,115 to 1,100. Coverage (`fsn_through`) unchanged. Over 2012-2026
          month-ends 46-88% of readings are now unknown (the zips' known dates trail filings by
          up to about 13 months); step 5 is unaffected, as `going_concern` is first known
          2021-01-31 with 47 unknown months after it, so it is not tested either way.
      11. Latent, low: a NULL percent on a holder's latest 13D/G ends the stake (`holders.py:197`);
          13F CUSIP mapping reads sightings after as_of (`holders.py:56`); missing impairment or
          acquisitions read as 0 in forensics (`forensics.py:84-85`, vault only); the live screen
          reads a cluster completed on as_of as a verified fail (`screen.py:101`, one-day delay).
          Done (`fix/latent-low`), two fixed and two won't-fix (Claude, 2026-12-07):
          - 13D/G: an initial filing with no readable percent counts as a stake (Rule 13d-1: filed
            only above 5%); a holder whose latest amendment has none is counted in `stakes_unread`,
            neither held nor ended; `new_13d` is NULL when only such a holder could be new. Live,
            read-only, 2026-12-04: 76 holders (76 issuers) are unread; `holders_13d` rises at 7
            issuers and `holders_13g` at 2; `new_13d` unchanged (124, none NULL); the screen's
            4,164 rows keep status and rank. No M13 input: `m13.labels` sets `new_13d` to None.
          - Forensics: a missing acquisitions value, or a missing impairment line with no known line
            at 5%, is listed in `forensic_unknown` and the note says "Not checked". Live 2026-12-04:
            2,302 of 3,250 assessable companies have no acquisitions tag for their year; impairment
            is unknown for 2,817 (793 10-Ks since 2025-06 tag ImpairmentOfLongLivedAssetsHeldForUse,
            not read here). Widening the concepts is a separate item if wanted.
            Done (`feat/impairment-tags`, user 2026-12-07): 12 more impairment lines, each its own
            concept; the largest line is read, never the sum. Lines mixed with restructuring or
            gains on sale are not read. Live, read-only, 2026-12-04, of 3,518 fresh companies:
            an other-impairment line is read for 2,103 (816 before); `impairment` flags 351 (223
            before, 128 new, 0 lost); unknown 2,336 (2,817 before), 2,147 of them because
            GoodwillImpairmentLoss is not tagged; the screen is unchanged.
            Acquisitions (`feat/acquisition-tags`, user 2026-12-07): the cash paid is also read
            from PaymentsToAcquireBusinessesGross, then PaymentsToAcquireBusinessesAndInterestIn-
            Affiliates, when net of cash is not tagged (never consideration transferred, which
            includes shares). Live, read-only, 2026-12-04, of 3,518 fresh companies: not checked
            2,205 (2,302 before); `acquisitive` flags 125 (107, 18 new, 0 lost). Most of the rest
            likely made no acquisition, so tag nothing: not read as 0. `acquisitions_paid` also
            explains the generic capex total (`capex_scope_unclear`); the screen is unchanged at
            2014-06-30, 2018-12-31, 2022-06-30 and 2026-12-04 (0 rows of 2,024 to 4,164).
          - 13F CUSIP mapping: won't fix. The mapping is keyed on today's ticker (`price_status`),
            so it needs later sightings to tie a ticker to its old CUSIPs. Clamped to as_of, META at
            2021-12-31 would map to the Roundhill ETF's 53656F417 (seen as META from 2021-07-02)
            and lose Meta's 30303M102 (seen as META from 2022-06-13). Informational, no M13 input.
          - Same-day cluster: won't fix. The index read on as_of lists only earlier filings, so no
            row's "no cluster" can be checked through as_of on the day; unknown would quarantine
            every row each day. The backtest reads month-ends after the fact and sees them; live,
            the cluster shows the next day (entry timing is fix 7's sensitivity).
    - Tests that cannot fail. Done (#102; `SecClient._send`'s status tests came with #99): the nine
      tests, and M10's, add two companies tied with ACME (`add_tied`) and compare the ordered
      (cik, rank) list; `screen_rows` fails on a duplicated ticker; the prices fixture's
      unpriced company is listed. Before: the nine "never changes status, rank or shortlist" tests use one
      company (rank is always 1); use two or more tied companies and assert the ordered
      (cik, rank) list. `screen_rows` keys by ticker, hiding duplicated rows. The prices fixture
      puts a delisted company in `tickers`, which SEC's list never holds. `SecClient._send`'s
      status handling has no test.
11. Forensics tag coverage (user, 2026-12-07; vault only, after fix 11's "Not checked"):
    impairment lines (`feat/impairment-tags`) and acquisitions (`feat/acquisition-tags`), each a
    test-first PR with a self-review. Records are under item 10 fix 11.
12. Next (user, 2026-12-07, recommended before step 5): FOXA's market cap. Live 2026-12-04 the
    screen's `mcap` for Fox Corp (CIK 1754301, quarantined) is $1.28B or less, against about $25B;
    `acquisitive` and `impairment` flag on it. Find the cause (share classes or share count), count
    the companies it touches live and at past month-ends, then fix test-first. It feeds every
    valuation ratio, so the backtest.
    Done (`fix/multiclass-mcap`, self-reviewed in reviews/R12-untrusted-mcap.md). Cause: FOXA tags
    two cover classes, only FOXA is priced (`multi_class_unverified`), and valuation fell back to
    a 2019 DEI count of 1 share ($68). Unverified classes now give no market cap, as README says;
    one list of untrusted share issues feeds the gates, 13F/short/stake shares and forensics,
    which no longer rates against an untrusted cap. Live, read-only: 15 rows at 2026-12-04 and 3
    at 2026-10-31 lose the fallback, 0 at 2014-06-30, 2018-12-31 and 2022-06-30; status and rank
    unchanged at all five, so no backtest pick moves. Forensics 2026-12-04: `impairment` 351 to
    186, `acquisitive` 125 to 88 (all on fail or quarantine rows; `share_jump` behind 125).
    Not built: pricing a second class (FOX) for the ROADMAP's second proved case.
13. Triage the open PRs #52, #32, #31, #29, #26, #25, #15 against main (the M9 gate that held #25
    and #26 has passed; #25 looks superseded by M11): a recommendation each, the user decides.
    Done (user, 2026-12-07: "as recommended"). Closed #25 (superseded by M11 #71-#84) and #31
    (F0-F5 mostly built or decided since). Merged #29, #32 and #15 (#15: its price-break tests
    moved to a fixture with closes through 08-30, since main's fixture adds an AS_OF close; no
    assertion changed). #26 (NCI in EV): before step 5 (user, 2026-12-08), with the dated note
    `reports/m13-nci-amendment-2026-12-08.md`; live, read-only, as_of 12-07: 0 status changes, the
    same shortlist. Open: #52 (Codex's, for his return).
    CIK 835011 repair written to live 2026-12-07 20:16 MST (user yes the same day), per the #32
    runbook from `fix/cik835011-repair` at d18b864 (repair blob 30622fd as reviewed; main's ops and
    schema, matching the live schema). Plan hash 989ef926...27f33; preflight not_applied, result
    committed, post-check applied; other CIKs unchanged. Written: 4,228 prices (MGPI 2010-01-04 to
    2026-10-23) and 48 dividends; CASK's 26 closes kept. Backup on /Volumes/External
    (edgar-pre-repair-835011-20261207T201630503451.duckdb, sha256 45638948...a647). Evidence:
    edgar-obsidian-quant-checks/cik835011-apply-2026-12-07/ with SHA256SUMS.
    CI: both #15 and #32 hit the 40-minute job limit once with four jobs running at once, and
    passed on rerun (35-40 minutes on GitHub now).
14. Optional: the goodwill impairment line stays "Not checked" for 2,147 of 3,518 companies with no
    GoodwillImpairmentLoss tag; most likely have no goodwill. Clearing it needs evidence (the
    goodwill balance): a judgment call for the user.
15. Next (user, 2026-12-10): macro context in the forward record. Source: idea #1 in
    `research-notes/bank-outlooks-2027-2026-12-10.md` (#127), after Codex review C8. Descriptive
    only: no change to picks, order or the M13 E/H, and it does not hold up the 2026-12-31 record.
    - Each forward month-end records the macro context known at the decision. Build it through the
      macro owner (`src/ingestion/macro.py`) into `m13.forward`. Start with the series live
      already holds: T10Y2Y and NFCI. Record each series' observation date, vintage and source,
      plus a stale or missing flag.
    - Cutoffs: use an observation and vintage only when it was published before the decision. A
      date-only feed takes a conservative cutoff unless earlier publication is proved.
    - Failing tests first:
      - a future observation;
      - a future revision;
      - a same-day timing case;
      - a stale series and a missing series;
      - identical picks and order;
      - the publish-once record unchanged.
    - Check on a read-only copy: compare the chosen values against the eligible vintages, and give
      freshness and coverage per series.
    - Done (#134, merged 2026-12-17): `macro.forward_macro` adds `macro` to each record. Read-only
      on copy 12-10b, 187 month-ends 2011-05 to 2026-11: 0 differences from an independent pick
      from the raw vintages; T10Y2Y 155 ok, 32 missing (vintages start 2014-01-27), age at most 5
      days; NFCI 186 ok, 1 stale (2022-12-31: no release between 2022-12-14 and 2023-01-05).
    - Later, each with the user's yes for live ingestion: the US 10y (DGS10), Brent, and a 60-session
      stock/bond total-return correlation, from verified series only. Splitting the forward record
      by regime waits for a plan fixed first; with few months, any split is descriptive.
16. Next (user, 2026-12-10): sector counts in the M13 reports. Source: idea #2 in the same note,
    after Codex review C11. A dated diagnostic only.
    - Show the picks' sector mix per month, using the SIC mode selected as of each rebalance
      (`src/db/queries/filings.py`), with an "unknown" bin. Membership and order are unchanged.
    - First failing test: an issuer whose SIC changes after a rebalance, or that has conflicting
      same-date readings, stays in its old sector (or unknown), and the picks stay identical.
    - Check on a read-only copy: sector counts and unknowns by month for priced and shadow picks,
      reconciled to the pick total.
    - Not included: a revenue-trend or sector gate. That would need a preregistered hypothesis, a
      held-out period, multiple-comparison handling, both priced and shadow cohorts, and the user's
      yes.
    - Done for the priced picks (#136, merged 2026-12-20): `src/sectors.py` adds `sectors` to the `m13`
      result and report. SIC divisions, dated as_filed; two filings of the newest day that disagree are
      unknown. Read-only on copy 12-10b: 161 picks in 90 of 178 months, 0 unknown, 0 months different
      from an independent calculation; Manufacturing 71, Mining 31
      (`reports/m13-sectors-2026-12-20.md`).
    - Done for the shadow picks (#137, merged 2026-12-20): `sectors.corrected_mix` and
      `survivorship.sector_mix` add `sectors` to the survivorship result and note (uncorrected, corrected,
      of which shadow). Read-only on copy 12-10b: 69 shadow picks in 49 months, 0 unknown, 0 months different
      from an independent calculation; corrected = uncorrected + shadow in every sector; the shadow picks
      add Retail 18 and Wholesale 9 (`reports/m13-sectors-shadow-2026-12-20.md`).
17. Planned (#142), not built. After the 2026-12-31 forward record (user, 2026-12-21): three data
    fixes found while reading the 2026-12-19 quarantine list. No shortlisted name (DINO, LPG, BLBD) is
    wrong because of them: every name below is quarantined. Each is its own test-first PR. (b) and (c) change the screen's method, so each
    needs a dated note, a live read-only diff and the user's yes before it is deployed.
    - (a) Suspect debt shown as if it were sound (vault only). 24 quarantined names have
      `stale_debt` or `missing_debt` with `tag_candidates`; the notes of 11 still print net cash (9 of
      them EV/EBIT) with no mark. ADTN shows debt $24.6M and net cash 7.3% while
      its 2026-09-30 10-Q lists $194.2M of convertible notes; LIF shows $5.2M and 10.3% against
      $312.0M. `none_found` needs the mark too: AN shows $555.0M (commercial paper only), and its
      2025-12-31 10-K has $3,704.8M in `LongTermDebtAndCapitalLeaseObligations` and $74.7M current.
      Mark those figures as unproved in the note and the Dashboard. M11's rule stands: a component
      line never joins the concept map and is never added up as total debt.
      First failing test: a `stale_debt` company's note marks net cash and EV/EBIT; a clean one does
      not.
    - (b) `stale_nci` when the balance sheet gives the answer. APA last tagged `MinorityInterest` at
      2025-09-30 ($898M), so EV counts $0 and the name is quarantined on that issue alone. Total
      equity less parent equity (`StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest`
      - `StockholdersEquity`) is $926M at 2026-09-30, and the same subtraction equals the tagged
      value at 2025-06-30 ($998M) and 2025-09-30. EV/EBIT would go from 3.9 to about 4.1, so APA
      would probably reach the shortlist. Use the difference only when both lines are in one filing
      at the balance-sheet date. Redeemable NCI is outside equity and stays as it is.
      Before building: compare the difference with the tagged value for every filer that has both,
      and list which `stale_nci` names (54 on 2026-12-07) would change status.
    - (c) Trust swaps counted as insider buys. PEP's $23.7M on 2026-10-14 (0001061272-26-000004,
      code P) is a director's revocable trust taking shares from irrevocable trusts the director
      set up, under a power to substitute assets. No share was bought in the market. The footnote filter in
      `_open_market_trade` drops offerings but not this. Rare: 12 officer or director filings of
      260,605 over all history, 7 issuers (a footnote text match, not yet read one by one).
      It also changes past months, so report the backtest months and picks that move.
      First failing tests: a P row with that footnote is not a buy; one whose footnote only names a
      trust as the holder still is; and one that only mentions an unexercised right to substitute trust
      property still is (Kirby, 0001140361-08-027740 line 0, $2,325,600). The footnote must say that
      the reported shares were acquired through that power.
    - Sources: the vault notes synced 2026-12-19; tag and Form 4 counts from the sealed copy 12-10b,
      read-only.
18. Before the 2026-12-31 forward record (user, 2026-12-23): ask again the same night for closes the
    provider left out. On 4 of the 7 sessions from 2026-12-15 to 12-23 the daily came back without
    many or most of them, with 0 errors, and `run forward` rightly refuses such a night, so one on a
    month-end loses that slot. The cause is not known, so a retry may not mend every such night.
    Done (#143, merged and deployed 2026-12-24; `cli._retry_missing_closes`): up to four more tries,
    stopping at 23:00. Its first night (12-24) had 9 closes missing, so it was not needed. It is untried
    on a thin night.
    - Likely cause (2026-12-24, moderate confidence): Yahoo's daily bars become available in groups, and
      some groups are incomplete at 21:00. The same companies recur: all 2,395 inferred missing on 12-17
      whose company number and ticker had not changed were missing again on 12-23. No raw reply was saved,
      so this is not proven (`~/edgar-obsidian-quant-checks/price-thin-cause-2026-12-24/REPORT.md`).
    - Two small Yahoo tests are approved for 12-28 to 12-30. One saves raw replies for two companies (at
      most 24 requests). The other asks for the last day only, for ten companies on the first thin night
      (at most 12), because users report that this returns closes the longer request leaves empty. Neither
      changes the nightly job.
19. Before that record (user, 2026-12-24): a second source for closes still missing after the retries.
    Built in draft #144 (`feat/price-backup-close`), off without a key. It only fills a missing close, marks
    its source and never overwrites a Yahoo close. The forward record's method is unchanged.
    - Merged only if, by 2026-12-30, all three hold; otherwise it stays out and the record runs without it:
      (1) permission, (2) a clean comparison over five past sessions, (3) Codex's review resolved.
    - Massive is out (user, 2026-12-27) and its code is removed: on the one session measured, 57 closes were still
      missing against 41 allowed. Of the 45 it left empty itself, 25 had no trade that day. No more requests go to it.
    - Candidate now: EODHD's free plan (user, 2026-12-28), one company per call.
      - Permission, condition (1): its terms (https://eodhd.com/financial-apis/terms-conditions, "Personal Use of
        Information", read 2026-12-28) say "Non-Professional Users are permitted to store, manipulate, and analyze the data
        for private, non-commercial purposes." They have no clause on indices, benchmarks or reference prices. Its storage
        help page says downloads may be kept after cancelling (read by the user, 2026-12-28). They prohibit displaying
        or redistributing the data, so no EODHD price goes into this public repository.
      - Its "No warranties" section says prices of stocks among others come from market makers, not exchanges, and may
        differ from the market price. So five closes Yahoo did send are checked every night first, and all must agree.
      - Limit: 20 calls a day, from midnight GMT, a 404 included. Five check, so at most 15 closes a night are filled.
        On 12-22 4,116 were missing and on 12-23 2,412, against 41 allowed: it can save only a night with 42 to 56
        missing. Its bulk request, the whole market at once, is not in the free plan.
      - Comparison, condition (2): clean, run 2026-12-28 with 20 calls. 20 companies, 10 of them drawn from those Yahoo left
        out on 12-23, over sessions 12-17 to 12-23: 100 of 100 closes agree with Yahoo's, none missing. The nightly rules would
        have filled 9 of those 10 for 12-23; the other did not trade. Not shown by it: whether EODHD has the closes the same
        evening (it was asked five days later), and a split (none in the sample). With 20 companies and no failure, up to about
        14% of companies could still fail (`~/edgar-obsidian-quant-checks/eodhd-backup-2026-12-28/REPORT.md`).
    - Tiingo is ruled out: its free plan may not store the data, and its terms prohibit using it to
      validate another dataset. Its saved prices were deleted on 2026-12-24.
20. After the 2026-12-31 record is saved and checked: the filing-language pilot. Question: when a company
    rewrites its Risk Factors more than others do, is its operating profit more likely to fall the next year
    than its financial statements predict? No stock price or return is used.
    - Plan draft 8 and its scripts are written. Codex reviewed drafts 1 to 4; Claude reviewed 5 to 7, which is
      not independent. The user approved the download (2026-12-24): SEC files only, to the external drive.
    - 300 random pairs come first. It stops if 5,000 pairs in all or 1,000 a year look out of reach.
    - Joining the text with outcomes needs a separate yes. 10-Ks filed 2021 to 2025 stay unread: they are for
      the repeat, under a new frozen plan, only after a pass.
    - Source: `~/edgar-obsidian-quant-checks/filing-language-2026-12-24/`.
21. Price history of companies that left (source chosen 2026-12-24; nothing bought). Sharadar, $299 a year,
    lists prices for 96 of 100 randomly drawn missing companies and 2,117 of all 2,286. These are the vendor's
    stated date ranges; the prices themselves are untested.
    - Buy only if the filing-language pilot and its repeat both pass, and with the user's yes. It would change
      the 2026-11-25 decision (no paid price data) and G4.
    - The 57% gap overstates the problem. Of the company-years without a price, 2012 to 2026, 22% are the real
      gap: a public value of $10 million or more and an exchange listing.
22. A record of why a company left (plan only, 2026-12-24). The closes are kept, but the reason, the last day
    and the payout are not stored, and a stock that moves to over-the-counter trading is no longer followed.
    Proposed: one `exits` table that is only added to, filled by the weekly job from Forms 25 and 15 and 8-Ks.
    Not before the 2026-12-31 record. It needs the user's yes to build and again to write to live.
23. A standard for new tests (written 2026-12-24). It applies to new tests only; the old backtest is not
    filtered or re-run. Test a business result before prices; state the smallest detectable effect first;
    match on industry, size, cheapness and past price swings; fix the cap on any single stock beforehand;
    log every test before it runs. The match on past price swings is Claude's addition to the user's rule.
    - Source for items 21 to 23: `~/edgar-obsidian-quant-checks/fix-missing-data-2026-12-24/` (PART-3 to 5).
24. Closed (2026-12-23): a test of insider buying alone. A price check found too many missing companies, and
    the one pilot of a 2014 start, with its rules frozen first, failed. No return for insider buyers was
    computed, so it says nothing for or against insider buying. It is not to be reopened, even with a
    source that covers the missing companies.
25. Fewer names in quarantine (user, 2026-12-24). 129 names were quarantined on 2026-12-24. For many the missing
    number cannot change the answer, or no source has it yet. Nothing here is merged before the 2026-12-31 record is
    saved and checked. Counts are from the 12-24 vault and the 2026-12-10 copy, and are estimates until each part's
    own before-and-after diff. Each part is its own test-first PR.
    - (a) Debt at zero (approved 2026-12-24, in build). Debt is never below zero. If EV/EBIT is at the limit or
      over it with no debt at all, the name fails whatever its debt is. About 22 names (LSTR is 21.8 with no debt).
    - (b) The listed share class alone (approved 2026-12-24, in build with (a)). If the listed class at its own
      cover count already puts EV/EBIT at the limit or over it, the name fails whatever the other classes are
      worth. About 7 names. The class comes from the symbol's own tag or its title on the same cover page.
    - (a) and (b) only move a name from quarantine to fail, so they cannot change the shortlist. Measured on the
      2026-12-10 copy as of 12-09: 123 quarantined become 92, 31 of them now fail, and no rank or issue changes.
    - (c) No annual figures stored: say so. For 23 names the stored facts have a 10-Q and no annual figures, so
      the inputs for a 12-month figure are unavailable. That does not show that no 10-K was filed: it can also be
      not loaded, or without the tags the screen reads. Show "no annual figures stored" in the note and the
      Dashboard, in a group of their own. Say that a first annual report is awaited only where the dated list of
      the company's filings shows it; the 22 that could be checked first filed in 2026. No status or rank
      changes. The issue clears when usable annual figures arrive. Keep a test of a company whose 10-K is in the
      filing ledger and has no usable facts.
    - (d) Foreign companies: a separate list, "annual reports only". 45 names are flagged `foreign_filer`; GRAB,
      JBS and AUNA have the same gaps without the flag, so check their forms first. No status changes. Reading
      IFRS tags is not planned: 15 of the 45 have 2025 IFRS figures stored, but those are past the 200-day limit,
      and the SEC feed has no newer interim figures for any of the 45. Currency and depositary-share ratios
      would also need handling. Look again when the 2026 annual reports arrive, about April 2027.
    - (e) Debt read by hand. Five names could still pass: AN, BBW, LOVE, CAL and CRMD. Read each balance
      sheet and debt note, and store the total with its filing and period, as M11 2d did for LPG's vessel
      spending. A value counts only for the filing it came from, so it is read again after every 10-Q and 10-K.
      This can add a name to the shortlist, and so to the forward record's picks: it needs a dated note, a live
      read-only diff and the user's yes before it is deployed.
    - (f) Shares the cover count leaves out (a shortlisted name, found 2026-12-24). BLBD's market cap uses the
      31,320,676 shares on its cover. Its balance sheet also has 2,702,180 exchangeable shares issued for Micro
      Bird. With them EV/EBIT is about 5.8, not 5.3: still under 6, but close. Before building: read the exchange
      terms, and count how many screened names have exchangeable shares or units outside the cover count. It
      changes the screen's market cap, so it needs the same note, diff and yes as (e).
    - (g) Turn the December 26 saved-screen filing reviews into repeatable checks (user, 2026-12-26).
      Start with PEP's `stale_financials` blocker. Its 10-Q (0000077476-26-000048) has matched 252-day
      year-to-date figures ending 2026-09-05 and 2025-09-06. The current period classifier leaves both out
      of the trailing-year calculation. Test a fiscal-year-aligned bridge against those exact periods and
      the saved FY2025 10-K (0000077476-26-000007). Check operating profit, operating cash flow and capex on
      the same basis. Reject an unmatched span or one that starts mid-year. Count the other issuers affected
      before proposing a general change. PEP's insider-trade issue remains under 17(c).
      - Next, carry the AN and APA evidence into the existing items. Under (e), AN's 2026-09-30 balance
        sheet shows $4.344B of recourse borrowings, including the $555M commercial paper used by the
        screen, and $2.587B of nonrecourse debt. Reconcile the debt note and vehicle floorplan obligations
        before proposing a filing-specific total. Under 17(b), reconcile APA's implied $926M of
        noncontrolling interest to the same-date equity presentation and check redeemable interests separately.
      - Keep AEBI, HUBS, SONO, CAT and LSTR in the filing-review queue. Add a case here when its remaining
        evidence supports a repeatable check with a testable rule.
      - Acceptance: use the December 26 saved snapshot and filing facts. For each proposed fix, show a failing
        test, affected issuer counts, and a before-and-after diff naming every change in an issue, status or
        shortlist entry with its filing and period. Verify the unaffected cases still agree. Keep the
        December 31 forward record on its locked method and use the existing review and approval steps for
        any later screen change.
    - About 28 names have several unrelated problems and stay in quarantine.
26. M14, a market-wide signal lab (user, 2026-12-27). Plan reviewed, resolved and merged in #155 (see `### M14`). Stage 0
    only: build after the 2026-12-31 record is saved and checked and the user says yes; the reference-data download
    needs its own yes. It changes no screen filter, status, rank, shortlist or forward-record method.

Each needs the user's yes separately, at any point in the order:
- deploying merged work (standing yes since 2026-12-03 for reviewed merges);
- live data loads: `fetch-factors` done 2026-12-04; `ingest 13f`, `ingest 13dg`, the `ingest 144`
  catch-up and `ingest nt8k-index` done 2026-12-05, with the 5xx retries on 2026-12-06;
- a monthly schedule for M13's forward record: done (#85, installed 2026-12-04);
- whether the screen stays a 2-3 name watchlist or the "about 20 names" outcome is revisited.
  Decided (user, 2026-12-08): it stays 2-3 names. The count is not the problem: the wider variants
  did worse (`value`, 13.4 picks, 0.4%; `insider_fcf`, 60.5 picks, 2.2%). The picks are a research
  list, not a buy list, until both of these land: the forward record from 2026-12-31 (the only
  out-of-sample test; a year or more of months) and the survivorship correction (item 9). Why (the
  step 5 report of record, 2026-12-09; the decision quoted an earlier baseline: E 16.3%, -0.3% to
  43.3%, H 51.3%, 5.6% CAGR, 99 of 177 months): the M13 default's E is 16.8% with a 95% interval of
  -0.1% to 44.1%, H is 52.0%, the monthly strategy made 6.1% CAGR against the universe's 9.5% (picks
  on 90 of 178 months), and 57.2% of active filers have no price on the average date.
  Status 2026-12-20: the survivorship correction landed (survives, 2026-12-19; item 9). The forward
  record is 36 fixed month-ends from 2026-12-31, read no earlier than 2030-11-30; only an "Agrees"
  reading can end the research-only status (`reports/m13-forward-criteria-2026-12-20.md`).

CI: the job limit is 60 minutes (#114, 2026-12-08; 40 from #83 cut #113 and #26 at 90%). Main 3ed09ae
ran 1,438 tests in 34m40s; #15 took 37m37s.

## Risks and open questions

| Risk | Impact | Mitigation |
|---|---|---|
| yfinance is unofficial and can break or rate-limit | No prices, no screen | One loader; a same-night retry (#143); a second source in draft (#144) |
| Survivorship bias from missing delisted prices | Backtest can look better or worse than reality: picks and benchmark both lack delisted names (M13 run) | Report the gap. Correction (item 9, report of record 2026-12-19): survives as an issuer-level sensitivity; E 16.8% becomes 12.4% (central, -0.2% to 33.5%) and 9.8% (low, -3.4% to 31.8%); 0 of 69 shadow picks have timely common-class proof |
| 10b5-1 XML element unconfirmed | Plan trades counted as conviction | Verify on real filings in M3; footnote check stays as backup |
| Multi-class share counts unreliable in companyfacts | Wrong market cap | Flag multi-class filers; manual check for shortlisted ones |
| Filer tagging errors | Silent bad ratios | Quarantine rules plus accession-level traceability |
| SEC blocks traffic | Ingestion stops | Real contact in User-Agent, 8 req/s, backoff on 403 |
| Yahoo leaves out many closes on a month-end night | That forward slot is lost for good | Order items 18 and 19; the 1% limit and the schedule do not change |
| yfinance / Yahoo data is personal-use only | Licence limits sharing results | Keep personal; no paid prices unless Order item 21's condition is met |
| New sources leak future data (13F quarter end, FINRA settlement date, recomputed factor files) | Backtest looks better than reality | M12 known-at date rule; snapshots for recomputed files |
| Licence-restricted series (ICE HY OAS, FINRA non-commercial) | Cannot store or redistribute | Live display only; licence recorded per source |
