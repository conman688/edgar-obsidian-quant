"""M13 item 3, part B: issuer lineage (plan #72, resolved; Codex's Alphabet ruling 2026-12-01).

An edge joins a predecessor's facts to its successor, and drops the predecessor from the universe,
only from active_from = greatest(effective, succession filed, cover filed) (C1), only with a 1:1
ratio, the succession and cover evidence, and a class pair whose symbol is the successor's priced
ticker (C4). One edge per CIK pair: two classes never multiply a fact. Facts keep their accession
and filing date. Only a fact both CIKs report in the same accession, tag, unit and period is kept
once (the successor's copy); between filings the usual policy chooses (C2). Backtest only
(`lineage=True`); the default SQL is unchanged.
"""
from datetime import date

import pytest

from src import backtest
from src.db.lineage import LINEAGE_SEED, active_from, lineage_scope
from src.db.schema import connect
from src.ingestion.companyfacts import load_docs
from src.screen import metrics_sql
from tests.test_failure_modes import fact
from tests.test_m4_screen import GAAP, add_company, cheap_company, doc_for

PRED, SUCC = 1111, 2222
EBIT = (GAAP, "OperatingIncomeLoss", "USD")


@pytest.fixture
def con():
    c = connect(":memory:")
    c.execute("DELETE FROM issuer_lineage_classes"); c.execute("DELETE FROM issuer_lineage")   # seeds aside
    return c


def edge(con, effective="2024-07-01", filed="2024-07-08", cover_filed=None, ratio=1.0, cover=True,
         classes=(("Old common", "New common", "SUCC"),), pred=PRED, succ=SUCC):
    con.execute("INSERT INTO issuer_lineage VALUES (?, ?, ?, 'acc-12b', '8-K12B', ?, 'Item 2.01', 'exchanged for one share', "
                "?, ?, ?, ?, ?)",
                [pred, succ, effective, filed, "acc-12b" if cover else None, cover_filed or filed,
                 "cover page" if cover else None, "Common Stock SUCC" if cover else None, ratio])
    for p, s, sym in classes:
        con.execute("INSERT INTO issuer_lineage_classes VALUES (?, ?, ?, ?, ?)", [pred, succ, p, s, sym])


def setup(con, pred_tags=None, succ_tags=None):
    """The successor is priced (today's ticker map); the predecessor is priced too, so its drop shows."""
    add_company(con, SUCC, "SUCC", succ_tags or {})
    add_company(con, PRED, "PRED", pred_tags if pred_tags is not None else cheap_company())


def rows(con, d, policy="as_first_reported", lineage=True):
    with lineage_scope(con, lineage):     # these edges carry no continuity quote: no copied closes
        rel = con.sql(metrics_sql(90, policy, lineage=lineage), params={"as_of": d})
        return {r["ticker"]: r for r in (dict(zip(rel.columns, t)) for t in rel.fetchall())}


# --- activation (C1) --------------------------------------------------------------------

def test_an_edge_filed_after_its_effective_date_applies_from_its_filing(con):
    setup(con)
    edge(con, effective="2024-07-01", filed="2024-07-08")
    before, after = rows(con, date(2024, 7, 7)), rows(con, date(2024, 7, 8))
    assert before["SUCC"]["ebit_ttm"] is None and "PRED" in before
    assert after["SUCC"]["ebit_ttm"] == 3_000_000 and "PRED" not in after


def test_an_edge_filed_before_its_effective_date_applies_from_the_effective_date(con):
    setup(con)
    edge(con, effective="2024-07-08", filed="2024-07-01")
    assert rows(con, date(2024, 7, 7))["SUCC"]["ebit_ttm"] is None
    assert rows(con, date(2024, 7, 8))["SUCC"]["ebit_ttm"] == 3_000_000


def test_active_from_is_the_latest_of_effective_succession_and_cover():
    assert active_from(date(2024, 7, 1), date(2024, 7, 8), date(2024, 7, 3)) == date(2024, 7, 8)
    assert active_from(date(2024, 7, 9), date(2024, 7, 8), date(2024, 7, 3)) == date(2024, 7, 9)
    assert active_from(date(2024, 7, 1), date(2024, 7, 1), date(2024, 11, 2)) == date(2024, 11, 2)


def test_a_predecessor_annual_supports_the_successors_ttm_once_active(con):
    """The successor files only a 10-Q; the YTD bridge needs the predecessor's FY."""
    succ = {EBIT: [fact("2024-01-01", "2024-06-30", 1_500_000, "2024-08-01", "s-q2", "10-Q", fp="Q2"),
                   fact("2023-01-01", "2023-06-30", 1_000_000, "2024-08-01", "s-q2", "10-Q", fp="Q2")]}
    setup(con, pred_tags={EBIT: [fact("2023-01-01", "2023-12-31", 3_000_000, "2024-02-15", "p-k")]}, succ_tags=succ)
    edge(con)
    assert rows(con, date(2024, 9, 3), lineage=False)["SUCC"]["ebit_ttm"] is None
    assert rows(con, date(2024, 9, 3))["SUCC"]["ebit_ttm"] == 3_000_000 + 1_500_000 - 1_000_000


def test_a_fact_filed_after_as_of_is_not_used_through_the_lineage(con):
    pred = {EBIT: [fact("2023-01-01", "2023-12-31", 5_000_000, "2024-09-04", "late")]}
    setup(con, pred_tags=pred)
    edge(con)
    assert rows(con, date(2024, 9, 3))["SUCC"]["ebit_ttm"] is None


# --- facts across the two CIKs (C2) ------------------------------------------------------

def facts_of(con, cik, d, tag="OperatingIncomeLoss"):
    from src.db.lineage import lineage_facts_sql
    return sorted(con.sql(f"SELECT accn, period_start, period_end, value FROM {lineage_facts_sql()} f "
                          f"WHERE cik = {cik} AND tag = '{tag}'", params={"as_of": d}).fetchall())


def test_a_shared_fact_counts_once_and_a_shared_accession_keeps_other_periods(con):
    joint = fact("2024-01-01", "2024-06-30", 7, "2024-08-01", "joint", "10-Q", fp="Q2")
    pred_only = fact("2023-01-01", "2023-06-30", 6, "2024-08-01", "joint", "10-Q", fp="Q2")
    setup(con, pred_tags={EBIT: [joint, pred_only]}, succ_tags={EBIT: [joint]})
    edge(con)
    assert [r[0] for r in facts_of(con, SUCC, date(2024, 9, 3))] == ["joint", "joint"]


def test_first_reported_and_last_known_hold_across_the_two_ciks(con):
    """A predecessor's first print of 10 and a later successor restatement of 99 for the same year."""
    pred = {EBIT: [fact("2023-01-01", "2023-12-31", 10, "2024-02-15", "p-k")]}
    succ = {EBIT: [fact("2023-01-01", "2023-12-31", 99, "2024-08-20", "s-k")]}
    setup(con, pred_tags=pred, succ_tags=succ)
    edge(con)
    assert rows(con, date(2024, 9, 3), "as_first_reported")["SUCC"]["ebit_ttm"] == 10
    assert rows(con, date(2024, 9, 3), "as_last_known")["SUCC"]["ebit_ttm"] == 99


# --- evidence and classes (C4, Alphabet) -------------------------------------------------

@pytest.mark.parametrize("kw", [dict(ratio=2.0), dict(cover=False), dict(classes=()),
                                dict(classes=(("Old common", "New common", "OTHER"),)),
                                dict(classes=((None, "New common", "SUCC"),))])
def test_an_edge_without_full_evidence_or_the_priced_class_is_not_applied(con, kw):
    setup(con)
    edge(con, **kw)
    r = rows(con, date(2024, 9, 3))
    assert r["SUCC"]["ebit_ttm"] is None and "PRED" in r


def test_two_classes_select_one_edge_and_never_multiply_facts(con):
    """Alphabet: Class A (GOOGL) and Class C (GOOG) both convert; the successor is priced as one."""
    setup(con)
    edge(con, classes=(("Class A", "Class A", "SUCC"), ("Class C", "Class C", "SUCCC")))
    assert len(facts_of(con, SUCC, date(2024, 9, 3))) == 3               # FY + two YTD rows, once each
    assert rows(con, date(2024, 9, 3))["SUCC"]["ebit_ttm"] == 3_000_000


def test_the_seeds_carry_their_evidence():
    by = {(e.predecessor_cik, e.successor_cik): e for e in LINEAGE_SEED}
    xom, goog = by[(34088, 2115436)], by[(1288776, 1652044)]
    assert (xom.succession_accn, xom.cover_accn, xom.share_ratio) == ("0001193125-26-291990",) * 2 + (1.0,)
    assert active_from(xom.effective, xom.succession_filed, xom.cover_filed) == date(2026, 7, 1)
    assert "Item 2.01" in xom.succession_locator and "12(b)" in xom.cover_locator
    assert active_from(goog.effective, goog.succession_filed, goog.cover_filed) == date(2015, 10, 2)
    assert "Item 1.01" in goog.cover_locator and "Explanatory Note" in goog.succession_locator
    assert sorted(c[2] for c in goog.classes) == ["GOOG", "GOOGL"]


def test_connect_syncs_the_seeds():
    c = connect(":memory:")
    assert c.sql("SELECT count(*) FROM issuer_lineage").fetchall()[0][0] == len(LINEAGE_SEED)
    assert c.sql("SELECT count(*) FROM issuer_lineage_classes").fetchall()[0][0] == 3


# --- default unchanged and backtest cache (C3) -------------------------------------------

def test_the_default_sql_is_unchanged_and_ignores_edges(con):
    setup(con)
    edge(con)
    assert metrics_sql(90, "as_first_reported") == metrics_sql(90, "as_first_reported", lineage=False)
    r = rows(con, date(2024, 9, 3), lineage=False)
    assert r["SUCC"]["ebit_ttm"] is None and "PRED" in r


def test_an_edge_moves_the_fingerprint_from_its_active_date_only(con):
    setup(con)
    days = (date(2024, 7, 7), date(2024, 7, 8), date(2024, 9, 3))
    base = backtest._input_hashes(con, "as_first_reported", lineage=True)
    before = {d: base(d) for d in days}
    edge(con)
    added = backtest._input_hashes(con, "as_first_reported", lineage=True)
    assert added(days[0]) == before[days[0]]
    assert added(days[1]) != before[days[1]] and added(days[2]) != before[days[2]]
    con.execute("DELETE FROM issuer_lineage_classes"); con.execute("DELETE FROM issuer_lineage")
    removed = backtest._input_hashes(con, "as_first_reported", lineage=True)
    assert [removed(d) for d in days] == [before[d] for d in days]


# --- review C1-C3 (Codex, d01561d) ----------------------------------------------------

@pytest.mark.parametrize("policy", ["as_first_reported", "as_last_known"])
def test_a_future_successor_copy_does_not_hide_a_known_predecessor_fact(con, policy):
    """C1: one accession, one key; the predecessor's copy filed 08-01, the successor's 09-04."""
    pred = {EBIT: [fact("2023-01-01", "2023-12-31", 10, "2024-08-01", "joint")]}
    succ = {EBIT: [fact("2023-01-01", "2023-12-31", 99, "2024-09-04", "joint")]}
    setup(con, pred_tags=pred, succ_tags=succ)
    edge(con)
    assert rows(con, date(2024, 9, 3), policy)["SUCC"]["ebit_ttm"] == 10
    assert rows(con, date(2024, 9, 4), policy)["SUCC"]["ebit_ttm"] == 99


def test_the_class_is_matched_to_the_quote_priced_on_the_date(con):
    """C2: today's ticker is SUCC, but every quote through the date is SUCC-WARRANT."""
    setup(con)
    edge(con)
    con.execute(f"UPDATE prices SET ticker = 'SUCC-WARRANT' WHERE cik = {SUCC}")
    r = rows(con, date(2024, 9, 3))
    assert r["SUCC"]["ebit_ttm"] is None and "PRED" in r


def test_an_edge_waits_for_a_quote_of_the_covered_class(con):
    setup(con)
    edge(con)
    con.execute(f"DELETE FROM prices WHERE cik = {SUCC}")
    assert "PRED" in rows(con, date(2024, 9, 3))


def test_sic_coverage_uses_the_lineage_cohort(con):
    """C3: both priced, only SUCC classified; the lineage panel holds SUCC alone."""
    setup(con)
    edge(con)
    con.execute("INSERT INTO filing_sic VALUES ('s-10k', ?, 3571, '10-K', DATE '2024-03-01', 'sha', "
                "TIMESTAMP '2024-04-01 12:00:00', 'f.zip', DATE '2024-04-01')", [SUCC])
    d = date(2024, 9, 3)
    [c] = backtest.sic_coverage(con, [d], lineage=True)
    assert (c["priced"], c["known_nonfinancial"], c["unknown"], c["known_excluded"]) == (1, 1, 0, 0)
    assert backtest.sic_coverage(con, [d])[0]["unknown"] == 1          # without lineage: PRED counts


def _anti_join_inputs(node):
    """Rows entering each shared-fact anti join (each child's output), from DuckDB's JSON profile:
    the anti joins whose conditions match on successor_cik."""
    ei = node["extra_info"]
    out = ([[ch["intermediate_rows"] for ch in node["children"]]]
           if "ANTI" in ei.get("Join Type", "") and "successor_cik" in str(ei.get("Conditions", "")) else [])
    return out + [x for ch in node.get("children", []) for x in _anti_join_inputs(ch)]


@pytest.mark.parametrize("query", ["facts", "metrics"])
def test_the_shared_fact_check_reads_only_the_edge_ciks(con, tmp_path, query):
    """The NOT EXISTS that keeps a shared fact once must not read every fact: on live it built a
    hash table over all 77M rows three times (3.6 GB peak, 15.6 GB spilled; profile 2026-12-05).
    Here 37 unrelated companies carry the bulk; no anti join may take more than the edge's facts."""
    from src.db.lineage import lineage_facts_sql
    joint = fact("2024-01-01", "2024-06-30", 7, "2024-08-01", "joint", "10-Q", fp="Q2")
    setup(con, pred_tags={EBIT: [joint]}, succ_tags={EBIT: [joint]})
    for k in range(3, 40):
        add_company(con, k * 1000, f"T{k}", cheap_company())
    edge(con)
    [[edge_facts]] = con.execute(f"SELECT count(*) FROM xbrl_facts WHERE cik IN ({PRED}, {SUCC})").fetchall()
    [[all_facts]] = con.execute("SELECT count(*) FROM xbrl_facts").fetchall()
    assert all_facts > 20 * edge_facts
    sql = (f"SELECT count(*) FROM {lineage_facts_sql()} f" if query == "facts"
           else f"SELECT count(*) FROM ({metrics_sql(90, 'as_first_reported', lineage=True)})")
    out = tmp_path / "profile.json"
    with lineage_scope(con, query != "facts"):
        con.execute("PRAGMA enable_profiling = 'json'"); con.execute(f"PRAGMA profiling_output = '{out}'")
        con.execute(sql, {"as_of": date(2024, 9, 3)}).fetchall()
        con.execute("PRAGMA disable_profiling")
    import json
    inputs = [x for op in json.loads(out.read_text())["operator"] for x in _anti_join_inputs(op)]
    assert inputs, "no anti join in the plan: the test no longer looks at the shared-fact check"
    assert max(max(i) for i in inputs) <= edge_facts, inputs
