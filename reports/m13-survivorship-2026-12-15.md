# M13 item 9: survivorship correction (2026-12-15)

Plan: reports/m13-survivorship-plan-2026-12-08.md. Code 4ecd839328159e7d3b9521afc0be4063018075e5; data edgar-snapshot-2026-12-10b-sv.duckdb (sha256 0fa5c28449608e835cf2edab75c758929c27fe3a83e9ea9eaabbacaf421fd4e9), read-only.

Reading: **survives** (plan part 5: survives if E > 0 under low; fragile if E > 0 under central only; gone if E <= 0 under central). The shadow population is an issuer-level registration sensitivity (re-check C9): see Listing below.

## Full window

| | E | 95% interval | H | 95% interval | measured / empty / unmeasured / immature |
|---|---|---|---|---|---|
| uncorrected | 16.8% | -0.1% to 44.1% | 52.0% | 41.8% to 66.4% | 84 / 82 / 0 / 12 |
| low | 9.8% | -3.4% to 31.8% | 41.2% | 32.3% to 53.9% | 104 / 62 / 0 / 12 |
| central | 12.4% | -0.2% to 33.5% | 39.4% | 30.8% to 51.3% | 104 / 62 / 0 / 12 |
| high | 14.9% | 2.1% to 35.4% | 66.1% | 53.8% to 79.0% | 104 / 62 / 0 / 12 |

## From 2020-12-31

| | E | 95% interval | H | 95% interval | measured / empty / unmeasured / immature |
|---|---|---|---|---|---|
| uncorrected | 8.4% | -3.9% to 19.0% | 48.0% | 32.5% to 64.4% | 40 / 19 / 0 / 12 |
| low | 7.1% | -4.1% to 14.8% | 50.0% | 34.1% to 62.0% | 43 / 16 / 0 / 12 |
| central | 8.2% | -2.3% to 16.4% | 47.8% | 34.4% to 57.6% | 43 / 16 / 0 / 12 |
| high | 9.2% | -1.5% to 18.9% | 55.6% | 37.1% to 74.0% | 43 / 16 / 0 / 12 |

## What the shadow rows add

- Population per month-end (unpriced, float of $75M or more): average 496, min 3, max 789.
- Shadow picks: 69 in 49 months. Their insider price check found no close and was skipped: 69.
- Exit types of shadow picks (12 months): {'merger': 4, 'none': 65}.
- Exit types of the population (12 months): {'bankruptcy': 1557, 'delisting': 3714, 'deregistration': 1203, 'merger': 11471, 'none': 70292, 'unknown': 131}.
- Shadow rows by status: {'fail': 87439, 'quarantine': 860, 'shortlist': 69}.
- A shadow row's market cap is its float, a lower bound (plan part 4). That lowers its EV/EBIT, so it passes the EV/EBIT gate more easily, and raises its net debt against market cap, so it fails the debt gate more easily (review C4). The bias runs both ways. It also changes their EV/EBIT rank; the default has no top N, so a rank change alone cannot add or drop a pick (re-check note C4).
- Listing (re-check C8, C9): a filer is shadowed only with dated evidence, filed by the rebalance, that a listing had begun and no delisting since: an original Form 8-A12B filed before any delisting, or a cover naming a common class. An 8-A12B/A, or an 8-A12B after a delisting, never counts. The index names no class and no exchange certification date, so this is an issuer-level registration sensitivity, not proof that the common stock was listed: 63 of 69 shadow picks have no cover naming a common class filed by the rebalance. Filers with no evidence are counted as unknown below, not shadowed.
- Shadow windows with an 8-K whose items were never read: 0.

## Gap per year (population: float of $75M or more)

| Year | Population | Unpriced | Gap | Unpriced, listing unknown |
|---|---|---|---|---|
| 2012 | 1,668 | 666 | 39.9% | 537 |
| 2013 | 1,787 | 695 | 38.9% | 551 |
| 2014 | 1,841 | 695 | 37.8% | 515 |
| 2015 | 1,996 | 741 | 37.1% | 500 |
| 2016 | 2,030 | 712 | 35.1% | 456 |
| 2017 | 1,938 | 592 | 30.5% | 413 |
| 2018 | 1,968 | 554 | 28.1% | 384 |
| 2019 | 2,053 | 524 | 25.5% | 358 |
| 2020 | 2,082 | 466 | 22.4% | 305 |
| 2021 | 2,157 | 431 | 20.0% | 273 |
| 2022 | 2,570 | 502 | 19.6% | 338 |
| 2023 | 2,499 | 386 | 15.4% | 288 |
| 2024 | 2,374 | 245 | 10.3% | 199 |
| 2025 | 2,309 | 127 | 5.5% | 122 |
| 2026 | 2,282 | 35 | 1.5% | 66 |

## Scenarios (fixed 2026-12-08)

| Exit type | low | central | high |
|---|---|---|---|
| bankruptcy | -100% | -95% | -80% |
| delisting | -75% | -50% | -25% |
| deregistration | -50% | -25% | 0% |
| merger | 0% | 15% | 30% |
| none | -20% | 0% | 20% |
| unknown | -100% | -50% | 0% |
