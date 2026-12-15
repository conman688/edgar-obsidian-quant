# M13 item 9: survivorship correction (2026-12-09)

Plan: reports/m13-survivorship-plan-2026-12-08.md. Code d198a009d6815aa4ef49e079d72b0f4acc24378e; data edgar-snapshot-2026-12-09-sv.duckdb (sha256 39c165992edef572831f1f71cc1a1fb434dd16d0a8bdcf0a5d84bfe6dea1c531), read-only.

Reading: **fragile** (plan part 5: survives if E > 0 under low; fragile if E > 0 under central only; gone if E <= 0 under central).

## Full window

| | E | 95% interval | H | 95% interval | measured / empty / unmeasured / immature |
|---|---|---|---|---|---|
| uncorrected | 16.8% | -0.1% to 44.1% | 52.0% | 41.8% to 66.4% | 84 / 82 / 0 / 12 |
| low | -2.7% | -9.5% to 4.5% | 27.1% | 19.4% to 36.4% | 140 / 26 / 0 / 12 |
| central | 3.8% | -2.4% to 10.8% | 37.8% | 26.1% to 53.9% | 140 / 26 / 0 / 12 |
| high | 10.2% | 3.7% to 17.6% | 76.9% | 67.0% to 86.4% | 140 / 26 / 0 / 12 |

## From 2020-12-31

| | E | 95% interval | H | 95% interval | measured / empty / unmeasured / immature |
|---|---|---|---|---|---|
| uncorrected | 8.4% | -3.9% to 19.0% | 48.0% | 32.5% to 64.4% | 40 / 19 / 0 / 12 |
| low | 2.7% | -4.6% to 8.9% | 42.0% | 32.1% to 49.6% | 46 / 13 / 0 / 12 |
| central | 6.0% | -2.0% to 12.7% | 50.0% | 39.0% to 58.2% | 46 / 13 / 0 / 12 |
| high | 9.3% | -0.4% to 17.4% | 62.5% | 44.7% to 77.1% | 46 / 13 / 0 / 12 |

## What the shadow rows add

- Population per month-end (unpriced, float of $75M or more): average 856, min 44, max 1313.
- Shadow picks: 200 in 120 months. Their insider price check found no close and was skipped: 200.
- Exit types of shadow picks (12 months): {'bankruptcy': 1, 'deregistration': 1, 'merger': 4, 'none': 189, 'unknown': 5}.
- Exit types of the population (12 months): {'bankruptcy': 3156, 'delisting': 5460, 'deregistration': 2411, 'merger': 18448, 'none': 120797, 'unknown': 2101}.
- Shadow rows by status: {'fail': 150536, 'quarantine': 1637, 'shortlist': 200}.
- A shadow row's EV/EBIT rests on its float, a lower bound on market cap: it passes the EV/EBIT gate more easily than its true value would (plan part 4). The default has no top N, so this only admits rows; it reorders nothing that is kept.

## Gap per year (population: float of $75M or more)

| Year | Population | Unpriced | Gap |
|---|---|---|---|
| 2012 | 2,209 | 1,206 | 54.6% |
| 2013 | 2,341 | 1,250 | 53.4% |
| 2014 | 2,358 | 1,212 | 51.4% |
| 2015 | 2,498 | 1,243 | 49.8% |
| 2016 | 2,487 | 1,170 | 47.0% |
| 2017 | 2,353 | 1,006 | 42.7% |
| 2018 | 2,354 | 940 | 39.9% |
| 2019 | 2,414 | 884 | 36.6% |
| 2020 | 2,389 | 773 | 32.3% |
| 2021 | 2,433 | 706 | 29.0% |
| 2022 | 2,913 | 846 | 29.0% |
| 2023 | 2,793 | 679 | 24.3% |
| 2024 | 2,576 | 446 | 17.3% |
| 2025 | 2,435 | 252 | 10.4% |
| 2026 | 2,351 | 103 | 4.4% |

## Scenarios (fixed 2026-12-08)

| Exit type | low | central | high |
|---|---|---|---|
| bankruptcy | -100% | -95% | -80% |
| delisting | -75% | -50% | -25% |
| deregistration | -50% | -25% | 0% |
| merger | 0% | 15% | 30% |
| none | -20% | 0% | 20% |
| unknown | -100% | -50% | 0% |
