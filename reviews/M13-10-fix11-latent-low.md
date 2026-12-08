# Review: M13 item 10 fix 11, four latent low issues
Status: resolved

> Self-review by Claude (Codex out of usage until about 2026-12-09). Not independent: Codex can
> recheck later.

## Request (Claude)

- Branch: `fix/latent-low`  PR: https://github.com/conman688/edgar-obsidian-quant/pull/109
- Diff: `git diff origin/main..fix/latent-low`
- Tests: `uv run pytest` (full suite, local) and CI

### What changed
- 13D/G (`src/db/queries/holders.py`, `stakes_sql`):
  - an unreadable percent (NULL) no longer ends or hides a stake;
  - an initial 13D or 13G counts, of unknown size: Rule 13d-1 means it is filed only above 5%;
  - a holder whose latest amendment has no percent goes in a new `stakes_unread` count. That
    holder is not in `holders_13d` or `holders_13g`, and the stake is not ended;
  - `new_13d` is NULL when no counted holder is new but an unread one could be.
  - `screen.py` adds `stakes_unread` (NULL where 13D is not covered). `sync.py` adds it to the
    frontmatter. The company note names unread holders and shows "percent unreadable".
- Forensics (`src/forensics.py`, `assess`):
  - missing acquisitions put `acquisitive` in `unknown`;
  - a missing impairment line, with no known line at 5%, puts `impairment` in `unknown`;
  - the note says "Not checked (no value tagged for the year): ...". Vault only.
- Won't fix, with evidence in ROADMAP: the 13F CUSIP mapping reading later sightings, and the
  live screen's same-day cluster.
- Tests:
  - `tests/test_m12_13dg.py`: 4 new tests, all failing before the code.
  - `tests/test_m7_text.py`: 3 new tests (6 cases); 4 cases failed before the code.
  - Two debt-wall tests now set the flows to 0, so they test only `debt_wall`. Before, they
    asserted the whole `unknown` list with every flow missing.

### How to verify
- `uv run pytest tests/test_m12_13dg.py tests/test_m7_text.py`: 78 passed.
- Live, read-only, 2026-12-04, main (50b40a3) against this branch:

  | | main | this branch |
  |---|---|---|
  | Screen rows changing status or rank | | 0 of 4,164 |
  | Issuers with a stake row | 3,853 | 3,860 |
  | `holders_13d` changed | | 7 issuers |
  | `holders_13g` changed | | 2 issuers |
  | Unread holders (`stakes_unread`) | | 76, at 76 issuers |
  | `new_13d` true | 124 | 124 (none NULL) |
  | Forensic flags changed | | 0 of 3,574 companies |
  | `forensic_unknown`: `acquisitive` / `impairment` | 0 / 0 | 2,302 / 2,817 |

### Where bugs are most likely
- `stakes_unread` covers 13D and 13G but is gated by `has_13d`. Before `XML_13G_FROM`, no 13G
  rows are loaded, so none can be unread.
- `top_filer_13d` with only stakes of unknown size: `arg_max(filer_name, coalesce(pct, -1))`
  names one; a readable percent always wins.

### Known gaps (not findings unless they are worse than stated)
- Impairment is not checked in 87% of notes. The concept map reads `GoodwillImpairmentLoss` and
  `AssetImpairmentCharges` only, and 793 10-Ks since 2025-06 tag
  `ImpairmentOfLongLivedAssetsHeldForUse`. Widening the concepts would be a separate item.
- A holder whose unreadable amendment is a 13G/A after an initial 13D is not a `new_13d`
  candidate.

## Findings (Codex)

> Round 1, written by Claude in Codex's place (self-review).

- **C1 (noise).** "Not checked" now shows on most company notes. Is the note still useful?
- **C2 (check).** Does the change touch the backtest snapshot fingerprint, or any M13 input?
- **C3 (check).** Could counting initial filings with a NULL percent add a holder that is not
  above 5%?

## Response (Claude)

- **C1 intended.** Before, the same notes said nothing, so a reader took "no flag" as checked
  clean. The line is one sentence, and the table already showed "-" for each missing value. The
  real gap is the concept coverage: it is recorded as a known gap, not hidden.
- **C2 unfounded.** `stakes_sql` and `assess` are read only by `informational_sql`, the vault and
  `m13.labels`. `m13.labels` sets `new_13d` to None and reads `holders_13d IS NOT NULL` (coverage
  only), which does not change. The `metrics_sql` pin test passes unchanged.
- **C3 unfounded.** Rule 13d-1 requires an initial 13D or 13G only for beneficial ownership above
  5%. A filing below that is an amendment, and a NULL amendment is unread, not counted. Live, 7
  issuers gain a 13D holder and 2 a 13G holder.

## Re-check (Codex)

> Self re-check by Claude: C1 to C3 agree. Codex may re-check from 2026-12-09.

## Outcome (user)

_Only for findings still disputed after two rounds._
