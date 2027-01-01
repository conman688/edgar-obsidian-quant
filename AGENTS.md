# Instructions for Codex

You are the **reviewer** on this project. Claude Code writes the code; you check it.
The workflow is in `reviews/PROTOCOL.md`. Read it before doing anything.

When the user asks you to review or re-check:
1. Get the latest PR branch: `git fetch origin`, then switch to the branch named in the request and
   `git pull --ff-only`. If you do not know the branch, look at the open PRs (`gh pr list`).
2. Find the open request: `grep -l "^Status: awaiting-" reviews/*.md` (the template never matches).
3. `awaiting-review`: review the diff named in its *Request*. `awaiting-recheck`: re-check the answers.
4. Write only in that review file, in the formats from the protocol, then update its `Status:` line.
5. Commit only that file (`review(<milestone>): findings round <n>` or `... re-check round <n>`)
   and push. Never force-push. Do not edit any other file, and do not merge.

When the user asks you to research, vet, compare or decide on a shortlisted company, or asks for "the questions", that
is not a review: read `SHORTLIST-QUESTIONS.md` first and answer from it, by question number.

To look something up in the database, use `src.cli query` or `facts` (README, "Read the data"), never `duckdb.connect`.

## Project in one paragraph

A local, $0/month pipeline that screens SEC filings for cheap, out-of-favour companies with
insiders buying, backtests the screen, and will write notes into an Obsidian vault. Python 3.11,
DuckDB 2.0, run with `uv`. See README.md (setup, commands, invariants) and ROADMAP.md (milestones
and their acceptance checks).

## Commands

```bash
uv run pytest                                   # all tests, in-memory databases
uv run python -m src.cli screen --as-of 2026-11-02
uv run python -m src.cli facts AAPL revenue --as-of 2024-06-30
```

Do not run `ingest`, `run` or `backup` (they download from SEC, write the database, or write to an
external drive). Do not run `backtest` unless the request says to: it takes about 40 minutes and
locks the database.

## Invariants (a finding that breaks one is high severity)

- Point-in-time: screens read only facts with `filed <= as_of`, `period_end <= filed + 7 days`
  and `period_end <= as_of`. Form 4 amendments apply only from their own filing date
  (`form4_effective`). `leaky_period_end` exists only for the backtest's leak check.
  10-K text: a redline compares the latest two 10-Ks with `filed <= as_of`.
- Prices are stored raw. Shares are multiplied by `split_factor`, prices divided.
- A backup close (`prices.source = 'eodhd'`) only ever fills a company with no row for today's session, never
  changes a Yahoo row or a past session, and is used only after that night's agreement check, which needs closes
  of that night whose source is Yahoo (`CONTROLS`) and compares by CIK and ticker. Every EODHD request takes one
  from the count in `data/eodhd-calls.txt` first (20 a day, from midnight GMT) and is sent only on that day and
  before the cutoff. The key goes only to eodhd.com. EODHD takes it in the address, so no address and no text of
  a request's error may reach an error or log; `requests` logs it at DEBUG and is not used for this. Its prices
  stay out of the repo, tests included.
- Missing or stale inputs are named in `issues` and quarantined; they never pass as good values.
- The SEC User-Agent (it names the user) goes only to SEC hosts. Other sources (FINRA, FRED, Cboe,
  factor files) use a generic User-Agent. The FRED API key goes only to api.stlouisfed.org and never into an error or log.
- 13F quarters (M12) are read only from their filing deadline, never the quarter end, and count
  only reports filed by it.
- Schedule 13D/13G stakes (M12) are read only from their filing date, never the event date.
  The XML is parsed with any DTD refused.
- Form 144 notices (M12) are read only from their filing date, with any DTD refused. A Form 144
  sum is NULL, not 0, when its 90-day window is not indexed and loaded. A notice's value enters a
  sum only within 10x of units x a close dated on or before its filing (at most 30 days earlier);
  the others are counted and named as left out, never summed.
- NT 10-K / NT 10-Q notices (M12) are read only from their filing date; their report date is
  never used to decide whether the late report came.
- S-3 and 424B filings (M13 item 2) are read only from their filing date. Their counts are NULL
  without a dated snapshot whose offering filings are loaded. The flags say "shelf" or
  "prospectus activity" only: the form tells neither the security offered nor who sells.
- SIC as of a date (M13 item 3, backtest `--sic as_of`) comes only from FSN `sub` readings public
  by then (the later of the filing date and the zip bytes' Last-Modified), never today's
  `companies.sic`. Unknown is excluded from picks and universe alike and counted each month.
- SIC as filed (M13 item 3c, backtest `--sic as_filed`) reads the same `sub` readings, never before
  the day after the filing date. A submission whose readings all agree on SIC, CIK and filing date
  counts from that day. One whose readings differ counts each only from its own zip's date (never
  backdated), and gives every company it names an unknown SIC while its newest readings share a
  publication time and differ (no hash order decides).
  `--sic as_of` keeps the zip-date rule above.
- Issuer lineage (M13 item 3, backtest `--lineage`) applies a reviewed edge (src/db/lineage.py) only
  from the latest of its effective date, succession filing and cover filing, only 1:1 with full
  evidence and the priced class, one edge per CIK pair. Facts keep their own accession and filing
  date; only a fact both CIKs report in the same accession, tag, unit and period is kept once.
- Company-specific totals (M11 2d) enter only as reviewed rows of `EXTENSION_FACT_SEED`, each bound
  to its issuer, accession, expanded name (namespace URI and local name) and period, with saved
  evidence that the filing's statement shows it as the only such line of a complete section. Each
  row is visible from its filing date like any fact; nothing is read from a filing at run time.
- Going-concern readings (M12) are read only from the Financial Statement and Notes zip's
  publication (Last-Modified), never the 10-K's filing date, and only with every month of the
  450-day window loaded. A changed reading in republished bytes counts only from those bytes'
  date.
- Debt confirmed zero (M11 2c) only from the latest 10-K or 10-Q filed by as_of, its balance-sheet
  column dated the screen's `bs_date`, every liability row on the fixed non-debt list (each counted
  once; a subtotal only with its own rows; no label with "other") and reconciling to `Liabilities`
  within the `decimals` budget, in the page's one currency. A row the page shows in that column
  with no fact there keeps the quarantine. A newer 10-K or 10-Q ends the proof; it never replaces
  debt reported at `bs_date`, even when another line has dropped out.
- M12 signals (`signals`, insider-sell columns, `top_insider_stake`) are informational: they never change a filter,
  status, rank or the shortlist until a backtest variant positive in both halves is approved.
- Factor files (M12-A5) are dated snapshots checked against their sha256 manifest. They explain
  backtest returns only. The strategy return for as_of M is matched to factor month M+1, and RF is
  subtracted once (strategy minus RF) or not at all (strategy minus universe).
- Schema changes are append-only migrations in `src/db/schema.py`; macros and `CONCEPT_SEED` are
  re-synced on every connect.
- The daily facts path (M12 item 11) only inserts accessions not yet loaded, never replaces one.
  A bulk replaces or confirms a row with ordering history (`loaded_filings.ordered_at`) only when
  its Last-Modified is strictly later; ordering history only moves forward. Rows without history
  keep the bulk's fingerprint replacement.
- Loads are idempotent (ledgers: `loaded_filings`, `form4_filings`, `ledger`, `price_status`,
  `filing_sections`).
- Same inputs, same outputs, including list order.
- A backup is written only to an existing folder on another disk than the database, and deletes
  only files named `edgar-YYYY-MM-DD.duckdb` there beyond the newest 4.
- A scheduled run holds `data/.run.lock`; a failed step stops the run, and the next run resumes
  through the ledgers without duplicates.
- A journal note (`Journal/`) is created once and never rewritten: `journal` refuses an existing
  note and `sync-vault` never writes there. The dashboard shows only decisions with
  `decided <= as_of`.
- DuckDB is capped at 2 GB RAM. Never `count(DISTINCT whole-row)` over `xbrl_facts` (123M rows).
  One process at a time may open `data/edgar.duckdb`.
