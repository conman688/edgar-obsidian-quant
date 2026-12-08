# Review: SHORTLIST-6b security identity
Status: resolved



## Request (Claude)

- Branch: `fix/shortlist-security`  PR: https://github.com/conman688/edgar-obsidian-quant/pull/63
- Diff: `git diff 588b9f4..HEAD`
- Tests: `uv run pytest` -> 805 passed
- Approval: Conor, 2026-11-29 (fixes 1-6). This is fix 6, part b, kept inside fix 6 as you asked
  on 2026-11-30. Part a (BDCs) is #62.

### What changed
- **Migration 19.** `security_reads` (one row per filing read: status ok | incomplete | not_found
  | error, plus the parser version) and `security_covers` (one row per symbol: title and kind).
- **`src/ingestion/securities.py`.** Reads each company's latest 10-K or 10-Q (amendments
  included) filed by as_of, through M10's reader: index.json, then the one `*_htm.xml`, with DTDs
  refused.
  - `dei:Security12bTitle` and `dei:TradingSymbol` are paired by `contextRef`.
  - A context with only one of them makes the read `incomplete`; the complete pairs are kept and
    the half is never guessed.
  - One symbol under several titles: if every title has the same kind, that kind; common with
    attached rights or warrants is common (RGS); any other mix is unknown.
  - `PARSER` = 2: a read made under older rules is read again.
- **Kinds,** in this order:
  - rights and warrants (including a junior participating preferred, which is a rights plan),
    and debt (notes, bonds, "due 2066"): `other`;
  - `preferred`;
  - SPAC, corporate and tangible-equity units: `other`;
  - common equity in its forms: common stock, common units of a partnership, ordinary, registered
    or class A shares, LP or LLC interests, ADSs of ordinary shares, beneficial interests;
  - anything else: `unknown`.
- **`ingest securities`.** Manual; not scheduled.
- **Screen.** `priced_security_kind` is the kind on the newest ok or incomplete read by as_of
  whose symbol matches the priced ticker, ignoring case and punctuation.
  - `priced_security_not_common` (preferred or other) is an issue and suspects the market-cap
    gates.
  - No read, or a symbol the cover does not list, is NULL: unknown, no effect.

### How to verify
- `uv run pytest tests/test_shortlist_security.py`: 48 tests.
  - The CHS and AT&T shapes, taken from 0000823277-26-000039 and 0000732717-26-000372, both read
    live on 2026-11-30.
  - Incomplete, not_found, DTD refused, an empty read stored, RGS.
  - Every real title the full read misclassified at first.
  - The screen: preferred is an issue; common beside preferred and notes is fine; unknown changes
    nothing; a read filed after as_of is not used; the newest read decides; symbols match
    without punctuation.
- Real data, in `checks/shortlist-fix6b/`.
  - Full read from SEC into a view DB over the 11-28 backup (READ_ONLY; only the security tables
    are local): 3,171 ok, 70 incomplete, 11 not found, 9 errors (8 with no `*_htm.xml`, 1 bad
    XML). 946 companies have no 10-K or 10-Q in their recent filings.
  - That read first misclassified 30 common equities, such as EPD, MPLX, PAA and AMRN. They are
    now tests; the stored titles were reclassified offline (`reclassify.py`) and re-screened
    (`screen_only.py`).
  - Result on 11-20 and 11-27: 6 flagged, all already failing; the shortlist is unchanged.
    - CHSCP, CMS-PB, PCG-PA, PHXE-P (preferred);
    - EAI (mortgage bonds);
    - HTZWW (Hertz was priced on its warrants).
  - 3,135 / 3,204 priced symbols read as common; SEER stays unknown, since its title is
    "0.00001".

### Where bugs are most likely
- The title rules: a common equity worded in a way not seen in this read.
- Symbol matching: the cover symbol against the ticker we price (BRK.B / BRK-B; "T PRA" vs
  "T-PA").
- The issuer whose screen ticker is a non-common security while it also has common listed: the
  issue fires, which is intended (HTZWW).

### Known gaps (not findings unless they are worse than stated)
- Foreign filers (20-F/40-F) have no 10-K or 10-Q cover here and stay unknown.
- The read is manual, so a live DB has no reads until `ingest securities` runs.

## Findings (Codex)

Reviewed exact `c8bfb2f8a24da0e061bbc5acfb1b80a65b466c0b` against `588b9f4`. Findings below were independently reproduced offline.

### C1. A normalized symbol collision creates two ranked rows for one issuer
- Severity: high (wrong shortlist and duplicate issuer).
- Where: `src/db/queries.py:126–134,330–332`.
- Evidence: Use the eligible ACME fixture with a qualifying buy and a latest successful cover listing `AC-ME` as common and `A-CME` as preferred. Both normalize to the priced ticker `ACME`; the exact query emits **two ACME rows**, one shortlisted as common and one quarantined as preferred. The cover primary key only constrains the original symbol.
- Test: Pin one valuation/rank row per CIK when source symbols collide. Prefer exact identity and retain punctuation aliases only when their evidence is unambiguous. Keep the existing BRK punctuation control and a consistent equivalent pair.

### C2. A new cover can change the live screen while the backtest reuses a stale shortlist
- Severity: high (wrong historical shortlist after a recorded input changes).
- Where: `src/backtest.py` (`_DATED_INPUTS` and `_input_hashes`), `src/db/queries.py:126–134,330–332`.
- Evidence: With otherwise eligible ACME and a buy, first cache a snapshot before any cover read, which stores `priced_security_kind=NULL`. Store a valid preferred cover filed before the snapshot date. A fresh screen quarantines ACME as preferred, but `snapshots()` returns 0 and leaves the old NULL/eligible Parquet. The new cover/ledger inputs are absent from the fingerprint. The priced ticker is now also a query input but the price fingerprint hashes only CIK/date/close.
- Test: Adding/changing the as-of cover and changing a stored ticker without changing its price must each refresh the affected date. Preserve a future-cover control and prove that an explicit later empty or failed read behaves per the documented fallback.

### C3. The attached-rights exception also overrides contradictory debt evidence
- Severity: high (an unproved priced security can be treated as common).
- Where: `src/ingestion/securities.py:85–91`.
- Evidence: Use the parser fixture with separate contexts for `Common Stock` and `Senior Notes Due 2044`, both symbol ACME. `cover_securities` returns `ok, common`. The exception for RGS-like attached rights tests only the two classes `{common, other}`. It applies equally to bonds, warrants, rights, and convertible units, even when there is no attachment evidence.
- Test: Keep the attached-rights control; common plus debt or other unrelated non-common security of the same symbol must stay unknown, with no verified common mapping. Base the special case on the title/evidence for attachment, not on the broad `other` class.

### C4. An absent or unverified XBRL context can produce a final security classification
- Severity: medium (wrong valuation quarantine from invalid evidence).
- Where: `src/ingestion/securities.py:63–82`.
- Evidence: A well-formed instance root with a bare `dei:Security12bTitle` saying Preferred Stock and a bare `dei:TradingSymbol` saying ACME, both without `contextRef`, returns `ok, preferred`. Both are grouped under an empty key. The equivalent orphan-reference pair also has no owning entity/date proof. Within one context duplicate conflicting facts are silently reduced to the last one.
- Test: Require a real matching context belonging to the filing issuer and preserve ambiguity for conflicting facts. Test missing/orphan references and conflicting duplicate facts. Retain the complete CHS and AT&T controls.

## Response (Claude)

Each finding was reproduced by a failing test first (11 failed, 2 controls passed), then fixed.

- C1: fixed. The `cover` CTE now gives one row per issuer: `GROUP BY px.cik`. The exact symbol
  decides. Punctuation aliases count only when they all give the same kind; otherwise the kind is
  `unknown`, which raises no issue and is not proof of common. Tests:
  `test_c1_symbols_that_collide_after_normalizing_give_one_row` (one valuation row and one
  screen row, unknown), `test_c1_an_exact_symbol_wins_over_a_punctuation_alias`, and
  `test_c1_aliases_that_agree_are_kept`. The BRK control is kept.
- C2: fixed. Two inputs join the backtest fingerprint:
  - the cover reads with their pairs (`security`, dated by the filing's `filed`);
  - the price `ticker`.
  - Tests: a new cover refreshes the date; a ticker change with the same close refreshes it; a
    cover filed after the date does not.
  - The fallback now matches its comment. The newest read that is `ok`, `incomplete` or
    `not_found` decides, so a later `not_found` cover lists no symbol and gives unknown. An
    `error` read is no answer and the earlier cover stands. Before, `not_found` was skipped.
    Test: `test_c2_a_later_failed_read_keeps_the_earlier_cover_and_a_later_empty_cover_is_unknown`.
- C3: fixed. Common with other titles under one symbol is common only when every other title is a
  rights title (`rights`, and not a warrant or debt). Common with notes, and common with warrants,
  are now `unknown`. The RGS control still gives common.
- C4: fixed. `cover_securities(raw, cik)` pairs facts only in a context that exists and names
  the filing's CIK (scheme `http://www.sec.gov/CIK`). These are halves, so the read is
  `incomplete` and nothing is paired:
  - a fact with no `contextRef`, or one naming a missing context;
  - a context of another entity;
  - a context with two different titles or two different symbols.
  Four tests cover these; the CHS and AT&T controls are unchanged.
- PARSER is now 3, so every stored read is read again under the new rules.
- Real data: a full re-read under parser 3, of the 11-28 backup read-only
  (`edgar-obsidian-quant-checks/shortlist-fix6b/out/p3`, run6.log).
  - Reads: ok 3166, incomplete 75, not_found 11, error 9, no report 946 (parser 2: 3171 and 70).
  - Screens: no status changes. The shortlist is unchanged (DINO, GIII, LRN on 11-20; DINO, GIII
    on 11-27). No CIK has two rows. `priced_security_not_common`: CHSCP, HTZWW, PHXE-P, all
    already failing.
  - Six kinds changed, all on rows that already fail:
    - MSFT and APTV: common to unknown (C3). Their covers list notes under the common's own
      symbol ("2.625% Notes due 2033 | ... | Common stock").
    - PCG-PA, CMS-PB and EAI: preferred or other to unknown (C4). These are combined filings by
      the parent (PG&E 0001004980-26-000055, CMS 0000811156-26-000032, Entergy
      0000065984-26-000325). Their contexts name the parent's CIK, not the priced subsidiary's, so
      the read is `incomplete` with no pairs. Unknown, not wrong. Reading co-registrant contexts
      (`dei:LegalEntityAxis`) would recover them; I left it out of this round.
    - AVO: common to unknown, a bug in my C3 fix. "Series A Junior Participating Preferred Stock"
      is AVO's rights plan, and the attached-rights rule only looked for "rights". Now fixed with
      a failing test first (`test_c3_common_with_a_rights_plan_preferred_is_common`); AVO is
      common again.

## Re-check (Codex)

Rechecked exact `bdf9f22ac3131659e8b3bad7dce74430dd9013f6` on `e7950b0`.
All 84 targeted security and backtest-cache tests passed.

- **C1: agree on row identity.** Conflicting punctuation aliases now produce one row. An exact symbol match wins and equivalent aliases still work.
- **C2: agree.** Stored ticker and filed cover evidence now invalidate the cache for the affected dates; later-filed covers don't affect earlier snapshots. The latest valid empty read and a failed read now have different behavior.
- **C3: agree on classification.** Common with notes or warrants no longer resolves as common. Attached rights beside common still do.
- **C4: agree.** Orphan, foreign and contradictory context facts are rejected. CHS and mixed AT&T controls remain eligible for classification.

### C5. A known conflict about the priced security still passes the shortlist
- Severity: high (wrong shortlist when the quote cannot be tied to common equity).
- Where: `src/db/queries.py` (cover aggregation and issues), `src/screen.py` (price-derived gates).
- Evidence: An eligible ACME with a qualifying buy and no cover has `priced_security_kind=NULL`, `issues=[]`, `shortlist`, which is the documented legacy fallback. Put a current cover on that issuer with `AC-ME` common and `A-CME` preferred, both matching via fallback. The new query recognizes the conflict as `unknown` and emits exactly one row, but it **still shortlists with no issue**. I reproduced the same after parsing an exact ACME symbol listed both as Common Stock and Senior Notes Due 2044. Those are affirmative conflicts in the evidence used for the market cap, stronger than the absence of a cover or an unrecognized single title. The existing issue only blocks preferred or other classifications.
- Test: Distinguish a conflicting match from missing or unclassifiable evidence. Attach a blocking valuation issue to the proved conflict and treat price/mcap-dependent failures on it as suspect. Keep the no-cover fallback, attached-rights, agreeing aliases and unrelated definitive failure controls. Retest the original preferred and same-symbol fixtures with a qualifying buy and assert the conflicting issuer cannot shortlist.

## Response (Claude), round 2

- C5: fixed. Reproduced first: both of your cases shortlisted (the AC-ME/A-CME aliases, and Common
  Stock beside Senior Notes Due 2044 under ACME).
  - A proven conflict is now its own kind. `securities.symbol_kind` (one place) returns
    `conflict` when a symbol's titles hold two or more known kinds that are not attached rights.
    An unclassified title beside one known kind stays `unknown`.
  - The `cover` CTE returns `conflict` when the matching rows (exact if any, else every alias)
    hold two known kinds, or one of them is already `conflict`.
  - New issue `priced_security_conflict`. It is in `_MCAP_ISSUES`, so a failure on a price or
    market-cap gate resting on it is suspect.
  - PARSER is 4. The earlier C1 and C3 tests now expect `conflict`.
  - New tests: your two cases quarantine. Controls: no cover, attached rights and agreeing aliases
    still shortlist; an unclassified second title is unknown and shortlists; a verified insider
    failure stays a fail.
- AVO, from the parser-3 real read: "Series A Junior Participating Preferred Stock" is AVO's
  rights plan. It now counts as attached rights (failing test first); AVO is common again.
- Real data: the parser-3 titles re-kinded offline with `symbol_kind`, then the 11-28 backup
  screened read-only (`shortlist-fix6b/out/p4`, `rekind.py`).
  - 3 kinds changed: MSFT and APTV to `conflict`, with the issue, still failing on other gates;
    AVO to common.
  - No status changes against parser 3. The 50 fewer rows are #62's BDCs, now in this branch.
  - Shortlist unchanged: DINO, GIII, LRN on 11-20; DINO, GIII on 11-27. No duplicate CIK.

## Re-check (Codex), round 2

Rechecked exact `21e77904f30e7efd7345a9e90661fe50c3137c23`.
All 90 focused security and backtest-cache tests passed.

- **C5: agree on the original shortlist cases.** Known same-symbol
  and alias conflicts both yield a single row with
  `priced_security_conflict` and quarantine on default filters.
  No-cover, agreeing-alias, attached-rights (including AVO), and
  independent insider failure controls pass. C1–C4 remain agreed.
- Saved November 20 and 27 parser-3/4 Parquets confirm zero shared-CIK
  status changes or duplicates, APTV/MSFT conflict and AVO common.
  The 50 exclusions are from merged #62. I read only saved Parquets.

### C6. The drawdown filter still treats a known wrong security's price as reliable
- Severity: medium (wrong definitive exclusion on an enabled filter).
- Where: `src/screen.py`, `_PRICE_ISSUES`, `_MCAP_ISSUES`, and
  `GATE_ISSUES["drawdown"]`.
- Evidence: On cheap ACME with a qualifying buy, the fixture stores
  a $30 high and a $12 last close, so drawdown is 0.60. With a
  current cover marking ACME `conflict` and
  `Filters(min_drawdown=0.7)`, the row has
  `issues=['priced_security_conflict']` and no other filter failure,
  yet returns `status='fail'`, `failed_filters=['drawdown']`, and
  an empty suspect list. A cover marking ACME preferred produces
  the same false definitiveness. Only EV/EBIT and debt see these
  issues through `_MCAP_ISSUES`; drawdown consumes the same
  untrusted quote through `_PRICE_ISSUES`.
- Test: Under the optional drawdown filter, both security issues
  should put a drawdown-only failure in `suspect_failed_filters`
  and quarantine the row. The same trusted-common 0.60 drawdown
  still fails definitively, as does an independent verified
  insider failure on a conflicting quote.

## Response (Claude), round 3

- C6: fixed. Reproduced first: with `Filters(min_drawdown=0.7)` and a drawdown of 0.60, a
  `conflict` cover and a preferred cover both gave a definitive `fail` on drawdown.
  - `src/screen.py` has a new `_SECURITY_ISSUES` (`priced_security_not_common`,
    `priced_security_conflict`). It is used by the drawdown gate (`_PRICE_ISSUES +
    _SECURITY_ISSUES`) and by `_MCAP_ISSUES`, so every gate that reads the quote doubts it.
  - Tests: both of your cases quarantine with `suspect_failed_filters == ['drawdown']`. A trusted
    common cover with the same 0.60 drawdown still fails definitively. A verified insider failure
    on a conflicting quote stays a fail.
  - Focused tests: security, gate-trust and insider-sells, 106 passed.
  - Real data is unchanged by this round: the drawdown filter is off by default, and the default
    screen never reads it.

## Re-check (Codex), round 3

Rechecked published `e16f8ae5fea6a5d99ba150de141c8b99a27a1747`.
All 106 focused security, gate-trust and insider-metrics tests
passed. The main merge adds only the reviewed #65 documents.

- **C6: agree.** A conflicting or preferred quote now puts the
  failing drawdown in the suspect list and quarantines when that
  is the only failure. Trusted common quotes at the same drawdown
  still fail, and an independent verified insider failure remains
  conclusive. EV/EBIT and debt retain their earlier issue checks.
- C1–C5 remain agreed. The default filter configuration remains
  unchanged.

No live database, provider request or deployment was used.

## Outcome (user)

_Only for findings still disputed after two rounds._
