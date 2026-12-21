# M13 forward record: what counts as agreeing (2026-12-20)

Fixed before the first forward record (2026-12-31) and before any forward return exists. It defines the
"forward record that agrees" that `reports/m13-survivorship-plan-2026-12-08.md` (part 5) requires, and adds a
decision rule to step 6 of `reports/m13-preregistration-2026-11-30.md`, which reads E and H once but sets no bar.
Step 6's lists and its 36 months stay as registered. This note fixes the calendar (no sliding start), how the
benchmark and stopped picks are scored, and when a window matures.

Decision: the user delegated the choice ("whichever you think best", 2026-12-20); Claude chose option E of the
draft `edgar-obsidian-quant-checks/forward-criteria-options-2026-12-20.md`. Basis: the swarm review of
2026-12-20 (Q1) and the Claude and Codex consensus in LINE.md. Revised after Codex review round 1
(reviews/DOCS-forward-criteria.md).

## Why a rule with tiers

Swarm Q1 simulated the registered bound on 36 forward months (2,000 paths, 1,000 inner bootstrap draws; not the
10,000 draws and seed of the final rule). A one-sided 95% bound above zero passed 7.4% to 10.9% of the time with
no edge, and 17.8% to 58.5% of the time with a true E of 8.4% to 12.4% (full-window or 2020-12-onward
volatility). Under those settings no strict 36-month test both rarely passes no edge and usually passes a real
8% to 12% edge, while a plain "E above zero" passes about half the time with no edge (a normal approximation,
not simulated). So only a strict tier may change the research-only status, and the likely middle result is
named in advance.

## Calendar

- **Slots:** 36 month-ends, 2026-12-31 to 2029-11-30, fixed. Slot 1 is 2026-12-31 whether or not it is
  recorded. Step 6's "a later start moves every date by the same months" does not apply: a refused or missed
  first record is a missing slot 1, not a later start.
- **Missing slot:** a slot with no record (the readiness gate refused it or it was missed). It counts as a slot
  without a measured pick in E and in the bootstrap, and it is counted and listed separately from recorded
  slots.
- **Exit:** a slot's 12-month window ends at the last market session on or before the calendar month-end 12
  months on (`calendar.last_session`), as the scorer's exit already does (the latest close on or before the
  target). Slot 36 (2029-11-30) exits at the Friday 2030-11-29 close; 2030-11-30 is a Saturday.
- **Maturity and read:** a window is mature once that session's closes are loaded. The read is taken on the
  first day every slot is mature, from a read-only copy, no earlier than 2030-11-30. Returns use only prices
  dated on or before each window's exit session: a later price neither supplies an exit nor is needed to make
  one known. The current scorer treats a window as unknown until a price dated on or after the calendar target
  exists (`backtest.returns_sql`, `target <= last.d`). The forward scorer must use the exit session instead.
  That change is code, needed before the first window matures (2027-12-31), and reviewed then.
- If the exit session's closes never load (an outage not repaired), the read waits until they do. The slots and
  the 36th month do not move.

## Scoring a slot

- **Picks:** the `default` list as recorded. Top-5 is reported and never judged. There is no candidate list
  (no signal helped in step 5).
- **Benchmark membership:** every row of the same screen the record came from (`rank_sql` for `default` on
  `metrics_sql(90, 'as_last_known')`, the slot's dated copy, any status) with a close of at least the step-4
  floor (`MIN_PRICE`, $1) on or before the slot date. Entry is that close (`entry = "close"`, as step 4).
- **Benchmark return:** the step-4 `u`: the equal-weight 12-month total return of those rows with a known
  return, by the scorer's rules (split-adjusted, dividends to exit, a stopped stock at its last close). It is
  computed first and never changed by rule 3 below.
- **Pick return:** the scorer's 12-month total return from the recorded close, net of 50 bps each way
  (100 bps a round trip), as step 4.
- **Retention:** the slot's membership and entries (cik, ticker, entry date, entry close) are frozen from that
  slot's dated copy into `reports/forward/<date>-benchmark.json`, committed with the record. Until `run
  forward` writes that file, each dated copy is kept until its file has been written from it, checked against
  the copy's sha256, and committed. Membership is never rebuilt from a later database.
- **Measured slot:** the state `m13.observations` returns: at least one pick, every pick's return known (after
  rule 3) and the benchmark known. A recorded slot whose benchmark is unknown is "unmeasured", counted, and
  outside E. Forward E and H are step 4's estimand over measured slots (`m13.estimate`).

## Stopped picks (rule 3)

A pick whose last close is more than `EXIT_GAP_DAYS` (10) before its exit session stopped trading. It is
scored from filings, never dropped:

- **Completed merger:** the consideration per share, valued on the completion date: cash, plus each acquirer
  share at the acquirer's close that day, plus dividends with ex-date after entry and on or before completion.
  Proceeds are then held at 0% to the exit session. Consideration that cannot be priced that day (no acquirer
  close, contingent rights) is valued at the pick's last close instead, and flagged.
- **Every other exit type:** the survivorship plan's low scenario as an excess over the slot's benchmark `u`:
  bankruptcy -100%, delisting -75%, deregistration -50%, still filing -20%, unknown -100%.
- **Order:** gross return = merger value or `u` + assumed excess, floored at -100%; then the 100 bps round-trip
  cost. A net return can be -101%, as for any total loss in step 4.

## The rule, applied in this order at the read

1. **Inconclusive:** fewer than 12 measured slots.
2. **Does not agree:** forward E <= 0; or the concentration guard fails.
3. **Agrees:** the lower bound is above 0, and no more than 3 slots are missing.
4. **Consistent, not proven:** every other result.

- **Lower bound:** the 5th percentile of forward E over the registered 12-month moving-block bootstrap of the
  36 slots (`BLOCK` 12, `DRAWS` 10,000, `SEED` 20261130 in `src/m13.py`). Resamples with no measured slot are
  left out, as step 4 does.
- **Concentration guard:** a company is a CIK. Its contribution is the sum, over measured slots, of (its net
  return minus that slot's `u`) / (picks in that slot) / (measured slots). The leaders are every company whose
  contribution equals the largest when rounded to 0.01 percentage point. For each leader separately: remove its
  picks, keep each slot's `u`, reweight the remaining picks equally, and mark a slot left without picks empty.
  The guard passes only if every such removal leaves a defined forward E above 0. No measured slot left, for
  any leader, fails the guard.

Only **Agrees** counts as "a forward record that agrees" (survivorship plan part 5). Together with a
survivorship reading of "survives", it ends the research-only status of the 2-3 names. Every other tier
keeps that status. The result is reported with its tier, E, H, the lower bound, the guard's removals, and the
counts of measured, empty, unmeasured and missing slots.

## Worked examples (computed with `m13.observations` and `m13.estimate`, benchmark 0)

- **One company carries everything:** [A +10%, empty, empty] repeated 12 times. E +10.00% over 12 measured
  slots. Without A, no measured slot is left: the guard fails. **Does not agree.**
- **Tied leaders:** [A +10%], [B +20%, C +12%], [D -18%] repeated 12 times. E +2.67%. Contributions: A +3.33,
  B +3.33, C +2.00, D -6.00 points; A and B tie. Without A, E is -1.00%; without B, +1.33%. One removal is not
  above 0: **Does not agree**, in any input order or labelling.
- **Unknown benchmark:** 11 slots [A +10%] with a known benchmark, 1 with an unknown one, 24 empty. 11 measured,
  1 unmeasured: **Inconclusive.**
- **Refused first slot:** 2026-12-31 refused, 2027-01-31 recorded. Slot 1 is missing, the January record is
  slot 2, the bootstrap runs over 36 slots, and the read stays at the first mature day from 2030-11-30.
- **Total loss:** benchmark `u` -20%, bankruptcy (-100% excess). Gross max(-100%, -120%) = -100%; net -101%;
  excess over `u` -81 points.
- **Mixed merger:** entry $10; at completion $2 cash plus half an acquirer share, the acquirer closing at $16
  that day, no dividends. Value $10, gross 0.0%, held at 0% to exit; net -1.0%.

## Other rules

1. **Interim looks:** matured slots may be reported each quarter, as step 6 already allows. Nothing is decided
   on them, and the read does not move.
2. **No change** after the first record, except for a data or code error under the pre-registration's "What
   would change this plan" rule, recorded in a new dated note.
3. **Code this needs, none of it changing the record taken on 2026-12-31:** the benchmark file (or kept dated
   copies until then), the exit-session maturity, rule 3's scoring and the guard. Each is test-first and
   reviewed before the first window matures.
