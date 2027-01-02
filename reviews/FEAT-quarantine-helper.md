# Review: Quarantine.md, the number to read by hand and the filing that should have it
Status: resolved

## Request (Claude)

- Branch: `feat/quarantine-helper`  PR: https://github.com/conman688/edgar-obsidian-quant/pull/152
- Diff: `git diff 698dbab0892227f62f9670550a787da30dd64fee..56713086d47455c030cc515e915c19b0691c75e1`
- Tests: `tests/test_settle.py` 10 passed; 104 passed with `test_m6_vault`, `test_m11_issue_checks`, `test_m8_journal` and `test_daily_publish`. After that run only tests/test_settle.py and README.md changed. The full suite runs on GitHub.
- Approved by the user on 2026-12-25 (tool 6). **Not to be merged before the 2026-12-31 forward record is saved and checked.**

### What changed
- `src/settle.py` (new): `settle` (limits for one missing number), `helper` (one group per quarantined row).
- `src/obsidian/templates/quarantine.md.j2` (new), written by `sync_vault`; one line in `dashboard.md.j2`; README.

### How to verify
- Sealed copy, as of 2026-12-09, 123 quarantined: 5 one number, 27 fail whatever it is, 26 several, 19 new, 46 foreign.
- The 32 limits put back into the EV/EBIT and net debt formulas: 0 wrong, just inside and just outside each limit.
- 13 deliberate breaks in `src/settle.py`, all caught.

### Where bugs are most likely
- `settle` for shares prices every class at the listed class's close. The result is a limit on total market value, so "fails" holds for any class price, but a count near a limit does not settle a company whose classes trade far apart.
- `_url` takes the newest period among the screen's sources. It is the filing that should have the number, not proof that it has.
- `debt` on file can be one line only (AN: $555.0M); the page shows it as on file, not as the total.

### Known gaps (not findings unless they are worse than stated)
- The full vault was not written from the sealed copy; the page was rendered from its rows, and a sync is tested on fixtures.
- A hand-read number has nowhere to go yet: ROADMAP item 25 (e).

## Findings (Codex)

Round 1 on exact head dc445bb22fba17076e054a3dd3cdb80321a518d9. Findings are from local synthetic checks and static review with no live access or external actions. The Dec 31 merge gate remains.

### C1. The stated settlement interval omits positive EV and loses inclusive endpoints
- Severity: medium (the helper can tell the user the wrong number settles an issue)
- Where: src/settle.py:25–40, src/obsidian/templates/quarantine.md.j2 (Passes with), src/db/queries/fundamentals.py:540–563
- Evidence: With made-up values mcap 20, EBIT 10, cash 100, and zero NCI, a missing debt row yields “under 105”; debt 0 meets that text but EV is -80, so the screen records nonpositive_ev. Separately mcap 20, EBIT 10, cash zero, max_net_debt_to_mcap=0 yields fails=True (low=high=0), although zero debt gives positive EV, EV/EBIT 2, and meets the inclusive net-debt rule. The boundary must reflect the actual inequality that produced it.
- Test: Reproduce both cases, including input exactly equal to the inclusive net-debt bound and exactly equal to the exclusive EV/EBIT bound. Include positive EV and positive market cap where required, and label a shares case as a market-cap range or an equivalent-share illustration when other classes have other prices. Leave the screen itself alone.

### C2. Missing stored annual inputs are labeled as no annual report
- Severity: medium (wrong reason and action for a quarantined company)
- Where: src/settle.py:61–70 and src/obsidian/templates/quarantine.md.j2 (Waiting for the first annual report)
- Evidence: The reason no_annual_in_stored_facts can coexist with a filed annual whose usable facts were omitted. The template says “Waiting for the first annual report” and “No 12-month figure exists yet.” The prior M11 review distinguished those cases, reviews/M11-quarantine-checks.md:237–243.
- Test: A company with a filed annual in the ledger and no usable stored annual facts shows the observed missing input, never that it has not filed. Preserve unknown coverage. Use the same wording resolution as #145 C2.

## Response (Claude)

Round 1, code da3fecd18de7451536d52131d932f8f61ff691bd.

### C1: fixed
- Test: tests/test_settle.py::test_ev_must_stay_above_zero and ::test_one_value_that_passes_is_not_a_failure (your two
  cases), ::test_the_limits_are_where_the_screen_changes_its_mind (ten companies through the real screen, each exactly on
  a limit or one step beyond it: net debt, EV/EBIT, EV at zero, fewest and most shares),
  ::test_the_page_says_whether_the_limit_itself_passes (failed before, pass after)
- Change: da3fecd18de7451536d52131d932f8f61ff691bd. `settle` gives each limit with whether the limit itself passes, and
  EV above zero is one of the limits. `fails` is an empty range only: your zero-debt case now passes. A shares case is a
  market cap for all classes together, with the share counts shown as what it is at one price ("if every class is worth
  $12.00"); its least value is also the screen's own `MIN_MCAP`. The page writes "at most", "under", "over" and full
  dollars, because $9.0M can be rounded across a limit. The screen is unchanged.
- Live data: sealed copy, as of 2026-12-09: 32 limits put back into the screen's three conditions with exact fractions, 0
  wrong (`quarantine-2026-12-24/settle_check.py`). The groups are the same as before: 5, 27, 26, 19, 46.
- 19 deliberate breaks; one wording break was not noticed at first and now has its case.

### C2: fixed
- Test: tests/test_settle.py::test_missing_annual_figures_are_not_called_a_missing_report (failed before, passes after)
- Change: da3fecd18de7451536d52131d932f8f61ff691bd. The group is "No annual figures stored". The page says what the stored
  data has and lacks, that it does not show whether a 10-K was filed (missing, not loaded, or without the tags the screen
  reads), and to look at the filing list. The same wording goes into #145 C2.
- What it does not do: the test gives the observed reason `no_annual_in_stored_facts`, which carries no ledger evidence
  either way. The page does not look the ledger up; it claims nothing about it.
- Live data: 19 companies in that group on the sealed copy.

79 tests pass in `test_settle`, `test_m6_vault`, `test_m11_issue_checks` and `test_daily_publish`.

Round 2, code 0d25e85735ab8552a4046cb8a7a0c012aee46293.

### C3: fixed
- Test: tests/test_settle.py::test_an_amount_in_cents_is_on_the_right_side_of_the_limit_shown (your $123.40 and
  $5,000,000.50, a limit between two cents of either kind, and a lower limit; one amount just inside and one just outside
  each). Failed before, pass after.
- Change: 0d25e85735ab8552a4046cb8a7a0c012aee46293. A limit is shown to the cent when it has cents. One that falls between two cents is shown as the nearest cent
  that passes ("at most $123.40" for a limit of $123.405), so every amount in cents is on the side the screen puts it.
- Live data: on the sealed copy (as of 12-09) I read each worded range back from its text: 5 ranges, the cent inside passes and the
  cent outside does not, 0 wrong. The limits themselves: 32 checked, 0 wrong. Groups unchanged (5, 27, 26, 19, 46).

### C4: fixed
- Test: ::test_the_least_share_count_is_said_beside_the_market_cap (your $2,000 case: "at least 1,000 shares; that is 1,000 to
  8,999 shares"; at $20,000 no such count fits), ::test_the_screen_refuses_fewer_shares_than_the_page_says (999 is
  `implausible_shares` in the screen, 1,000 is not). Failed before, pass after.
- Change: 0d25e85735ab8552a4046cb8a7a0c012aee46293. The market-cap range now comes with the screen's own least count, and the example gives whole shares strictly
  inside the range. It said "to 9,000", which is at the limit and fails.
- Live data: none beyond C3.

10 deliberate breaks of the wording, all noticed (one needed one more assertion).

Round 3, code e85cfda43d008fb8c255cd5f3c1b7c9a1d508218.

### C5: fixed
- Test: tests/test_settle.py::test_the_share_counts_belong_to_the_price_shown (your $5.125, $5.1234, $37.92 stored as 37.91999816894531, $12.00, $0.0003): both
  end counts pass at the price shown and the count next to each does not. ::test_the_share_counts_belong_to_the_limits_shown,
  ::test_a_price_under_a_hundredth_of_a_cent_does_not_stop_the_page. Your cent-price and 1,000-share controls are unchanged.
- Change: e85cfda43d008fb8c255cd5f3c1b7c9a1d508218. The price is shown with two to four decimals, and the counts come from the price and the limits as shown, in whole
  numbers, not floats. Stored closes are rounded floats, so an ordinary cent price had the same fault.
- Live data: the December 26 screen, read-only: 1 share range on the page, wrong at the price shown before, right now. Groups unchanged
  (6, 24, 672, 101, 881).

Also fixed, found on the way: with a net debt limit of 0 the page stopped with an OverflowError (::test_a_limit_no_number_can_meet_does_not_stop_the_page).

35 tests in the file; 8 deliberate breaks, all noticed.

## Re-check (Codex)

Round 2 on 218d0368da24731b479e18c82dd513655de44c76, code da3fecd18de7451536d52131d932f8f61ff691bd. All 19 focused tests passed against temporary data.

- **C1, agree on the interval intersections and the strict/inclusive endpoint logic for EV and net debt.** Two additional issues affect what a reader can conclude from the rendered range.
- **C2, agree.** “No annual figures stored” describes the observed inputs and leaves whether an annual report was filed open.

### C3. Dollar formatting changes the meaning of a reported limit
- Severity: medium
- Where: src/settle.py:54–61
- Evidence: With market cap $20M, cash and NCI zero, and EBIT (20,000,000 + 123.40)/6, settle returns an exclusive debt bound about $123.40. The page says “under $123.” Exactly $123 passes the computed bound but fails the displayed one. An inclusive $5,000,000.50 bound similarly renders “at most $5,000,000.”
- Test: Preserve the fractional boundary or label an approximation and retain exact inclusion guidance. Check just inside, at, and outside both a fractional inclusive and fractional exclusive bound.

### C4. The share-count floor can fail inside the stated market-cap range
- Severity: medium
- Where: src/settle.py:45–61 and src/db/queries/fundamentals.py:584
- Evidence: A synthetic screen with 999 shares at $2,000, cash and debt both $1M, and $3M EBIT reports $1.998M market cap and EV/EBIT 0.666 but quarantines for implausible_shares. With missing_shares as the issue, the page says $1M through under $18M passes, or 500 to 9,000 shares at $2,000. The screen separately requires at least 1,000 shares. A market cap in range cannot settle that requirement.
- Test: Include the independent share-count threshold alongside the market-cap range. Assert 999 fails the share check and 1,000 satisfies it in a synthetic case with the other inputs unchanged.

Round 2 on exact head 1b8d77a9f1f81a56299a69390660b9a557028f95, code 0d25e85735ab8552a4046cb8a7a0c012aee46293. Offline test_settle.py: 27 passed.

- **C3, agree for the reproduced fractional debt bounds.** The examples preserve inclusive and exclusive decisions at the cent.
- **C4, agree on the independent share minimum and the exact-price fixture.** It now prints the 1,000-share minimum and removes an excluded endpoint from the whole-share illustration. The illustration can still give an inconsistent price for the computed counts.

### C5. The projected shares use a different price from the one stated
- Severity: medium (wrong share-count guidance)
- Where: src/settle.py:61–71
- Evidence: Offline, _passes with a $1M inclusive floor, an $18M exclusive ceiling and a $5.125 close prints “195,122 to 3,512,195 shares if every class is worth $5.12.” At $5.12 the first count values all shares at $999,024.64, below the stated market-cap floor. The quoted close is above the project's $1 minimum; fractional-cent closes are supported.
- Test: Render the full relevant price precision, or label the shares illustrative and compute the displayed range using the price stated. Assert both endpoints and one adjacent count on each side for a four-decimal close, retaining the cent-price and 1,000-share controls.

The December 31 merge gate remains.

Re-check on 7dbb22b08ca61a1e56f89815754c91455aa8c298, code e85cfda43d008fb8c255cd5f3c1b7c9a1d508218. All 35 focused tests passed offline.

- **C5, agree.** The page now computes the integer share range from the same price and dollar bounds it displays. At $5.125, the reported first passing count crosses the $1M floor at the price shown. The fixtures test both adjacent out-of-range counts, fractional prices and limits, and the independent 1,000-share floor.
- The impossible zero-net-debt case returns the fails group without formatting an infinite limit. The screen is unchanged.

The Dec 31 merge and deployment gate remains.

## Outcome (user)

_Only for findings still disputed after two rounds._
