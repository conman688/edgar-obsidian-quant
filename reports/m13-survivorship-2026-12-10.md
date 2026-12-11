# M13 item 9: survivorship correction (2026-12-10)

Plan: reports/m13-survivorship-plan-2026-12-08.md. Code ed13de4f4a5407f0a83573710e20fbcc540e628f; data edgar-snapshot-2026-12-10-sv.duckdb (sha256 252a55b5686bfb7fcfa86f0701ae32c243fa342a0c86d0e07b4ce9c6b6ab3690), read-only.

Reading: **survives** (plan part 5: survives if E > 0 under low; fragile if E > 0 under central only; gone if E <= 0 under central).

## Full window

| | E | 95% interval | H | 95% interval | measured / empty / unmeasured / immature |
|---|---|---|---|---|---|
| uncorrected | 16.8% | -0.1% to 44.1% | 52.0% | 41.8% to 66.4% | 84 / 82 / 0 / 12 |
| low | 7.8% | -5.4% to 28.3% | 36.5% | 27.5% to 49.4% | 113 / 53 / 0 / 12 |
| central | 10.5% | -1.5% to 29.8% | 39.7% | 30.5% to 52.6% | 113 / 53 / 0 / 12 |
| high | 13.2% | 1.2% to 31.7% | 69.0% | 57.1% to 80.7% | 113 / 53 / 0 / 12 |

## From 2020-12-31

| | E | 95% interval | H | 95% interval | measured / empty / unmeasured / immature |
|---|---|---|---|---|---|
| uncorrected | 8.4% | -3.9% to 19.0% | 48.0% | 32.5% to 64.4% | 40 / 19 / 0 / 12 |
| low | 7.3% | -3.5% to 15.1% | 47.9% | 33.1% to 59.3% | 43 / 16 / 0 / 12 |
| central | 8.0% | -2.4% to 16.3% | 50.0% | 37.0% to 59.3% | 43 / 16 / 0 / 12 |
| high | 8.5% | -2.1% to 18.3% | 56.4% | 40.0% to 73.2% | 43 / 16 / 0 / 12 |

## What the shadow rows add

- Population per month-end (unpriced, float of $75M or more): average 798, min 14, max 1254.
- Shadow picks: 100 in 67 months. Their insider price check found no close and was skipped: 100.
- Exit types of shadow picks (12 months): {'bankruptcy': 1, 'merger': 4, 'none': 95}.
- Exit types of the population (12 months): {'bankruptcy': 2945, 'delisting': 5463, 'deregistration': 2025, 'merger': 18167, 'none': 112681, 'unknown': 820}.
- Shadow rows by status: {'fail': 140413, 'quarantine': 1588, 'shortlist': 100}.
- A shadow row's market cap is its float, a lower bound (plan part 4). That lowers its EV/EBIT, so it passes the EV/EBIT gate more easily, and raises its net debt against market cap, so it fails the debt gate more easily (review C4). The bias runs both ways. The default has no top N, so it changes which rows pass, not their order.
- Shadow windows with an 8-K whose items were never read: 0.

## Gap per year (population: float of $75M or more)

| Year | Population | Unpriced | Gap |
|---|---|---|---|
| 2012 | 2,146 | 1,143 | 53.3% |
| 2013 | 2,279 | 1,188 | 52.1% |
| 2014 | 2,305 | 1,158 | 50.3% |
| 2015 | 2,440 | 1,185 | 48.6% |
| 2016 | 2,431 | 1,113 | 45.8% |
| 2017 | 2,296 | 950 | 41.4% |
| 2018 | 2,299 | 885 | 38.5% |
| 2019 | 2,360 | 830 | 35.2% |
| 2020 | 2,336 | 720 | 30.8% |
| 2021 | 2,380 | 653 | 27.4% |
| 2022 | 2,829 | 762 | 26.9% |
| 2023 | 2,715 | 602 | 22.2% |
| 2024 | 2,518 | 389 | 15.4% |
| 2025 | 2,390 | 207 | 8.7% |
| 2026 | 2,314 | 67 | 2.9% |

## Scenarios (fixed 2026-12-08)

| Exit type | low | central | high |
|---|---|---|---|
| bankruptcy | -100% | -95% | -80% |
| delisting | -75% | -50% | -25% |
| deregistration | -50% | -25% | 0% |
| merger | 0% | 15% | 30% |
| none | -20% | 0% | 20% |
| unknown | -100% | -50% | 0% |
