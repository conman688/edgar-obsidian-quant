"""M13 item 1 runner (reports/m13-preregistration-2026-11-30.md and the pre-run note of 2026-12-01).

The statistics must reproduce Codex's independent oracle exactly
(tests/fixtures/m13/bootstrap_expected.json, from edgar-obsidian-quant-checks/
m13-offline-review-2026-12-01/bootstrap_oracle.py, sha256 5456392a...)."""
import json
from datetime import date
from pathlib import Path

import pytest

from src import m13
from src.backtest import VARIANTS
from src.screen import metrics_sql, rank_sql
from tests.test_failure_modes import CIK
from tests.test_m4_screen import AS_OF, add_buy, add_company, cheap_company, con  # noqa: F401
from tests.test_m12_insider_sells import add_txn

ORACLE = json.loads((Path(__file__).parent / "fixtures" / "m13" / "bootstrap_expected.json").read_text())
SIGNALS = ("drop_weak", "drop_strong", "drop_mixed")


@pytest.fixture(scope="module")
def result():
    return m13.analyse(ORACLE["months"], SIGNALS)


def test_settings_and_block_starts_match_the_oracle(result):
    assert result["settings"] == ORACLE["settings"]


def test_baseline_matches_the_oracle_exactly(result):
    assert result["baseline"] == ORACLE["baseline"]


@pytest.mark.parametrize("signal", SIGNALS)
def test_each_ablation_matches_the_oracle_exactly(result, signal):
    assert result["ablations"][signal] == ORACLE["ablations"][signal]


def test_a_signal_whose_removal_lowers_e_never_helps(result):
    """The synthetic adverse case: dropping drop_strong's picks lowers E with every resample agreeing,
    so it cannot pass however clear the difference is."""
    r = result["ablations"]["drop_strong"]
    assert r["D"] < 0 and r["D_star_nonpositive"] == r["paired_valid"] and not r["helps"]
    assert result["ablations"]["drop_weak"]["helps"]


def test_worked_example_of_the_preregistration():
    """Step 4's table: E = 0.02 over 2 measured months, H = 2/5, one empty and one unmeasured."""
    pick = lambda r: {"return_net": r, "signals": {}}
    months = [{"mature": True, "benchmark": 0.05, "picks": [pick(0.20), pick(0.00)]},
              {"mature": True, "benchmark": 0.04, "picks": []},
              {"mature": True, "benchmark": 0.03, "picks": [pick(None)]},
              {"mature": True, "benchmark": 0.02, "picks": [pick(0.03), pick(0.00), pick(0.00)]}]
    stats, states = m13.observations(months)
    e, h = m13.estimate(stats, range(4))
    assert states == dict(measured=2, empty=1, unmeasured=1, immature=0)
    assert e == pytest.approx(0.02) and h == pytest.approx(2 / 5)


# ---- eligibility and placebo ----------------------------------------------------------------

def months_with(labels):
    """One mature pick-month per label (True, False or None)."""
    return [{"mature": True, "benchmark": 0.0, "picks": [{"return_net": 0.0, "signals": {"s": v}}]} for v in labels]


def test_eligibility_needs_source_coverage_first():
    assert m13.eligibility(months_with([True] * 10), "s", source_ok=False, reason="no index evidence") == \
        (False, "no index evidence")


def test_eligibility_needs_three_quarters_known_and_five_positive_months():
    assert not m13.eligibility(months_with([True] * 5 + [None] * 3), "s", True)[0]          # 62% known
    assert not m13.eligibility(months_with([True] * 4 + [False] * 4), "s", True)[0]         # 4 positive
    assert m13.eligibility(months_with([True] * 5 + [False] * 2 + [None]), "s", True)[0]    # 88%, 5


def test_the_placebo_is_fixed_and_near_its_share():
    flags = [m13.placebo(c, date(2020, 1, 31), 0.2) for c in range(5000)]
    assert flags == [m13.placebo(c, date(2020, 1, 31), 0.2) for c in range(5000)]
    assert 0.17 < sum(flags) / len(flags) < 0.23


# ---- the panel ------------------------------------------------------------------------------

def test_months_from_a_ranked_panel(con):
    con.execute("""CREATE TEMP TABLE rk AS SELECT * FROM (VALUES
        (DATE '2020-01-31', 1, 'shortlist', 0.20, FALSE), (DATE '2020-01-31', 2, 'fail', 0.00, FALSE),
        (DATE '2020-02-29', 1, 'fail', 0.10, FALSE),
        (DATE '2020-03-31', 1, 'shortlist', NULL, TRUE), (DATE '2020-03-31', 2, 'fail', 0.04, FALSE),
        (DATE '2020-04-30', 1, 'shortlist', NULL, FALSE)) v(as_of, cik, status, ret_12m, price_break_12m)""")
    months = m13.months_from_ranked(con, "rk", {(date(2020, 1, 31), 1): {"x": True}}, cost_bps=50)
    assert [(m["as_of"], m["mature"], m["benchmark"]) for m in months] == [
        ("2020-01-31", True, pytest.approx(0.10)), ("2020-02-29", True, pytest.approx(0.10)),
        ("2020-03-31", True, pytest.approx(0.04)), ("2020-04-30", False, None)]
    assert months[0]["picks"] == [{"cik": 1, "return_net": pytest.approx(0.19), "signals": {"x": True}}]
    assert months[1]["picks"] == [] and months[2]["picks"][0]["return_net"] is None
    assert m13.observations(months)[1] == dict(measured=1, empty=1, unmeasured=1, immature=1)


def ranked(con):
    con.execute(f"CREATE OR REPLACE TEMP TABLE snap AS {metrics_sql(90, 'as_first_reported')}", {"as_of": AS_OF})
    con.execute(f"CREATE OR REPLACE TEMP TABLE rk AS {rank_sql(VARIANTS['default'], 'snap')}")
    return "rk"


def cover_form4_since(con, year):
    con.execute("DELETE FROM form4_quarters")
    for y in range(year, 2025):
        for q in (1, 2, 3, 4):
            con.execute("INSERT INTO form4_quarters VALUES (?, 'dataset', TIMESTAMP '2099-01-01')", [f"{y}q{q}"])


def test_cluster_sell_is_unknown_without_the_routine_history(con):
    """Pre-run note: routine sales look back to Jan 1 three years before the window (2021-01-01
    for 2024-09-03). Form 4 covered for 2024 alone leaves cluster_sell unknown."""
    add_company(con, CIK, "ACME", cheap_company())
    add_buy(con, CIK, "b1")
    cover_form4_since(con, 2024)
    assert m13.labels(con, ranked(con), AS_OF)[CIK]["cluster_sell"] is None


def test_cluster_sell_with_the_routine_history_covered(con):
    add_company(con, CIK, "ACME", cheap_company())
    add_buy(con, CIK, "b1")
    cover_form4_since(con, 2021)
    assert m13.labels(con, ranked(con), AS_OF)[CIK]["cluster_sell"] is False
    add_txn(con, "s1", 501, "2024-08-20")
    add_txn(con, "s2", 502, "2024-08-21")
    assert m13.labels(con, ranked(con), AS_OF)[CIK]["cluster_sell"] is True


def test_index_evidence_signals_are_never_a_known_negative(con):
    """late_filing and 8k_red_flag need the per-pick index check: without it, absent is unknown."""
    add_company(con, CIK, "ACME", cheap_company())
    add_buy(con, CIK, "b1")
    lab = m13.labels(con, ranked(con), AS_OF)[CIK]
    assert lab["late_filing"] is None and lab["8k_red_flag"] is None


def test_top_n_breaks_ties_by_lower_cik(con):
    con.execute("""CREATE TEMP TABLE val AS SELECT * FROM (VALUES
        (DATE '2026-12-31', 300, 'shortlist', 5.0), (DATE '2026-12-31', 100, 'shortlist', 4.0),
        (DATE '2026-12-31', 200, 'shortlist', 5.0), (DATE '2026-12-31', 400, 'shortlist', 6.5),
        (DATE '2026-12-31', 500, 'fail', 1.0), (DATE '2026-12-31', 600, 'shortlist', -2.0))
        v(as_of, cik, status, ev_ebit)""")
    assert m13.top_n(con, "val", date(2026, 12, 31)) == [100, 200, 300, 400]


def test_forward_record_matches_the_dry_run():
    """Step 6's dry run: default 100 and 300; going_concern positive on 100, cluster_sell unknown on 300."""
    labels = {100: {"going_concern": True}, 300: {"cluster_sell": None}}
    r = m13.forward_record([100, 300], labels, ["going_concern", "cluster_sell"], [100, 200, 300, 400],
                           as_of=date(2026, 12, 31), commit="abc", db_sha256="def")
    assert (r["default"], r["candidate"], r["top5"]) == ([100, 300], [300], [100, 200, 300, 400])
    assert m13.forward_record([100], labels, [], [], as_of=date(2026, 12, 31), commit="a", db_sha256="b")["candidate"] is None


# ---- the run, on a read-only file ---------------------------------------------------------------

def fixture_file(tmp_path):
    from src.db.schema import connect
    path = tmp_path / "copy.duckdb"
    c = connect(str(path))
    add_company(c, CIK, "ACME", cheap_company())
    add_buy(c, CIK, "b1")
    c.close()
    return path


def sha(path):
    import hashlib
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_a_run_reads_the_copy_without_writing_it(tmp_path):
    path = fixture_file(tmp_path)
    before = sha(path)
    con = m13.open_read_only(str(path))
    r = m13.run(con, date(2024, 8, 31), date(2024, 8, 31), tmp_path / "cache", draws=50)
    con.close()
    assert sha(path) == before
    assert r["family"] == [] and set(r["eligibility"]) == set(m13.SIGNALS)
    assert r["coverage"]["late_filing"]["all"] is False and "index evidence" in r["coverage"]["late_filing"]["reason"]
    md = m13.render(r, {"run_date": "2026-12-01", "commit": "c", "db": "copy.duckdb", "db_sha256": before})
    assert "## Step 4: default" in md and "| 8k_red_flag | no |" in md


def test_a_copy_whose_macros_differ_from_the_code_is_refused(tmp_path):
    import duckdb
    path = fixture_file(tmp_path)
    c = duckdb.connect(str(path))
    c.execute("CREATE OR REPLACE MACRO split_factor(p_cik, p_date) AS 1.0")
    c.close()
    with pytest.raises(RuntimeError, match="macros differ"):
        m13.open_read_only(str(path))


def test_the_cli_refuses_the_live_file(monkeypatch, tmp_path):
    from src import cli, config
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "live.duckdb")
    (tmp_path / "live.duckdb").write_bytes(b"")
    with pytest.raises(SystemExit, match="read-only copy"):
        cli.main(["m13", "--db", str(tmp_path / "live.duckdb")])


def test_a_copy_missing_a_migration_of_this_code_is_refused(tmp_path):
    """Codex 2026-12-01: an older schema (before 18/19) cannot represent the deployed fixes."""
    import duckdb
    path = fixture_file(tmp_path)
    c = duckdb.connect(str(path))
    c.execute("DELETE FROM schema_migrations WHERE version = (SELECT max(version) FROM schema_migrations)")
    c.close()
    with pytest.raises(RuntimeError, match="migrations"):
        m13.open_read_only(str(path))


def test_provenance_records_schema_form4_and_security_reads(tmp_path):
    path = fixture_file(tmp_path)
    con = m13.open_read_only(str(path))
    p = m13.provenance(con)
    con.close()
    from src.db.schema import MIGRATIONS
    assert p["migrations"] == sorted(v for v, _ in MIGRATIONS)
    assert {"form4_quarters", "form4_filings_by_status", "security_reads", "max_price_date"} <= set(p)
