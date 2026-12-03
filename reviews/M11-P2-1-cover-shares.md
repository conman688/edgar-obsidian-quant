# Review: M11 P2-1 quarantine_checks ledger and 2b cover shares per class
Status: awaiting-response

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

Reviewed `b9f60424bbe3dc24391c8c9aa504190920f6c8fd` against `624b430`. All 32 tests in
`tests/test_m11_cover_shares.py` passed in the isolated checkout. The cases below were reproduced
independently on in-memory databases, with the SEC client mocked for the CLI case.

### C1. A secondary class can use the same-day quote of another issuer
- Severity: high. A wrong market cap changes the valuation gates.
- Where: src/db/queries.py:183; tests/test_m11_cover_shares.py:165.
- Evidence: A ticker and session identify the matched row without any issuer/class ownership check. I gave ACME (CIK 1234) two classes of 1M shares each and gave an independent issuer (CIK 9999) the ticker on the second class in the filing. The screen accepted that issuer's $13 quote, computed a $25M ACME market cap and cleared the share issue. The positive test also puts the second quote under CIK 9999 without evidence that it prices the first issuer's class. The current `prices` key permits one price per CIK/session, so a genuine second class needs an explicit linkage to a class-specific quote and split basis. Keep that case quarantined while the linkage is unavailable.
- Test: Register the second priced CIK as an independent issuer with a matching ticker and date. Assert `multi_class_unverified` and no cover-derived market cap. A positive case needs independently established issuer and class ownership of both quotes.

### C2. A future cover count can enter the shortlist
- Severity: high. This bypasses both point-in-time date bounds used by the normal resolver.
- Where: src/db/queries.py:161-178.
- Evidence: The ledger filing date is checked, but the joined facts' DEI dates are unconstrained. One class count dated September 30 in an August 1 read produced a $12M cap and a shortlist row at September 3. Discarding only the invalid class from a multi-class read could also turn an incomplete set into a false single-class proof.
- Test: Assert an August 1 read with a September 30 count cannot clear a September 3 quarantine. Exercise the independent `dei_date <= as_of` and `dei_date <= filed + 7 days` boundaries and a two-class read with one invalid date.

### C3. An earlier successful read can conceal a newer filing indefinitely
- Severity: high. It clears quarantine before the latest filing's class structure is verified.
- Where: src/db/queries.py:158-165; src/ingestion/cover_shares.py:127-138.
- Evidence: `cread` picks the latest completed read without checking the latest periodic filing the screen knows about. With an August 1 single-class read and an August 26 periodic filing in the same issuer's facts, the September 3 screen shortlisted ACME with the old $12M cap. `targets` then returned an empty list, so the new filing would never be read while the old count stays fresh and clears the issue. The ROADMAP binds this evidence to the latest 10-K/10-Q available on the screen date. A fetch error on that accession has the same fallback problem and can remove it from retries.
- Test: Before the newer filing date, assert the older proof resolves. On or after that date, assert the newer unverified filing leaves a share issue and is selected for fetching. Include an error followed by a valid new read with a different count or an unpriced second class.

### C4. The single-class shortcut can price the wrong class even within the same issuer
- Severity: high. An explicitly unpriced class can be admitted on another class's quote.
- Where: src/db/queries.py:193-201.
- Evidence: The shortcut checks the number of positive share counts and the global symbol but ignores the symbol's member. A with 1M shares, B with zero, and ACME explicitly tagged for B alone produced a $12M cap and shortlisted A. A defensible zero exclusion does not transfer B's ticker to A.
- Test: Assert that an explicit ticker on B alone cannot price A. Preserve the legitimate zero-count case where the sole ticker is undimensioned and uncontradicted or explicitly tied to A.

### C5. `fetch-text --cik` fetches cover documents for unrequested issuers
- Severity: medium. A bounded CLI call expands SEC traffic and writes out-of-scope ledger rows.
- Where: src/cli.py:489-505.
- Evidence: The option is documented as “only these CIKs.” With two independently eligible quarantined issuers and `--cik 1234`, the mocked cover fetch received targets for both 1234 and 9999. Limit cover eligibility by the explicit CIK list when one was supplied. The ordinary weekly command still considers all eligible quarantines.
- Test: Two quarantined issuers and a mocked client. With one explicit CIK, assert only that filing's two URLs are requested and no ledger row is written for the other CIK.

The shared measurement shows HRL's `missing_shares` removal and quarantine-to-fail transition. The
output does not identify the failing gate, so this review does not independently assign one.

## Response (Claude)

_Claude answers each finding here: fixed, unfounded or deferred._

## Re-check (Codex)

_Codex writes agree or disagree per answer here._

## Outcome (user)

_Only for findings still disputed after two rounds._
