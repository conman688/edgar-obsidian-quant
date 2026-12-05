"""Backtest snapshot fingerprints (src/backtest.py): every table the snapshot SQL reads is an input.

A snapshot is reused while sha256([metrics_sql, input hashes at its date]) matches. A table that
metrics_sql reads but no input covers can change without moving any fingerprint, so a stale
snapshot is reused silently. The guard below lists every table the SQL reads, in every policy and
mode, with the bodies of the macros it calls, and requires each to be covered.
"""
import re
from datetime import date
from typing import get_args

from src import backtest as bt
from src.db.pit import Policy
from src.db.schema import connect
from src.screen import metrics_sql

# Every policy, the leakage check's leaky_period_end included (Codex #90 C1), taken from the type so
# a new policy is covered without editing this list.
MODES = [(p, s, lin) for p in get_args(Policy) for s in ("today", "as_of", "as_filed") for lin in (False, True)]


def _tables(con):
    return ({t for (t,) in con.execute("SELECT table_name FROM duckdb_tables() WHERE NOT internal").fetchall()}
            | {t for (t,) in con.execute("SELECT view_name FROM duckdb_views() WHERE NOT internal").fetchall()})


def _refs(sql, known):
    return {t for t in re.findall(r"\b(?:FROM|JOIN)\s+([a-z_][a-z0-9_]*)", sql, re.I)} & known


def _uncovered(build=metrics_sql):
    """Tables the snapshot SQL (from `build`) reads in any mode, with its macros' bodies, that no
    fingerprint input covers; and the set read, so an empty result is not vacuous."""
    con = connect(":memory:")
    known = _tables(con)
    macros = dict(con.execute("SELECT function_name, macro_definition FROM duckdb_functions() "
                              "WHERE function_type IN ('macro', 'table_macro') AND NOT internal").fetchall())
    read = set()
    for policy, sic, lineage in MODES:
        sql = build(90, policy, sic, lineage)
        read |= _refs(sql, known)
        read |= {t for name, body in macros.items() if re.search(rf"\b{name}\s*\(", sql) for t in _refs(str(body), known)}
    covered = {t for src, *_ in bt._DATED_INPUTS.values() for t in _refs(src, known) | ({src} & known)}
    covered |= {src for src, _ in bt._STATIC_INPUTS.values()}
    for src, *_ in (bt._sic_input("as_of"), bt._sic_input("as_filed"), bt._LINEAGE_INPUT):
        covered |= _refs(src, known) | ({src} & known)
    return read - covered, read


def test_every_table_the_snapshot_sql_reads_is_a_fingerprint_input():
    missing, read = _uncovered()
    assert read and missing == set()


def test_the_guard_sees_a_table_read_only_by_the_leakage_check():
    """The backtest's leakage check snapshots under leaky_period_end too (Codex #90 C1): a table only
    that policy reads must still trip the guard."""
    def build(n, policy, sic, lineage):
        sql = metrics_sql(n, policy, sic, lineage)
        return sql + ("\n-- leak only\nSELECT count(*) FROM dividends" if policy == "leaky_period_end" else "")
    assert "dividends" in _uncovered(build)[0]


def test_a_held_source_action_moves_the_fingerprint_from_its_ex_date_only():
    """price_actions_held feeds the screen's held_source_action issue (actions in the past 365 days)."""
    con = connect(":memory:")
    days = (date(2024, 6, 28), date(2024, 7, 1), date(2024, 9, 3))
    base = bt._input_hashes(con, "as_first_reported")
    before = {d: base(d) for d in days}
    con.execute("INSERT INTO price_actions_held VALUES (1, 'split', DATE '2024-07-01', 2.0, 'ACME', 'yahoo', now())")
    moved = bt._input_hashes(con, "as_first_reported")
    assert moved(days[0]) == before[days[0]]
    assert moved(days[1]) != before[days[1]] and moved(days[2]) != before[days[2]]
