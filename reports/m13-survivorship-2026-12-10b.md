# M13 item 9: survivorship correction (2026-12-10)

Plan: reports/m13-survivorship-plan-2026-12-08.md. Code 05c4c2fce3966422bdf6fbca7bdfdb2e4e06d637; data edgar-snapshot-2026-12-10b-sv.duckdb (sha256 0fa5c28449608e835cf2edab75c758929c27fe3a83e9ea9eaabbacaf421fd4e9), read-only.

Reading: **survives** (plan part 5: survives if E > 0 under low; fragile if E > 0 under central only; gone if E <= 0 under central).

## Full window

| | E | 95% interval | H | 95% interval | measured / empty / unmeasured / immature |
|---|---|---|---|---|---|
| uncorrected | 16.8% | -0.1% to 44.1% | 52.0% | 41.8% to 66.4% | 84 / 82 / 0 / 12 |
| low | 9.6% | -3.4% to 30.8% | 40.8% | 32.0% to 53.3% | 106 / 60 / 0 / 12 |
| central | 12.2% | -0.2% to 32.6% | 39.0% | 30.5% to 50.6% | 106 / 60 / 0 / 12 |
| high | 14.8% | 2.2% to 34.9% | 65.9% | 53.6% to 78.9% | 106 / 60 / 0 / 12 |

## From 2020-12-31

| | E | 95% interval | H | 95% interval | measured / empty / unmeasured / immature |
|---|---|---|---|---|---|
| uncorrected | 8.4% | -3.9% to 19.0% | 48.0% | 32.5% to 64.4% | 40 / 19 / 0 / 12 |
| low | 7.4% | -3.9% to 15.0% | 50.0% | 34.1% to 62.0% | 43 / 16 / 0 / 12 |
| central | 8.2% | -2.2% to 16.4% | 47.8% | 34.4% to 57.6% | 43 / 16 / 0 / 12 |
| high | 9.0% | -1.6% to 18.8% | 54.4% | 36.5% to 72.7% | 43 / 16 / 0 / 12 |

## What the shadow rows add

- Population per month-end (unpriced, float of $75M or more): average 531, min 3, max 828.
- Shadow picks: 71 in 51 months. Their insider price check found no close and was skipped: 71.
- Exit types of shadow picks (12 months): {'merger': 4, 'none': 67}.
- Exit types of the population (12 months): {'bankruptcy': 1775, 'delisting': 4058, 'deregistration': 1319, 'merger': 12245, 'none': 74969, 'unknown': 137}.
- Shadow rows by status: {'fail': 93501, 'quarantine': 931, 'shortlist': 71}.
- A shadow row's market cap is its float, a lower bound (plan part 4). That lowers its EV/EBIT, so it passes the EV/EBIT gate more easily, and raises its net debt against market cap, so it fails the debt gate more easily (review C4). The bias runs both ways. It also changes their EV/EBIT rank; the default has no top N, so a rank change alone cannot add or drop a pick (re-check note C4).
- Listing (re-check C8): a filer is shadowed only with dated evidence, filed by the rebalance, that a listing had begun (Form 8-A12B, or a cover naming a common class) and no delisting since. Neither form names the class. Filers with no such evidence are counted as unknown below, not shadowed.
- Shadow windows with an 8-K whose items were never read: 0.

## Gap per year (population: float of $75M or more)

| Year | Population | Unpriced | Gap | Unpriced, listing unknown |
|---|---|---|---|---|
| 2012 | 1,701 | 698 | 41.0% | 505 |
| 2013 | 1,820 | 728 | 40.0% | 518 |
| 2014 | 1,877 | 731 | 38.9% | 479 |
| 2015 | 2,034 | 779 | 38.3% | 462 |
| 2016 | 2,070 | 752 | 36.3% | 416 |
| 2017 | 1,980 | 633 | 32.0% | 371 |
| 2018 | 2,009 | 595 | 29.6% | 343 |
| 2019 | 2,098 | 568 | 27.1% | 314 |
| 2020 | 2,120 | 504 | 23.8% | 267 |
| 2021 | 2,190 | 463 | 21.1% | 241 |
| 2022 | 2,615 | 548 | 20.9% | 293 |
| 2023 | 2,540 | 426 | 16.8% | 248 |
| 2024 | 2,401 | 271 | 11.3% | 173 |
| 2025 | 2,327 | 144 | 6.2% | 104 |
| 2026 | 2,288 | 42 | 1.8% | 59 |

## Scenarios (fixed 2026-12-08)

| Exit type | low | central | high |
|---|---|---|---|
| bankruptcy | -100% | -95% | -80% |
| delisting | -75% | -50% | -25% |
| deregistration | -50% | -25% | 0% |
| merger | 0% | 15% | 30% |
| none | -20% | 0% | 20% |
| unknown | -100% | -50% | 0% |
