# M13 forward record: what counts as agreeing (2026-12-20)

Fixed before the first forward record (2026-12-31) and before any forward return exists. It defines the
"forward record that agrees" that `reports/m13-survivorship-plan-2026-12-08.md` (part 5) requires, and adds a
decision rule to step 6 of `reports/m13-preregistration-2026-11-30.md`, which reads E and H once but sets no bar.
Nothing else in step 6 changes: the lists, the 36 months, the read date and the scoring stay as registered.

Decision: the user delegated the choice ("whichever you think best", 2026-12-20); Claude chose option E of the
draft `edgar-obsidian-quant-checks/forward-criteria-options-2026-12-20.md`. Basis: the swarm review of
2026-12-20 (Q1, checked by its red team, and the Claude and Codex consensus in LINE.md).

## Why a rule with tiers

Thirty-six forward months cannot both rarely pass a strategy with no edge and usually pass a real 8% to 12%
edge. In the swarm's simulation of the registered bootstrap on 36 months, a one-sided 95% bound above zero
passes 7.4% to 10.9% of the time with no edge, and 17.8% to 58.5% of the time with a true E of 8.4% to 12.4%
(full-window or 2020-12-onward volatility). A plain "E above zero" passes about half the time with no edge.
So only a strict tier may change the research-only status, and the likely middle result is named in advance.

## Terms

- **Forward months:** the 36 month-ends registered in step 6, 2026-12-31 to 2029-11-30, for the `default` list.
  Top-5 is reported and never judged. There is no candidate list (no signal helped in step 5).
- **Forward E and H:** step 4's estimand: 12-month excess return over the same universe benchmark, net of the
  same 50 bps cost, over the measured forward months (`m13.analyse`).
- **Measured pick month:** a forward month with at least one `default` pick and a known 12-month return for
  each pick (rule 3 below scores picks that stop trading).
- **Lower bound:** the 5th percentile of forward E over the registered 12-month moving-block bootstrap (`BLOCK`
  12, `DRAWS` 10,000, `SEED` 20261130 in `src/m13.py`): a one-sided 95% bound.
- **Without its largest company:** forward E recomputed with every pick of the company whose picks add most to
  forward E removed. History shows why: LEU was 58.9% of the backtest's E.
- **Missing month:** a forward month-end with no record, because the readiness gate refused it or it was missed.

## The rule, applied in this order on 2030-11-30

1. **Inconclusive:** fewer than 12 measured pick months.
2. **Does not agree:** forward E <= 0, or forward E without its largest company <= 0.
3. **Agrees:** the lower bound is above 0, and no more than 3 forward months are missing.
4. **Consistent, not proven:** every other result.

Only **Agrees** counts as "a forward record that agrees" (survivorship plan part 5). Together with a
survivorship reading of "survives", it ends the research-only status of the 2-3 names. Every other tier
keeps that status, and the result is reported with its tier, E, H, the lower bound, and the month counts.

## Rules that go with it

1. **List judged:** `default` only.
2. **Costs and benchmark:** as step 4.
3. **A pick that stops trading** before its 12 months end is scored from its filings, never dropped. A completed
   merger is scored at its deal price. A bankruptcy or exchange delisting is scored at the survivorship plan's
   low scenario: -100% and -75% excess. Any other unpriced exit is "unknown" at -100% excess. Every score is
   floored at a -100% total return.
4. **Missing months** count as forward months without a measured pick, and each one is listed in the read.
5. **Interim looks:** matured months may be reported each quarter, as step 6 already allows. Nothing is decided
   on them, and the read date does not move.
6. **No change** after the first record, except for a data or code error under the pre-registration's "What
   would change this plan" rule, recorded in a new dated note.
