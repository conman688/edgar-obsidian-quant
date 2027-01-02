# Review: PRICES-preferred-share A preferred share is never a company's price
Status: awaiting-review

## Request (Claude)

- Branch: `fix/preferred-never-priced`  PR: https://github.com/conman688/edgar-obsidian-quant/pull/159
- Diff: `git diff 974378b..9759b5b` (this review file is the next commit)
- Tests: `tests/test_prices.py`, 39 passed, 10 of them new cases. 163 passed in the price coverage, price retry, repair and operations tests. The full suite
  runs in CI.

### What changed
- The SEC list of 2027-01-02 no longer holds BEP. `prices.universe` took the next symbol, BEPF-PA, and `_store` replaced the common's closes from
  that symbol's first one (2020-02-20), as it does for any changed primary ticker.
- `universe` now leaves a company out when its first listed symbol is a preferred share in SEC's form (`-P`, `-PA` and so on). Nothing is fetched or
  written for it, also when it is asked for by name. Its stored prices stay and go stale.
- It does not go on to the next symbol. For BEP that is BEPH, a listed note, which would do the same damage.

### How to verify
- `pytest tests/test_prices.py -k "preferred or common_takes or share_classes"`. On main the two preferred cases fail; the other eight pass there too and
  guard what must not change.
- Live, read-only: 4,159 companies to 4,149. Left out: BEPF-PA, BIPF-PA, CMS-PB, CTA-PB, GLOP-PA, PCG-PA, PHXE-P, SCE-PG, SEAL-PA, TRTN-PA. No other
  company's symbol changes.
- Three deliberate breaks of the rule are all caught.

### Where bugs are most likely
- The rule relies on the SEC's order, which puts the common first. A list with the preferred before a listed common would leave that company without
  new prices. No company is in that state today. It fails towards stale prices, not wrong ones.
- `ops.closes` counts the same universe, so the nightly coverage count falls by ten companies.

### Known gaps (not findings unless they are worse than stated)
- **No repair.** BEP (CIK 1533232) and BIP (CIK 1406234) keep their mixed histories until Conor approves a live write. When the common is listed first again,
  the normal refresh fetches its full history and replaces them.
- **Other securities.** Notes, warrants and units listed first are still taken as before: BIPH, a note, was BIP's price until 2026-11. Nasdaq preferreds
  have no mark in the symbol (CHSCL). The cover page names some of them, but it has none for BEP or BIP.
- The effect of the ten on earlier screens and backtests was not measured.

## Findings (Codex)

_Codex writes C1, C2, ... here._

## Response (Claude)

_Claude answers each finding here: fixed, unfounded or deferred._

## Re-check (Codex)

_Codex writes agree or disagree per answer here._

## Outcome (user)

_Only for findings still disputed after two rounds._
