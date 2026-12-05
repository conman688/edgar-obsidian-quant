"""8-K items, late-filing notices and S-3/424B offerings.

Part of src.db.queries (split from one module with no change in behaviour); every query
takes $as_of and sees only filings with filed <= as_of.
"""
from __future__ import annotations



# M12-A2: 8-K items read as red flags, with how far back each counts. 5.02 covers departures,
# elections and appointments alike (Codex, Form 8-K check 2026-11-25), so its label is neutral
# and its window short. Order here is the order of `signals`.
EVENT_ITEMS: dict[str, tuple[str, str, int]] = {
    "4.02": ("8k_non_reliance", "non-reliance on prior financial statements", 365),
    "4.01": ("8k_auditor_change", "change in certifying accountant", 365),
    "2.06": ("8k_impairment", "material impairment", 365),
    "3.01": ("8k_listing_notice", "delisting or listing-rule notice, or transfer", 365),
    "5.02": ("8k_officer_change", "director or officer change", 90),
}
RESULTS_ITEM = "2.02"


def events_8k_sql() -> str:
    """One row per (8-K, red-flag item) known by as_of (filed <= as_of: the SEC filing date,
    never the acceptance time) inside that item's window. Binds $as_of. Items are SEC's
    comma-separated string, matched as whole tokens; the legacy integers used before
    2004-08-23 never match. Informational (M12-A2): never feeds status or rank."""
    cases = "\n".join(f"WHEN '{k}' THEN {w}" for k, (_, _, w) in EVENT_ITEMS.items())
    return f"""
    WITH t AS (
        SELECT e.accn, e.cik, e.form, e.filed, trim(unnest(string_split(e.items, ','))) AS item
        FROM filings_8k e
        WHERE e.filed <= $as_of AND e.filed > $as_of - INTERVAL {max(w for *_, w in EVENT_ITEMS.values())} DAY
    )
    SELECT accn, cik, form, filed, item FROM t
    WHERE filed > $as_of - (CASE item {cases} END) * INTERVAL 1 DAY
    """


def last_results_8k_sql() -> str:
    """Per company, the newest 8-K carrying Item 2.02 (results) filed by as_of. Binds $as_of."""
    return f"""
    SELECT cik, max(filed) AS last_results_8k FROM filings_8k
    WHERE filed <= $as_of AND list_contains(list_transform(string_split(items, ','), lambda x: trim(x)), '{RESULTS_ITEM}')
    GROUP BY cik
    """


# M12-B9: NT 10-K / NT 10-Q late-filing notices.
LATE_FILING_DAYS = 90                   # signal window
NT_HISTORY_DAYS = 730                   # the count shown beside it
NT_NOTICE_FORMS = ("NT 10-K", "NT 10-Q")   # amendments of a notice are not new notices


def late_filings_sql() -> str:
    """Per company, NT 10-K / NT 10-Q notices known by as_of (filed <= as_of, the SEC filing date).
    nt_count_2y counts those in the NT_HISTORY_DAYS to the day the loaded snapshots are complete
    through (late_filings_coverage_sql), never past it: an old snapshot cannot vouch for later
    days (review C1). The newest loaded notice and its form are shown whatever its date (on a
    tie, the later form name, so the pick is fixed). Binds $as_of. Informational (M12-B9). The
    notice's report date is not used: SEC's metadata can name the wrong period (ROADMAP item 9)."""
    forms = ", ".join(f"'{f}'" for f in NT_NOTICE_FORMS)
    return f"""
    WITH k AS ({late_filings_coverage_sql()})
    SELECT cik,
           count(*) FILTER (WHERE filed <= k.nt_known_through
                              AND filed > k.nt_known_through - INTERVAL {NT_HISTORY_DAYS} DAY) AS nt_count_2y,
           max(filed) AS nt_last_filed, arg_max(form, CAST(filed AS VARCHAR) || form) AS nt_last_form
    FROM filings_nt CROSS JOIN k
    WHERE form IN ({forms}) AND filed <= $as_of
      AND filed > least(k.nt_known_through, CAST($as_of AS DATE)) - INTERVAL {NT_HISTORY_DAYS} DAY
    GROUP BY cik
    """


def late_filings_coverage_sql() -> str:
    """One row: whether a dated NT snapshot is loaded (one with provenance; review C2), and the
    last day the notices are complete through at as_of: the newest loaded snapshot's complete_through, or as_of if earlier. A weekday screen
    after the Saturday snapshot is complete only through the day before that snapshot's newest
    filing (review C1)."""
    # least() skips NULLs in DuckDB: with no dated snapshot it would return as_of.
    return """SELECT max(complete_through) IS NOT NULL AS has_nt,
                     CASE WHEN max(complete_through) IS NOT NULL
                          THEN least(CAST($as_of AS DATE), max(complete_through)) END AS nt_known_through
              FROM filings_nt_snapshots"""


OFFERING_DAYS = 90                      # M13 item 2: signal and count window


def offering_coverage_sql() -> str:
    """Per company, the last day its offering filings are complete through at as_of: the newest
    dated snapshot (filings_nt_snapshots, the NT stage's dating of the same bytes) whose offering
    stage loaded and read that company's file, or as_of if earlier. A company no such snapshot
    read has no row, so its counts stay unknown (review C1)."""
    from src.ingestion.events_8k import OFFERING_STAGE, SCHEMA_VERSION, key
    k = key("x" * 64)[:-16]                 # 'submissions@'
    return f"""SELECT r.cik, least(CAST($as_of AS DATE), max(s.complete_through)) AS offering_known_through
              FROM filings_offering_read r JOIN filings_nt_snapshots s USING (sha256)
              WHERE EXISTS (SELECT 1 FROM ledger l WHERE l.accn = '{k}' || left(s.sha256, 16)
                            AND l.stage = '{OFFERING_STAGE}' AND l.schema_version = {SCHEMA_VERSION}
                            AND l.model = '' AND l.status = 'done')
              GROUP BY r.cik"""


def offering_sql() -> str:
    """Per company, S-3 and 424B filings known by as_of (filed <= as_of, the SEC filing date)
    (M13 item 2). Counts run over the OFFERING_DAYS to the day the snapshots that read the company
    are complete through, never past it; the newest loaded filing and its form are shown whatever its date. Binds $as_of.
    Informational: forms only, so neither the security offered nor who sells is known."""
    from src.ingestion.events_8k import PROSPECTUS_FORMS, SHELF_FORMS
    shelf = ", ".join(f"'{f}'" for f in SHELF_FORMS)
    pro = ", ".join(f"'{f}'" for f in PROSPECTUS_FORMS)
    return f"""
    WITH k AS ({offering_coverage_sql()})
    SELECT o.cik,
           count(*) FILTER (WHERE form IN ({shelf}) AND filed <= k.offering_known_through
                              AND filed > k.offering_known_through - INTERVAL {OFFERING_DAYS} DAY) AS shelf_n,
           count(*) FILTER (WHERE form IN ({pro}) AND filed <= k.offering_known_through
                              AND filed > k.offering_known_through - INTERVAL {OFFERING_DAYS} DAY) AS prospectus_n,
           max(filed) FILTER (WHERE form IN ({shelf})) AS shelf_last_filed,
           max(filed) FILTER (WHERE form IN ({pro})) AS prospectus_last_filed,
           max(filed) AS offering_last_filed, arg_max(form, CAST(filed AS VARCHAR) || form) AS offering_last_form
    FROM filings_offering o LEFT JOIN k ON k.cik = o.cik
    WHERE filed <= $as_of
    GROUP BY o.cik
    """
