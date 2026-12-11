"""M13 item 3, part B: issuer lineage, a reviewed seed of successions (plan #72, resolved).

An edge is written only from filings that state the succession: an 8-K12B or 8-K12G3 under Rule
12g-3(a) naming both issuers, the effective date and the conversion, and the successor's cover
evidence naming the priced class. Never a name or ticker match. Each edge records accessions,
section locators and quotes (Codex: the Alphabet 8-K12B serves both roles).

Applied by the backtest only (`metrics_sql(lineage=True)`), and only from active_from, the latest
of the effective date, the succession filing and the cover filing (C1). Only share_ratio 1, with
full evidence and a class pair whose symbol is the successor's priced ticker (C4). One edge per CIK
pair, so classes never multiply facts. The activation date is not the successor's first trading
session; prices stay as today's ticker map gives them.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date

import duckdb


@dataclass(frozen=True)
class Edge:
    predecessor_cik: int
    successor_cik: int
    effective: date
    succession_accn: str
    succession_form: str
    succession_filed: date
    succession_locator: str
    succession_quote: str
    cover_accn: str
    cover_filed: date
    cover_locator: str
    cover_quote: str
    share_ratio: float
    classes: tuple[tuple[str, str, str], ...]       # (predecessor class, successor class, symbol)


def active_from(effective: date, succession_filed: date, cover_filed: date) -> date:
    return max(effective, succession_filed, cover_filed)


# Evidence fetched 2026-12-01: edgar-obsidian-quant-checks/m13-3-lineage/ (manifest.json, sha256).
LINEAGE_SEED: tuple[Edge, ...] = (
    Edge(34088, 2115436, date(2026, 7, 1),
         "0001193125-26-291990", "8-K12B", date(2026, 7, 1),
         "Explanatory Note (Rule 12g-3(a) successor registrant); Item 2.01 (conversion)",
         "each share of common stock, without par value, of ExxonMobil (“ExxonMobil Common Stock”) issued "
         "and outstanding immediately prior to the Effective Time (other than treasury shares, which were "
         "cancelled) was automatically exchanged for one share of common stock, par value $0.001 per share, of "
         "ExxonMobil Holdings Corporation",
         "0001193125-26-291990", date(2026, 7, 1),
         "cover page, Securities registered pursuant to Section 12(b) of the Act",
         "Common Stock, par value $0.001 XOM New York Stock Exchange",
         1.0, (("Common Stock, without par value", "Common Stock, par value $0.001", "XOM"),)),
    Edge(1288776, 1652044, date(2015, 10, 2),
         "0001193125-15-336577", "8-K12B", date(2015, 10, 2),
         "Explanatory Note (Rule 12g-3(a) successor issuer); Items 1.01 and 3.03 (conversion)",
         "each share of each class of Google stock issued and outstanding immediately prior to the Alphabet "
         "Merger automatically converted into an equivalent corresponding share of Alphabet stock",
         "0001193125-15-336577", date(2015, 10, 2),
         "Item 1.01 (classes and symbols; 2015 covers have no symbol column)",
         "Alphabet Class C shares and Alphabet Class A shares continue to trade on the NASDAQ Global Select "
         "Market on an uninterrupted basis under the symbol “GOOG” and “GOOGL” respectively",
         1.0, (("Google Class A Common Stock", "Alphabet Class A Common Stock", "GOOGL"),
               ("Google Class C Capital Stock", "Alphabet Class C Capital Stock", "GOOG"))),
)


def sync_lineage(con: duckdb.DuckDBPyConnection) -> None:
    """Make issuer_lineage and issuer_lineage_classes equal LINEAGE_SEED (the code is the source)."""
    edges = {(e.predecessor_cik, e.successor_cik, e.effective, e.succession_accn, e.succession_form,
              e.succession_filed, e.succession_locator, e.succession_quote, e.cover_accn, e.cover_filed,
              e.cover_locator, e.cover_quote, e.share_ratio) for e in LINEAGE_SEED}
    classes = {(e.predecessor_cik, e.successor_cik, *c) for e in LINEAGE_SEED for c in e.classes}
    if ({tuple(r) for r in con.execute("SELECT * FROM issuer_lineage").fetchall()} == edges
            and {tuple(r) for r in con.execute("SELECT * FROM issuer_lineage_classes").fetchall()} == classes):
        return
    con.begin()
    try:
        con.execute("DELETE FROM issuer_lineage_classes")
        con.execute("DELETE FROM issuer_lineage")
        con.executemany("INSERT INTO issuer_lineage VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", sorted(edges))
        con.executemany("INSERT INTO issuer_lineage_classes VALUES (?, ?, ?, ?, ?)", sorted(classes))
        con.commit()
    except BaseException:
        con.rollback()
        raise


# The day an edge takes effect, as SQL over issuer_lineage l (greatest skips NULLs; an edge missing
# a date is excluded by active_edges_sql's evidence test anyway).
ACTIVE_FROM_SQL = "greatest(l.effective, l.succession_filed, l.cover_filed)"


def active_edges_sql(at: str = "$as_of") -> str:
    """Edges in force on `at` (default $as_of): active, 1:1, full evidence, and a class pair whose
    symbol is the ticker of the successor's latest quote by `at`, the quote the panel prices it by
    (review C2). No quote yet: not in force. One row per (predecessor, successor). `at` may be a
    column of an outer query (survivorship's horizon end)."""
    return f"""
    SELECT l.predecessor_cik, l.successor_cik FROM issuer_lineage l
    WHERE {ACTIVE_FROM_SQL} <= {at} AND l.share_ratio = 1
      AND l.effective IS NOT NULL AND l.succession_filed IS NOT NULL AND l.cover_filed IS NOT NULL
      AND l.succession_accn IS NOT NULL AND l.succession_quote IS NOT NULL
      AND l.cover_accn IS NOT NULL AND l.cover_quote IS NOT NULL
      AND EXISTS (SELECT 1 FROM issuer_lineage_classes c
                  JOIN (SELECT ticker FROM prices WHERE cik = l.successor_cik AND price_date <= {at}
                        ORDER BY price_date DESC LIMIT 1) q ON upper(c.symbol) = upper(q.ticker)
                  WHERE c.predecessor_cik = l.predecessor_cik AND c.successor_cik = l.successor_cik
                    AND c.predecessor_class IS NOT NULL AND c.successor_class IS NOT NULL)
    """


def lineage_facts_sql(policy: str = "as_first_reported") -> str:
    """The facts (FACTS: xbrl_facts and the reviewed extension rows) plus each active edge's
    predecessor facts under the successor's CIK, with their own
    accession and filing date. A fact the successor also reports (same accession, taxonomy, tag, unit,
    period start and end) is kept once, as the successor's (C2), but only when the successor's copy
    is one the resolver may read on $as_of under the policy: a copy filed later never hides a
    known one (review C1). Binds $as_of."""
    from src.db.pit import FACTS, admissible_sql
    return f"""(
    -- NOT MATERIALIZED: each of the three reads keeps its own filters on the scan; a materialized x
    -- would hold every fact row once per reader (Codex P2-3 C3).
    WITH e AS ({active_edges_sql()}), x AS NOT MATERIALIZED ({FACTS})
    SELECT * FROM x
    UNION ALL
    SELECT f.* REPLACE (e.successor_cik AS cik)
    FROM x f JOIN e ON f.cik = e.predecessor_cik
    -- s.cik IN (successors): uncorrelated, so it filters the scan. Without it DuckDB builds the
    -- anti join's hash table over every fact (77M rows on live, three times; profile 2026-12-05).
    WHERE NOT EXISTS (SELECT 1 FROM x s
                      WHERE s.cik IN (SELECT successor_cik FROM e)
                        AND s.cik = e.successor_cik AND s.accn = f.accn AND s.taxonomy = f.taxonomy
                        AND s.tag = f.tag AND s.unit = f.unit AND s.period_start = f.period_start
                        AND s.period_end = f.period_end
                        AND {admissible_sql(policy, "s")}
                      )
    )"""
