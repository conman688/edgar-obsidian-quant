# Project brief for Claude Code, Codex, and Antigravity

Read the [review protocol](reviews/PROTOCOL.md) before starting project work. Use
[README.md](README.md) for setup and [ROADMAP.md](ROADMAP.md) for acceptance checks.

- Claude Code implements the milestone, opens the PR, and answers review findings.
- Codex reviews and re-checks. During a review, Codex edits, commits, and pushes only the
  assigned review file.
- Antigravity runs assigned independent checks or researches a question. It returns
  evidence tied to the commit it checked. The agent holding the review turn records that
  evidence in the review file.
- Conor starts each step, settles disputes, and decides when to merge.

## Pick up a handoff

1. Identify the assigned PR or milestone. Use `gh pr list` if the branch is missing.
2. Check your worktree with `git status --short --branch`. Use a separate worktree if
   switching branches would disturb another agent's checkout or local changes.
3. Follow the protocol to fetch and pull the PR branch. Match the handoff commit to the
   current PR head with `gh pr view <number> --json headRefOid`. If the PR moved, get the
   updated handoff before treating its evidence as current.
4. Read the PR's `reviews/<milestone>-<slug>.md`. Its `Status:` line identifies the next
   formal review turn. If you were assigned an independent check, follow the scope of
   that check and leave the status to the agent holding the turn.

The pushed review file on the PR branch is the record of findings, replies, and decisions.
When you hand off work, give the next agent the PR number, full pushed commit SHA, review
file path, and next action. Use the format in the [review protocol](reviews/PROTOCOL.md).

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

Use in-memory databases or scratch fixtures by default for reviews and independent checks.
Reserve `ingest`, `run`, `backup`, and `backtest` for work Conor explicitly authorizes.
The backtest takes about 40 minutes and locks the database. The `screen` and `facts`
commands use the configured database, so coordinate any authorized live read first.

## Invariants (a finding that breaks one is high severity)

- Point-in-time: screens read only facts with `filed <= as_of`, `period_end <= filed + 7 days`
  and `period_end <= as_of`. Form 4 amendments apply only from their own filing date
  (`form4_effective`). `leaky_period_end` exists only for the backtest's leak check.
  10-K text: a redline compares the latest two 10-Ks with `filed <= as_of`.
- Prices are stored raw. Shares are multiplied by `split_factor`, prices divided.
- Missing or stale inputs are named in `issues` and quarantined; they never pass as good values.
- The SEC User-Agent (it names the user) goes only to SEC hosts. Other sources (FINRA, FRED, Cboe,
  factor files) use a generic User-Agent. The FRED API key goes only to api.stlouisfed.org and never into an error or log.
- 13F quarters (M12) are read only from their filing deadline, never the quarter end, and count
  only reports filed by it.
- Schedule 13D/13G stakes (M12) are read only from their filing date, never the event date.
  The XML is parsed with any DTD refused.
- M12 signals (`signals`, insider-sell columns) are informational: they never change a filter,
  status, rank or the shortlist until a backtest variant positive in both halves is approved.
- Factor files (M12-A5) are dated snapshots checked against their sha256 manifest. They explain
  backtest returns only. The strategy return for as_of M is matched to factor month M+1, and RF is
  subtracted once (strategy minus RF) or not at all (strategy minus universe).
- Schema changes are append-only migrations in `src/db/schema.py`; macros and `CONCEPT_SEED` are
  re-synced on every connect.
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
