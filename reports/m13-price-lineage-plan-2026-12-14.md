# M13 plan: price a predecessor from its successor's inherited series (ROADMAP item 9), 2026-12-14

Written before any part of it is built or run. No return was computed for this plan.

## Decision

- 2026-12-14, the user: "yes, start the successor price link", after the price-gap findings
  (`edgar-obsidian-quant-checks/price-gap-2026-12-14.md`). Item 9's next step 1 asked why the price
  layer has no rows for listed names such as Exxon at the shadow picks' dates.

## The problem

- `prices` holds one series per ticker in today's SEC ticker map, stored under today's CIK for
  that ticker (`src/ingestion/prices.py: universe`). Yahoo serves a ticker's whole history.
- When a holding company or redomicile takes over a ticker, Yahoo's history from before the
  succession lands under the successor's CIK. The predecessor's CIK, which holds the filings for
  those years, has no prices at all.
- Issuer lineage (#75, `src/db/lineage.py`) fixes only the half after the succession: from
  `active_from` on, the successor reads the predecessor's facts. Before it, nothing joins.
- Measured read-only on the 12-10b survivorship copy, for the month-end 2013-03-31:
  - The priced panel has XOM (2115436) and DINO (1915657) rows, each with every input missing
    (`missing_shares`, `missing_cash`, `missing_debt`, `missing_ebit`, `missing_fcf`). These are
    Exxon's and HollyFrontier's prices under their later holding companies, with no facts.
  - Exxon (34088) is in neither the priced panel nor the shadow rows. HollyFrontier (48039) is a
    shadow row with an assumed return and its float as market cap.
- The two seeded edges, as they stand today:
  - Exxon: 34088 has facts filed 2009-08 to 2026-05. Its prices sit under 2115436 from 2010-01-04.
  - Google: 1288776 has facts filed 2009-08 to 2015-10. Its prices sit under 1652044 (GOOGL)
    from 2010-01-04.
  - So the backtest misses Exxon before 2026-07 and Google before 2015-10 in every month.
- In the 12-09 run, 15 of the 200 shadow picks were Exxon (8) and HollyFrontier (7). Each has a
  real price series that is not used.
- Wider: 516 priced CIKs have prices starting more than two years before their first XBRL filing.
  Most look like successors, but not all: some are late foreign filers or preferred-share tickers.
  None of them is an edge until its filings are read (part C).

## Part A: the rule

1. For an edge in the seed, on a date before the edge's `effective` date, the successor's price
   rows are read as the predecessor's. This is a relabel, not a copy: the same rows leave the
   successor for those dates, so one series is never counted twice (in the panel, the benchmark
   or the universe counts).
2. Conditions, all required (the facts half's C4 tests, plus one new one):
   - `share_ratio` is 1, and the succession and cover evidence are complete, as
     `active_edges_sql` already requires.
   - The class pair's symbol is the successor series' ticker.
   - New: a continuity quote, from a filing, saying the class kept trading under that symbol
     through the succession. Without it, the edge gives no prices before `effective`.
     - Alphabet 8-K12B: Class C and Class A shares "continue to trade ... on an uninterrupted
       basis under the symbol GOOG and GOOGL respectively".
     - Exxon successor 10-Q: EMHC "replaced EMC as the publicly held corporation traded on the New
       York Stock Exchange under the ticker symbol XOM".
3. Splits and dividends are keyed by CIK (`split_factor(cik, date)`, `dividends`). They move with
   the prices: a successor's split or dividend dated before `effective` is read as the
   predecessor's. Otherwise `close_raw / split_factor` would mix bases at the succession.
4. On and after `effective`, nothing changes. Part B of #72 already moves the facts to the
   successor from `active_from`.
   - Open question for review: the gap between `effective` and `active_from` (Exxon: none;
     Alphabet: none in the seed). In that gap a date would have the successor's prices and the
     predecessor's facts. The plan leaves both as today and records the gap per edge in the report.
5. Backtest only, like the facts half: `lineage=True` (`metrics_sql`, `panel_sql`, and the
   survivorship population). The live screen is as of today, where predecessors are gone, and does
   not change.

## Part B: where it applies

- One SQL view, `lineage_prices_sql()` in `src/db/lineage.py`, gives prices with the relabel, as
  `lineage_facts_sql` does for facts. Matching views give splits and dividends.
- The backtest reads prices through it everywhere `lineage=True` reaches: valuation as of the date
  (`queries/fundamentals.py`), forward returns (`backtest.py` legs and `adj`), drawdown, liquidity
  and the 52-week window.
- Survivorship: the shadow population is "no close by the date" (`survivorship.py:139`). It reads
  the same view, so a predecessor with an inherited series is priced, not shadowed.
- Insider price checks (`queries/insiders.py`) and the journal are outside the backtest and stay
  as they are.

## Part C: more edges

- Today's seed has two edges. HollyFrontier to HF Sinclair (48039 to 1915657, 2022) is the next.
  Its succession filing, cover and continuity quote must be read and quoted before it is seeded.
  A ticker or name match is never evidence.
- The candidate list: priced CIKs whose prices start more than two years before their first XBRL
  filing (516 on the 12-09 copy), each checked for an 8-K12B or 8-K12G3. Order: shadow picks and
  near-picks first. Each new edge is a reviewed seed row, a few per PR.

## Tests (each written to fail first)

1. A predecessor with facts and no prices, and a successor with inherited prices: with
   `lineage=True`, before `effective` the predecessor is priced from the successor's closes and the
   successor has no row. On and after `effective`, as today.
2. The relabel never duplicates: the count of priced rows per date is the same with and without
   lineage.
3. A successor split before `effective` adjusts the predecessor's returns; one after it adjusts the
   successor's.
4. An edge without a continuity quote, with `share_ratio` not 1, or with a symbol that is not the
   series' ticker gives no prices.
5. Survivorship: the predecessor is not a shadow row on a date where it is priced through the edge.
6. `lineage=False` is byte-for-byte today's output.
7. Live screen unchanged.

## Report

- Replay on a new copy, only with the user's yes. Report per edge: months moved from missing or
  shadow to priced, picks gained or lost, and E and H with and without the change.
- Exxon and Alphabet are large caps that rarely pass the gates, so the expected effect on E is
  small. The point is a correct priced universe and benchmark, and fewer assumed returns.
