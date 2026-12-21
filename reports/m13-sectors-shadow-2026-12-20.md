# M13 picks by sector, with the shadow picks (2026-12-20)

ROADMAP item 16, the shadow picks of the survivorship correction (item 9). Code b618604
(`sectors.corrected_mix`, `survivorship.sector_mix`); data the sealed copy edgar-snapshot-2026-12-10b-sv.duckdb
(sha256 0fa5c28449608e835cf2edab75c758929c27fe3a83e9ea9eaabbacaf421fd4e9), read-only, with a copy of the
2026-12-19 survivorship run's cache. Default variant, policy as_first_reported, rebalance months 2012-01-31 to
2026-10-31. Only `survivorship.build`, the uncorrected and central month lists and the sector counts were run;
no E or H was computed.

Checked against an independent calculation in plain Python: SIC from the raw `filing_sic` rows, and a pick
tagged shadow when it has no priced panel row at its rebalance (the code tags it by `sv_shadow`). Both tags give
the same 69 shadow picks, as in the 2026-12-19 note (69 in 49 months). 0 months differ in any of the three
lists; 0 unknown. The low scenario's picks equal the central's.

What it shows: in every sector the corrected count is the uncorrected count plus the shadow picks. That holds by
construction: the default shortlist has no cutoff, so a shadow row can change rank but drops no priced pick. The shadow picks lean to Retail (18 of 69) and Wholesale (9), where the priced
picks have 9 and 5. Retail's share of the picks doubles (5.6% to 11.7%); Mining's falls (19.3% to 16.1%) and
Manufacturing's barely moves (44.1% to 41.7%). These are counts of picks: one company can be picked in many
months, and the shadow returns are assumed, so this says nothing about which sector earned what.

## Picks by sector, with the shadow picks (diagnostic)

SIC division as of each rebalance, dated as in the M13 report's sector section. The corrected picks are the same in every scenario (only returns differ). The default shortlist has no cutoff: it adds every qualifying shadow row, which can change rank but drops no priced pick. Descriptive only: no pick, order or return reads it.

69 shadow picks in 49 months; 0 unknown.

| Sector | Uncorrected | Corrected | of which shadow |
|---|---|---|---|
| Manufacturing | 71 | 96 | 25 |
| Mining | 31 | 37 | 6 |
| Transportation, communications and utilities | 21 | 29 | 8 |
| Retail trade | 9 | 27 | 18 |
| Services | 22 | 25 | 3 |
| Wholesale trade | 5 | 14 | 9 |
| Construction | 2 | 2 | 0 |
| Total | 161 | 230 | 69 |

| Month | Shadow picks | Mix |
|---|---|---|
| 2012-01-31 | 2 | Manufacturing 2 |
| 2012-02-29 | 1 | Manufacturing 1 |
| 2012-04-30 | 1 | Manufacturing 1 |
| 2012-05-31 | 2 | Manufacturing 1, Retail trade 1 |
| 2012-06-30 | 2 | Manufacturing 1, Retail trade 1 |
| 2012-07-31 | 2 | Manufacturing 1, Retail trade 1 |
| 2012-08-31 | 1 | Retail trade 1 |
| 2012-09-30 | 1 | Retail trade 1 |
| 2012-10-31 | 1 | Retail trade 1 |
| 2012-11-30 | 1 | Retail trade 1 |
| 2012-12-31 | 1 | Retail trade 1 |
| 2013-01-31 | 1 | Retail trade 1 |
| 2013-02-28 | 2 | Retail trade 1, Transportation, communications and utilities 1 |
| 2013-03-31 | 2 | Manufacturing 1, Retail trade 1 |
| 2013-04-30 | 2 | Manufacturing 1, Retail trade 1 |
| 2013-05-31 | 2 | Manufacturing 1, Retail trade 1 |
| 2013-06-30 | 2 | Manufacturing 1, Retail trade 1 |
| 2013-07-31 | 3 | Manufacturing 2, Retail trade 1 |
| 2013-08-31 | 3 | Manufacturing 2, Retail trade 1 |
| 2015-03-31 | 1 | Mining 1 |
| 2015-04-30 | 1 | Mining 1 |
| 2015-05-31 | 2 | Manufacturing 1, Mining 1 |
| 2015-06-30 | 1 | Manufacturing 1 |
| 2015-07-31 | 1 | Manufacturing 1 |
| 2015-08-31 | 1 | Mining 1 |
| 2015-09-30 | 1 | Mining 1 |
| 2015-10-31 | 1 | Mining 1 |
| 2016-08-31 | 1 | Services 1 |
| 2016-09-30 | 1 | Services 1 |
| 2016-10-31 | 1 | Services 1 |
| 2017-03-31 | 1 | Retail trade 1 |
| 2017-04-30 | 1 | Retail trade 1 |
| 2017-05-31 | 2 | Transportation, communications and utilities 2 |
| 2017-06-30 | 2 | Transportation, communications and utilities 2 |
| 2017-07-31 | 2 | Transportation, communications and utilities 2 |
| 2017-08-31 | 1 | Transportation, communications and utilities 1 |
| 2020-05-31 | 1 | Manufacturing 1 |
| 2021-07-31 | 1 | Wholesale trade 1 |
| 2021-08-31 | 1 | Wholesale trade 1 |
| 2021-09-30 | 2 | Manufacturing 1, Wholesale trade 1 |
| 2021-10-31 | 2 | Manufacturing 1, Wholesale trade 1 |
| 2021-11-30 | 2 | Manufacturing 1, Wholesale trade 1 |
| 2021-12-31 | 1 | Wholesale trade 1 |
| 2023-11-30 | 1 | Manufacturing 1 |
| 2023-12-31 | 1 | Manufacturing 1 |
| 2024-01-31 | 1 | Manufacturing 1 |
| 2024-08-31 | 1 | Wholesale trade 1 |
| 2024-09-30 | 1 | Wholesale trade 1 |
| 2024-10-31 | 1 | Wholesale trade 1 |
