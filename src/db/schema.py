"""DuckDB schema for point-in-time SEC fundamentals, insider flow and the run ledger.

Invariants:
- Schema changes are append-only MIGRATIONS; connect() applies pending ones.
- A restatement (10-K/A, recast comparatives in a later 10-K) arrives as new rows
  under a new accession number; earlier filings are never overwritten by it. A
  filing's own rows are replaced only when SEC's snapshot of that same filing
  changes (facts added, removed or corrected), detected by its fingerprint.
- `filed` is the date the market could know a number. Every screen filters on it.
- Instant facts store period_start = period_end so key columns have no NULLs.
- xbrl_facts has no PRIMARY KEY: an index over ~100M rows would dominate memory and
  load time. Uniqueness is enforced per filing by the loader via loaded_filings.
"""
from __future__ import annotations

from datetime import date
from typing import Callable

import duckdb

from src import config

# Migration 1 is the schema as of M1. Its CREATE ... IF NOT EXISTS statements also
# adopt databases built before migrations existed: the tables are already there,
# so applying it only records the version.
BASELINE_DDL = """
CREATE TABLE IF NOT EXISTS xbrl_facts (
    cik           INTEGER NOT NULL,
    taxonomy      VARCHAR NOT NULL,          -- 'us-gaap' | 'dei' | 'ifrs-full'
    tag           VARCHAR NOT NULL,
    unit          VARCHAR NOT NULL,          -- 'USD' | 'shares' | 'USD/shares' | 'pure'
    period_start  DATE    NOT NULL,
    period_end    DATE    NOT NULL,
    period_days   INTEGER NOT NULL,          -- 0 for instant facts
    period_kind   VARCHAR NOT NULL,          -- instant | quarterly | semiannual | ytd9m | annual | other
    fy            INTEGER,
    fp            VARCHAR,
    form          VARCHAR NOT NULL,
    accn          VARCHAR NOT NULL,
    filed         DATE    NOT NULL,
    frame         VARCHAR,
    value         DOUBLE  NOT NULL
);

-- Every (cik, accn) whose facts are fully in xbrl_facts. A filing's facts never change,
-- so a filing listed here is skipped on reload.
CREATE TABLE IF NOT EXISTS loaded_filings (
    cik   INTEGER NOT NULL,
    accn  VARCHAR NOT NULL,
    PRIMARY KEY (cik, accn)
);

-- Current snapshot, replaced each run. Tickers get reused, so CIK is the only
-- durable key; tickers are for display and lookup only.
CREATE TABLE IF NOT EXISTS tickers (
    cik         INTEGER NOT NULL,
    ticker      VARCHAR NOT NULL,
    name        VARCHAR,
    exchange    VARCHAR,
    fetched_on  DATE    NOT NULL,
    PRIMARY KEY (ticker)
);

CREATE TABLE IF NOT EXISTS companies (
    cik               INTEGER PRIMARY KEY,
    name              VARCHAR,
    sic               INTEGER,
    sic_description   VARCHAR,
    fiscal_year_end   VARCHAR,          -- 'MMDD'
    entity_type       VARCHAR,
    filer_category    VARCHAR,
    exchanges         VARCHAR[],
    tickers           VARCHAR[],
    is_financial      BOOLEAN NOT NULL, -- SIC 6000-6799: EV/EBIT meaningless
    is_shell          BOOLEAN NOT NULL  -- SIC 6770 blank checks / SPACs
);

-- Ratio = new shares per old share. 2-for-1 forward split = 2.0, 1-for-10 reverse = 0.1.
CREATE TABLE IF NOT EXISTS splits (
    cik      INTEGER NOT NULL,
    ex_date  DATE    NOT NULL,
    ratio    DOUBLE  NOT NULL CHECK (ratio > 0),
    source   VARCHAR NOT NULL,
    PRIMARY KEY (cik, ex_date)
);

-- close_raw is the price printed that day, on that day's share basis. Never mix a
-- split-adjusted price with an as-filed share count.
CREATE TABLE IF NOT EXISTS prices (
    cik         INTEGER NOT NULL,
    ticker      VARCHAR NOT NULL,
    price_date  DATE    NOT NULL,
    close_raw   DOUBLE  NOT NULL,
    source      VARCHAR NOT NULL,
    PRIMARY KEY (cik, price_date)
);

-- Ordered fallback ladder: lowest priority wins when a filer reports several tags.
CREATE TABLE IF NOT EXISTS concept_map (
    concept   VARCHAR NOT NULL,
    taxonomy  VARCHAR NOT NULL,
    tag       VARCHAR NOT NULL,
    unit      VARCHAR NOT NULL,
    priority  INTEGER NOT NULL,
    PRIMARY KEY (concept, taxonomy, tag, unit)
);

CREATE TABLE IF NOT EXISTS form4_transactions (
    accn                    VARCHAR NOT NULL,
    line_no                 INTEGER NOT NULL,
    is_derivative           BOOLEAN NOT NULL,
    is_holding              BOOLEAN NOT NULL,     -- holding row (no transaction)
    issuer_cik              INTEGER NOT NULL,
    owner_cik               INTEGER NOT NULL,     -- canonical person key
    owner_name              VARCHAR NOT NULL,
    is_director             BOOLEAN,
    is_officer              BOOLEAN,
    is_ten_pct              BOOLEAN,
    officer_title           VARCHAR,
    filed                   DATE    NOT NULL,
    txn_date                DATE,
    security_title          VARCHAR,
    txn_code                VARCHAR,              -- P, S, A, M, F, G, ...
    acq_disp                VARCHAR,              -- 'A' acquired | 'D' disposed (NOT the grant code)
    shares                  DOUBLE,
    price                   DOUBLE,
    shares_owned_following  DOUBLE,
    ownership_form          VARCHAR,              -- 'D' direct | 'I' indirect
    nature_of_ownership     VARCHAR NOT NULL DEFAULT '',
    is_10b5_1               BOOLEAN,              -- NULL = unknown, never coerced to FALSE
    footnotes               VARCHAR,
    PRIMARY KEY (accn, is_derivative, is_holding, line_no)
);

-- One row per (accession, stage, schema, model). Claim before work, mark done after.
CREATE TABLE IF NOT EXISTS ledger (
    accn            VARCHAR NOT NULL,
    stage           VARCHAR NOT NULL,     -- 'facts' | 'form4' | 'llm:footnotes' | 'vault'
    schema_version  INTEGER NOT NULL,
    model           VARCHAR NOT NULL DEFAULT '',
    input_sha256    VARCHAR,
    status          VARCHAR NOT NULL,     -- 'pending' | 'done' | 'failed'
    output_ref      VARCHAR,
    error           VARCHAR,
    updated_at      TIMESTAMP NOT NULL DEFAULT current_timestamp,
    PRIMARY KEY (accn, stage, schema_version, model)
);

CREATE TABLE IF NOT EXISTS llm_cache (
    cache_key   VARCHAR PRIMARY KEY,      -- sha256(model|schema_version|prompt|chunk)
    response    JSON    NOT NULL,
    created_at  TIMESTAMP NOT NULL DEFAULT current_timestamp
);

CREATE TABLE IF NOT EXISTS person (
    cik        INTEGER PRIMARY KEY,
    canonical  VARCHAR NOT NULL UNIQUE,
    aliases    VARCHAR[] NOT NULL
);

CREATE TABLE IF NOT EXISTS person_issuer (
    cik         INTEGER NOT NULL,
    issuer_cik  INTEGER NOT NULL,
    PRIMARY KEY (cik, issuer_cik)
);
"""

# Append-only. Never edit a migration that has run on a real database; add a new
# (version, sql) pair instead. Each one runs once, inside its own transaction. A
# migration is SQL, or a function when it must inspect the database first.
# Migration 2: count facts per filing, so a later snapshot that adds facts to a known
# filing is noticed, and register filings loaded before loaded_filings existed (M0
# databases), which would otherwise be replayed into xbrl_facts' old primary key.
FILING_COUNTS_DDL = """
ALTER TABLE loaded_filings ADD COLUMN n_facts BIGINT;
INSERT INTO loaded_filings (cik, accn)
    SELECT DISTINCT f.cik, f.accn FROM xbrl_facts f
    ANTI JOIN loaded_filings l ON l.cik = f.cik AND l.accn = f.accn;
UPDATE loaded_filings SET n_facts = c.n
    FROM (SELECT cik, accn, count(*) AS n FROM xbrl_facts GROUP BY cik, accn) c
    WHERE loaded_filings.cik = c.cik AND loaded_filings.accn = c.accn;
"""

# Migration 3 (M2): prices lose their PRIMARY KEY (~17M rows; refreshes delete and
# re-insert a date range instead) and gain raw volume. Dividends and per-company
# price coverage get their own tables.
PRICES_DDL = """
CREATE TABLE prices_v3 (
    cik         INTEGER NOT NULL,
    ticker      VARCHAR NOT NULL,
    price_date  DATE    NOT NULL,
    close_raw   DOUBLE  NOT NULL,      -- as printed that day, on that day's share basis
    volume_raw  DOUBLE,                -- shares traded that day, unadjusted
    source      VARCHAR NOT NULL
);
INSERT INTO prices_v3 SELECT cik, ticker, price_date, close_raw, NULL, source FROM prices;
DROP TABLE prices;
ALTER TABLE prices_v3 RENAME TO prices;

CREATE TABLE IF NOT EXISTS dividends (
    cik         INTEGER NOT NULL,
    ex_date     DATE    NOT NULL,
    amount_raw  DOUBLE  NOT NULL,      -- per share, on that day's share basis
    source      VARCHAR NOT NULL,
    PRIMARY KEY (cik, ex_date)
);

-- One row per company we tried to price. status: 'ok' | 'no_data' (source has
-- nothing for the ticker, often delisted or renamed) | 'error'.
CREATE TABLE IF NOT EXISTS price_status (
    cik         INTEGER PRIMARY KEY,
    ticker      VARCHAR NOT NULL,
    status      VARCHAR NOT NULL,
    first_date  DATE,
    last_date   DATE,
    message     VARCHAR,
    fetched_at  TIMESTAMP NOT NULL
);
"""

# A filing's fingerprint: order-independent hash of its distinct fact rows. `frame`
# is left out on purpose: SEC attaches it to the most recently filed fact for a
# period, so it can move between filings without the facts changing, and nothing
# here reads it. Changing this expression marks every filing as changed once.
FILING_FINGERPRINT = """bit_xor(hash(cik, taxonomy, tag, unit, period_start, period_end, period_days,
                             period_kind, fy, fp, form, accn, filed, value))"""

XBRL_FACTS_V4_DDL = """
CREATE TABLE xbrl_facts_v4 (
    cik INTEGER NOT NULL, taxonomy VARCHAR NOT NULL, tag VARCHAR NOT NULL, unit VARCHAR NOT NULL,
    period_start DATE NOT NULL, period_end DATE NOT NULL, period_days INTEGER NOT NULL,
    period_kind VARCHAR NOT NULL, fy INTEGER, fp VARCHAR, form VARCHAR NOT NULL, accn VARCHAR NOT NULL,
    filed DATE NOT NULL, frame VARCHAR, value DOUBLE NOT NULL
);
INSERT INTO xbrl_facts_v4 SELECT * FROM xbrl_facts;
DROP TABLE xbrl_facts;
ALTER TABLE xbrl_facts_v4 RENAME TO xbrl_facts;
"""


def _filing_fingerprints(con: duckdb.DuckDBPyConnection) -> None:
    """Migration 4: fingerprint every loaded filing, so a changed SEC snapshot of a known
    filing replaces its rows. M0 databases still carry a PRIMARY KEY on xbrl_facts that
    such a replacement can violate; it is dropped by rebuilding the table."""
    has_pk = con.execute("""SELECT count(*) FROM duckdb_constraints()
                            WHERE table_name = 'xbrl_facts' AND constraint_type = 'PRIMARY KEY'""").fetchall()[0][0]
    if has_pk:
        con.execute(XBRL_FACTS_V4_DDL)
    con.execute("ALTER TABLE loaded_filings ADD COLUMN fingerprint UBIGINT")
    con.execute(f"""
        UPDATE loaded_filings SET fingerprint = f.fingerprint
        FROM (SELECT cik, accn, {FILING_FINGERPRINT} AS fingerprint FROM xbrl_facts GROUP BY cik, accn) f
        WHERE loaded_filings.cik = f.cik AND loaded_filings.accn = f.accn
    """)


Migration = str | Callable[[duckdb.DuckDBPyConnection], None]

MIGRATIONS: list[tuple[int, Migration]] = [
    (1, BASELINE_DDL),
    (2, FILING_COUNTS_DDL),
    (3, PRICES_DDL),
    (4, _filing_fingerprints),
    (5, """
-- M3: Form 4 rows carry their form type and period so amendments can supersede
-- originals; form4_filings is the per-accession ledger shared by the bulk data
-- sets and per-filing XML; form4_index lists filings SEC has not bulk-published yet.
ALTER TABLE form4_transactions ADD COLUMN form_type VARCHAR;          -- '4' | '4/A'
ALTER TABLE form4_transactions ADD COLUMN period_of_report DATE;

CREATE TABLE IF NOT EXISTS form4_filings (
    accn        VARCHAR PRIMARY KEY,
    issuer_cik  INTEGER,
    form_type   VARCHAR,
    filed       DATE,
    source      VARCHAR NOT NULL,      -- 'dataset:2025q2' | 'xml'
    status      VARCHAR NOT NULL,      -- 'done' | 'skipped' (no XML) | 'failed'
    message     VARCHAR,
    loaded_at   TIMESTAMP NOT NULL
);

CREATE TABLE IF NOT EXISTS form4_index (
    quarter     VARCHAR NOT NULL,      -- '2026q3'
    accn        VARCHAR NOT NULL,
    filer_cik   INTEGER NOT NULL,      -- issuer or a reporting owner: SEC lists both
    form_type   VARCHAR NOT NULL,
    filed       DATE    NOT NULL,
    path        VARCHAR NOT NULL,
    PRIMARY KEY (accn, filer_cik)
);
"""),
    (6, """
-- M7: text sections cut from 10-K primary documents (Item 1A Risk Factors). One row per
-- filing and section is also the fetch ledger: a section that could not be found is kept
-- as status 'not_found' with no text, so the document is not downloaded again.
CREATE TABLE IF NOT EXISTS filing_sections (
    cik          INTEGER   NOT NULL,
    accn         VARCHAR   NOT NULL,
    form         VARCHAR   NOT NULL,
    filed        DATE      NOT NULL,
    report_date  DATE,
    section      VARCHAR   NOT NULL,   -- 'risk_factors'
    status       VARCHAR   NOT NULL,   -- 'ok' | 'not_found'
    text         VARCHAR,
    url          VARCHAR   NOT NULL,
    fetched_at   TIMESTAMP NOT NULL,
    PRIMARY KEY (accn, section)
);
"""),
    (7, """
-- M7 review C1: which version of the text extractor cut each section. NULL (rows from before
-- this column) and older versions are fetched again once by fetch_sections.
ALTER TABLE filing_sections ADD COLUMN parser INTEGER;
"""),
    (8, """
-- M9: one row per scheduled run (`run weekly` / `run daily`). counts are the table row
-- counts at the end of the run, for the next run's drift check; steps, warnings and backup
-- are JSON for the health report.
CREATE TABLE IF NOT EXISTS run_log (
    started    TIMESTAMP PRIMARY KEY,
    finished   TIMESTAMP NOT NULL,
    job        VARCHAR   NOT NULL,     -- 'weekly' | 'daily'
    status     VARCHAR   NOT NULL,     -- 'ok' | 'failed'
    steps      VARCHAR   NOT NULL,
    counts     VARCHAR   NOT NULL,
    throttled  INTEGER   NOT NULL,     -- SEC 403/429/503 responses during the run
    backup     VARCHAR,
    warnings   VARCHAR   NOT NULL
);
"""),
    (9, """
-- Review PRICES-ticker-change C2: source corporate actions dated before a new symbol's first
-- close, when the company already has stored history there (a ticker change). They cannot be
-- tied to the old or the new security, so they are held here instead of being stored as the
-- company's or dropped. Screens, journals and backtests treat them as unresolved.
-- kind: 'dividend' (value = amount_raw) | 'split' (value = ratio). Never cleared by a refresh.
CREATE TABLE IF NOT EXISTS price_actions_held (
    cik      INTEGER   NOT NULL,
    kind     VARCHAR   NOT NULL,
    ex_date  DATE      NOT NULL,
    value    DOUBLE    NOT NULL,
    ticker   VARCHAR   NOT NULL,
    source   VARCHAR   NOT NULL,
    held_at  TIMESTAMP NOT NULL,
    PRIMARY KEY (cik, kind, ex_date, ticker)
);
"""),
    (10, """
-- M12-A2: Forms 8-K and 8-K/A of the profiled companies, from submissions.zip (recent and
-- paged files). Known-at date is `filed` (SEC filing date); `accepted` can be the evening
-- before and is kept for reference only. `items` is SEC's raw string ("2.02,9.01"; legacy
-- integers before 2004-08-23); NULL when SEC gives none (unknown, not "no items").
-- An accession filed by several registrants appears once per CIK.
CREATE TABLE IF NOT EXISTS filings_8k (
    accn         VARCHAR   NOT NULL,
    cik          INTEGER   NOT NULL,
    form         VARCHAR   NOT NULL,     -- '8-K' | '8-K/A'
    filed        DATE      NOT NULL,
    accepted     TIMESTAMP,
    report_date  DATE,
    items        VARCHAR,
    primary_doc  VARCHAR,
    PRIMARY KEY (accn, cik)
);
"""),
    (11, """
-- M12-A3: FINRA equity short interest, one row per settlement date and symbol.
-- published_est is settlement + 9 weekdays (FINRA publishes after 7 business days); known_at
-- is the later of that and our first fetch, because rows may be FINRA revisions and a cycle
-- may be late (see short_interest.py). A screen reads a row only when known_at <= as_of.
CREATE TABLE IF NOT EXISTS short_interest (
    settlement_date  DATE      NOT NULL,
    symbol           VARCHAR   NOT NULL,
    known_at         DATE      NOT NULL,
    published_est    DATE      NOT NULL,
    market           VARCHAR,
    issue_name       VARCHAR,
    short_shares     BIGINT,
    prev_short_shares BIGINT,
    avg_daily_volume BIGINT,
    days_to_cover    DOUBLE,
    revision_flag    VARCHAR,
    split_flag       VARCHAR,
    fetched_at       TIMESTAMP NOT NULL,
    PRIMARY KEY (settlement_date, symbol)
);
"""),
    (12, """
-- M12-A4: macro series as ALFRED published them. One row per observation per vintage in which
-- its value changed; known-at is realtime_start. The value of obs d as of a date is the row
-- with the newest realtime_start <= that date, so rows are never updated. value NULL is FRED's
-- "." (no value that day).
CREATE TABLE IF NOT EXISTS macro_vintages (
    series_id       VARCHAR   NOT NULL,
    obs_date        DATE      NOT NULL,
    realtime_start  DATE      NOT NULL,
    value           DOUBLE,
    fetched_at      TIMESTAMP NOT NULL,
    PRIMARY KEY (series_id, obs_date, realtime_start)
);
-- Cboe daily closes (VIX, VIX9D, VVIX), inserted once. Cboe backdated the modern VIX to 1990
-- after its 2003 redesign, so known_at is the later of trade_date and our first fetch.
CREATE TABLE IF NOT EXISTS cboe_daily (
    index_id    VARCHAR   NOT NULL,
    trade_date  DATE      NOT NULL,
    close       DOUBLE    NOT NULL,
    known_at    DATE      NOT NULL,
    fetched_at  TIMESTAMP NOT NULL,
    PRIMARY KEY (index_id, trade_date)
);
"""),
    (13, """
-- M12-B6: 13F institutional holdings, one row per quarter and CUSIP. A quarter counts only the
-- reports filed by its deadline (quarter end + 45 days, next business day), so a row never
-- changes and is known from that deadline. Shares on SH lines only: no options, no PRN.
CREATE TABLE IF NOT EXISTS form13f_quarters (
    period          DATE    NOT NULL,
    cusip           VARCHAR NOT NULL,
    holders         INTEGER NOT NULL,
    shares          BIGINT  NOT NULL,
    title           VARCHAR,            -- the most common title of class (ADR, CL A, COM, ...)
    known_at        DATE    NOT NULL,
    PRIMARY KEY (period, cusip)
);
-- One row per quarter: what its window held by the deadline.
CREATE TABLE IF NOT EXISTS form13f_periods (
    period        DATE      PRIMARY KEY,
    deadline      DATE      NOT NULL,
    source_file   VARCHAR   NOT NULL,
    filers        INTEGER   NOT NULL,   -- managers with a holdings or combination report
    notices       INTEGER   NOT NULL,   -- 13F-NT: holdings reported by another manager
    restatements  INTEGER   NOT NULL,
    new_holdings  INTEGER   NOT NULL,
    other_amendments INTEGER NOT NULL,  -- no amendment type: not used
    late          INTEGER   NOT NULL,   -- reports for the quarter filed after the deadline: not used
    elsewhere     INTEGER   NOT NULL,   -- on-time reports for another quarter found in this window
    bad_cusip_rows INTEGER  NOT NULL,   -- SH lines whose CUSIP is not 9 characters or fails its check digit
    outlier_rows  INTEGER   NOT NULL,   -- SH lines dropped: price (value / shares) off the CUSIP's median in the filing's unit
    outlier_filers INTEGER  NOT NULL,   -- reports dropped whole: as many lines off the median as in the filing's unit
    cusips        INTEGER   NOT NULL,
    loaded_at     TIMESTAMP NOT NULL
);
-- Every loaded quarter's positions per manager. New and exited managers are counted from it per
-- company when read, across the company's CUSIP at each quarter. cusip NULL marks a manager with
-- a report and no SH lines; a report dropped whole has no rows.
CREATE TABLE IF NOT EXISTS form13f_positions (
    period     DATE    NOT NULL,
    filer_cik  INTEGER NOT NULL,
    cusip      VARCHAR,
    shares     BIGINT
);
-- SEC fails-to-deliver files pair a CUSIP with the ticker it traded under (first and last
-- settlement date seen). The only SEC source of CUSIP-ticker pairs.
CREATE TABLE IF NOT EXISTS cusip_symbols (
    cusip        VARCHAR NOT NULL,
    symbol       VARCHAR NOT NULL,
    first_seen   DATE    NOT NULL,
    last_seen    DATE    NOT NULL,
    description  VARCHAR,
    PRIMARY KEY (cusip, symbol)
);
"""),
    (14, """
-- M12-B7: Schedule 13D/13G stakes of 5% or more. Filings come one by one from the quarterly
-- form.idx (each is listed under the subject and under the filer). XML from 2024-12-18 (13D and
-- 13G); legacy SC 13D and SC 13D/A text before. Known at the filing date, never the event date.
CREATE TABLE IF NOT EXISTS sched13_index (
    quarter    VARCHAR NOT NULL,
    accn       VARCHAR NOT NULL,
    cik        INTEGER NOT NULL,
    form_type  VARCHAR NOT NULL,
    filed      DATE    NOT NULL,
    path       VARCHAR NOT NULL,
    PRIMARY KEY (accn, cik)
);
-- Each quarter whose form.idx was read, even if it listed no 13D/13G line: counts are known
-- (0 or more) only for dates inside the indexed quarters.
CREATE TABLE IF NOT EXISTS sched13_quarters (
    quarter     VARCHAR PRIMARY KEY,
    lines       INTEGER   NOT NULL,
    indexed_at  TIMESTAMP NOT NULL
);
CREATE TABLE IF NOT EXISTS sched13_filings (
    accn        VARCHAR PRIMARY KEY,
    status      VARCHAR   NOT NULL,     -- done, skipped (no schedule document) or failed (retried)
    error       VARCHAR,
    fetched_at  TIMESTAMP NOT NULL
);
-- One row per filing. The stake is the largest reporting person's: group members repeat it.
CREATE TABLE IF NOT EXISTS sched13_stakes (
    accn        VARCHAR PRIMARY KEY,
    form        VARCHAR NOT NULL,       -- 13D or 13G
    amendment   BOOLEAN NOT NULL,
    form_type   VARCHAR NOT NULL,       -- as indexed: SCHEDULE 13D/A, SC 13D, ...
    source      VARCHAR NOT NULL,       -- xml or text (legacy cover page)
    issuer_cik  INTEGER,                -- XML issuer, else the header's subject company
    filer_cik   INTEGER,                -- the header's FILED BY; NULL when only the subject is listed
    filer_name  VARCHAR,
    cusip       VARCHAR,
    event_date  DATE,                   -- the event that required the filing
    filed       DATE    NOT NULL,       -- the known-at date
    accepted    TIMESTAMP,
    rule        VARCHAR,                -- 13G only: 13d-1(b), (c) or (d)
    persons     INTEGER NOT NULL,
    shares      DOUBLE,                 -- NULL when the cover page could not be read
    pct         DOUBLE                  -- percent of class, NULL when the cover page could not be read
);
"""),
    (15, """
-- M12-B8: Form 144 notices of proposed sales (XML era: electronic in full from 2023-05-01).
-- Filings come one by one from the quarterly form.idx (each is listed under the issuer and the
-- seller), as for 13D/13G. Known at the filing date.
CREATE TABLE IF NOT EXISTS form144_index (
    quarter    VARCHAR NOT NULL,
    accn       VARCHAR NOT NULL,
    cik        INTEGER NOT NULL,
    form_type  VARCHAR NOT NULL,
    filed      DATE    NOT NULL,
    path       VARCHAR NOT NULL,
    PRIMARY KEY (accn, cik)
);
CREATE TABLE IF NOT EXISTS form144_quarters (
    quarter     VARCHAR PRIMARY KEY,
    lines       INTEGER   NOT NULL,
    indexed_at  TIMESTAMP NOT NULL
);
CREATE TABLE IF NOT EXISTS form144_filings (
    accn        VARCHAR PRIMARY KEY,
    status      VARCHAR   NOT NULL,     -- done, skipped (no Form 144 XML) or failed (retried)
    error       VARCHAR,
    fetched_at  TIMESTAMP NOT NULL
);
CREATE TABLE IF NOT EXISTS form144_notices (
    accn              VARCHAR PRIMARY KEY,
    form_type         VARCHAR NOT NULL,       -- 144 or 144/A
    amendment         BOOLEAN NOT NULL,
    previous_accn     VARCHAR,                -- the notice a 144/A replaces
    issuer_cik        INTEGER,
    seller_cik        INTEGER,                -- the header's REPORTING-OWNER (the XML filer can be an agent)
    seller_name       VARCHAR,
    relationships     VARCHAR,                -- e.g. 'Director, Officer'
    filed             DATE    NOT NULL,       -- the known-at date
    accepted          TIMESTAMP,
    units             DOUBLE,                 -- proposed, summed over classes
    market_value      DECIMAL(18, 2),         -- aggregate market value of the proposed sale, USD
    units_outstanding DOUBLE,
    approx_sale_date  DATE,                   -- the earliest across classes
    plan_adopted      DATE,                   -- earliest 10b5-1 plan adoption date; NULL = no plan given
    acquired_how      VARCHAR                 -- distinct natures of acquisition, '; '-joined
);
"""),
    (16, """
-- M12-B9: NT 10-K / NT 10-Q late-filing notices (Form 12b-25) from submissions.zip, loaded beside
-- the 8-Ks. Known at the filing date. report_date is SEC's metadata and can be wrong.
CREATE TABLE IF NOT EXISTS filings_nt (
    accn         VARCHAR   NOT NULL,
    cik          INTEGER   NOT NULL,
    form         VARCHAR   NOT NULL,     -- 'NT 10-K' | 'NT 10-K/A' | 'NT 10-Q' | 'NT 10-Q/A'
    filed        DATE      NOT NULL,
    accepted     TIMESTAMP,
    report_date  DATE,
    items        VARCHAR,                -- always NULL: the 8-K row layout, shared by the loader
    primary_doc  VARCHAR,
    PRIMARY KEY (accn, cik)
);
-- Each snapshot with a trustworthy date, and the last day it is complete through: the day before
-- the earlier of its quorum horizon (the newest day 20 company files had filed by) and SEC's
-- Last-Modified for those exact bytes. No provenance: no row, so counts stay unknown.
CREATE TABLE IF NOT EXISTS filings_nt_snapshots (
    sha256            VARCHAR   PRIMARY KEY,
    complete_through  DATE      NOT NULL,
    published_et      TIMESTAMP NOT NULL,   -- SEC's Last-Modified, Eastern time
    loaded_at         TIMESTAMP NOT NULL
);
"""),
    (17, """
-- M12 item 10: going-concern doubt in 10-Ks from SEC's Financial Statement and Notes zips.
-- One row per zip loaded: the filing dates it covers (from its name) and the day its rows are
-- public (SEC's Last-Modified for the first bytes loaded, UTC date; else the load day).
CREATE TABLE IF NOT EXISTS fsn_files (
    name           VARCHAR   PRIMARY KEY,   -- '2026_10_notes', '2025q1_notes'
    filed_from     DATE      NOT NULL,
    filed_through  DATE      NOT NULL,
    sha256         VARCHAR   NOT NULL,      -- the bytes loaded last
    last_modified  TIMESTAMP,               -- SEC's Last-Modified for those bytes, UTC
    known_date     DATE      NOT NULL,      -- earliest date any loaded bytes of this zip were public
    parser         INTEGER   NOT NULL,
    tenk           INTEGER   NOT NULL,      -- original 10-K / 10-KT submissions in the bytes loaded last
    loaded_at      TIMESTAMP NOT NULL
);
-- One row per original 10-K / 10-KT seen in any zip.
CREATE TABLE IF NOT EXISTS going_concern (
    adsh      VARCHAR PRIMARY KEY,
    cik       INTEGER NOT NULL,
    form      VARCHAR NOT NULL,             -- '10-K' | '10-KT'
    period    DATE,
    filed     DATE    NOT NULL
);
-- One reading per 10-K per publication of zip bytes: public from that publication's date (max(filed, SEC Last-Modified)),
-- never the filing date alone. At as_of the newest reading public by then counts, so a changed
-- reading never inherits an earlier publication (review C1).
CREATE TABLE IF NOT EXISTS going_concern_readings (
    adsh      VARCHAR NOT NULL,
    sha256    VARCHAR NOT NULL,             -- the zip bytes read
    published_at TIMESTAMP NOT NULL,        -- SEC's Last-Modified for this publication (UTC); load time if none
    fsn_file  VARCHAR NOT NULL,
    parser    INTEGER NOT NULL,
    label     VARCHAR NOT NULL,             -- 'gc' | 'alleviated' | 'mention' | 'none' | 'unreadable'
    sentence  VARCHAR,                      -- the deciding sentence, at most 400 characters
    known_at  DATE    NOT NULL,
    PRIMARY KEY (adsh, sha256, published_at)
);
CREATE INDEX IF NOT EXISTS going_concern_cik ON going_concern (cik, filed);
"""),
    (18, """
-- Shortlist fix 5: when each Form 4 quarter was read, so "no cluster buy" is a verified failure only
-- when the window is covered (index_known_sql). A data set covers its whole quarter; an index read
-- on a day lists the filings before it.
CREATE TABLE IF NOT EXISTS form4_quarters (
    quarter     VARCHAR   PRIMARY KEY,      -- '2026q3'
    source      VARCHAR   NOT NULL,         -- 'dataset' | 'index'
    indexed_at  TIMESTAMP NOT NULL          -- the index lists the filings before this day: the day
                                            -- after its newest line (any form), not the fetch time
);
-- NYSE full-day holidays (src/db/calendar.py), synced at connect: the expected session for a date.
CREATE TABLE IF NOT EXISTS market_holidays (day DATE PRIMARY KEY);
-- Weekdays EDGAR is closed (federal holidays), synced at connect: an index need not list them.
CREATE TABLE IF NOT EXISTS edgar_holidays (day DATE PRIMARY KEY);
-- Backfill: data sets from the ledger (their load time); index quarters from their newest listed
-- filing, plus a day: the index was read no earlier than that (conservative).
INSERT OR IGNORE INTO form4_quarters
SELECT split_part(split_part(accn, ':', 2), '@', 1), 'dataset', max(updated_at)
FROM ledger WHERE stage = 'form4_dataset' AND status = 'done' GROUP BY 1;
INSERT OR IGNORE INTO form4_quarters
SELECT quarter, 'index', CAST(max(filed) + INTERVAL 1 DAY AS TIMESTAMP) FROM form4_index GROUP BY quarter;
"""),
    (19, """
-- Shortlist fix 6b: each listed symbol's security, from the filing's own cover page
-- (src/ingestion/securities.py). Known from the filing date.
CREATE TABLE IF NOT EXISTS security_reads (
    cik      INTEGER   NOT NULL,
    accn     VARCHAR   NOT NULL,
    filed    DATE      NOT NULL,
    status   VARCHAR   NOT NULL,     -- 'ok' | 'incomplete' | 'not_found' | 'error'
    error    VARCHAR,
    read_at  TIMESTAMP NOT NULL,
    parser   INTEGER   NOT NULL,     -- securities.PARSER: an older read is read again
    PRIMARY KEY (cik, accn)
);
CREATE TABLE IF NOT EXISTS security_covers (
    cik      INTEGER NOT NULL,
    accn     VARCHAR NOT NULL,
    symbol   VARCHAR NOT NULL,       -- dei:TradingSymbol as filed
    title    VARCHAR NOT NULL,       -- dei:Security12bTitle in the same context
    kind     VARCHAR NOT NULL,       -- 'common' | 'preferred' | 'other' | 'unknown' | 'conflict'
    PRIMARY KEY (cik, accn, symbol)
);
"""),
    (20, """
-- 13D/G and Form 144 quarters indexed before the coverage fix carry the fetch time, which proves
-- nothing about how far the bytes reached (Codex, #61 C1 follow-up). Lower each to a conservative
-- bound from its own stored lines: the day after the newest, or the quarter's start when there is
-- none, never later than the old stamp. Index rows and loaded filings are kept; the bounded ingest
-- re-reads every quarter whose bound stops short of its end (form_index.indexed_quarters).
UPDATE sched13_quarters q SET indexed_at = least(q.indexed_at, coalesce(
    (SELECT CAST(max(i.filed) + INTERVAL 1 DAY AS TIMESTAMP) FROM sched13_index i WHERE i.quarter = q.quarter),
    CAST(make_date(CAST(left(q.quarter, 4) AS INTEGER), 3 * CAST(right(q.quarter, 1) AS INTEGER) - 2, 1) AS TIMESTAMP)));
UPDATE form144_quarters q SET indexed_at = least(q.indexed_at, coalesce(
    (SELECT CAST(max(i.filed) + INTERVAL 1 DAY AS TIMESTAMP) FROM form144_index i WHERE i.quarter = q.quarter),
    CAST(make_date(CAST(left(q.quarter, 4) AS INTEGER), 3 * CAST(right(q.quarter, 1) AS INTEGER) - 2, 1) AS TIMESTAMP)));
"""),
    (21, """
-- M13 item 2: S-3 shelf registrations and Rule 424(b) prospectuses from submissions.zip, loaded
-- beside the NT notices under a ledger stage of their own. Known at the filing date. The snapshot's
-- date comes from filings_nt_snapshots (the same bytes), counted only where this stage loaded them.
CREATE TABLE IF NOT EXISTS filings_offering (
    accn         VARCHAR   NOT NULL,
    cik          INTEGER   NOT NULL,
    form         VARCHAR   NOT NULL,     -- 'S-3' | 'S-3/A' | 'S-3ASR' | '424B1' ... '424B8'
    filed        DATE      NOT NULL,
    accepted     TIMESTAMP,
    report_date  DATE,
    items        VARCHAR,                -- always NULL: the 8-K row layout, shared by the loader
    primary_doc  VARCHAR,
    PRIMARY KEY (accn, cik)
);
-- The issuers whose company file, with every page it declares, the offering stage read in each
-- snapshot: only these have counts through that snapshot's date (review C1).
CREATE TABLE IF NOT EXISTS filings_offering_read (
    sha256  VARCHAR NOT NULL,
    cik     INTEGER NOT NULL,
    PRIMARY KEY (sha256, cik)
);
"""),
    (22, """
-- M13 item 3, part A: SIC as of the filing date, from the FSN `sub` table (SEC: the Commission's
-- assignment as of the filing date). One reading per submission per publication of zip bytes, public
-- from the later of the filing date and those bytes' Last-Modified (UTC date), as going-concern
-- readings. The backtest reads, per company, its newest submission with a reading public by as_of.
CREATE TABLE IF NOT EXISTS filing_sic (
    adsh          VARCHAR   NOT NULL,
    cik           INTEGER   NOT NULL,
    sic           INTEGER   NOT NULL,       -- only 1-9999: a blank or 0000 reading is not stored
    form          VARCHAR   NOT NULL,
    filed         DATE      NOT NULL,
    sha256        VARCHAR   NOT NULL,       -- the zip bytes read
    published_at  TIMESTAMP NOT NULL,       -- SEC's Last-Modified for those bytes (UTC); load time if none
    fsn_file      VARCHAR   NOT NULL,
    known_at      DATE      NOT NULL,
    PRIMARY KEY (adsh, sha256, published_at)
);
CREATE INDEX IF NOT EXISTS filing_sic_cik ON filing_sic (cik, filed);
-- Which zip bytes have their SIC readings loaded, and by which version. Separate from fsn_files, so
-- adding SIC never re-reads or re-dates going-concern readings.
CREATE TABLE IF NOT EXISTS fsn_sic_files (
    name          VARCHAR   NOT NULL,
    sha256        VARCHAR   NOT NULL,
    published_at  TIMESTAMP NOT NULL,       -- the publication of those bytes the readings carry
    parser        INTEGER   NOT NULL,
    rows          INTEGER   NOT NULL,       -- SIC readings in those bytes
    loaded_at     TIMESTAMP NOT NULL,
    PRIMARY KEY (name, sha256, published_at)
);
"""),
    (23, """
-- M13 item 3, part B: issuer lineage, synced from LINEAGE_SEED (src/db/lineage.py) on connect.
-- One row per predecessor/successor pair, with the succession and cover evidence; one row per
-- class pair with the successor's symbol. Applied by the backtest only, from active_from.
CREATE TABLE IF NOT EXISTS issuer_lineage (
    predecessor_cik     INTEGER NOT NULL,
    successor_cik       INTEGER NOT NULL,
    effective           DATE,
    succession_accn     VARCHAR,           -- 8-K12B / 8-K12G3 under Rule 12g-3(a)
    succession_form     VARCHAR,
    succession_filed    DATE,
    succession_locator  VARCHAR,
    succession_quote    VARCHAR,
    cover_accn          VARCHAR,           -- the successor's cover evidence for the priced class
    cover_filed         DATE,
    cover_locator       VARCHAR,
    cover_quote         VARCHAR,
    share_ratio         DOUBLE,
    PRIMARY KEY (predecessor_cik, successor_cik)
);
CREATE TABLE IF NOT EXISTS issuer_lineage_classes (
    predecessor_cik     INTEGER NOT NULL,
    successor_cik       INTEGER NOT NULL,
    predecessor_class   VARCHAR,
    successor_class     VARCHAR,
    symbol              VARCHAR NOT NULL,
    PRIMARY KEY (predecessor_cik, successor_cik, symbol)
);
"""),
    (24, """
-- M11 Phase 2 (P2-1): the fetch ledger of the quarantine families, one row per filing and family
-- (m11_cover now; m11_balance_sheet in P2-2), and 2b's cover facts per class. A filing is complete
-- for a family when its row is ok or not_found at the family's current parser; error is retried.
CREATE TABLE IF NOT EXISTS quarantine_checks (
    cik         INTEGER NOT NULL,
    accn        VARCHAR NOT NULL,
    family      VARCHAR NOT NULL,
    filed       DATE    NOT NULL,          -- the filing's date: a read is visible from it on
    parser      INTEGER NOT NULL,
    status      VARCHAR NOT NULL,          -- ok | not_found | error
    error       VARCHAR,
    checked_at  TIMESTAMP NOT NULL,
    PRIMARY KEY (cik, accn, family)
);
-- One row per dei fact in a context of the filer: fact 'shares' (EntityCommonStockSharesOutstanding
-- with a StatementClassOfStockAxis member, its only dimension) or 'symbol' (TradingSymbol; member
-- NULL when its context has no class member). Duplicate contexts stay as rows, so a disagreement
-- is visible to the screen.
CREATE TABLE IF NOT EXISTS cover_shares (
    cik         INTEGER NOT NULL,
    accn        VARCHAR NOT NULL,
    filed       DATE    NOT NULL,
    fact        VARCHAR NOT NULL,
    member      VARCHAR,
    shares      DOUBLE,
    symbol      VARCHAR,
    dei_date    DATE,
    decimals    VARCHAR
);
"""),
    (25, """
-- M11 Phase 2 (P2-2): 2c debt confirmed zero. One row per proved filing (quarantine_checks family
-- m11_balance_sheet, status ok): the balance-sheet column it proves (bs_date), the method and the
-- rows used, as JSON (element, value, decimals, role). The screen reads it only for the latest 10-K
-- or 10-Q filed by as_of and its own bs_date (src/ingestion/debt_zero.py).
CREATE TABLE IF NOT EXISTS debt_zero (
    cik         INTEGER NOT NULL,
    accn        VARCHAR NOT NULL,
    filed       DATE    NOT NULL,
    bs_date     DATE    NOT NULL,
    method      VARCHAR NOT NULL,
    rows_json   VARCHAR NOT NULL,
    PRIMARY KEY (cik, accn)
);
"""),

    (26, """
-- M11 Phase 2d (P2-3): company-specific capex totals, one row per reviewed (issuer, accession,
-- expanded name, period). The columns of xbrl_facts plus the element's namespace URI; rows come
-- only from EXTENSION_FACT_SEED (sync_extension_facts). 25 is P2-2's debt_zero.
CREATE TABLE IF NOT EXISTS extension_facts (
    cik           INTEGER NOT NULL,
    taxonomy      VARCHAR NOT NULL,          -- the filer's prefix, e.g. 'lpg'
    namespace     VARCHAR NOT NULL,          -- the element's namespace URI in that filing
    tag           VARCHAR NOT NULL,
    unit          VARCHAR NOT NULL,
    period_start  DATE    NOT NULL,
    period_end    DATE    NOT NULL,
    period_days   INTEGER NOT NULL,
    period_kind   VARCHAR NOT NULL,
    fy            INTEGER,
    fp            VARCHAR,
    form          VARCHAR NOT NULL,
    accn          VARCHAR NOT NULL,
    filed         DATE    NOT NULL,
    frame         VARCHAR,
    value         DOUBLE  NOT NULL
);
"""),

    (27, """
-- M12 item 11: the daily facts refresh (plan reports/m12-11-facts-refresh-plan-2026-12-03.md).
-- loaded_filings: who loaded an accession and its ordering history. source 'api' (daily path) or
-- 'bulk' (a trusted weekly bulk since); NULL for every row loaded before this and by undated
-- bulks. ordered_at: the last trusted instant (UTC) of the accession's facts; NULL = no history.
ALTER TABLE loaded_filings ADD COLUMN source VARCHAR;
ALTER TABLE loaded_filings ADD COLUMN source_sha256 VARCHAR;
ALTER TABLE loaded_filings ADD COLUMN ordered_at TIMESTAMP;
-- One row per business day whose EDGAR daily form index was read: open (read on its own day),
-- closed (read on a later run), error (missing or unreadable: read again), absent (no index after
-- a week: a holiday or SEC gap; the weekly bulk covers it).
CREATE TABLE IF NOT EXISTS facts_index_days (
    day         DATE PRIMARY KEY,
    status      VARCHAR   NOT NULL,
    fetched_at  TIMESTAMP NOT NULL,
    n_filings   INTEGER,
    error       VARCHAR
);
-- Accessions found in a daily index and not yet loaded; removed once loaded (by either path).
CREATE TABLE IF NOT EXISTS facts_pending (
    cik            INTEGER NOT NULL,
    accn           VARCHAR NOT NULL,
    form           VARCHAR NOT NULL,
    filed          DATE    NOT NULL,
    discovered_on  DATE    NOT NULL,
    attempts       INTEGER NOT NULL DEFAULT 0,
    last_error     VARCHAR,
    PRIMARY KEY (cik, accn)
);
-- A bulk that was not trusted for a row with ordering history and would have changed it.
CREATE TABLE IF NOT EXISTS facts_refused (
    cik           INTEGER   NOT NULL,
    accn          VARCHAR   NOT NULL,
    ordered_at    TIMESTAMP,
    prior_sha256  VARCHAR,                    -- the accepted payload the refusal protected (Codex C7)
    bulk_sha256   VARCHAR,
    bulk_instant  TIMESTAMP,
    seen_at       TIMESTAMP NOT NULL
);
"""),
    (28, """
-- M13 step 5 (plan reports/m13-nt8k-plan-2026-12-04.md): EDGAR's quarterly form.idx as evidence for
-- the NT and 8-K loads. One row per (quarter, accession, CIK) listed with form NT 10-K, NT 10-Q,
-- 8-K or 8-K/A; a filing is listed under each company it names. Filled by `ingest nt8k-index`
-- from bodies proved whole (src/ingestion/nt8k_index.py); read only by M13's step 5.
CREATE TABLE IF NOT EXISTS nt8k_index (
    quarter    VARCHAR NOT NULL,
    accn       VARCHAR NOT NULL,
    cik        INTEGER NOT NULL,
    form_type  VARCHAR NOT NULL,
    filed      DATE    NOT NULL,
    PRIMARY KEY (quarter, accn, cik)
);
-- Each quarter read, even with no NT or 8-K line (a true zero). indexed_at: the coverage bound,
-- the day after the newest line of any form, never later than the fetch (not the fetch time).
CREATE TABLE IF NOT EXISTS nt8k_quarters (
    quarter        VARCHAR   PRIMARY KEY,
    lines          INTEGER   NOT NULL,       -- NT and 8-K lines kept
    gz_sha256      VARCHAR   NOT NULL,
    gz_bytes       BIGINT    NOT NULL,
    last_modified  TIMESTAMP,                -- SEC's Last-Modified (UTC); NULL if not sent
    indexed_at     TIMESTAMP NOT NULL
);
"""),
    (29, """
-- Where a quarter's nt8k evidence came from: 'full-index' (its quarterly form.gz) or 'daily-index'
-- (rebuilt from the daily form files when SEC serves the quarterly one header only; 2012q2-q4 since
-- 2026-12-05; src/ingestion/daily_index.py). For 'daily-index', gz_sha256 and gz_bytes describe the
-- daily files read and last_modified is the newest of theirs.
ALTER TABLE nt8k_quarters ADD COLUMN source VARCHAR DEFAULT 'full-index';
"""),
    (30, """
-- M13 item 9 (plan reports/m13-survivorship-plan-2026-12-08.md): Forms 25 and 25-NSE (delisting) and
-- 15-12B, 15-12G and 15-15D (deregistration) from EDGAR's quarterly form.idx, for the backtest's exit
-- dates. Same shape and proofs as nt8k_index/nt8k_quarters (src/ingestion/nt8k_index.py, Spec EXITS);
-- filled by `ingest exit-index`, read only by the survivorship correction (src/survivorship.py).
CREATE TABLE IF NOT EXISTS exit_index (
    quarter    VARCHAR NOT NULL,
    accn       VARCHAR NOT NULL,
    cik        INTEGER NOT NULL,
    form_type  VARCHAR NOT NULL,
    filed      DATE    NOT NULL,
    PRIMARY KEY (quarter, accn, cik)
);
CREATE TABLE IF NOT EXISTS exit_quarters (
    quarter        VARCHAR   PRIMARY KEY,
    lines          INTEGER   NOT NULL,       -- Form 25 and 15 lines kept
    gz_sha256      VARCHAR   NOT NULL,
    gz_bytes       BIGINT    NOT NULL,
    last_modified  TIMESTAMP,
    indexed_at     TIMESTAMP NOT NULL,
    source         VARCHAR   DEFAULT 'full-index'
);
"""),
    (31, """
-- M13 item 9, survivorship re-check C8: Form 8-A12B (and /A), the exchange registration filed when a
-- class lists, from EDGAR's quarterly form.idx: dated evidence that a listing had begun. Same shape and
-- proofs as exit_index (src/ingestion/nt8k_index.py, Spec LISTINGS); filled by `ingest listing-index`,
-- read only by the survivorship correction (src/survivorship.py).
CREATE TABLE IF NOT EXISTS listing_index (
    quarter    VARCHAR NOT NULL,
    accn       VARCHAR NOT NULL,
    cik        INTEGER NOT NULL,
    form_type  VARCHAR NOT NULL,
    filed      DATE    NOT NULL,
    PRIMARY KEY (quarter, accn, cik)
);
CREATE TABLE IF NOT EXISTS listing_quarters (
    quarter        VARCHAR   PRIMARY KEY,
    lines          INTEGER   NOT NULL,       -- Form 8-A12B lines kept
    gz_sha256      VARCHAR   NOT NULL,
    gz_bytes       BIGINT    NOT NULL,
    last_modified  TIMESTAMP,
    indexed_at     TIMESTAMP NOT NULL,
    source         VARCHAR   DEFAULT 'full-index'
);
"""),

]

# Macros and views are code, not data: recreated on every connect so edits take effect.
MACROS = """
CREATE OR REPLACE MACRO split_factor(p_cik, p_date) AS (
    SELECT coalesce(product(ratio), 1.0) FROM splits WHERE cik = p_cik AND ex_date > p_date
);

-- Form 4 rows known on p_as_of, after amendments: a 4/A filed by then replaces
-- earlier filings (original or earlier amendments) by the same owner for the same
-- issuer and period of report. An amendment filed later cannot reach back: that
-- would be look-ahead. Originals never replace each other: two separate Form 4s
-- for one period are both real.
-- p_since (exclusive) bounds the filings read. Exact for any caller that only counts
-- trades after p_since: a trade is never reported before it happens, and an amendment is
-- always filed after the filing it replaces.
CREATE OR REPLACE MACRO form4_effective(p_as_of, p_since := DATE '0001-01-01') AS TABLE
WITH known AS (
    SELECT * FROM form4_transactions WHERE filed <= p_as_of AND filed > p_since
),
f AS (
    SELECT DISTINCT accn, issuer_cik, owner_cik, period_of_report, filed, form_type FROM known
),
superseded AS (
    SELECT DISTINCT f.accn FROM f
    JOIN f a ON a.form_type = '4/A' AND a.accn <> f.accn
            AND a.issuer_cik = f.issuer_cik AND a.owner_cik = f.owner_cik
            AND a.period_of_report = f.period_of_report
            AND (a.filed > f.filed OR (a.filed = f.filed AND a.accn > f.accn))
)
SELECT k.* FROM known k ANTI JOIN superseded s ON s.accn = k.accn;
"""

CONCEPT_SEED: list[tuple[str, str, str, str, int]] = [
    ("revenue", "us-gaap", "RevenueFromContractWithCustomerExcludingAssessedTax", "USD", 1),
    ("revenue", "us-gaap", "RevenueFromContractWithCustomerIncludingAssessedTax", "USD", 2),
    ("revenue", "us-gaap", "Revenues", "USD", 3),
    ("revenue", "us-gaap", "SalesRevenueNet", "USD", 4),
    ("revenue", "us-gaap", "SalesRevenueGoodsNet", "USD", 5),
    ("operating_income", "us-gaap", "OperatingIncomeLoss", "USD", 1),
    # EBIT for EV/EBIT. Some filers (XOM, many conglomerates) never tag an operating-income
    # subtotal; pre-tax income stands in. It is after net interest, so EBIT is understated
    # for indebted filers and EV/EBIT errs high (conservative). Screens flag the proxy.
    ("ebit", "us-gaap", "OperatingIncomeLoss", "USD", 1),
    ("ebit", "us-gaap", "IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest", "USD", 2),
    ("ebit", "us-gaap", "IncomeLossFromContinuingOperationsBeforeIncomeTaxesMinorityInterestAndIncomeLossFromEquityMethodInvestments", "USD", 3),
    ("diluted_shares", "us-gaap", "WeightedAverageNumberOfDilutedSharesOutstanding", "shares", 1),
    ("shares_outstanding", "dei", "EntityCommonStockSharesOutstanding", "shares", 1),
    ("shares_outstanding", "us-gaap", "CommonStockSharesOutstanding", "shares", 2),
    ("cash", "us-gaap", "CashAndCashEquivalentsAtCarryingValue", "USD", 1),
    ("cash", "us-gaap", "CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents", "USD", 2),
    ("st_investments", "us-gaap", "ShortTermInvestments", "USD", 1),
    ("st_investments", "us-gaap", "MarketableSecuritiesCurrent", "USD", 2),
    ("debt_total", "us-gaap", "DebtLongtermAndShorttermCombinedAmount", "USD", 1),
    ("debt_total", "us-gaap", "LongTermDebt", "USD", 2),
    # A debt plus finance-lease total (UPBD); last, so a filer's own total tag wins (shortlist fix 4).
    ("debt_total", "us-gaap", "DebtAndCapitalLeaseObligations", "USD", 3),
    # Balance-sheet debt lines. Many 10-Qs (KO, HD, PM, VZ) tag only the *AndCapitalLease*
    # pair; DebtCurrent already includes short-term borrowings, the others do not.
    ("debt_noncurrent", "us-gaap", "LongTermDebtNoncurrent", "USD", 1),
    ("debt_noncurrent", "us-gaap", "LongTermDebtAndCapitalLeaseObligations", "USD", 2),
    ("debt_noncurrent", "us-gaap", "LongTermNotesPayable", "USD", 3),        # small filers (SMID)
    ("debt_current", "us-gaap", "LongTermDebtCurrent", "USD", 1),
    ("debt_current", "us-gaap", "LongTermDebtAndCapitalLeaseObligationsCurrent", "USD", 2),
    ("debt_current", "us-gaap", "DebtCurrent", "USD", 3),
    ("debt_current", "us-gaap", "NotesPayableCurrent", "USD", 4),
    ("short_term_debt", "us-gaap", "ShortTermBorrowings", "USD", 1),
    ("short_term_debt", "us-gaap", "CommercialPaper", "USD", 2),
    ("cfo", "us-gaap", "NetCashProvidedByUsedInOperatingActivities", "USD", 1),
    ("cfo", "us-gaap", "NetCashProvidedByUsedInOperatingActivitiesContinuingOperations", "USD", 2),
    # A ladder takes one capex line per filing; filers that split capex across lines
    # are undercounted (FCF errs high). Oil and gas and "other" lines cover VZ, COP.
    ("capex", "us-gaap", "PaymentsToAcquirePropertyPlantAndEquipment", "USD", 1),
    ("capex", "us-gaap", "PaymentsToAcquireProductiveAssets", "USD", 2),
    ("capex", "us-gaap", "PaymentsToAcquireOtherPropertyPlantAndEquipment", "USD", 3),
    ("capex", "us-gaap", "PaymentsToAcquireOtherProductiveAssets", "USD", 4),
    ("capex", "us-gaap", "PaymentsForCapitalImprovements", "USD", 5),
    ("capex", "us-gaap", "PaymentsToExploreAndDevelopOilAndGasProperties", "USD", 6),
    ("capex", "us-gaap", "PaymentsToAcquireOilAndGasPropertyAndEquipment", "USD", 7),
    # M11 2d (P2-3): a company-specific capex total. Its facts are only the reviewed rows of
    # EXTENSION_FACT_SEED; companyfacts never carries a filer's own taxonomy.
    ("capex", "lpg", "PaymentsForVesselsUnderConstruction", "USD", 8),
    # Capitalized software: a cash-flow line disjoint from PP&E purchases, deducted from FCF
    # (shortlist review S1: NTWK). Never added to a PaymentsToAcquireProductiveAssets total.
    ("capsw", "us-gaap", "PaymentsToDevelopSoftware", "USD", 1),
    ("capsw", "us-gaap", "PaymentsForSoftware", "USD", 2),
    # Total investing purchases for most filers, but NTWK tags software with it. Never capex;
    # a value that differs from the capex line makes the FCF scope unknown (capex_scope_unclear).
    ("capex_generic", "us-gaap", "PaymentsToAcquireAssetsInvestingActivities", "USD", 1),
    ("goodwill", "us-gaap", "Goodwill", "USD", 1),
    ("equity", "us-gaap", "StockholdersEquity", "USD", 1),
    ("equity", "us-gaap", "StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest", "USD", 2),
    # Noncontrolling interest, added to EV: EBIT consolidates 100% of subsidiaries, so the
    # outside owners' share of them is part of what a buyer of the whole would take on.
    ("nci", "us-gaap", "MinorityInterest", "USD", 1),
    ("nci", "us-gaap", "NonredeemableNoncontrollingInterest", "USD", 2),
    # Redeemable NCI sits in temporary equity, outside both equity and liabilities.
    ("nci_redeemable", "us-gaap", "RedeemableNoncontrollingInterestEquityCarryingAmount", "USD", 1),
    ("nci_redeemable", "us-gaap", "RedeemableNoncontrollingInterestEquityFairValue", "USD", 2),
    # Class lines, summed when no total is tagged for that date (KNTK, MCK).
    ("nci_redeemable_common", "us-gaap", "RedeemableNoncontrollingInterestEquityCommonCarryingAmount", "USD", 1),
    ("nci_redeemable_preferred", "us-gaap", "RedeemableNoncontrollingInterestEquityPreferredCarryingAmount", "USD", 1),
    ("nci_redeemable_other", "us-gaap", "RedeemableNoncontrollingInterestEquityOtherCarryingAmount", "USD", 1),
    ("current_assets", "us-gaap", "AssetsCurrent", "USD", 1),
    ("current_liabilities", "us-gaap", "LiabilitiesCurrent", "USD", 1),
    ("total_liabilities", "us-gaap", "Liabilities", "USD", 1),
    # Capital-allocation forensics: already in companyfacts, so no per-filing fetch or LLM needed.
    ("goodwill_impairment", "us-gaap", "GoodwillImpairmentLoss", "USD", 1),
    ("asset_impairment", "us-gaap", "AssetImpairmentCharges", "USD", 1),
    # Forensics reads each impairment line as its own concept and takes the largest (forensics.py).
    ("impairment_lla_held", "us-gaap", "ImpairmentOfLongLivedAssetsHeldForUse", "USD", 1),
    ("impairment_lla_disposal", "us-gaap", "ImpairmentOfLongLivedAssetsToBeDisposedOf", "USD", 1),
    ("impairment_intangibles", "us-gaap", "ImpairmentOfIntangibleAssetsExcludingGoodwill", "USD", 1),
    ("impairment_intangibles_finite", "us-gaap", "ImpairmentOfIntangibleAssetsFinitelived", "USD", 1),
    ("impairment_intangibles_indefinite", "us-gaap", "ImpairmentOfIntangibleAssetsIndefinitelivedExcludingGoodwill",
     "USD", 1),
    ("impairment_goodwill_intangibles", "us-gaap", "GoodwillAndIntangibleAssetImpairment", "USD", 1),
    ("impairment_tangible", "us-gaap", "TangibleAssetImpairmentCharges", "USD", 1),
    ("impairment_other_assets", "us-gaap", "OtherAssetImpairmentCharges", "USD", 1),
    ("impairment_leases", "us-gaap", "OperatingLeaseImpairmentLoss", "USD", 1),
    ("impairment_real_estate", "us-gaap", "ImpairmentOfRealEstate", "USD", 1),
    ("impairment_software", "us-gaap", "CapitalizedComputerSoftwareImpairments1", "USD", 1),
    ("impairment_oil_gas", "us-gaap", "ImpairmentOfOilAndGasProperties", "USD", 1),
    ("acquisitions_paid", "us-gaap", "PaymentsToAcquireBusinessesNetOfCashAcquired", "USD", 1),
    # Cash paid for businesses when net of cash is not tagged (live 10-Ks filed 2025-06 to 2026-12:
    # 130 filers tag only the gross line, 27 only the one with affiliates). Never
    # BusinessCombinationConsiderationTransferred1: it includes shares issued.
    ("acquisitions_paid", "us-gaap", "PaymentsToAcquireBusinessesGross", "USD", 2),
    ("acquisitions_paid", "us-gaap", "PaymentsToAcquireBusinessesAndInterestInAffiliates", "USD", 3),
    ("buybacks_paid", "us-gaap", "PaymentsForRepurchaseOfCommonStock", "USD", 1),
    ("sbc", "us-gaap", "ShareBasedCompensation", "USD", 1),
    # Shown in the company note only (src/research.py); no filter, EV or rank reads them.
    ("interest_expense", "us-gaap", "InterestExpense", "USD", 1),
    # One concept per interest line: some filers use one in the 10-K and another in the 10-Qs (LPG), and a
    # ladder would mix them in the 12-month bridge.
    ("interest_nonoperating", "us-gaap", "InterestExpenseNonoperating", "USD", 1),
    ("interest_debt", "us-gaap", "InterestExpenseDebt", "USD", 1),
    ("interest_and_debt", "us-gaap", "InterestAndDebtExpense", "USD", 1),
    ("interest_paid", "us-gaap", "InterestPaidNet", "USD", 1),
    ("lease_total", "us-gaap", "OperatingLeaseLiability", "USD", 1),
    ("lease_current", "us-gaap", "OperatingLeaseLiabilityCurrent", "USD", 1),
    ("lease_noncurrent", "us-gaap", "OperatingLeaseLiabilityNoncurrent", "USD", 1),
    ("pension_liability", "us-gaap", "PensionAndOtherPostretirementDefinedBenefitPlansLiabilitiesNoncurrent", "USD", 1),
    ("pension_liability", "us-gaap", "DefinedBenefitPensionPlanLiabilitiesNoncurrent", "USD", 2),
    # Maturity buckets are relative to the balance-sheet date: year N = fiscal year end + N.
    ("debt_due_y1", "us-gaap", "LongTermDebtMaturitiesRepaymentsOfPrincipalInNextTwelveMonths", "USD", 1),
    ("debt_due_y2", "us-gaap", "LongTermDebtMaturitiesRepaymentsOfPrincipalInYearTwo", "USD", 1),
    ("debt_due_y3", "us-gaap", "LongTermDebtMaturitiesRepaymentsOfPrincipalInYearThree", "USD", 1),
    ("debt_due_y4", "us-gaap", "LongTermDebtMaturitiesRepaymentsOfPrincipalInYearFour", "USD", 1),
    ("debt_due_y5", "us-gaap", "LongTermDebtMaturitiesRepaymentsOfPrincipalInYearFive", "USD", 1),
    ("debt_due_after_y5", "us-gaap", "LongTermDebtMaturitiesRepaymentsOfPrincipalAfterYearFive", "USD", 1),
]


def migrate(con: duckdb.DuckDBPyConnection,
            migrations: list[tuple[int, Migration]] | None = None) -> list[int]:
    """Apply pending migrations in version order. Returns the versions applied."""
    migrations = MIGRATIONS if migrations is None else migrations
    con.execute("""CREATE TABLE IF NOT EXISTS schema_migrations (
        version INTEGER PRIMARY KEY, applied_at TIMESTAMP NOT NULL DEFAULT current_timestamp)""")
    applied = {r[0] for r in con.execute("SELECT version FROM schema_migrations").fetchall()}
    known = {v for v, _ in migrations}
    if applied - known:
        raise RuntimeError(f"database schema is at version {max(applied)} but this code only knows "
                           f"up to {max(known)}; update the code before opening this database")
    done = []
    for version, sql in sorted(migrations):
        if version in applied:
            continue
        con.begin()
        try:
            sql(con) if callable(sql) else con.execute(sql)
            con.execute("INSERT INTO schema_migrations (version) VALUES (?)", [version])
            con.commit()
        except BaseException:
            con.rollback()
            raise
        done.append(version)
    return done


# M11 2d (P2-3): each row a reviewed filing/period pair (LINE 2026-12-03; evidence in
# tests/fixtures/m11/extension and tests/test_m11_extension_capex.py). In every one the filing's
# consolidated cash-flow statement shows the line as the only capex outflow of a complete investing
# section, and its calculation makes it a -1 child of the investing total. LPG's label: "Payments for
# vessels under construction and other capital expenditures for vessels". The prior YTD is kept from
# both filings, so each policy's pick has its value. A new filing is added only after the same review.
# (cik, taxonomy, namespace, tag, unit, period_start, period_end, fy, fp, form, accn, filed, value)
_D = date.fromisoformat
EXTENSION_FACT_SEED: list[tuple] = [
    (1596993, "lpg", "http://dorianlpg.com/20260331", "PaymentsForVesselsUnderConstruction", "USD",
     _D("2025-04-01"), _D("2026-03-31"), 2026, "FY", "10-K", "0001596993-26-000025", _D("2026-05-27"), 93_843_962.0),
    (1596993, "lpg", "http://dorianlpg.com/20250930", "PaymentsForVesselsUnderConstruction", "USD",
     _D("2025-04-01"), _D("2025-09-30"), 2026, "Q2", "10-Q", "0001596993-25-000049", _D("2025-11-06"), 16_312_969.0),
    (1596993, "lpg", "http://dorianlpg.com/20260930", "PaymentsForVesselsUnderConstruction", "USD",
     _D("2025-04-01"), _D("2025-09-30"), 2027, "Q2", "10-Q", "0001596993-26-000052", _D("2026-11-05"), 16_312_969.0),
    (1596993, "lpg", "http://dorianlpg.com/20260930", "PaymentsForVesselsUnderConstruction", "USD",
     _D("2026-04-01"), _D("2026-09-30"), 2027, "Q2", "10-Q", "0001596993-26-000052", _D("2026-11-05"), 57_256_911.0),
]


def sync_extension_facts(con: duckdb.DuckDBPyConnection) -> None:
    """Make extension_facts equal EXTENSION_FACT_SEED, with period_days and period_kind derived as
    companyfacts derives them (inclusive durations)."""
    from src.ingestion.companyfacts import period_kind
    rows = [(cik, tax, ns, tag, unit, start, end, (end - start).days + 1, period_kind((end - start).days + 1),
             fy, fp, form, accn, filed, None, value)
            for cik, tax, ns, tag, unit, start, end, fy, fp, form, accn, filed, value in EXTENSION_FACT_SEED]
    if {tuple(r) for r in con.execute("SELECT * FROM extension_facts").fetchall()} == set(rows):
        return
    con.begin()
    try:
        con.execute("DELETE FROM extension_facts")
        con.executemany("INSERT INTO extension_facts VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", rows)
        con.commit()
    except BaseException:
        con.rollback()
        raise


def sync_concept_map(con: duckdb.DuckDBPyConnection) -> None:
    """Make concept_map equal CONCEPT_SEED. The seed in code is the source of truth,
    so changed priorities and removed tags reach existing databases too."""
    current = {tuple(r) for r in con.execute("SELECT * FROM concept_map").fetchall()}
    if current == set(CONCEPT_SEED):
        return
    con.begin()
    try:
        con.execute("DELETE FROM concept_map")
        con.executemany("INSERT INTO concept_map VALUES (?, ?, ?, ?, ?)", CONCEPT_SEED)
        con.commit()
    except BaseException:
        con.rollback()
        raise


def sync_market_holidays(con: duckdb.DuckDBPyConnection) -> None:
    """Make market_holidays and edgar_holidays equal the rule-based calendars (src/db/calendar.py)."""
    from src.db.calendar import edgar_closed, holidays
    for table, days in (("market_holidays", holidays()), ("edgar_holidays", edgar_closed())):
        _sync_days(con, table, set(days))


def _sync_days(con: duckdb.DuckDBPyConnection, table: str, want: set) -> None:
    if {r[0] for r in con.execute(f"SELECT day FROM {table}").fetchall()} == want:
        return
    con.begin()
    try:
        con.execute(f"DELETE FROM {table}")
        # One set-based statement: a row-by-row executemany here cost ~0.08 s on every fresh
        # connect, which the test suite does hundreds of times (Codex, #61 CI timing).
        con.execute(f"INSERT INTO {table} SELECT unnest(?::DATE[])", [sorted(want)])
        con.commit()
    except BaseException:
        con.rollback()
        raise


def connect(path: str = str(config.DB_PATH)) -> duckdb.DuckDBPyConnection:
    con = duckdb.connect(path, config={
        "memory_limit": config.DB_MEMORY_LIMIT,
        "max_temp_directory_size": config.DB_TEMP_MAX,
        "threads": config.DB_THREADS,
    })
    migrate(con)
    con.execute(MACROS)
    sync_concept_map(con)
    sync_extension_facts(con)
    sync_market_holidays(con)
    from src.db.lineage import sync_lineage
    sync_lineage(con)
    return con
