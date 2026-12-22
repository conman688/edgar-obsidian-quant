"""M13 item 1 runner (reports/m13-preregistration-2026-11-30.md and the pre-run note of 2026-12-01).

The statistics must reproduce Codex's independent oracle exactly
(tests/fixtures/m13/bootstrap_expected.json, from edgar-obsidian-quant-checks/
m13-offline-review-2026-12-01/bootstrap_oracle.py, sha256 5456392a...)."""
import json
from datetime import date, datetime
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
    cal = [date(2020, 1, 31), date(2020, 2, 29), date(2020, 3, 31), date(2020, 4, 30)]
    months = m13.months_from_ranked(con, "rk", {(date(2020, 1, 31), 1): {"x": True}}, cost_bps=50,
                                    calendar=cal, mature_through=date(2020, 3, 31))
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
    r = m13.run(con, date(2023, 9, 30), date(2024, 8, 31), tmp_path / "cache", draws=50,
                mature_through=date(2024, 8, 31))
    con.close()
    assert sha(path) == before
    assert r["family"] == [] and set(r["eligibility"]) == set(m13.SIGNALS)
    assert r["coverage"]["late_filing"]["all"] is False and "full-index form.idx" in r["coverage"]["late_filing"]["reason"]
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
    from src import cli
    (tmp_path / "live.duckdb").write_bytes(b"")
    with pytest.raises(SystemExit, match="live database"):
        cli.main(["m13", "--db", str(tmp_path / "live.duckdb"), "--live", str(tmp_path / "live.duckdb")])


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


# --- Codex round 1 -------------------------------------------------------------------------------

def test_c1_the_calendar_is_fixed_and_every_month_stays_in_place(con):
    """2025-09 and 2025-11 have rows, 2025-10 none; the cutoff is 2025-10-31. October stays as an
    empty month and November is immature even with returns. A mature pick with no return and no
    break is unmeasured; the measured month after it still counts."""
    con.execute("""CREATE TEMP TABLE rk2 AS SELECT * FROM (VALUES
        (DATE '2025-08-31', 1, 'shortlist', CAST(NULL AS DOUBLE), FALSE), (DATE '2025-08-31', 2, 'fail', 0.02, FALSE),
        (DATE '2025-09-30', 1, 'shortlist', 0.10, FALSE), (DATE '2025-09-30', 2, 'fail', 0.04, FALSE),
        (DATE '2025-11-30', 1, 'shortlist', 0.30, FALSE), (DATE '2025-11-30', 2, 'fail', 0.01, FALSE))
        v(as_of, cik, status, ret_12m, price_break_12m)""")
    cal = [date(2025, 8, 31), date(2025, 9, 30), date(2025, 10, 31), date(2025, 11, 30)]
    months = m13.months_from_ranked(con, "rk2", {}, 0, calendar=cal, mature_through=date(2025, 10, 31))
    assert [(m["as_of"], m["mature"], len(m["picks"])) for m in months] == [
        ("2025-08-31", True, 1), ("2025-09-30", True, 1), ("2025-10-31", True, 0), ("2025-11-30", False, 1)]
    stats, states = m13.observations(months)
    assert states == dict(measured=1, empty=1, unmeasured=1, immature=1)
    assert m13.estimate(stats, range(3)) == (pytest.approx(0.10 - 0.07), 1.0)    # benchmark: both rows


def test_c3_index_signals_stay_unproved_and_there_is_no_override(con):
    import inspect
    from src import cli
    assert "evidence" not in inspect.getsource(cli.cmd_m13) and "--evidence" not in inspect.getsource(cli.build_parser)
    assert "evidence" not in inspect.signature(m13.source_coverage).parameters
    assert "evidence" not in inspect.signature(m13.run).parameters


def test_c4_eligibility_counts_picks_not_whole_months():
    """One month of eight known picks and four months each with a known positive and an unknown:
    12 of 16 picks known (75%), 5 positive picks: eligible."""
    k = lambda v: {"return_net": 0.0, "signals": {"s": v}}
    months = ([{"mature": True, "benchmark": 0.0, "picks": [k(False)] * 7 + [k(True)]}]
              + [{"mature": True, "benchmark": 0.0, "picks": [k(True), k(None)]} for _ in range(4)])
    ok, why = m13.eligibility(months, "s", True)
    assert ok and "12 of 16 picks" in why and "5 positive picks" in why


def test_c5_the_placebo_matches_the_tested_family_only():
    picks = [{"signals": {"going_concern": i % 4 == 0, "late_filing": None}} for i in range(100)]
    assert m13.placebo_share(picks, ("going_concern",)) == pytest.approx(0.25)
    assert m13.placebo_share(picks, ()) is None


def test_c6_coverage_reports_the_first_known_month_and_its_gaps():
    dates = [date(2020, 1, 31), date(2020, 2, 29), date(2020, 3, 31)]
    c = m13.summarise_coverage(dates, [True, False, True])
    assert c == {"all": False, "first": "2020-01-31", "gaps": ["2020-02-29"]}


def test_c6_cluster_sell_coverage_starts_with_the_matched_month_three_years_back(con):
    """Form 4 from 2011Q4 (data sets): the routine history for a sale in Oct 2014 needs Oct 2011.
    2014-11-30 (window from Sep 2014) is unknown; 2014-12-31 (window from Oct 2014) is known."""
    con.execute("DELETE FROM form4_quarters")
    for y in range(2011, 2016):
        for q in (1, 2, 3, 4):
            if f"{y}q{q}" >= "2011q4":
                con.execute("INSERT INTO form4_quarters VALUES (?, 'dataset', TIMESTAMP '2099-01-01')", [f"{y}q{q}"])
    known = lambda d: con.execute(f"SELECT {m13.routine_known_sql(d)}", {"as_of": d}).fetchall()[0][0]
    assert known(date(2014, 11, 30)) is False and known(date(2014, 12, 31)) is True


def test_c7_the_cli_refuses_a_hard_link_to_the_live_file_before_reading_it(monkeypatch, tmp_path):
    import os
    from src import cli
    live = tmp_path / "live.duckdb"
    live.write_bytes(b"live")
    os.link(live, tmp_path / "alias.duckdb")
    monkeypatch.setattr(m13, "open_read_only", lambda p: pytest.fail("opened the live file"))
    with pytest.raises(SystemExit, match="live database"):
        cli.main(["m13", "--db", str(tmp_path / "alias.duckdb"), "--live", str(live)])


def test_c8_the_forward_record_is_written_once(tmp_path):
    rec = m13.forward_record([100, 300], {}, [], [100, 200], as_of=date(2026, 12, 31), commit="c", db_sha256="d")
    p = m13.write_forward(rec, tmp_path)
    assert p == tmp_path / "forward" / "2026-12-31.json" and json.loads(p.read_text())["default"] == [100, 300]
    again = dict(rec, default=[999])
    with pytest.raises(FileExistsError):
        m13.write_forward(again, tmp_path)
    assert json.loads(p.read_text())["default"] == [100, 300]


def test_c2_one_command_runs_the_baseline_first_then_steps_4_and_5_on_the_same_copy(tmp_path):
    path = fixture_file(tmp_path)
    before = sha(path)
    con = m13.open_read_only(str(path))
    out = m13.run_all(con, date(2023, 9, 30), date(2024, 8, 31), tmp_path / "cache", draws=50,
                      mature_through=date(2024, 8, 31))
    con.close()
    assert sha(path) == before
    assert list(out) == ["baseline", "m13"]
    res = out["baseline"]["results"]
    assert set(res) == set(VARIANTS) and all(set(p) == {"as_first_reported", "leaky_period_end"} for p in res.values())
    assert "survivorship_gap" in out["m13"] and "monthly" in out["m13"]
    md = m13.render(out["m13"], {"run_date": "d", "commit": "c", "db": "x", "db_sha256": before})
    assert "Survivorship gap" in md and "Monthly strategy" in md
    gap = next(x for x in md.splitlines() if x.startswith("Survivorship gap"))
    assert "upper bound" not in gap and "either way" in gap          # swarm 2026-12-20: not a bound


def test_a_calendar_shorter_than_one_block_is_refused():
    with pytest.raises(ValueError, match="at least 12"):
        m13.analyse([{"mature": True, "benchmark": 0.0, "picks": []}] * 11, ())


def test_c8_a_manual_forward_record_from_a_copy(tmp_path):
    path = fixture_file(tmp_path)
    con = m13.open_read_only(str(path))
    rec = m13.forward(con, AS_OF, [], commit="c", db_sha256=sha(path))
    con.close()
    assert rec["as_of"] == "2024-09-03" and rec["default"] == [CIK] and rec["candidate"] is None
    assert rec["top5"] == [CIK] and "migrations" in rec["provenance"]
    assert m13.write_forward(rec, tmp_path).exists()


# --- Codex re-check round 1: C7, C9, C10 -----------------------------------------------------------

def test_c7_a_live_path_that_does_not_exist_is_refused_before_any_read(monkeypatch, tmp_path):
    from src import cli
    fake_live = tmp_path / "edgar.duckdb"
    fake_live.write_bytes(b"live")
    monkeypatch.setattr(m13, "open_read_only", lambda p: pytest.fail("opened"))
    with pytest.raises(SystemExit, match="does not exist"):
        cli.main(["m13", "--db", str(fake_live), "--live", str(tmp_path / "edgr.duckdb")])


def restate_ebit_negative(path, filed="2024-08-29"):
    import duckdb
    c = duckdb.connect(str(path))
    c.execute(f"""INSERT INTO xbrl_facts SELECT * REPLACE (-5000000.0 AS value, DATE '{filed}' AS filed, 'restate-1' AS accn)
                  FROM xbrl_facts WHERE cik = ? AND tag = 'OperatingIncomeLoss'""", [CIK])
    c.close()


def test_c9_the_forward_lists_are_the_live_screens(tmp_path):
    """An EBIT restatement filed 2024-08-29 fails ACME on the live (as_last_known) screen; the first
    report would keep it. The record must hold the live screen's lists."""
    from src.screen import Filters, screen
    path = fixture_file(tmp_path)
    restate_ebit_negative(path)
    con = m13.open_read_only(str(path))
    live = lambda f: sorted(c for c, s in screen(con, AS_OF, f).select("cik, status").fetchall() if s == "shortlist")
    rec = m13.forward(con, AS_OF, [], commit="c", db_sha256="d")
    assert rec["default"] == live(Filters()) == []
    assert sorted(rec["top5"]) == live(VARIANTS["value"])
    con.close()


@pytest.mark.parametrize("as_of, today, ok", [
    (date(2026, 11, 30), date(2026, 11, 30), False),      # before the forward hold-out
    (date(2026, 12, 30), date(2026, 12, 30), False),      # not a month-end
    (date(2026, 12, 31), date(2027, 1, 4), False),        # retrospective: not recorded that day
    (date(2026, 12, 31), date(2026, 12, 31), True)])
def test_c9_only_a_prospective_month_end_recorded_that_day(as_of, today, ok):
    assert (m13.forward_date_problem(as_of, today) is None) is ok


def test_c9_the_cli_writes_a_valid_month_end_once_and_refuses_others(monkeypatch, tmp_path):
    from src import cli
    import duckdb
    path = fixture_file(tmp_path)
    c = duckdb.connect(str(path))                        # listed, with the session's close (Codex C1, #138)
    c.execute("INSERT INTO tickers (ticker, cik, exchange, fetched_on) VALUES ('ACME', ?, 'NYSE', DATE '2026-12-01')", [CIK])
    c.execute("INSERT INTO prices (cik, ticker, price_date, close_raw, source) SELECT cik, ticker, DATE '2026-12-31', "
              "close_raw, source FROM prices ORDER BY price_date DESC LIMIT 1")
    c.close()
    live = tmp_path / "live.duckdb"
    live.write_bytes(b"live")
    args = ["m13-forward", "--db", str(path), "--live", str(live), "--reports", str(tmp_path / "rep")]
    monkeypatch.setattr(m13, "today", lambda: date(2027, 1, 4))
    with pytest.raises(SystemExit, match="recorded on the day"):
        cli.main(args + ["--as-of", "2026-12-31"])
    assert not (tmp_path / "rep" / "forward").exists()
    monkeypatch.setattr(m13, "today", lambda: date(2026, 12, 31))
    cli.main(args + ["--as-of", "2026-12-31"])
    assert (tmp_path / "rep" / "forward" / "2026-12-31.json").exists()
    with pytest.raises(SystemExit, match="already exists"):    # refused before any write (#140 C1)
        cli.main(args + ["--as-of", "2026-12-31"])


def test_c10_new_13d_stays_unproved_on_this_head(con, tmp_path):
    """Only 2024q3 read: this head's 13D coverage would call that known. It stays unproved, for
    the source and for every pick, until the reviewed full-window coverage is in the runner."""
    from src.ingestion import sched13 as s13
    from tests.test_m12_13dg import form_idx
    add_company(con, CIK, "ACME", cheap_company())
    add_buy(con, CIK, "b1")
    # 2024q3 only, empty bytes, read while it ran (an ended quarter's empty body is refused,
    # tests/test_header_only_index.py)
    s13.load_index(con, "2024q3", form_idx([]), now=datetime(2024, 9, 3, 12))
    # With #66 the 13D coverage itself reads the whole stake window, so this is unknown too. The
    # runner keeps new_13d unproved until a dated note puts it back in (pre-run note, C10).
    from src.db.queries import stakes_coverage_sql
    assert con.execute(f"SELECT has_13d FROM ({stakes_coverage_sql()})", {"as_of": AS_OF}).fetchall()[0][0] is False
    cov = m13.source_coverage(con, [AS_OF])
    assert cov["new_13d"]["all"] is False and "unproved" in cov["new_13d"]["reason"]
    assert m13.labels(con, ranked(con), AS_OF)[CIK]["new_13d"] is None
