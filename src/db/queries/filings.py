"""Text and filing readings: going concern and SIC as of a date.

Part of src.db.queries (split from one module with no change in behaviour); every query
takes $as_of and sees only filings with filed <= as_of.
"""
from __future__ import annotations



# M12 item 10: going-concern doubt in 10-Ks, from SEC's Financial Statement and Notes zips.
GOING_CONCERN_DAYS = 450                # a 10-K older than this is no reading (a missed year)


def going_concern_coverage_sql() -> str:
    """One row: fsn_through, the last filing day SEC's loaded zips cover at $as_of (zips whose rows
    were public by then), capped at as_of. NULL, so every reading is unknown, unless loaded zips
    cover each month of the GOING_CONCERN_DAYS to it: a missing zip must not read as "no 10-K"."""
    return f"""
    WITH f AS (SELECT filed_from, filed_through FROM fsn_files WHERE known_date <= $as_of),
         h AS (SELECT least(max(filed_through), CAST($as_of AS DATE)) AS horizon FROM f),
         m AS (SELECT CAST(unnest(generate_series(
                          date_trunc('month', CAST($as_of AS DATE) - INTERVAL {GOING_CONCERN_DAYS} DAY),
                          date_trunc('month', h.horizon), INTERVAL 1 MONTH)) AS DATE) AS month
               FROM h WHERE h.horizon IS NOT NULL)
    SELECT CASE WHEN h.horizon >= CAST($as_of AS DATE) - INTERVAL {GOING_CONCERN_DAYS} DAY
                 AND NOT EXISTS (SELECT 1 FROM m WHERE NOT EXISTS (
                         SELECT 1 FROM f WHERE f.filed_from <= m.month AND f.filed_through >= m.month))
                THEN h.horizon END AS fsn_through
    FROM h
    """


def going_concern_sql() -> str:
    """Per company, the latest original 10-K / 10-KT filed in the GOING_CONCERN_DAYS to $as_of
    that has a reading public by as_of, and that reading: the newest one public by then (one per
    zip bytes, current PARSER; review C1). Only where coverage is complete
    (going_concern_coverage_sql). Informational on the screen (M12 item 10); M13 step 5 reads it.

    gc_newer_10k_filed: an original 10-K or 10-KT of the company filed after the one read and by
    as_of, from the notes zips' own submission list or from companyfacts (xbrl_facts). Its text
    is not read yet (the zips trail EDGAR by about a month), so the older reading no longer
    stands: gc_label and gc_sentence are NULL (ROADMAP M13 item 10, fix 10: 56 companies at
    2026-10-31 showed an older 10-K's label, 23 of them `gc`)."""
    from src.ingestion.going_concern import PARSER
    return f"""
    WITH r AS (
        SELECT adsh, label, sentence FROM going_concern_readings
        WHERE parser = {PARSER} AND known_at <= $as_of
        QUALIFY row_number() OVER (PARTITION BY adsh ORDER BY known_at DESC, published_at DESC, sha256 DESC) = 1
    ),
    latest AS (
        SELECT g.cik, r.label, g.filed, g.adsh, r.sentence
        FROM going_concern g JOIN r USING (adsh) CROSS JOIN ({going_concern_coverage_sql()}) k
        WHERE k.fsn_through IS NOT NULL AND g.filed <= k.fsn_through
          AND g.filed > CAST($as_of AS DATE) - INTERVAL {GOING_CONCERN_DAYS} DAY
        QUALIFY row_number() OVER (PARTITION BY g.cik ORDER BY g.filed DESC, g.adsh DESC) = 1
    ),
    tenk AS (
        SELECT cik, max(filed) AS filed FROM (
            SELECT cik, filed FROM going_concern WHERE form IN ('10-K', '10-KT') AND filed <= $as_of
            UNION ALL
            SELECT cik, filed FROM xbrl_facts WHERE form IN ('10-K', '10-KT') AND filed <= $as_of
        ) WHERE cik IN (SELECT cik FROM latest) GROUP BY cik
    )
    SELECT l.cik, CASE WHEN t.filed > l.filed THEN NULL ELSE l.label END AS gc_label,
           l.filed AS gc_10k_filed, l.adsh AS gc_10k_accn,
           CASE WHEN t.filed > l.filed THEN NULL ELSE l.sentence END AS gc_sentence,
           CASE WHEN t.filed > l.filed THEN t.filed END AS gc_newer_10k_filed
    FROM latest l LEFT JOIN tenk t USING (cik)
    """


def sic_readings_sql(mode: str = "as_of") -> str:
    """filing_sic with known_from, the day each reading counts from (M13 item 3).

    as_of: its known_at (the later of the filing date and the zip bytes' Last-Modified).
    as_filed (item 3c): SUB.sic is the EDGAR header value of the filing, public once EDGAR has
    disseminated it. A filing can be disseminated after the close of its filing date, so nothing
    counts before the day after the filing (review C1). A submission whose readings all agree counts
    from that day, its zip's date notwithstanding. A submission whose readings differ in SIC, CIK or
    filing date proves no original header value (review C2): each reading counts only from its own
    zip's date, and still never before the day after the filing."""
    if mode == "as_of":
        return "SELECT *, known_at AS known_from FROM filing_sic"
    if mode != "as_filed":
        raise ValueError(f"no SIC dating mode {mode!r}")
    return """SELECT *, CASE WHEN count(DISTINCT (cik, filed, sic)) OVER (PARTITION BY adsh) = 1 THEN filed + 1
                         ELSE greatest(known_at, filed + 1) END AS known_from
              FROM filing_sic"""


def sic_resolved_sql(mode: str = "as_of") -> str:
    """Each submission as of $as_of, resolved to one row per company it names: (adsh, cik, filed, sic),
    from its newest reading counted by as_of (sic_readings_sql's known_from for the mode). Binds $as_of.

    as_filed: when the newest counted readings of a submission share a publication time and
    differ in SIC, CIK or filing date, the hash order proves nothing: that submission gives NULL
    (unknown) to every company it names, dated by its latest disputed filing date (review C2,
    round 2). as_of keeps its order."""
    if mode == "as_filed":
        # Ambiguity is decided per accession on (cik, filed, sic) together, before ranking a
        # company's filings (review round 2): an ambiguous accession gives NULL to every company it
        # names, at its latest disputed filing date.
        return f"""
    WITH k AS (SELECT * FROM ({sic_readings_sql(mode)}) WHERE known_from <= $as_of
               QUALIFY rank() OVER (PARTITION BY adsh ORDER BY published_at DESC) = 1),
    a AS (SELECT adsh, count(DISTINCT (cik, filed, sic)) = 1 AS clean, max(filed) AS last_filed FROM k GROUP BY adsh)
    SELECT DISTINCT k.adsh, k.cik, a.last_filed AS filed, CASE WHEN a.clean THEN k.sic END AS sic
    FROM k JOIN a USING (adsh)
    """
    return f"""
    SELECT adsh, cik, filed, sic FROM ({sic_readings_sql(mode)}) WHERE known_from <= $as_of
    QUALIFY row_number() OVER (PARTITION BY adsh ORDER BY published_at DESC, sha256 DESC) = 1
    """


def sic_as_of_sql(mode: str = "as_of") -> str:
    """Per company, the SIC as of $as_of (M13 item 3): its newest resolved submission (filed, then
    adsh; sic_resolved_sql). No reading: no row (unknown), never today's companies.sic. Binds $as_of.
    as_filed: a company is unknown while an ambiguous submission is its newest."""
    return f"""
    SELECT cik, sic, adsh AS sic_adsh, filed AS sic_filed FROM ({sic_resolved_sql(mode)})
    QUALIFY row_number() OVER (PARTITION BY cik ORDER BY filed DESC, adsh DESC) = 1
    """
