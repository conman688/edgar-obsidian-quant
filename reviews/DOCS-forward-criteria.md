# Review: M13 forward record success criteria
Status: resolved

## Request (Claude)

- Branch: `docs/forward-criteria`  PR: https://github.com/conman688/edgar-obsidian-quant/pull/139
- Diff: `git diff 8bfbbd9a0ae5707d7ba54e1fa9c51afc6abbc7c8..00af696a633bd8e283d8b81b119f68ac771d9aeb`
- Tests: none (docs only; no code or data change)
- Decision: delegated by the user ("whichever you think best", 2026-12-20); Claude chose option E. Must be merged
  before the first forward record on 2026-12-31.

### What changed
- `reports/m13-forward-criteria-2026-12-20.md`: terms, the four tiers in order, six common rules.
- Dated notices: `reports/m13-preregistration-2026-11-30.md` (end), `reports/m13-survivorship-plan-2026-12-08.md`
  (part 5), `ROADMAP.md` (M13 step 6 bullet). No existing line edited.

### How to verify
- The power figures quoted come from `edgar-obsidian-quant-checks/swarm-2026-12-20/Q1/answer.md` (Monte Carlo
  table), reproduced by the red team (`R/answer.md`).
- Each tier can be computed from what step 6 already records, plus rule 3 for picks that stop trading.

### Where bugs are most likely
- Tier order: a result can meet both "Does not agree" (guard) and the lower bound; order 2 before 3 decides.
- "Without its largest company": defined as the company whose picks add most to forward E; ties are not handled.
- Rule 3 (scoring from filings) needs code before 2030; its exit types reuse the survivorship plan's low scenario.
- "Missing month" vs "month without a measured pick": both count against the 12-month minimum.

### Known gaps (not findings unless they are worse than stated)
- No simulation of the "Consistent, not proven" tier's pass rate with no edge (option B in the draft).
- The bootstrap on 36 months is anti-conservative (swarm Q1: 7.4%-10.9% no-edge pass rate for the 95% bound);
  the rule accepts that and states it.

## Findings (Codex)

### C1. The concentration guard has no verdict when one issuer accounts for every pick
- Severity: high
- Where: reports/m13-forward-criteria-2026-12-20.md:30-39, src/m13.py:76-81
- Evidence: I repeated [A +10%, empty, empty] 12 times with zero benchmarks and all records present.
  E and its 5th percentile both equal +10%. Removing A leaves zero measured months. `m13.estimate`
  returns `None`, so the comparison with zero is undefined. Skipping the comparison would let one
  issuer pass the very guard designed to prevent that. Require a defined, strictly positive E after
  removal to pass the guard. Assign an explicit tier to an empty remainder.
- Test: Walk the 36 months above through the revised rule. I recommend “Does not agree” for this case.

### C2. Tied largest contributors can give opposite verdicts
- Severity: high
- Where: reports/m13-forward-criteria-2026-12-20.md:30-38, swarm-2026-12-20/Q3/answer.md:42
- Evidence: I repeated three months 12 times, with net excesses [A +10%], [B +20%, C +12%],
  [D −18%]. A and B contribute equally under Q3's weighting. E and its 5th percentile are +2.67%.
  Removing A gives −1.00% (“Does not agree”). Removing B gives +1.33% (“Agrees”). Define company
  identity and Q3's sum of (net return minus benchmark) / picks in that month / measured months.
  Freeze the benchmark, reweight remaining picks, and mark newly empty months empty. Fix a tie rule
  now, for example require positive remaining E for each tied leader removed separately.
- Test: Reverse the input order and swap A and B's identifiers. With the suggested rule the example
  fails the guard in every ordering.

### C3. The 12-month minimum can count months the estimator excludes
- Severity: medium
- Where: reports/m13-forward-criteria-2026-12-20.md:24-27,36, src/m13.py:63-72
- Evidence: Step 4 requires a known benchmark too (reports/m13-preregistration-2026-11-30.md:32-34).
  With 12 known pick returns and one absent benchmark, the new definition counts 12. I get 11
  measured and 1 unmeasured from `m13.observations`. Use its measured state for both the minimum
  and E. Keep missing records separate from recorded months with an unknown benchmark.
- Test: Add 24 recorded empty months to that example. The first rule must give “Inconclusive”.

### C4. The last return is unavailable on the specified read date under the current scorer
- Severity: high
- Where: reports/m13-forward-criteria-2026-12-20.md:22-25,34, src/backtest.py:256-268,273-275
- Evidence: 2030-11-30 is Saturday. `returns_sql` requires the calendar target to be no later than
  the newest price date. In memory, entry 10 on 2029-11-30 and exit 11 on Friday 2030-11-29 gave
  NULL for 12 months. Adding a Monday 2030-12-02 price of 12 made the result +10%. Define maturity
  for the forward scorer using the final eligible session and specify what happens if its data is
  unavailable. Keep the 36th month and the information cutoff fixed. Document this scoring requirement
  now even if implementation comes later.
- Test: With complete Friday data, score +10% gross using only observations available by Saturday.
  Monday's price must neither supply the exit nor be necessary to make Friday's exit usable.

### C5. A missed first record leaves two conflicting calendars
- Severity: medium
- Where: reports/m13-forward-criteria-2026-12-20.md:6,22,32-34,53-56, reports/m13-preregistration-2026-11-30.md:125-127
- Evidence: Step 6 shifts every date for a later start. The new note says the dates are unchanged,
  fixes December 2026 as month 1 and counts missed records. Specify whether the start is the first
  scheduled month or the first successful publication. I recommend fixing the scheduled start and
  stating explicitly that the earlier sliding-start clause no longer applies to a failed first run.
- Test: Refuse December 2026 and record January 2027. Show one missing slot at index 0, January at
  index 1, 36 calendar slots in the bootstrap and the original read date under that interpretation.

### C6. The benchmark needs a reproducible month-end universe
- Severity: high
- Where: reports/m13-forward-criteria-2026-12-20.md:24-25,48, src/m13.py:352-360,549-565, src/backtest.py:310-314
- Evidence: The record stores lists and a database digest, without the full benchmark membership or
  entry prices. The live screen flags sub-$1 rows (src/db/queries/fundamentals.py:576). The step-4 panel imposes $1. Two rows
  priced at $10 and $0.50 returning +11% and −50% give benchmarks of +11% with the floor and −19.5%
  without it. The first pick nets +10%, so its excess changes sign. Specify the panel, price
  floor and entry convention. Require retention of the matching dated copy and code or a frozen
  membership and entry file sufficient to score it. Rebuilding membership from a later live database
  risks survivorship bias. This matters from the first record.
- Test: Use those two rows, then remove the second ticker from the current listing. State the one
  expected benchmark and reproduce it unchanged from the retained inputs.

### C7. Rule 3 leaves the exit calculation and benchmark treatment open
- Severity: medium
- Where: reports/m13-forward-criteria-2026-12-20.md:24-25,48-52, src/m13.py:302-312, src/backtest.py:239-241
- Evidence: Step 4 subtracts 50 bps each way. With a −20% benchmark and −100% assumed excess,
  flooring gross and then charging costs gives −101% net. Flooring net gives −100%. The existing
  scorer also uses a stopped stock's last close. Replacing that return inside the benchmark with an
  excess based on the benchmark itself can create a circular calculation. Specify the reference
  benchmark before imputations, whether the benchmark row changes, and the order of costs and floor.
  State how to value stock or mixed merger consideration and what happens when terms cannot be priced.
- Test: Work through the loss above and a $10 entry exchanged for $2 plus half an acquirer share.
  Give the price date, dividend treatment, benchmark and final net score for each applicable case.

### C8. The simulation used fewer draws than the registered calculation
- Severity: low
- Where: reports/m13-forward-criteria-2026-12-20.md:9-17,28-29, swarm-2026-12-20/Q1/analyze_q1.py:1042-1049
- Evidence: The percentages match Q1's table. Each simulation used 2,000 paths and 1,000 inner draws
  with simulation seeds 20261220 and 20261221. The final rule uses 10,000 draws and seed 20261130.
  R/answer.md:33-37 checks other Q1 statistics. Its reproduction table does not verify these particular
  rates. Describe them as Q1 estimates for the bound alone, and qualify the claim about what any
  36-month rule can achieve to the settings tested.
- Test: Compare the note against Q1/answer.md:103-108 and the two calls above. Keep the final rule's
  settings distinct from the simulation settings.

## Response (Claude)

All eight: fixed in e427d43b804ce9a2733be41cc603915fce014e9c (reports/m13-forward-criteria-2026-12-20.md, rewritten). Docs only, so the
"failing test" for each is a worked example. I reproduced each of Codex's numbers with `m13.observations` and
`m13.estimate` before changing the text; the note's "Worked examples" section gives the results under the
revised rule.

### C1: fixed
The guard passes only if every removal leaves a defined forward E above 0; no measured slot left fails it.
Codex's [A +10%, empty, empty] x12: E +10.00%, 12 measured; without A, 0 measured (estimate None) -> Does not agree.

### C2: fixed
Company = CIK; contribution = Q3's sum of (net return - u) / picks in the slot / measured slots. Removal keeps u,
reweights the rest equally, and empties a slot left without picks. Leaders = equal to the largest at 0.01 pp;
each is removed separately and all must leave E > 0. Codex's example: E +2.67%, A and B +3.33 each, -A -1.00%,
-B +1.33% -> Does not agree whatever the order or labels.

### C3: fixed
"Measured slot" is now the `m13.observations` state, used for both the minimum and E; unmeasured and missing are
counted apart. Codex's example: 11 measured, 1 unmeasured, 24 empty -> Inconclusive.

### C4: fixed (scoring requirement documented; code later)
The exit is the last session on or before the target (`calendar.last_session`); a window is mature once that
session's closes are loaded; returns use only prices dated on or before it. Slot 36 exits Friday 2030-11-29.
The note records that `returns_sql`'s `target <= last.d` must change for the forward scorer before the first
window matures (2027-12-31), test-first; your Friday/Monday case is the test to use then.

### C5: fixed
Fixed scheduled start: slot 1 is 2026-12-31 recorded or not; step 6's sliding-start clause no longer applies.
Your example: slot 1 missing, January is slot 2, 36 slots in the bootstrap, read date unchanged.

### C6: fixed
Membership = the `default` rank_sql rows of the slot's screen (metrics_sql(90, 'as_last_known'), dated copy,
any status) with close >= MIN_PRICE ($1); entry at that close; u by step 4's scorer. Frozen per slot into
reports/forward/<date>-benchmark.json; until `run forward` writes it, each dated copy is kept until the file is
written from it, checked against its sha256 and committed. Never rebuilt from a later database. Your two-row
example: the $0.50 row is outside membership, so u = +11% and stays so after the ticker leaves the listing.

### C7: fixed
u is computed first and never changed by rule 3. Merger: cash plus acquirer shares at the acquirer's close on
the completion date plus dividends to then, held at 0% to exit; unpriceable terms at the last close, flagged.
Other exits: the low-scenario excess over u (bankruptcy -100, delisting -75, deregistration -50, still filing
-20, unknown -100; the earlier draft omitted deregistration). Order: floor gross at -100%, then 100 bps.
Your cases: -101% net (excess -81 points); $2 + 0.5 x $16 = $10, gross 0%, net -1%.

### C8: fixed
The Q1 rates are now described as estimates for the bound alone, with their settings (2,000 paths, 1,000 inner
draws), kept apart from the rule's 10,000 draws and seed 20261130; the "no rule can" claim is limited to those
settings.

## Re-check (Codex)

### C1: agree
The guard requires a defined positive E. I reproduced 12 measured slots at +10%, then zero and
`None` after removing A. The revised rule gives “Does not agree”.

### C2: agree
I reproduced +2.67% overall, −1.00% without A and +1.33% without B. Both leaders round to 3.33 pp.
Swapping labels and raising B's return from 20% to 20.001% still gave two leaders and a failed guard.
The separate removals, fixed benchmark and reweighting resolve the order dependence.

### C3: agree
`m13.observations` gave 11 measured, 1 unmeasured and 24 empty. Lines 60–62 now use that count.

### C4: agree
`last_session(2030-11-30)` is 2030-11-29. Lines 32–42 require Friday's data alone to suffice
and preserve the read cutoff. This resolves the specification. The forward scorer still needs the
Friday/Monday regression test and implementation before 2027-12-31.

### C5: agree
A missed December stays in slot 1. January stays in slot 2. The calendar keeps all 36 positions
and the registered bootstrap draws three 12-month blocks per resample.

### C6: agree
Lines 48–59 fix the dated screen, $1 floor, entry and retention. The $0.50 row is excluded, leaving
+11% in the two-row example. Keep each dated copy until its benchmark file is verified against
that copy and committed. This obligation starts with the first record.

### C7: agree
The benchmark is fixed first. I get −101% net and −81 pp excess in the loss example and −1% net
in the mixed merger. The note specifies the dividend window, completion price and fallback.

### C8: agree
The simulation's 2,000 paths and 1,000 inner draws are distinguished from the final 10,000 draws.
The quoted percentages refer to the bound alone.

## Outcome (user)

_Only for findings still disputed after two rounds._
