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

## Part A: the rule (revised after the self-review, reviews/M13-price-lineage-plan.md)

1. For an edge in the seed, the predecessor's price view gets the successor's whole series, before
   and after the succession, as a copy. The successor keeps its rows. A leg opened by the
   predecessor before the succession therefore finds its exit price after it. The successor's
   52-week and price-break windows after the succession still see the rows before it (C1).
2. Conditions, all required (the facts half's C4 tests, plus one new one):
   - `share_ratio` is 1, and the succession and cover evidence are complete, as
     `active_edges_sql` already requires.
   - The class pair's symbol is the successor series' ticker.
   - New: `continuity_from`, with a quote from a filing saying the class traded as this series from
     that date through the succession, symbol changes included. No close before `continuity_from`
     is copied. An edge without the quote copies nothing (C3).
     - Alphabet: Class A was "listed ... under the symbol GOOG since August 19, 2004 and under the
       symbol GOOGL since April 3, 2014" (2015 10-K). After the succession, the 8-K12B says Class C
       and Class A shares "continue to trade ... on an uninterrupted basis".
     - Exxon: after the succession, the successor 10-Q says EMHC "replaced EMC as the publicly
       held corporation traded on the New York Stock Exchange under the ticker symbol XOM". Before
       it, a quote from Exxon's own 10-K is to be read before the build.
3. One member per date, with one switch date for prices and facts: `active_from` (C2).
   - Before it, the predecessor is the panel member: its own facts and the copied closes. The
     successor's row is dropped from the panel, the benchmark (`sv_u`) and the universe counts.
   - From it on, the successor is the member, as the facts half already makes it, and the
     predecessor is dropped.
   - The copy is for legs and windows only. It never puts both CIKs in one cross-section.
4. Splits and dividends are keyed by CIK (`split_factor(cik, date)`, `dividends`). The copy carries
   them, so a series has one share basis under either CIK.
5. Point in time (C5): the edge is known only after the succession, but it adds no information to
   any date. Every copied close was public on its own date, under a symbol the continuity quote
   names. The edge changes only where a close is stored. No close dated after the as-of date is
   read by that date's cross-section, as today.
6. Backtest only, like the facts half: `lineage=True` (`metrics_sql`, `panel_sql`, and the
   survivorship population). The live screen is as of today, where predecessors are gone, and does
   not change.

## Part B: where it applies

- One SQL view, `lineage_prices_sql()` in `src/db/lineage.py`, gives prices with the copy, as
  `lineage_facts_sql` does for facts. Matching views give splits and dividends.
- The backtest reads prices through it everywhere `lineage=True` reaches: valuation as of the date
  (`queries/fundamentals.py`), forward returns (`backtest.py` legs and `adj`), drawdown, liquidity
  and the 52-week window.
- The membership filter (Part A.3) sits beside the facts half's predecessor drop in `metrics_sql`
  (`src/screen.py:80`).
- Survivorship: the shadow population is "no close by the date" (`survivorship.py:139`). It reads
  the same view, so a predecessor with a copied series is priced, not shadowed.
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

1. A predecessor with facts and no prices, and a successor holding the series: with
   `lineage=True`, before `active_from` the predecessor is priced from the copied closes. A
   12-month leg opened before `active_from` gets its exit price after it.
2. One member per date: on every as-of date, exactly one of the two CIKs is in the panel, the
   benchmark and the universe counts. The count of priced rows per date equals the count without
   lineage.
3. The successor's 52-week high, price-break and ticker-change windows just after `active_from`
   include the closes before it.
4. No copied close before `continuity_from`. An edge without a continuity quote, with
   `share_ratio` not 1, or with a symbol that is not the series' ticker copies nothing.
5. A split before `active_from` adjusts the predecessor's returns, as it does the successor's.
6. Google (1288776) at 2014-06-30, three classes: valued only as the existing multi-class rule
   allows, with a proved case or `multi_class_unverified` and no market cap.
7. Survivorship: the predecessor is not a shadow row on a date where it is priced through the edge.
8. `lineage=False` gives byte-for-byte today's output. The live screen is unchanged.

## Report

- Replay on a new copy, only with the user's yes. Report per edge: months moved from missing or
  shadow to priced, picks gained or lost, and E and H with and without the change.
- Exxon and Alphabet are large caps that rarely pass the gates, so the expected effect on E is
  small. The point is a correct priced universe and benchmark, and fewer assumed returns.
