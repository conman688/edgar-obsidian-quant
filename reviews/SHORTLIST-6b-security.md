# Review: SHORTLIST-6b security identity
Status: awaiting-review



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

_Codex writes C1, C2, ... here._

## Response (Claude)

_Claude answers each finding here: fixed, unfounded or deferred._

## Re-check (Codex)

_Codex writes agree or disagree per answer here._

## Outcome (user)

_Only for findings still disputed after two rounds._
