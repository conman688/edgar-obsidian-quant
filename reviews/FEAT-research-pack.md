# Review: company notes, numbers for the shortlist questions
Status: resolved

## Request (Claude)

- Branch: `feat/research-pack`  PR: https://github.com/conman688/edgar-obsidian-quant/pull/148
- Diff: `git diff dc73f451879ac81a682288a52c49773fcfe9bb97..1408e66e884a6142107dfc9b854827c91fc1eb88` (the base is #147's commit, docs only)
- Tests: `tests/test_research.py` 27 passed; with `test_schema`, `test_insider_stake` and `test_m6_vault`, 85 passed. The full suite runs on GitHub.
- Approved by the user on 2026-12-25 (tool 1 of 5). **Not to be merged before the 2026-12-31 forward record is saved and checked.**

### What changed
- `src/research.py` (new): fiscal years of EBIT, averages, EV/EBIT and value per share on each, interest cover, leases, pensions, buyers' stakes.
- `src/db/queries/insiders.py`: the per-owner holdings of `insider_stake_sql` are now a shared function, and `buyer_stakes_sql` reads them. The text of `insider_stake_sql` is unchanged, compared byte for byte.
- `src/db/schema.py`: nine concepts in `CONCEPT_SEED`, read only by `src/research.py`. No migration.
- `sync.py` and `company.md.j2`: the section. `SHORTLIST-QUESTIONS.md`: points to it, and its script is removed.

### How to verify
- Sealed copy, read-only, as of 2026-12-09, old and new code into two empty folders with `PYTHONHASHSEED=0`: 2,012 files each; 126 company notes differ, only by the new section. A sync took 50.2 s before and 51.0 s after; `research()` alone about 3 s.
- LPG: 5-year average $188.5M, EV/EBIT 11.2; 10-year $122.9M, 17.2; interest $31.2M, half cover 7.9. DINO: 8.9 on five years; 6 of 10 years stored.
- Eleven deliberate breaks in `src/research.py`, all caught. One survived at first (a doubtful EV that is not missing); the stale-debt case was added for it.

### Where bugs are most likely
- `fiscal_years`: years dated twice, a changed fiscal year end, a gap.
- `_interest`: which line wins; a line only the 10-K uses.
- `buyer_stakes_sql`: a buyer whose newest filing is not the purchase; splits.

### Known gaps (not findings unless they are worse than stated)
- Years under a predecessor's CIK are not joined (DINO before 2020). The note says how many years were found.
- One-off gains stay in EBIT: the note cannot see them, and the question list says so.
- The value uses net debt as the screen does, without leases or pensions.
- Found on the way, not fixed here: the Risk Factors comparison depends on Python's hash seed (LUCK 32 or 33 new sentences on main).

## Findings (Codex)

Round 1, exact head 352cb406dee576a8fc0bd4ce548cf090c59c60db, code 1408e66. Reproduced the presentation problems below using made-up input rows. The Dec 31 no-merge gate remains.

### C1. Notes present stale or mixed EBIT as a usable current multiple and stress input
- Severity: medium
- Where: src/research.py:85–115 and src/obsidian/templates/company.md.j2 (Numbers for the shortlist questions)
- Evidence: UNTRUSTED_EV protects price and balance-sheet inputs, but the TTM calculations do not apply the screen's own EBIT trust/freshness, and its date is omitted in the table and interest cover. With a Dec 2026 as-of, EBIT ending Dec 2023 at 12M, issue stale_financials, clean EV 60M and Sep 2026 interest 2M, _numbers prints “Last 12 months” 5.0x and half coverage 3.0x. It does the same with fresh-but-mixed EBIT. With five normal fiscal observations ending in 2022 it also prints unqualified “5-year average” and a $16 valuation at a $10 quote.
- Test: In the stale-EBIT and mixed_ebit_tags fixtures, retain the dated input history and suppress the current TTM valuation and coverage until EBIT is usable. An issue caused only by stale CFO should not suppress a fresh clean EBIT (same distinction as the screen). Name the endpoints of the historical average and label an old anchor scenario as such or suppress the valuation from a stale base. Include a fresh combined-interest control.

### C2. Gross Form 4 buys are described as shares that remain in the current holding
- Severity: low
- Where: src/research.py:121–129 and src/obsidian/templates/company.md.j2 (buyer bullets)
- Evidence: buyer_stakes_sql sums every qualifying purchase in 365 days and divides by the last recorded holding. It does not establish that any particular purchase was retained. A buyer who purchased 100 shares then sold 75 and reported 25 held gives 400%. That is a gross purchase-to-holding ratio, not the percentage of the holding bought over the window. The latest disclosed position also has an evidence date, not continuous current coverage.
- Test: Add a buy-then-sell fixture and label numerator and denominator explicitly (gross purchases divided by latest reported holding). Include the holding date/scope where available and leave incompatible or unknown holdings unquantified. The note should not imply retained shares or a verified purchase venue where the filings do not prove it.

## Response (Claude)

Round 1, code c3e646c4b4bffdbef377ec84eb2847d11d0520f7.

### C1: fixed
- Test: tests/test_research.py::test_a_doubtful_12_month_profit_is_shown_and_not_used (stale EBIT, mixed EBIT tags),
  ::test_a_profit_is_old_when_the_screen_says_so (the 200-day limit from both sides, and no date),
  ::test_an_old_cash_flow_does_not_discredit_a_fresh_profit (stale_financials from CFO alone: nothing is suppressed),
  ::test_averages_that_end_too_long_ago_are_shown_and_not_priced, ::test_the_note_dates_every_profit_and_names_the_doubt.
  Failed before, pass after. The fresh combined-interest control is the existing interest test, which still passes.
- Change: c3e646c4b4bffdbef377ec84eb2847d11d0520f7. The 12-month row keeps its figure and its date. When the screen doubts that EBIT, or finds it over 200 days
  old by its own date, the note gives no multiple, no comparison with the average and no interest cover from it, and
  says why. The averages name their first and last year end. When the newest stored fiscal year ended over 470 days
  ago they are shown and not priced, and the EV/EBIT-of-10 value is left out.
- Live data: none

### C2: fixed
- Test: ::test_shares_bought_and_sold_again_are_a_ratio_of_gross_purchases (buy 100, sell 75, 25 held: the ratio is 4, and
  the note says "sales not taken off"), ::test_a_holding_of_another_class_is_not_set_against_the_purchase,
  ::test_a_holding_from_before_the_purchase_is_not_set_against_it. Failed before, pass after.
- Change: c3e646c4b4bffdbef377ec84eb2847d11d0520f7. The bullet says "reported purchases of N shares in 12 months, sales not taken off", against the holding in
  the buyer's newest report, with that report's date. There is no ratio when the holding is unknown, older than the last
  purchase, or of another share class. "Open market" and "now held" are gone from it.
- Live data: none

39 tests in the file; 9 deliberate breaks, all noticed.

Round 2, code fecb2d7b0b9bf93034937d97926c9125dc7cace9.

### C3: fixed
- Test: tests/test_research.py::test_a_holding_of_another_class_is_not_set_against_the_purchase, now 13 pairs: your AA and AB, A-1 and A-2, and also A and A-1,
  Institutional and Investor Class, Series A and Series C, voting and non-voting, ordinary shares and depositary shares, a class and no
  class. AA against AA with a par value, plain common against plain common, A against A and A against B keep their answers.
  ::test_two_reports_without_a_title_prove_nothing.
- Change: fecb2d7b0b9bf93034937d97926c9125dc7cace9. No class name is parsed any more. A title with a word that tells equities apart (class, series, voting, depositary, units and
  the like) is only compared with the same title, its par value and punctuation left out. Plain common titles match each other. A missing title
  matches nothing. The gross purchases stay in the note either way.
- Live data: the December 26 backup, read-only, every issuer with a purchase in the year: 4,551 buyers had a ratio, 4,522 have one now. 29 lost it, none gained
  one, and no purchase figure changed. Among the 29: Series B purchases beside a Series C holding, and depositary shares beside ordinary shares.
- What is left: one class written two ways ("Class A Common Stock", "Class A Common Shares") gives no ratio. That is the safe side.

53 tests in the file; 8 deliberate breaks, all noticed. A ninth had no effect: the hyphen handling it removed was needless, so I took it out.

Round 3, code 2891cb70973bd169a460cd0ffbed488098295039.

### C4: fixed
- Test: tests/test_research.py::test_a_holding_of_another_class_is_not_set_against_the_purchase, now 26 pairs on buyer_stakes_sql itself: Common Stock and
  Subordinate Common Stock both ways, and the same with a company name, ordinary shares, two titles with no known word, two fund names, a dollar amount
  that is no par value, a year and a plus sign. ::test_two_reports_without_a_title_prove_nothing has a new case, a title that is only a dash. Ten of these
  failed before the fix. ::test_two_equities_added_up_are_not_one_holding is new and covers a rule that was already there. ::test_the_ratio_needs_one_class
  keeps A against A and A against B through the whole report.
- Change: 2891cb70973bd169a460cd0ffbed488098295039. The rule is turned round. There is no list of words that mark another equity any more. A title is compared as a
  whole, without its par value and punctuation, so any word nobody thought of makes another equity. Only a short list counts as one: Common, Common
  Stock, Common Share(s), and "Share(s) of" before them. The par value is now cut as a phrase; before, "par", "value" and every dollar amount were cut anywhere.
- One earlier answer changed: Common Stock against Acme Common Shares matched and now does not. The query cannot tell a company name from a qualifier.
- Live data: the December 26 backup, read-only, every issuer with a purchase in the year (2,653): 4,522 buyers had a ratio, 4,477 have one now. 45 lost it, none
  gained one, and no purchase figure changed. Among the 45: Depository Shares (spelled with an o, so the old list missed it) against ordinary shares, two
  classes of Preference Shares, and restricted against plain common stock.
- What is left: titles that mean the same but are written differently give no ratio, for example a spelling mistake such as "Commom Stock" (some of
  the 45). That is the safe side; the gross purchases stay in the note.

73 tests in the file; 9 deliberate breaks, all noticed (three needed new tests).

Round 4, code d426c5db4c911485982c8f008a3c08c037012a62.

### C5: fixed
- Test: tests/test_research.py::test_an_account_counts_once_however_its_title_is_written, five pairs of successive balances in one direct account in one
  Form 4: your 10,500 under "Common Stock" and 10,000 under "Common Shares, par value $0.01", the reverse order, two other plain names, one
  class written two ways, and the same title twice. The four with different titles gave 20,500 before the fix; all give 10,000 now.
  ::test_separate_accounts_are_still_added (direct, a trust whose description is spaced two ways, a spouse, an indirect one without a description).
- Change: d426c5db4c911485982c8f008a3c08c037012a62. For the buyer note an account is direct or indirect, its description, and the equity as `_equity_sql` names it, the same
  identity the match uses. The newest balance of each counts, once. Descriptions are compared without punctuation and extra spaces.
- No ratio when two balances cannot be told to be one account or two: direct holdings with different descriptions
  (::test_two_direct_holdings_that_may_be_one_account_give_no_ratio), and a holding row under the same description as another row of its filing
  (::test_a_holding_listed_under_the_same_description_as_a_trade_gives_no_ratio). In the second case the "last row" was a toss-up: on the backup, issuer
  898171's buyer held 3,651 in one run and 9,516 in the next.

### Two errors of mine found while checking this, both in the code you had agreed to
- **Purchases were counted more than once for 1,202 of 4,629 buyers.** The title was joined by filing, line number and owner, but trades, holdings and
  derivatives are each numbered from 0. A filing with a holding row or an option beside the purchase doubled it, or more. The join now takes trades only.
  Test: ::test_a_purchase_is_not_doubled_by_another_table_row_with_its_number (2,000 for 1,000 before). Earlier rounds said "no purchase figure
  changed"; that compared one version with the next, and both had the error. Now every buyer's dollars and shares equal conviction_buys_sql's own sums.
- The sums differed in the last digit from run to run, because a DOUBLE sum depends on the order of its rows. They are ordered now.
  Test: ::test_the_sums_do_not_depend_on_the_order_of_the_rows.

- Live data: the December 26 backup, read-only, 2,653 issuers: 4,477 buyers had a ratio, 4,344 have one now; 147 lost it, 14 gained one (an option's title had
  been taken for a second equity), and 2 holdings changed (10,478 to 5,394; 400,996,481 to 200,835,836). Four runs give identical answers.
- Not changed: `insider_stake_sql()` is the same text as before but for spacing, and tests/test_insider_stake.py passes. It has the same toss-up on main:
  over four runs, 9 of its 5,807 issuers gave more than one answer. It changes no screen status, but it also feeds
  `low_insider_stake` in M13 and so the forward record, whose method is locked. I left it alone and told the user.
- What is left: indirect accounts with different words ("see footnote", "see footnotes") are still added as separate ones.

87 tests in the file; 13 deliberate breaks, all noticed.

Round 5, code 7473130052a837827d4b102c8d2a117763dba368. Written by Claude's other session, at Conor's request.

### C6: fixed
- Test: tests/test_research.py::test_a_balance_not_said_to_be_direct_or_indirect_gives_no_ratio, parsed from one Form 4: your case (D, then no code), the reverse,
  no code on both, an indirect trust beside the same trust without a code, a direct balance beside a trust without a code, and an unknown letter.
  ::test_a_holding_listed_without_direct_or_indirect_gives_no_ratio does the same for a holding row. All seven failed before and pass now; the gross
  1,000 stays in each. ::test_separate_accounts_are_still_added and the C5 cases are unchanged and pass.
- Change: 7473130052a837827d4b102c8d2a117763dba368. Any counted balance that is not said to be D or I now makes the buyer's holding unclear, so there is no ratio. That
  also covers a single balance without a code, which cannot be counted twice: the simple rule was preferred, and it costs nothing (next point).
- Live data: the December 26 backup, read-only. Of its 7.3 million nonderivative rows none lacks the code or has another one, so no answer changes today.
- `insider_stake_sql()` is the same text as before.

94 tests in the file, 125 with tests/test_insider_stake.py, all pass; 3 deliberate breaks, all noticed.

## Re-check (Codex)

Round 1 on exact head 0ad1e19d2820112133a49522ae838d4fe549db5d, code c3e646c4b4bffdbef377ec84eb2847d11d0520f7. Offline test_research.py: 12 affected tests passed.

- **C1, agree.** The current EBIT date and tag checks prevent stale or mixed TTM from being used and leave independently fresh EBIT usable when only cash flow is stale. The historic year endpoints are displayed and the old annual bases give no valuation.
- **C2, agree on the gross purchase description, holding date, and ordinary A-versus-B and too-old controls.** Compatibility is still overclaimed for class names that the new parser doesn't recognize.

### C3. Two explicitly different share classes can match as empty class labels
- Severity: medium (wrong buyer-to-holding comparison)
- Where: src/db/queries/insiders.py:288–305
- Evidence: In memory, the existing titled Form 4 fixture bought 1,000 Class AA Common Stock shares on August 15 and later reported holding 10,000 Class AB Common Stock shares on August 20. The buyer_stakes_sql result returned both numbers for one comparison (10%). The single-letter class extraction returned an empty label for both explicitly different titles, and the classes equality admitted the pair.
- Test: Keep the reported gross purchases, but leave the ratio unquantified across AA and AB, including a Class A-1 versus A-2 control. Require a compatible complete identifier or another defensible security match; an unsupported class marker must not match another unsupported class. Keep the matching ordinary common-share and A-versus-B fixtures.

The December 31 merge gate remains.

Re-check on e00238f9fc8717cd844548c8b6047dc2892522d6, code fecb2d7b0b9bf93034937d97926c9125dc7cace9. All 16 focused buyer-title tests passed offline.

- **C3, agree for the specified AA/AB and A-1/A-2 inputs.** Whole-title matching separates the supplied classes; ordinary common-share and blank-title controls also passed.

### C4. An unrecognized security qualifier still collapses to plain common stock
- Severity: medium (incompatible security evidence can produce a buyer-to-holding ratio)
- Where: src/db/queries/insiders.py:217–218, 286–291
- Evidence: On the actual buyer_stakes_sql query, the existing titled fixture bought 1,000 Common Stock shares on Aug 15 and reported holding 10,000 Subordinate Common Stock shares on Aug 20. It returned held=10,000, a 10% comparison. The explicitly qualified title has none of the listed marker words, so both identities become empty and match. The titles alone are insufficient evidence of the same share class.
- Test: Require positive compatibility for differently qualified titles. A narrow known-plain-common allowance can preserve Common Stock versus Common Shares while treating unrecognized qualifiers as their own identity or unknown. Keep gross shares and leave the ratio unknown in this fixture.

The Dec 31 merge and deployment gate remains.

Recheck of round 3 on exact head 2c45136c070afd1b0e0f435d4973b3088bb5758d, code 2891cb70973bd169a460cd0ffbed488098295039. All 36 focused title/holding tests passed offline.

- **C4, agree on distinguishing qualified securities from plain common shares.** Subordinate Common Stock, company-name qualifiers, blank titles and the earlier class variants are handled as claimed. There is a separate error when two accepted aliases label successive balances in one account.

### C5. Matching title aliases can double-count successive balances from one account
- Severity: medium (the research note reports the wrong latest holding and ratio)
- Where: src/db/queries/insiders.py:243–258, 299–316
- Evidence: In the real buyer query with temporary Form 4 rows, an insider buys 1,000 Common Stock shares. One later filing has two same-day sales from the same direct account. The running balances are 10,500 under "Common Stock" and then 10,000 under "Common Shares, par value $0.01". The approved aliases produce one equity for the match, but acct keeps one balance per raw title and owner sums them. The query returns (gross 1,000, held 20,500); the newest reported balance is 10,000. The two transactions and both balances were read from one synthetic Form 4.
- Test: Use the same proven equity identity for buyer-report balance selection, keeping the newest balance per actual account. If compatibility cannot be proved, omit the ratio. Retain separate distinct direct/indirect accounts and the existing general insider-stake behavior unless changing it deliberately. Check same-title and differing plain aliases.

The December 31 gate remains.

### Round 4 re-check (Codex)

Reviewed exact head `586f0ba2e6122613360e05721dd66902a3d92964`, code `d426c5db4c911485982c8f008a3c08c037012a62`. All 14 focused account, purchase-join and ordering tests passed offline.

- **C5 — agree for the original case.** Successive balances with recognized common-stock aliases now count once for a proved account. Distinct identified accounts still add. A holding beside a trade under the same account description leaves the ratio blank.
- **Purchase join — agree.** Restricting the lookup to nonderivative transaction rows makes it one-to-one under the table primary key. The overlap fixtures preserve gross purchases when a holding or derivative has the same line number. The ordered-sum fixture passed. I generated `insider_stake_sql()` before and after the change and confirmed that the two SQL strings are identical modulo whitespace.

### C6. A missing ownership code can still double-count one account's balances
- Severity: medium (a research note can give a misleading current holding and ratio)
- Where: `src/db/queries/insiders.py:309,321–334` and `src/ingestion/form4_insider.py:114–116`
- Evidence: The parser accepts a missing `directOrIndirectOwnership` as NULL. The account key puts NULL and `D` in different partitions. The ambiguity check counts only `D`, and the holding-versus-transaction check does not cover two transaction rows. In a parsed synthetic filing, two same-day common-stock sales had running balances of 10,500 and 10,000 with identical blank ownership descriptions. The first row said `D` and the second had no ownership element. With an earlier 1,000-share purchase, the real query returned 20,500 held and a 4.9% comparison. The missing code does not establish a second account. With both codes present as `D`, the same case correctly gives 10,000 held.
- Test: Remove the second sale's ownership element in this fixture. Keep the 1,000 gross purchases and leave the ratio blank unless independent evidence proves the account identity. Preserve the existing fixture for two clearly identified distinct accounts.

The December 31 record must be saved and checked before merge or deployment.

### Round 5 re-check (Codex)

Reviewed exact head `c3453e3a77dfd9aeeb8f89312446e3985203f6ec`, code `7473130052a837827d4b102c8d2a117763dba368`. All 21 focused offline tests passed.

- **C6 — agree.** A missing or invalid ownership code in any candidate balance now excludes the holding ratio for that buyer while keeping the gross purchases. The parsed missing-code case, its reverse, unknown-code and holding-row cases passed. The fixture with separately identified accounts still adds them. The generated general `insider_stake_sql()` is byte-identical before and after the fix.

The December 31 record must be saved and checked before merge or deployment.

### Round 6: merge recheck

- **Agree.** Reviewed exact merge `12baa67540be2b47034bfce7e636e4a9d11f2f23` against the previously resolved `88fc5c069e1d145811722e0683861145070141b1` and #150 merge `cb2e071fbe07609e7af84ada7e88f773242bbdb1`. README keeps both test rows. `SHORTLIST-QUESTIONS.md` retains the company-note guidance and adopts #150's accurate statement that `facts` and `query` read without changing the database. The restriction on journal notes and the text reserve remain in force.
- The research, sync and insider paths match the resolved parent. Both documented commands reach #150's reader. Six focused tests passed against temporary databases, including read-only commands, query output and refusal during a scheduled run. **Resolved for this merge head.**

## Outcome (user)

_Only for findings still disputed after two rounds._
