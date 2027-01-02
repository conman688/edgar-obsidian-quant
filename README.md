# edgar-obsidian-quant

Local-first equity research pipeline. Screens SEC filings for cheap, out-of-favour
companies with insider buying, and writes linked notes into an Obsidian vault.
No paid data or LLM API required.

## Setup

```bash
uv sync
uv run pytest
```

## Load SEC data

```bash
cp .env.example .env        # then put your name and email in SEC_USER_AGENT
uv run --env-file .env python -m src.cli ingest all
uv run python -m src.cli stats
uv run python -m src.cli facts AAPL revenue --as-of 2024-06-30
```

`ingest all` downloads the ticker map, `submissions.zip` (company profiles, SIC codes),
`companyfacts.zip` (all XBRL financials) and daily prices. Re-running skips anything SEC
has not changed. Raw zips are deleted after loading unless `--keep-raw` is passed.

`ingest prices` loads daily closes, volume, splits and dividends from Yahoo Finance
(via yfinance, unofficial) for non-financial NYSE and Nasdaq companies from 2010
(`--include-otc` adds OTC names, `--ticker` limits to given tickers). Yahoo adjusts
history for later splits; the loader stores raw values as printed on the day, so they
line up with as-filed share counts. Re-running fetches only the last week onward.

`ingest form4` loads insider trades (Form 4 and 4/A, stock rows only). Quarters SEC has
published as Insider Transactions Data Sets load from one zip each, for every issuer.
SEC publishes them a quarter or more late, so the rest come from the quarterly form index:
each filing's XML is fetched, for priced companies only. A per-filing ledger keeps the two
paths from loading a filing twice, and both produce identical rows for the same filing.
Default range is two years back (`--since 2024q4` to change). The backtest needs history from
2011q4: `ingest form4 --since 2011q4` loads 52 more quarters (5.9M rows, +1.2 GB of database,
about 10 minutes). Data sets before 2023 have no 10b5-1 checkbox; only plan footnotes mark those.
Amendments (4/A) replace the filing they amend only from the day they were filed.

## Read the data

For a person or any LLM with a terminal, from the main project folder. Nothing here can change the database:

```bash
uv run python -m src.cli query --tables                    # every table and its columns
uv run python -m src.cli query "SELECT ..." --limit 50     # one DuckDB statement, answered as CSV
uv run python -m src.cli facts LPG ebit                    # one figure over time, with its filing
```

`query`, `facts`, `stats` and `screen` open the database read-only (`src/reader.py`), with no way to files, the network or
settings, for at most 90 seconds from opening to closing (a read that is stuck then ends itself within 10 more). One read at a time: while another read is open, or a scheduled run is going or waiting, they answer "try again
later"; a run that starts during a read waits for it, and no new read starts before it. Use these, never `duckdb.connect` on `data/edgar.duckdb`: DuckDB's own lock would make the nightly run fail.

Before trusting a query of your own:
- `xbrl_facts` holds every version of every figure ever filed. Use `facts`, which picks the one known on a date.
- `prices.close_raw` is as printed that day. Divide by `split_factor(cik, price_date)` for today's share basis.
- `form4_transactions` holds superseded filings too. Use `form4_effective(DATE '2026-12-24')`, and `txn_code = 'P'` for purchases.
- For what the screen concluded, read the company's note in the vault. `screen` works it all out again, in about 40 s.
- `filing_sections` (10-K text) is refused: text filed from 2021 to 2025 is held back for the filing-language test.

## Screen

```bash
uv run python -m src.cli screen --as-of 2026-11-02            # default filters
uv run python -m src.cli screen --min-drawdown 0.3 --max-ev-ebit 10 --trace
```

Ranks priced, non-financial companies (an issuer with no SIC code that reports investment-company
figures, such as a BDC's NAV per share, counts as financial) on four filters: trailing FCF > 0 (operating cash flow less
capex and capitalized software), EV/EBIT < 6 (EV = market cap + debt - cash + noncontrolling
interest, equity and redeemable), net
debt <= 25% of market cap, and a cluster buy by insiders known within 90 days. A drawdown rule
(`--min-drawdown 0.5`: at least 50% below the 52-week high) is available but off by default;
the backtest found it worked only after 2020. Every input is point-in-time. Each company gets a status:

- `shortlist`: passes every filter on clean data. Ranked by EV/EBIT, cheapest first.
- `quarantine`: no filter fails, but an input is missing or suspect (`issues`). Never ranked.
- The insider filter fails only when Form 4 is complete for its 90-day window (`form4_known`): every
  quarter read after the dates it covers, through the day before the screen date, and no indexed
  filing of a priced company left unloaded in the window. Otherwise it is unknown and the row is
  quarantined with the issue `form4_unknown`; a cluster buy found still passes. A Form 4 skipped
  for having no ownership XML was never read, so it does not count as proof of no buy.
- `fail`: some filter fails on inputs with no issue (`failed_filters` says which). A filter that
  fails only on a suspect input of its own (a stale share count under the debt filter, a mixed
  capex bridge under FCF) is not a verified failure: it is listed in `suspect_failed_filters`, and
  without another verified failure the row is quarantined. EBIT at or below zero fails EV/EBIT
  whatever the market value, so only EBIT's own issues make that failure suspect. An unknown debt or
  share class can also leave no way to pass: `ev_ebit_floor` is EV/EBIT with doubted debt at zero and,
  when the classes are not verified, only the listed class's own count. At or over the limit there, the
  row is a verified fail (LSTR: over 20 with no debt at all). Any other suspect input leaves no floor.

Issues: `missing_*` / `stale_*` (shares, cash, debt, balance sheet, financials older than
200 days or older than the newest balance-sheet item), `fcf_period_mismatch` (cash flow and
capex, or capitalized software reported in the last year, from different periods: FCF is then
unknown, never priced from the older leg), `capex_scope_unclear` (`PaymentsToAcquireAssetsInvestingActivities`
reported in the last year, other than equal to the capex line for the same period: some filers tag software or acquisitions
with it, so it is never capex, but the FCF scope is unknown), `mixed_ebit_tags` / `mixed_fcf_tags` (a TTM bridge mixing
ladder tags), `debt_sources_disagree` (total and current + noncurrent differ by over 10%;
the larger is used), `debt_scope_unproved` (debt read through `DebtAndCapitalLeaseObligations`,
`LongTermNotesPayable` or `NotesPayableCurrent`, whose scope a filer may not match: UPBD's is
its facilities only; it blocks a pass, never a failure, since a partial read is a lower bound), `stale_debt` also when a debt line over 5% of debt, reported in the
last 400 days, is missing from the newest balance sheet, `stale_nci` (nonzero noncontrolling
interest reported in the last 400 days, missing from the newest balance sheet; a redeemable
class line counts unless the redeemable total is current), `share_jump` (>40% share change in a
year: missed split or M&A), `foreign_filer` (20-F/40-F: ADS price vs ordinary shares),
`implausible_shares` (under 1,000 shares or a market cap under $1M: a typo or stub count), `one_class_shares` (market cap from a balance-sheet count, not the cover count: one class of a multi-class filer can price the company far too low), `multi_class_unverified` (M11 2b: the latest 10-K or 10-Q tags cover counts per share class, and neither proved case applies, so no market cap is computed; the counts are shown as `cover_classes` for manual review), `nonpositive_ev` (EV at or below zero, which would pass EV/EBIT trivially), `priced_security_not_common` (the priced symbol is preferred stock, notes or warrants on the company's own cover page: `ingest securities`, manual), `priced_security_conflict` (the cover lists the priced symbol as two kinds of security), `stale_price`, `price_feed_stale` (the newest close of any company is older than the expected session: the latest weekday on or before the screen date that is not an NYSE holiday, from `src/db/calendar.py`), `ticker_change` (the last year's prices were priced under more than one ticker, which may be two securities; journal and backtest returns across a ticker change are unknown), `held_source_action` (a source dividend or split dated before a renamed symbol's first close, where history was already stored, is held in `price_actions_held` instead of being stored: it cannot be tied to either security; returns across it are unknown). Flags, shown but not blocking: `multi_class_risk` (no cover-page share
count, so a class count or nothing), `ebit_is_pretax` (pre-tax income stands in for EBIT).

The terminal shows the shortlist and quarantine; `--trace` prints the tag, period and
accession numbers behind each number. Every company, with all metrics, issues, sources and
Form 4 accessions, is written to `data/screens/screen-<as_of>.parquet`; the filters used are
in the file metadata. A full screen takes about 9 s.

## Backtest

```bash
uv run python -m src.cli backtest --start 2012-01-31          # about 45 min first time, 1 min after
```

Asks whether the screen picked stocks that beat the market they were picked from. On every
month end since 2012 it rebuilds the screen's inputs as first reported and known on that date,
then measures 1, 3, 6 and 12-month total returns (splits adjusted, dividends added) of the
picks against the equal-weight average of every company the screen looked at. Costs are 50 bps
each way (`--cost-bps`). It compares filter variants (`VARIANTS` in `src/backtest.py`) and reports
excess return, hit rate, a one-month-holding strategy's CAGR, drawdown and turnover, and whether
a variant worked in both halves of the period.

Monthly snapshots are cached in `data/backtest/` with a fingerprint of the data and SQL, so a
rerun recomputes only what changed. The report goes to `reports/backtest-<date>.md` and to the
vault's `Reports/` folder.

Factor attribution (M12):

```bash
uv run python -m src.cli fetch-factors        # French, q5 and AQR files to data/factors/<today>/
```

The report then regresses each variant's monthly strategy (after costs) on CAPM, FF3,
FF5+momentum, q5 and FF5+momentum+QMJ+BAB, using the newest snapshot (`--factors` picks another).
An April 30 entry is explained by May's factors. It shows alpha and loadings for strategy minus
RF (invested months only) and for strategy minus universe. The factor files only explain past
returns; they never feed the screen.

Safeguards and limits:
- Leak check: the whole run is repeated with numbers visible from their period end, weeks
  before filing. That version must score better, or the harness cannot tell look-ahead from skill.
- Only names closing at $1 or more count; a 10x one-day jump is a broken price series and the
  return across it is left out.
- Survivorship: free prices exist only for companies listed today. On an average date 57% of
  active non-financial filers have no price (mostly later delisted). The picks and the benchmark
  both lack them, so the bias can go either way and the gap bounds no result. M13 item 9's
  correction (`reports/m13-survivorship-2026-12-19.md`) gives a sensitivity range, not the true return.
- Tickers are today's. SIC codes (the financial exclusion) are today's by default. `--sic as_of`
  reads the FSN `sub` SIC known each month, dated by its zip's publication (none before
  2020-12-22, SEC's oldest Last-Modified); `--sic as_filed` dates the same readings by their
  filing. In both, a company with no reading yet is excluded and counted each month.
- Issuer lineage (`--lineage`, M13 item 3): after a reviewed succession (`src/db/lineage.py`), the
  successor reads its predecessor's facts. Before it, today's ticker map stores the shared price
  history under the successor's CIK (XOM under 2115436, GOOGL under 1652044). With a filing quote
  that the class traded as that series (`continuity_from`), a lineage run copies the series,
  splits and dividends to the predecessor, in temp views only (`price_lineage`). One CIK per date
  is in the screen: the predecessor before `active_from`, the successor from it.

## Obsidian vault

```bash
uv run --env-file .env python -m src.cli sync-vault --as-of 2026-11-03   # vault: EOQ_VAULT_DIR
```

Writes the screen into the vault: `Companies/` (shortlisted and quarantined names, plus any
company that already has a note), `Executives/` (one note per insider, by SEC owner CIK, other
spellings as aliases), `Events/` (one note per Form 4 purchase), `Filings/` (every filing a
number came from, with an EDGAR link), `Journal/` (decision notes, below; never written by a
sync), `Dashboard.md` with Dataview tables (shortlist, quarantine, new insider buys, reviews
due; needs the Dataview plugin) and a then-vs-now table of decisions, and `Quarantine.md`: for each
quarantined company the number to read by hand and the filing that should have it. Where one number
is all that is missing it also gives the values that would pass the screen's EV and debt limits (total debt, or a
market cap of all classes together, beside the screen's least count of 1,000 shares), or says that none would (`src/settle.py`). Reading one there changes nothing in the screen. Each company note also
lists a year of officer and director sales (10b5-1 plan, discretionary or routine, with EDGAR
links), the window's net insider flow, and `signals` (`cluster_sell`: two or more discretionary
sellers; `buy_while_peers_sell`: a cluster buy while another insider sells). These are for
reading only and never change status or rank. A section "8-K events" lists Forms 8-K and
8-K/A with Item 4.02 (non-reliance), 4.01 (auditor change), 2.06 (impairment) or 3.01 (listing
notice) in the last year and 5.02 (any director or officer change) in the last 90 days, each a
signal too, plus the date of the last results 8-K (Item 2.02). `ingest companies` stores them
from the same `submissions.zip`, so they refresh on Saturdays. The same section gives the NT 10-K
/ NT 10-Q late-filing notices of the last 2 years (signal `late_filing` for one in the last 90
days), from the same archive. A "Short interest" line gives
FINRA's newest known cycle: short shares as a share of shares outstanding (signal
`high_short_interest` at 10% or more) and days to cover. An "Institutional holders (13F)" line
gives the newest quarter past its filing deadline: managers reporting a position, their shares as
a share of shares outstanding, and how many managers that filed both quarters started or stopped
reporting one. `ingest 13f` loads it by hand; it is not scheduled. An "Insider stake" section gives the
officer or director holding the most shares (`top_insider_stake`, with holder, title and filing date):
direct and indirect shares from that holder's newest Form 4 filing day, on the price date's split
basis, as a share of shares outstanding. Only the newest filing day counts: a trust closed since
never files a zero row. Holders with no Form 4 in 2 years, and 10% owners that are not officers or
directors, are left out. NULL means unknown, never 0: Form 3 is not loaded, so an insider who has
not traded since the IPO has no row. No share is given for a holding in one share class
(`share_class`) or an untrusted share count (`untrusted_shares`: missing, stale, jumped, a 20-F/40-F
count, a typo count, one class's balance-sheet count, or classes counted but not priced, the same list
the market-cap gates read); above 100% is shown and flagged.
Informational: it never changes a filter, status or rank. A "5% holders (13D/13G)" line
counts the filers whose latest Schedule 13D or 13G, filed by the sync date, reports 5% or more,
with the largest 13D holder (signal `new_13d` for an initial 13D in the last 90 days). An initial
filing with no readable percent still counts (it is filed only above 5%); a holder whose latest
amendment has no readable percent is neither counted nor dropped but named in `stakes_unread`. `ingest 13dg`
loads it by hand (XML schedules from 2024-12-18, legacy 13D text from 2001); it is not scheduled.
A "Form 144 notices" line sums the notices of proposed sales filed in the 90 days to the sync
date: sellers, proposed value, the part under a 10b5-1 plan, and (signal `form144_pending`) the
part filed in the last 10 days, outside a plan, with no Form 4 sale by that seller yet. A notice
whose value is more than 10 times (or under a tenth of) its units at the last close in the 30 days
to its filing, or with no such close, is left out of every amount and named as left out (about 1%
of notices; one states $4.1B for 12,000 shares). `ingest 144` loads it by hand (XML notices from
2023q2); it is not scheduled.
A "Going concern" section reads the latest 10-K or 10-KT filed in the 450 days to the sync date
(signal `going_concern` when a sentence says substantial doubt exists about the company's ability
to continue as a going concern, quoted in the note), from SEC's Financial Statement and Notes
zips. `ingest fsn` loads them by hand (about 28 GB the first time, then one zip a month); it is
not scheduled.
`Sources/` holds one note per added
data source with its terms and known-at rule. The dashboard's "Macro" line gives the 10y-2y
Treasury spread, NFCI, VIX, VIX9D/VIX and VVIX as known on the sync date, with regime labels
`curve_inverted` (spread < 0), `tight_financial_conditions` (NFCI > 0) and `vol_backwardation`
(VIX9D/VIX > 1 on the same trade date); it never changes the screen.

Notes are found by the `cik` in their frontmatter, so renaming one is safe. Only the
`AUTO-GENERATED` block and the auto frontmatter keys change; your own keys, comments and text
outside the block are kept. A file is written only if its content changes: syncing the same
date twice writes nothing. First sync on 2026-11-03: 762 notes in 10 s.

```bash
uv run --env-file .env python -m src.cli fetch-text --as-of 2026-11-03   # before sync-vault
```

`fetch-text` downloads the latest two 10-Ks of each company the vault shows and keeps only
Item 1A (Risk Factors) in `filing_sections`; each filing is downloaded once. The company note
then lists the sentences that are new or removed against the prior 10-K (numbers and dates are
masked, below 0.8 similarity counts as new), and forensics from facts already loaded: buybacks,
acquisitions and impairments of the latest fiscal year, the debt maturity schedule, and flags
`debt_wall` (due within 2 years above cash), `acquisitive` (10% of market cap),
`impairment` (5% of market cap, one line: goodwill, or the largest of 13 other us-gaap impairment
lines, never their sum since they overlap). Flags are for checking by hand; they do not change the screen.
A value with no tag for the year is not read as 0: the note lists that check as not checked
(`forensic_unknown`), since a year may have none or tag it under a concept not read here.
`acquisitive` and `impairment` are also not checked when the market cap itself is untrusted (a share
count or quote issue other than an old quote): FOXA's two counted classes left a 2019 count of 1
share, a $68 market cap against which every line was large. The note names the issue.

Company-specific capex (M11 Phase 2d): companyfacts carries no filer taxonomy, so a capex total a
filer tags only with its own element is missing. `extension_facts` holds reviewed rows only
(`EXTENSION_FACT_SEED` in `src/db/schema.py`, loaded on connect), and the capex concept reads them
beside `xbrl_facts`, from each row's filing date. Today: LPG's
`lpg:PaymentsForVesselsUnderConstruction` for the FY to 2026-03-31 and the YTDs to 2025-09-30 and
2026-09-30, the four filing/period pairs whose cash-flow statements show it as the only capex
outflow of a complete investing section (evidence in `tests/fixtures/m11/extension`). A later
filing adds nothing until it is reviewed the same way.

`fetch-text` also reads cover shares per class (M11 Phase 2b) for each quarantined name whose
share issue has the Phase 1 reason `no_cover_count`: `index.json`, then the filing's one
`*_htm.xml`, from the latest 10-K or 10-Q filed by the date (ledger `quarantine_checks`, family
`m11_cover`; facts in `cover_shares`). Each `dei:EntityCommonStockSharesOutstanding` in a
`StatementClassOfStockAxis` context is a class count. A class count that cannot be used (another
dimension beside the class, no instant, a value that is not a count of zero or more) makes the read
`invalid`: final, never read by the screen, so the name stays `missing_shares`. A read counts only for the latest 10-K or
10-Q filed by the date, and only with counts dated by then and within a week of the filing. The
screen computes a market cap from it only when one class is counted (a class with 0 shares adds
nothing) and the filing tags one symbol, the priced ticker, in no class context or that class's
own (a symbol in a class context keeps that class, whatever other dimensions it has). Pricing every class at its own close waits for secondary tickers. Otherwise the name gets
`multi_class_unverified`. A resolution counts from the next screen (one week of lag in the weekly
job). A document read once in a run is not fetched again by another reader in that run.

`fetch-text` also tries to confirm debt is zero (M11 Phase 2c) for each quarantined name whose
`missing_debt` or `stale_debt` has the Phase 1 reason `none_found` or `tag_candidates`. It reads the
latest 10-K or 10-Q filed by the date: `index.json`, `FilingSummary.xml` (the one consolidated
balance-sheet report), that R page and the instance. The ledger is `quarantine_checks`, family
`m11_balance_sheet`; proofs go in `debt_zero`. Debt is 0 only when the page has a column dated the
screen's `bs_date`. Every liability row of that column, from `Assets` to the `Liabilities` total,
must be a us-gaap element on a fixed non-debt list (payables, accruals, compensation, taxes,
deferred revenue, operating leases, dividends payable). The rows must reconcile to `Liabilities`,
and each subtotal's rows to it, within 0.5 x 10^(-decimals) per fact. Any other row keeps the
quarantine and is named in the ledger as a candidate: "other liabilities", "accrued and other" (by
element, or by a label with "other" on a listed element), an extension element or a debt-like
element. So does a row the page shows in that column with no fact there, and a fact not in the
page's currency. So do a fact only in a dimensioned context and a fact
with no `decimals`. The screen uses a proof only for that filing and column; a newer 10-K or 10-Q
ends it. It never replaces debt reported at `bs_date`.

`fetch-text` also reads each of those 10-Ks' related-party note
(`us-gaap:RelatedPartyTransactionsDisclosureTextBlock`) from its XBRL instance: `index.json`
to find the one `*_htm.xml`, then the instance (section `fn_related_party`, its own ledger). Only
the filer's own, non-dimensional block ending on `dei:DocumentPeriodEndDate` counts. The company
note's "Related parties" section shows it (10-K only), the new and removed sentences against the
prior 10-K as candidates to read, and the full text folded; frontmatter `related_party_new`. A
10-K without the tag is "no related-party note tagged", never "no dealings"; a note found only in
other contexts, or two different current notes, is shown as not uniquely identified; an
instance that could not be read is retried next run and listed in the health warnings.
Informational only: it never changes status, rank or the shortlist.

### Decision journal

Before a decision, go through [SHORTLIST-QUESTIONS.md](SHORTLIST-QUESTIONS.md): what to ask about a shortlisted company,
and how an LLM should answer. `CLAUDE.md` and `AGENTS.md` point to it.

```bash
uv run --env-file .env python -m src.cli journal DINO              # --as-of DATE, --review-days 90
```

Creates `Journal/DINO-YYYY-MM-DD.md`: sections for the thesis, what the market believes, why it
is wrong, kill criteria, position size and the review, frontmatter keys `decision`,
`position_size`, `thesis`, `review_date` (90 days on by default) for you to fill in, and the
company's screen row on that date frozen under `snapshot` (status, rank, EV/EBIT, FCF yield, net
cash, raw close and its date, issues, filters). The note is never rewritten: `journal` refuses a
note that exists, and `sync-vault` does not write in `Journal/`. A journaled company keeps its
company note updated even after it leaves the screen.

The dashboard sets each snapshot decided on or before the sync date against the screen on that
date: status, EV/EBIT, FCF yield, net cash, price change and total return from the snapshot's
close (splits adjusted; dividends that went ex after the decision date added). If a dividend
went ex between that close and the decision, the total return shows "-". "Reviews due" lists notes whose `review_date` has passed.

### Tone

The note also shows the share of Risk Factors words on the Loughran-McDonald negative,
litigious and uncertainty lists, this 10-K against the prior one (frontmatter
`tone_negative_change` etc., in share points). The word lists are free for academic research;
commercial use needs a licence from the authors. They are not in the repository: download
`Loughran-McDonald_MasterDictionary_1993-2025.csv` from
https://sraf.nd.edu/loughranmcdonald-master-dictionary/ into `data/lm/` (or set `EOQ_LM_DICT`).
Without the file, notes say the lists are not installed.

## Operations

```bash
uv run --env-file .env python -m src.cli run weekly    # backup, ingest all, screen, fetch-text, sync-vault
uv run --env-file .env python -m src.cli run daily     # Form 4, prices (both strict), facts-daily, then sync-vault
uv run --env-file .env python -m src.cli run forward   # M13 step 6, only on a forward month-end
uv run --env-file .env python -m src.cli backup        # the backup step alone
uv run python -m src.cli schedule                      # launchd files in data/launchd (not installed)
```

A run takes a lock (`data/.run.lock`), so two runs never overlap, and stops at the first step
that fails. Every load keeps a ledger, so the next run picks up where it stopped: a run killed
mid-way refetches at most the batch it was writing. Each run adds a row to `run_log` and writes
a health report (stdout, and `Reports/Health.md` in the vault). The report lists step results,
row counts against the previous run, and warnings for: a step that failed, a table that shrank,
failed Form 4 or price ledger entries, a stale latest price (more than 4 days old after a run
that refreshed prices; more than 8 on a daily without a vault, which does not), SEC throttling, and a
backup that did not happen. Right after a price refresh it also counts how many of the
refreshed companies have a close under their current ticker for the expected session, and warns when
more than 1% do not: the provider can answer for every company and still leave that session out
(2026-12-17: 2,412 of 4,177). The count is saved with the step in `run_log`.

The weekday daily republishes the dashboard on that day's closes. It runs `ingest form4
--strict`, then `ingest prices --strict`. Each fails its step if any filing or company failed;
the failures stay in their ledger (`form4_filings`, `price_status`) and are retried next run.
A provider outage ends the daily's price step after 3 batches in a row fail whole (each after
its own retries, about 10 minutes in all); the rest are not attempted and keep their stored
closes. The weekly and a standalone `ingest prices` still try every batch.
When the provider answers but leaves the session out for more than 1% of the companies
(2026-12-15, 12-17, 12-22 and 12-23), the strict price step waits and asks again for the missing ones
only, up to 4 times (after 10, 20, 30 and 30 minutes), and stops once 1% or fewer are missing, or at
23:00 whatever the provider is doing (a reply that comes later is not used). Such a daily can end at about 23:05 instead of 21:10; it holds
the run lock and the database until then, and publishes on what it has. A retry only adds: its answer
is stored only if it has the session's close and every stored day, dividend and split of its window, and
no close that is zero, negative or infinite. One that fails does not fail the step, and Health counts what
is still missing; a stored close like that counts as missing there and for the month-end record. A run that starts before the
session's 16:00 New York close does not wait.
Only after both are complete does it run `sync-vault`, which recomputes the screen. A failed step
stops the run, so the vault keeps the previous dashboard. On a market holiday the provider has no
new close and the dashboard uses the last one. Without `EOQ_VAULT_DIR` the daily is what it
was before it published: `ingest form4` alone, without `--strict` (failures warn and are retried)
and without a price fetch. Tickers, company profiles, XBRL facts, 10-K text and the dated screen Parquet
(`data/screens/`) refresh only on Saturday's weekly. The dashboard shows the newest dated close,
Form 4 and XBRL fact in the database (across all companies, not a coverage claim), and each
company note keeps its own close date (`price_date`) and sources. The screen's freshness rules
apply as on any day: a close more than 7 days old quarantines the company (`stale_price`).
Journal notes are never rewritten.

Phone alerts (`src/alerts.py`) are off until `.env` has `EOQ_ALERT_LIST="Quant alerts"`. After a scheduled run
the Mac then adds one reminder to that list in its Reminders app, and iCloud shows it on the phone; the Mac and
the phone must share an iCloud account with Reminders on. An alert says when a run failed, crashed or did not
start, when more than 1% of the companies have no close for the session, when the published shortlist changes,
and when 3 or more insiders of a screened company have bought $1M or more in 30 days. The weekly always sends
one, so a Saturday without an alert means the alerts or the runs have stopped: a Mac that is off cannot say so.
An alert never changes a run or its exit code. One that could not be sent is printed in the log, and its
news goes out with the next run (`data/alerts.json` holds what was last told). To set it up, add the line to
`.env`, then start the forward job on any day that is not a month-end, and allow access to Reminders when the
Mac asks:

```bash
launchctl kickstart gui/$(id -u)/com.edgar-obsidian-quant.forward
```

The phone should show "Phone alerts are on." within a few minutes; if not, read `data/logs/forward.log`.

Backups: set `EOQ_BACKUP_DIR` to a folder on another disk, for example
`/Volumes/External/edgar-obsidian-quant-backups`. The weekly run copies the database there as
`edgar-YYYY-MM-DD.duckdb` and checks the copy (it opens and has the same number of loaded
filings). Then it deletes all but the newest 4 files with that name pattern. It never deletes
any other file, and never creates the folder. If the folder is missing (drive unplugged), on
the database's own disk, or the disk has too little room, the backup is skipped and the health
report says so. The rest of the run goes ahead.

Daily facts (M12 item 11, `ingest facts-daily`, a step of `run daily` before sync-vault): the EDGAR
daily company index (`company.YYYYMMDD.idx`; SEC published no daily form index after 2026-12-04) of
each open business day lists the periodic filings (the loader's forms); each
company with a filing not yet loaded gets one companyfacts API request, and only those accessions
are loaded, never replacing one. A day stays open until read on a later run; what a 10-minute
budget or 3 consecutive SEC refusals leave undone stays pending (`facts_pending`) and is a health
warning, and the step never stops the publish. A row's form is read at the Form Type column, where
SEC pads every company name to; a row that does not line up and names a loader form leaves the day
`error`. The weekly bulk still loads everything; it replaces
a daily-loaded accession only when its Last-Modified is later than that accession's last trusted
instant (`loaded_filings.ordered_at`), and a refused replacement is a warning (`facts_refused`).

Scheduling: `schedule` writes three launchd agents: weekly on Saturday at 07:00, daily on weekdays
at 21:00, forward every day at 22:30 (a month-end can fall on a weekend). All run under
`caffeinate`, and a run missed while the Mac sleeps starts when it wakes. `run forward` does nothing
except on a forward month-end (M13 step 6, from 2026-12-31). There it reads the month-end's market
session: the latest weekday on or before it that is not an NYSE holiday (Friday for a Sunday
month-end). It needs that session's daily run, the last since then, finished ok, and closes dated
that session. Then it copies the live file under the run lock (refusing a file with a `.wal`) to a
`.part` file, checks the copy, and renames it to `data/m13-forward/edgar-<date>.duckdb`, read-only.
It records the month-end from the copy as `m13-forward` does, in `reports/forward/<date>.json`. A
record that failed after the copy is finished from that copy by a second run the same day; an
existing record is never replaced. A record is written only on its day, so a forward run that starts
after midnight records nothing. Install them with the `launchctl bootstrap` commands that `schedule` prints. Logs go to
`data/logs/`. The jobs run the code checked out in this folder: keep `main` checked out here and
do branch work in a separate worktree. GitHub Actions runs the tests on every push (`.github/workflows/tests.yml`).

## First full load

First full load (2026-11-02, 8 GB MacBook):

| Step | Download | Load | Result |
|---|---|---|---|
| tickers | 1 request | 4 s | 10,410 tickers |
| companies | 1.6 GB | 2.8 min | 75,242 company profiles |
| facts | 1.4 GB | 10 min | 17,087 companies, 123.6M facts, 424k filings |
| prices (first) | Yahoo, 4,184 tickers | 6.1 min | 11.2M daily rows from 2010, 2,823 splits |
| prices (refresh) | last week only | 3.4 min | network-bound: one request per ticker |

Database size: 3.1 GB with prices. Peak free disk needed during load: about 5 GB (zip + database).

DuckDB is capped at 2 GB RAM and 4 GB of spill files (`EOQ_DB_MEMORY`, `EOQ_DB_TEMP_MAX`).
Uncapped, a heavy query on an 8 GB machine with little free disk can crash the computer.

## Layout

| Path | Role |
|---|---|
| `src/db/schema.py` | DuckDB tables: immutable XBRL facts, splits, prices, Form 4 rows, run ledger |
| `src/db/pit.py` | Point-in-time resolution (`filed <= as_of`), tag fallback ladder, TTM |
| `src/db/queries.py` | Screens: share-count trend, valuation, cluster buys, insider holdings |
| `src/screen.py` | `screen`: joins the screens into one ranked, traceable table; Parquet snapshot |
| `src/alerts.py` | Phone alerts after a scheduled run, through the Mac's Reminders app (off by default) |
| `src/backtest.py` | Monthly point-in-time backtest, snapshot cache, forward returns, leak check, report |
| `src/sectors.py` | Sector mix of the M13 picks per month, by the SIC dated at each rebalance, and beside the survivorship shadow picks (diagnostic only) |
| `src/settle.py` | The vault's `Quarantine.md`: the number to read by hand per quarantined company, and the values that would pass |
| `reviews/` | Milestone reviews: Claude Code builds, Codex reviews (`reviews/PROTOCOL.md`) |
| `AGENTS.md`, `CLAUDE.md` | Standing instructions each agent reads on start |
| `SHORTLIST-QUESTIONS.md` | What to ask about a shortlisted company, and how an LLM answers |
| `src/config.py` | Data paths, SEC URLs, `SEC_USER_AGENT` |
| `src/cli.py` | `ingest`, `facts`, `stats`, `query` commands |
| `src/reader.py` | The live database opened for reading only, without costing a scheduled run its night |
| `src/db/ledger.py` | Run ledger: skip finished work, resume after crashes |
| `src/ingestion/sec.py` | Rate-limited SEC client, streaming conditional download |
| `src/ingestion/companyfacts.py` | Loads SEC `companyfacts.zip` into `xbrl_facts`, per-filing idempotent |
| `src/ingestion/reference.py` | Ticker map and company profiles (SIC, fiscal year end) |
| `src/ingestion/prices.py` | Yahoo daily prices, splits, dividends; raw-price rebuild, coverage tracking |
| `src/ingestion/form4_insider.py` | Form 4 XML parser |
| `src/ingestion/form4_sources.py` | Form 4 bulk data sets, form index, per-filing XML fetch, shared ledger |
| `src/llm/schemas.py` | Optional quote-anchored extraction guard (only if an LLM is added) |
| `src/obsidian/writer.py` | Atomic note writer, AUTO-block merge (comments kept), CIK-keyed person registry |
| `src/ingestion/filing_text.py` | `fetch-text`: 10-K primary document to text, Item 1A cut, `filing_sections` ledger |
| `src/ingestion/related_party.py` | `fetch-text` (M10): 10-K XBRL instance, current related-party block, `fn_related_party` rows |
| `src/ingestion/debt_zero.py` | `fetch-text` (M11 2c): debt confirmed zero from the balance-sheet R page and instance, `m11_balance_sheet` ledger, `debt_zero` proofs |
| `src/ingestion/cover_shares.py` | `fetch-text` (M11 2b): cover shares per class for quarantined `no_cover_count` names, `quarantine_checks` ledger, `cover_shares` rows |
| `src/redline.py` | Risk Factors and related-party redline: sentences, number/date masking, new and removed sentences |
| `src/tone.py` | Loughran-McDonald word lists (current words only) and word-share tone |
| `src/forensics.py` | Buybacks, acquisitions, impairments, debt maturities of the latest fiscal year; flags |
| `src/obsidian/sync.py`, `src/obsidian/templates/` | `sync-vault`: companies, insiders, purchases, filings, dashboard (Jinja); `journal` notes |
| `src/ops.py` | `run`, `backup`, `schedule`: run lock, steps, `run_log`, health report, backup and retention, launchd files |
| `src/journal.py` | Decision journal: frozen screen snapshot, journal notes read back, return since the decision |
| `tests/test_failure_modes.py` | One test per audited failure mode |
| `tests/test_alerts.py` | Phone alerts: what each run says, when it stays quiet, resending, and that an alert never breaks a run |
| `tests/test_reader.py` | Read-only access: nothing can be changed or reached outside, the time limit, one read at a time, giving way to runs |
| `tests/test_ingest.py` | Bulk load idempotency, crash resume, reference data, conditional download |
| `tests/test_ingest_recovery.py` | 304 after failed or filtered loads, M0 upgrade, facts added to known filings |
| `tests/test_schema.py` | Migrations: fresh, legacy adoption, new, failing, newer-than-code |
| `tests/test_prices.py` | Split undo, refresh idempotency, primary-ticker choice, failed batches |
| `tests/test_review_fixes.py` | Price split direction, filing order before tag priority |
| `tests/test_m2_review.py` | Price refresh windows, corporate actions, failure status, filing replacement |
| `tests/test_form4_sources.py` | Data set vs XML parity on a real filing, ledger, amendments, identical lots |
| `tests/test_m4_screen.py` | Debt source by date, stale items, EBIT/capex ladders, typo dates, screen status and trace |
| `tests/test_settle.py` | Quarantine helper: limits for one missing number, groups, filing links, the vault page |
| `tests/test_shortlist_coverage.py` | Form 4 coverage makes a no-buy insider failure verified or unknown; a stopped price feed is told apart from one quiet stock |
| `tests/test_shortlist_security.py` | Cover-page security identity: title and symbol paired by context; preferred, notes or warrants priced as the company are an issue; unknown stays unknown |
| `tests/test_shortlist_universe.py` | No-SIC investment companies (BDCs) leave the screen, point-in-time; a SIC code decides otherwise |
| `tests/test_shortlist_gate_trust.py` | A failure resting on a suspect input quarantines; a verified failure stays a fail |
| `tests/test_shortlist_decisive_bounds.py` | EV/EBIT at zero debt, or on the listed class alone, over the limit is a fail; anything less stays quarantined |
| `tests/test_shortlist_debt.py` | Debt ladder tags (UPBD, SMID), no tag is missing not zero (CRMD), dropped lines stay stale (AN), no double count of paper (AR) |
| `tests/test_shortlist_capex_fcf.py` | FCF deducts capitalized software; generic asset purchases and older capex legs are never used as current capex |
| `tests/test_shortlist_share_ev.py` | Implausible share counts, one-class balance-sheet counts and EV at or below zero quarantine |
| `tests/test_m6_vault.py` | Frontmatter comments survive, idempotent sync, hand edits, renamed notes, one note per insider, name order |
| `tests/test_m7_text.py` | Self-diff and number-only checks, extraction, fetch ledger, PIT redline, forensics, note |
| `tests/test_m9_ops.py` | Backup checks and retention, run log and health warnings, run lock, killed Form 4 fetch resumes, launchd files |
| `tests/test_m8_journal.py` | Journal template and snapshot, never overwritten, then-vs-now returns, PIT, missing keys |
| `tests/test_m5_backtest.py` | Split/dividend returns, delisted exits, statistics, costs, halves, leaky policy, cache, report |

## Invariants

- Every screen sees only data with `filed <= as_of`. No look-ahead.
- A Risk Factors redline compares the latest two 10-Ks filed on or before `as_of`.
- A fact whose period ends more than 7 days after its filing date, or after `as_of`, is ignored.
- Balance-sheet items are compared to the newest one; an older item is stale, never current.
- Schema changes are append-only migrations in `src/db/schema.py`. `connect()` applies pending ones; it refuses a database newer than the code.
- Restatements are new rows under a new filing; earlier filings are never overwritten by them.
  A filing's rows are replaced only when SEC's snapshot of that same filing changes (fingerprint).
- A price refresh replaces prices, splits and dividends only inside windows that returned data.
- Market cap = raw close on `as_of` x cover-page shares. Historical share trends are split-adjusted.
- Conviction buys = non-derivative, code `P`, acquired `A`, price > 0, not a 10b5-1 plan.
- Insider sells (M12) = the same row rules with code `S`, disposed `D`; discretionary only when
  outside a 10b5-1 plan and not routine (same month in each of the 3 prior years). They and
  `signals` are informational: they never change a filter, status, rank or the shortlist.
- Quarantine checks (M11 Phase 1): `issue_checks` gives each quarantined row one reason per issue
  from stored facts only, joined after ranking, so it changes no filter, status, rank, issue list
  or the shortlist. Form and filing date come from `xbrl_facts` by accession (`filed <= as_of`), never
  from `loaded_filings`; a loaded filing with no usable facts makes filing-dependent answers `unknown`.
- 8-K events (M12) are known from their SEC filing date (`filed <= as_of`), never the acceptance
  time. Items are SEC's raw string, matched as whole tokens; the legacy numbers used before
  2004-08-23 are not mapped to the current ones.
- S-3 and 424B filings (M13 item 2) are known from their filing date. `shelf_activity` and
  `prospectus_activity` are informational signals for one in the last 90 days, from the form only.
- NT 10-K / NT 10-Q notices (M12) are known from their filing date. Their report date is SEC
  metadata that can name the wrong period, so it is stored but never read: the screen does not
  infer whether the late report came. Counts are NULL until a snapshot's notices are loaded, and
  run only to the day the loaded snapshots are complete through, shown as `nt_known_through`:
  the day before the earlier of the archive's 20-company filing horizon and SEC's Last-Modified
  for those bytes. Without that provenance the count is unknown.
- FINRA short interest (M12) is known at the later of 9 weekdays after its settlement date
  (FINRA publishes after 7 business days) and the day it was first fetched, because rows are
  revised in place; it is matched to companies by current ticker. FINRA requests use a
  generic User-Agent, never the SEC one.
- 13F holdings (M12) are known from the quarter's filing deadline (quarter end + 45 days, the next
  business day). A quarter counts only reports filed by then, so it never changes; it is never
  dated by the quarter end. CUSIPs are matched by SEC fails-to-deliver symbols to the current
  ticker: under one symbol they take turns by first sighting, and a CUSIP that later trades under
  another symbol for more than 92 days only borrowed the ticker. New and exited managers are
  counted per company across its CUSIPs, so a CUSIP change is not a change of holders.
- Schedule 13D/13G stakes (M12) are known from the filing date, never the event date (a quarter
  of sampled initial 13Ds came more than 20 business days after the event). Each filer's latest
  filing stands; one below 5% ends the stake, and one last filed more than 3 years ago is not
  counted (filers often stop filing without an exit). Group members repeat the same shares, so a
  filing counts its largest reporting person, never the sum.
  Counts are NULL (unknown) outside the indexed quarters, and 13G counts before 2024-12-18.
- Form 144 notices (M12) are known from the filing date. A 144/A replaces the notice it names from
  its own filing date. Sums are NULL (unknown) unless the whole 90-day window is indexed and
  loaded, and before 2023-07-30 (electronic filing in full from 2023-05-01). The seller is the
  header's reporting owner, never the XML filer, which can be a filing agent. A notice's value counts
  only against a close dated on or before its filing; the frontmatter total is NULL when a notice
  was left out of it.
- Going-concern readings (M12) are known from the day SEC published the Financial Statement and
  Notes zip that holds the 10-K (its Last-Modified for those bytes), never the filing date: a
  monthly zip comes weeks later. Each zip's bytes give each 10-K its own reading from their own
  date, and the newest reading public by `as_of` counts, so a republished zip that reads a 10-K
  differently never takes an earlier date. Readings are NULL (unknown) unless loaded zips cover
  every month of the 450 days to `as_of`, so a missing zip never reads as "no doubt", and NULL
  for a 10-K with no readable consolidated text block. Only original 10-K and 10-KT, the
  consolidated entity's facts, and fixed sentence rules (tags alone miss 78% of such 10-Ks); a
  doubt about another entity (a subsidiary, a tenant) is not the issuer's. 10-K/A and 20-F/40-F
  are not read.
- FRED macro series (M12) are known at their ALFRED vintage date (`realtime_start`), so a revised
  value is read as it was published on or before `as_of`. The M13 forward record (`macro` in
  `reports/forward/<date>.json`, descriptive only) is stricter: vintages are date-only, so it
  uses only vintages and observations dated before the month-end, and flags each series `ok`,
  `stale` (T10Y2Y over 7 days old, NFCI over 16) or `missing`. The FRED key (`FRED_API_KEY`) goes only
  to api.stlouisfed.org, with redirects refused. Cboe closes (M12) are known at the later of the
  trade date and the first fetch, because Cboe backdated the modern VIX to 1990.
- Factor files (M12) are recomputed in full by their publishers, so they are kept as dated
  snapshots with a sha256 manifest; a report names the snapshot it used, and a same-date fetch
  keeps the first one. They explain backtest returns only and never feed the screen.
- Notes are written atomically. Only the `AUTO-GENERATED` block and auto frontmatter keys change.
- A journal note is written once, on its decision date, and never rewritten; its snapshot is the
  screen as it was then.
- A backup goes only to an existing folder on another disk, and deletes only its own
  `edgar-YYYY-MM-DD.duckdb` files beyond the newest 4.

## SEC access

SEC requires a `User-Agent` with a real contact email and caps traffic at 10 req/s.
`SecClient` enforces 8 req/s.

## Status

Done: schema with migrations, PIT layer, screens, Obsidian writer, M1 ingestion (live SEC data),
M2 prices/splits/dividends, M3 insider trades, M4 screener, M5 backtest, M6 vault sync,
M7 Risk Factors redline and forensics, M8 decision journal, M9 operations (run, backup, health,
launchd files, CI), CLI.
M10 related-party footnotes: merged 2026-11-22; first live weekly run pending (ROADMAP M10, Status).
Not done: M7 executive pay (deferred); footnotes other than related-party (out of M10's scope);
two unattended weeks of the installed launchd agents (M9 check, to about 2026-11-19).

See [ROADMAP.md](ROADMAP.md) for goals, milestones and acceptance checks.
