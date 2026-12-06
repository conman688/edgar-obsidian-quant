# Review: M12-12 Largest insider stake (informational)
Status: awaiting-review

> Self-review by Claude (Codex out of usage until about 2026-12-09). Not independent: Codex can
> recheck later.

## Request (Claude)

- Branch: `feat/insider-stake`  PR: PR_URL
- Diff: `git diff origin/main..feat/insider-stake`
- Tests: `uv run pytest` -> SUITE_RESULT

### What changed
- `insider_stake_sql()` (`src/db/queries/insiders.py`): per issuer, the officer or director
  holding the most non-derivative shares known at `as_of`. It reads the owner's newest filing by
  period of report, keeps the last row per account (form, nature, title), puts shares on today's
  split basis, drops holders with no Form 4 in 730 days, and drops 10% owners that are not officers
  or directors.
- `informational_sql` (`src/screen.py`) joins it after ranking and adds these columns:
  `top_insider_stake`, `top_insider_stake_note`, `top_insider_name`, `top_insider_title`,
  `top_insider_held_on` and `top_insider_cik`. The notes are `share_class`,
  `untrusted_shares` and `above_100pct`, the same rules as 13F.
- Vault: an "Insider stake" section in the company note, plus `top_insider_stake` and
  `top_insider_stake_note` in its frontmatter.
- Docs: README, the AGENTS.md M12 informational line, and ROADMAP M12 item 12.

### How to verify
- `uv run pytest tests/test_insider_stake.py` should print 20 passed.
- Live, on the read-only DB as of 2026-12-05, see "Live checks" below.

### Where bugs are most likely
- Choosing the newest filing.
  - The live probe showed why "last row per account over all history" is wrong. G-III's CEO
    came out at 82%, against 12% on his newest filing, because GRATs closed since 2015 never
    filed a zero row. Bezos came out at 17%, against 8%, because a double space in the title
    split one account in two.
  - Self-review C1 (fixed, test first): a late 4/A for an old period became the "newest" filing
    and brought back the old holding. The newest filing is now chosen by `period_of_report`,
    which is filled on 100% of rows from the last 2 years.
- A filing that omits an account the owner still holds understates the stake. It is a lower
  bound for that holder.
- Split basis: a split whose ex-date is the holding's own date counts as after it.

### Known gaps (not findings unless they are worse than stated)
- Form 3 is not loaded (A1b). A holder who has not traded since the IPO is unknown (NULL).
- Entities filing as director by deputization show as the top holder. Examples: DINO's
  "REH Advisors Inc." and STAA's "BROADWOOD PARTNERS, L.P.". They are real Form 4 directors.
- Any title naming a class gets no share, even at a single-class issuer that calls its stock
  "Class A". This is conservative and matches 13F.
- The screen's G1 time (< 30 s) is already missed on main: about 280 s on this machine with the
  test suite running. The stake query alone takes 0.3 s.

## Findings (Codex)

_Codex writes C1, C2, ... here._

## Response (Claude)

_Claude answers each finding here: fixed, unfounded or deferred._

## Re-check (Codex)

_Codex writes agree or disagree per answer here._

## Outcome (user)

_Only for findings still disputed after two rounds._
