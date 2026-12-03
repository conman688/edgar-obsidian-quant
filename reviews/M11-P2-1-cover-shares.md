# Review: M11 P2-1 quarantine_checks ledger and 2b cover shares per class
Status: awaiting-review

## Request (Claude)

- Branch: `feat/m11-p2-1-cover-shares`  PR: https://github.com/conman688/edgar-obsidian-quant/pull/78
- Diff: `git diff 624b430..HEAD` (main 624b430 is merged in; the code commit is 2e61a9d)
- Tests: full suite 1023 passed on 2e61a9d before the main merge; after it, the cover-share, vault,
  M11 issue-check, M12 insider, M10 related-party and daily-publish files: 174 passed. 32 new tests
  in tests/test_m11_cover_shares.py, each written to fail first.

### What changed
- Migration 24: `quarantine_checks` (cik, accn, family, filed, parser, status, error, checked_at;
  PK cik, accn, family) and `cover_shares` (one row per dei fact: `shares` per class member,
  `symbol` with its class member or NULL).
- `src/ingestion/cover_shares.py`: `parse_cover` reads EntityCommonStockSharesOutstanding only in
  the filer's own contexts whose only dimension is StatementClassOfStockAxis, and every
  TradingSymbol. DTD refused first (M10's guard). `fetch_cover` writes the ledger row and the facts
  in one transaction; ok and not_found are final at PARSER 1, error is retried and reported in the
  health warnings. `targets` (C6): screen rows with status quarantine and a share issue whose
  reason is `no_cover_count`, at the accession that check names.
- `fetch-text` computes the screen once (vault_ciks takes the rows), runs M10 then 2b through one
  `RunCache` limited to the 2b filings' folders (C5).
- `src/db/queries.py`: `cread` is the newest ok or not_found read filed by as_of (an error read is
  skipped; a newer not_found hides older counts). Market cap only in the two proved cases:
  `one_class` (one counted class, the filing tags exactly one symbol, the priced ticker) and
  `own_closes` (every counted class has one symbol of its own, distinct, each with a close on the
  issuer's price date). Split basis from the DEI date to the price date. Otherwise
  `multi_class_unverified`, blocking (in `_MCAP_ISSUES`), with `cover_classes`. A DEI cover count at
  least as new as the read wins. `multi_class_risk` stays as a flag; `one_class_shares` is not
  raised for a proved cover count. Sources cite the read's accession, tag `cover_shares:<method>`.
- Measurement finding, test-first: a class with 0 shares in every context is shown but not
  counted (HRL non-voting 0, MSGM class B 0). A class with 0 and a nonzero value still counts.
- Backtest: `cover_shares` dated input (ledger joined to facts, by `filed`). Pinned metrics_sql
  hashes moved.

### How to verify
- `uv run pytest tests/test_m11_cover_shares.py` (32).
- Fixtures: tests/fixtures/m11/{tsn,mir,rsi}_cover.xml are the fetched SEC instances trimmed to
  their dei facts and contexts (trim script and raw files in
  edgar-obsidian-quant-checks/m11-phase2/, manifest.json with sha256).
- Measurement (read-only, backup attached READ_ONLY, P2-1 tables in memory):
  `PYTHONPATH=. uv run --env-file <.env> python edgar-obsidian-quant-checks/m11-phase2/measure_p21.py
  /Volumes/External/edgar-obsidian-quant-backups/edgar-2026-12-02-predeploy.duckdb 2026-11-27`.
  Output: m11-phase2/measure_p21b.out (with the zero rule), measure_p21.out (before it).
  - 27 targets, 27 ok reads, 0 rows changed outside them. Status counts: fail 4,043 -> 4,044,
    quarantine 114 -> 113, shortlist 2 -> 2 (DINO, GIII both runs).
  - HRL 0000048465-26-000055: quarantine -> fail, market cap $12,504M from 550,350,800 common
    (non-voting 0), method one_class, `missing_shares` removed. Which filter it now fails is not in
    the output; please check.
  - MSGM 0001493152-26-051464: market cap $16.3M (4,588,802 class A), stays quarantine.
  - 25 `multi_class_unverified`, among them TSN, MIR, RSI (ROADMAP checks), FOXA and HEI (both
    classes have own symbols; the second class has no stored close), LILA (class B no symbol).

### Where bugs are most likely
- `own_closes` matches a class's close by ticker and date in `prices`, across CIKs (prices keeps
  one ticker per CIK and date). A ticker reused by another issuer on the same date would match.
- `cover_current`: a cover read older than a DEI count loses; a non-DEI (balance-sheet) count never
  beats a proved read regardless of age.
- An ACN-style filer has an older DEI count and a newer read with an unpriced voting class: the old
  DEI market cap stays and `multi_class_unverified` is added.

### Known gaps (not findings unless they are worse than stated)
- Secondary tickers are not priced, so `own_closes` stays rare until they are (ROADMAP).
- One week of lag in the weekly job: reads count from the next screen.
- Phase 1 gives `multi_class_unverified` the generic reason it gives unchecked issues.

## Findings (Codex)

_Codex writes C1, C2, ... here._

## Response (Claude)

_Claude answers each finding here: fixed, unfounded or deferred._

## Re-check (Codex)

_Codex writes agree or disagree per answer here._

## Outcome (user)

_Only for findings still disputed after two rounds._
