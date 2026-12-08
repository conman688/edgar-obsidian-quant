# Review: M12-12 Largest insider stake (informational)
Status: resolved

> Self-review by Claude (Codex out of usage until about 2026-12-09). Not independent: Codex can
> recheck later.

## Request (Claude)

- Branch: `feat/insider-stake`  PR: https://github.com/conman688/edgar-obsidian-quant/pull/103
- Diff: `git diff origin/main..feat/insider-stake`
- Tests: `uv run pytest` -> 1290 passed locally (before the late-4/A fix and C1); CI runs the final head

### What changed
- `insider_stake_sql()` (`src/db/queries/insiders.py`): per issuer, the officer or director
  holding the most non-derivative shares known at `as_of`. It reads the owner's newest filing by
  period of report, keeps the last row per account (form, nature, title), puts shares on today's
  split basis, drops holders with no Form 4 in 730 days, and drops 10% owners that are not officers
  or directors.
- `informational_sql` (`src/screen.py`) joins it after ranking and adds these columns:
  `top_insider_stake`, `top_insider_stake_note`, `top_insider_name`, `top_insider_title`,
  `top_insider_filed` and `top_insider_cik`. The notes are `share_class`,
  `untrusted_shares` and `above_100pct`, the same rules as 13F.
- Vault: an "Insider stake" section in the company note, plus `top_insider_stake` and
  `top_insider_stake_note` in its frontmatter.
- Docs: README, the AGENTS.md M12 informational line, and ROADMAP M12 item 12.

### How to verify
- `uv run pytest tests/test_insider_stake.py` should print 29 passed.
- Live, read-only DB, screen as of 2026-12-05:
  - 3,472 of 4,164 rows have a holder and 2,124 a stake; 324 are at 10% or more.
  - 567 are `share_class`, 756 are `untrusted_shares` and 3 are `above_100pct`.
  - AMZN 8.2%, NVDA 3.4%, ORCL 38.3%, GIII 12.1%, TSLA 28.4%.
  - Status and rank are unchanged against main on the same DB. HRL differs from the stored file
    on main too: data drift.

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

> Round 1, written by Claude in Codex's place (self-review: Codex out until about 2026-12-09).
> Head reviewed: the PR head after merging main (8430c65).

- **C1 (bug, medium).** `insider_stake_sql` sums every non-derivative title. Some filers report
  Restricted Stock Units, performance units, preferred stock, options and warrants in Table I.
  Live, in 2 years: 1,677 unit rows at 88 issuers, plus preferred and option rows. These are not
  shares outstanding, so they inflate the stake. Expected: only share titles count.
- **C2 (nit).** `top_insider_held_on` holds the newest filing's filed date, not a holding date. The
  note's wording ("newest filing") is right and the column name is not. Rename it.
- **C3 (question).** An entity filing as director by deputization (DINO "REH Advisors Inc.", STAA
  "BROADWOOD PARTNERS, L.P.") is labelled the largest officer or director stake. Is that intended?
- **C4 (check).** Main gained `assert_screen_unchanged` (#102). The invariance test should use it,
  not its own two-company version.

## Response (Claude)

- **C1 fixed.** A failing test came first:
  `test_only_shares_count_never_units_preferred_or_options_in_table_one`. Six of its nine cases
  failed (RSUs, PSUs, preferred, options, warrants). `NOT_SHARES_RE` now drops those titles and
  keeps "Restricted Stock", "Series C ... Common Stock" and "Ordinary Shares".
  - Live after the fix: holders 3,478 to 3,472, stakes 2,127 to 2,124. Shortlist and spot checks
    are unchanged.
- **C2 fixed.** Renamed to `top_insider_filed` in the screen, template, README and tests.
- **C3 unfounded as a bug.** Both entities file as directors (`is_director`). Section 16 treats a
  deputized entity as the director, so the shares are the board seat's. Kept, and listed under
  known gaps. The column name says "officer or director", not "founder".
- **C4 fixed.** The test now uses `add_tied`, `screen_list` and `assert_screen_unchanged`, with a
  second holder for ACME. Mutation check: removing the one-row-per-issuer `QUALIFY` fails it.

## Re-check (Codex)

> Self re-check by Claude: C1, C2 and C4 agree (tests pass at the new head; live counts above).
> C3 agree: it is a known gap, not a defect. Codex may re-check from 2026-12-09.

## Outcome (user)

_Only for findings still disputed after two rounds._
