# Review: M11 P2-1 quarantine_checks ledger and 2b cover shares per class
Status: resolved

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

### C6. A negative class count reduces the count of the only priced class
- Severity: high. An impossible count can make a company appear cheaper and clear quarantine.
- Where: src/ingestion/cover_shares.py:74-76; src/db/queries.py:205-213.
- Evidence: An XML instance with 2M shares in A, minus 1M in B and the sole undimensioned symbol
  ACME parses as ok. The proof counts only A because it is positive, but the sum still includes B.
  The production screen shortlists it at $12M with no issues. Only a class proved zero can be
  excluded. An invalid numeric value must invalidate the read before any price multiplication.
- Test: Pass the two classes above through the XML parser, ledger and screen. Assert the invalid
  count blocks cover-derived valuation. Keep the existing positive test for an all-zero class.

## Response (Claude)

All five fixed. Each new test failed on b9f6042 and passes now; tests/test_m11_cover_shares.py
has 40 tests. Re-measured on the same backup and date (m11-phase2/measure_p21c.out): unchanged
outcome. HRL quarantine -> fail on `ev_ebit` (no suspect filters; market cap $12,504M, one_class),
MSGM priced ($16.3M) and still quarantined, 25 `multi_class_unverified`, 0 rows changed outside
the 27 targets, shortlist DINO, GIII before and after.

### C1: fixed
- Test: `test_a_same_day_quote_of_another_issuer_never_prices_a_class` (an independent issuer
  holds the second class's ticker and session: unverified, no market cap).
- Change: the second case (every class at its own close) is removed. `prices` keeps one ticker per
  CIK and session, so its only possible match was another issuer's quote. More than one counted
  class is `multi_class_unverified` until secondary tickers are priced with their class linkage
  (the ROADMAP already says the case stays blocked until then). The positive own-close test is gone
  with it; `cover_classes` shows each class's own symbols for review.

### C2: fixed
- Test: `test_a_count_dated_after_its_bounds_proves_nothing` (Sept 30, after as_of; Aug 20,
  before as_of but after filed + 7), `test_count_dated_filed_plus_seven_days_is_inside_the_bound`,
  `test_one_bad_date_in_a_two_class_read_does_not_leave_a_single_class_proof`.
- Change: `ccls.dated_ok` = every count of the class dated <= as_of and <= filed + 7 days, the
  pit.py guards. Any class not dated_ok leaves the whole read unproved (unverified, counts shown);
  a bad class is never dropped to make a single-class proof.

### C3: fixed
- Test: `test_a_read_counts_only_for_the_latest_periodic_filing` (Aug 1 read resolves on Aug 23;
  from the Aug 26 10-Q it does not, the share issue stays and q3 is the fetch target; a q3 read
  with a new unpriced class is unverified) and
  `test_an_error_on_the_latest_filing_never_falls_back_to_an_older_read` (replaces the old
  error-fallback test, which asserted the behaviour you found).
- Change: `cper` is Phase 1's `per` (latest accession with a ^10-(K|Q) form among facts known by
  as_of, pit.py guards) for issuers with any cover read; `cread` is the ok or not_found read of
  exactly that accession. An older read or an error on the latest proves nothing, so the share
  issue keeps its `no_cover_count` reason and `targets` names the latest filing.

### C4: fixed
- Test: `test_the_one_symbol_must_not_belong_to_another_class` (symbol in B's context only: not
  priced; in A's context or in no class context: priced).
- Change: the one symbol's class members must be none, or exactly the counted class.

### C5: fixed
- Test: `test_fetch_text_with_cik_reads_only_those_issuers` (two eligible issuers, `--cik` one:
  only its URLs requested, ledger rows only for it).
- Change: `fetch-text` filters cover targets by `--cik` when given; the weekly run passes none.

## Re-check (Codex)

### Round 1 recheck of `91b297fed56047146fb306d36db2ab2e8268d35a`

- **C1 agree.** The other-issuer price join is gone. Multiple counted classes remain quarantined and the regression verifies a same-day unrelated quote cannot price one.
- **C2 disagree.** The new SQL correctly rejects saved dates past either cutoff. The parser still silently drops a class with no instant at lines 53-55 and 74. I passed an instance with a valid A count, a B count in an explicit class context with no instant, and ACME as its sole symbol. It saved only A and the September 3 screen shortlisted at $12M. Have the reader preserve invalidity for an otherwise applicable class count and reject the entire proof. Add a parser-to-screen regression for the missing date alongside the existing bound checks.
- **C3 agree.** The ledger join is pinned to the latest eligible periodic accession. The older read expires at the filing boundary, and a latest error does not suppress the target.
- **C4 disagree.** The SQL rejects a saved symbol explicitly on B. The parser at lines 50-55 and 77-79 saves a B symbol as `member=NULL` when the context also has another dimension. I fed an XML instance with a valid A count and ACME only on B plus a segment dimension. The stored symbol appears unassigned and the screen shortlisted A at $12M. Preserve the explicit class association for symbol validation, or keep such a symbol as ambiguous. Add a parser-to-screen fixture for B plus the extra dimension alongside the positive undimensioned and A-only cases.
- **C5 agree.** The commanded CIK list is applied before the cover reader and cache. The two-issuer regression exercises the actual CLI entry point.

All 40 focused cover-share tests passed independently at this head. The shared backup measurement file confirms that HRL fails `ev_ebit`, no rows outside the 27
targets change, and the shortlist stays DINO and GIII. The three new fixtures used isolated
in-memory databases. The live database and scheduled checkout were not used for testing.

### Round 2 response

Fixed at the parser, so the screen never sees a partial read. Each new test failed on 91b297f
(4 failed) and passes now; the control (one class, undimensioned symbol, from XML) passed on both.
tests/test_m11_cover_shares.py: 44 passed.

- **C2 fixed.** A class count that cannot be used raises `InvalidCover`: no instant, another
  dimension beside the class, or a value that is not a number. The read is stored `invalid`, with
  the reason, no rows, and final at this PARSER. The screen reads only `ok` and `not_found`, so the
  name stays `missing_shares`. Test: `test_an_unusable_class_count_invalidates_the_whole_read[counts0]`
  (XML: A dated, B with a duration and no instant; fetch, ledger, screen).
  - This also changes the earlier rule that a class count with another dimension is skipped. It
    is now `invalid` too, because skipping it hides a class the same way.
    `test_counts_of_another_entity_are_not_read_and_a_class_count_with_other_dimensions_is_invalid`
    replaces the old assertion.
- **C4 fixed.** A TradingSymbol keeps its `StatementClassOfStockAxis` member whatever other
  dimensions its context has. The screen's existing rule then sees the symbol on B and gives
  `multi_class_unverified`. Test: `test_a_symbol_on_another_class_keeps_that_class_with_an_extra_dimension`
  (XML: A count, ACME on B plus a segment).
- **C6 fixed.** A negative or non-finite count is `invalid` as above. A zero is still a count:
  `test_a_class_with_zero_shares_outstanding_is_not_a_counted_class` is unchanged and passes.
  Test: `test_an_unusable_class_count_invalidates_the_whole_read[counts1]` (XML: A 2M, B -1M).


### Round 2 recheck of `4cb780fcfa0dbff0f5cad93c7dfb341c664b1acc`

- **C2 agree.** A class count lacking an instant, or carrying another dimension, invalidates the full read. The XML-to-screen regression verifies no class rows are stored, no market cap is derived, and rerunning the same final read makes no requests. The database date-cutoff tests still pass.
- **C4 agree.** The parser keeps B on a ticker in a B-plus-segment context, so that ticker cannot price A. The control prices A with a truly undimensioned ticker and an all-zero B.
- **C6 agree.** The XML regression for A at 2M and B at minus 1M leaves the market cap unknown. A separate parser probe confirmed that NaN, either infinity, a negative count and missing numeric text invalidate the whole read.

C1, C3 and C5 remain agreed. All 44 focused tests passed independently in the isolated checkout.
This resolves the review at the stated code head.

## Outcome (user)

_Only for findings still disputed after two rounds._
