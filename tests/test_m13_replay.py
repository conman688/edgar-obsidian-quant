"""M13 item 3 replay driver (reports/m13-3-replay-note-2026-12-03.md and its amendment), on a tiny
read-only fixture copy. It must read the copy without writing it, run every mode on every variant,
score the strict as_of modes only on the common window (earlier months unmeasurable, never empty),
and carry the diagnostics the note names."""
from datetime import date

import pytest

from src import cli, m13, m13_replay
from src.backtest import VARIANTS
from src.db.schema import connect
from tests.test_failure_modes import CIK
from tests.test_m4_screen import add_buy, add_company, cheap_company
from tests.test_m13_runner import sha
from tests.test_m13_sic_as_of import load, sub

# 14 month-ends: one before the strict common window (2023-08), a common window of 13, of which
# the last (2024-09) is after MATURE: 12 mature common months for the block-12 bootstrap.
START, END, STRICT, MATURE = date(2023, 8, 31), date(2024, 9, 30), date(2023, 9, 29), date(2024, 8, 31)


def copy_file(tmp_path):
    path = tmp_path / "copy.duckdb"
    c = connect(str(path))
    add_company(c, CIK, "ACME", cheap_company())
    add_buy(c, CIK, "b1")
    # filed 2022-01-03, zip published 2023-09-15: as_filed knows it all along, as_of from 2023-09-15
    load(c, tmp_path, "2022q1_notes", [sub("a1", CIK, "3571", "2022-01-03")], "2023-09-15")
    c.close()
    return path


@pytest.fixture(scope="module")
def run(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("replay")
    path = copy_file(tmp)
    before = sha(path)
    con = m13.open_read_only(str(path))
    res = m13_replay.replay(con, START, END, tmp / "cache", strict_start=STRICT, draws=50,
                            mature_through=MATURE)
    con.close()
    return res, sha(path) == before


def test_the_copy_is_not_written(run):
    assert run[1]


def test_every_mode_runs_every_variant(run):
    res, _ = run
    assert list(res["modes"]) == list(m13_replay.MODES)
    assert m13_replay.PRIMARY == "sic_as_filed+lineage"
    for mode in m13_replay.MODES:
        assert set(res["modes"][mode]) == set(VARIANTS)


def test_strict_modes_are_scored_on_the_common_window_only(run):
    res, _ = run
    strict = res["modes"]["sic_as_of"]["default"]
    assert strict["full"] is None
    assert strict["unmeasurable_before_common"] == 1                     # 2023-08
    assert sum(strict["common"]["states"].values()) == 13                # 2023-09 .. 2024-09
    assert strict["common"]["states"]["immature"] == 1                   # 12 mature for the bootstrap
    other = res["modes"]["sic_as_filed"]["default"]
    assert other["unmeasurable_before_common"] == 0
    assert sum(other["full"]["states"].values()) == 14
    assert sum(other["common"]["states"].values()) == 13
    assert set(other["full"]["states"]) == {"measured", "empty", "unmeasured", "immature"}


def test_picks_and_moves_against_today(run):
    res, _ = run
    picks = res["picks"]["sic_as_filed"]["default"]
    assert all(res["picks"][m]["default"] for m in m13_replay.MODES)      # a real pick in every mode
    assert all(isinstance(c, int) and isinstance(t, str) for p in picks.values() for c, t in p)
    moves = res["moves"]["sic_as_of"]["default"]
    assert set(moves) <= set(res["picks"]["today"]["default"]) | set(res["picks"]["sic_as_of"]["default"])
    assert all(set(m) == {"added", "removed"} for m in moves.values())


def test_diagnostics(run):
    res, _ = run
    assert {(e["predecessor_cik"], e["successor_cik"]) for e in res["edges"]} == {(34088, 2115436), (1288776, 1652044)}
    assert all("active_from" in e for e in res["edges"])
    assert set(res["sic_coverage"]) == {"as_of", "as_of+lineage", "as_filed", "as_filed+lineage"}
    assert set(res["porch"]) == set(m13_replay.MODES)
    assert len(res["porch_sic"]["as_filed"]) == 14 and len(res["porch_sic"]["as_of"]) == 14
    assert "survivorship_gap" in res and "provenance" in res and "fsn" in res


def test_the_cli_refuses_the_live_file(tmp_path):
    (tmp_path / "live.duckdb").write_bytes(b"")
    with pytest.raises(SystemExit, match="live database"):
        cli.main(["m13-replay", "--db", str(tmp_path / "live.duckdb"), "--live", str(tmp_path / "live.duckdb"),
                  "--out", str(tmp_path / "out")])


# --- review round 1 (Codex) ---------------------------------------------------------------

def test_c1_the_cli_writes_date_keyed_results_as_iso_json(tmp_path, monkeypatch):
    import json
    path = copy_file(tmp_path)
    (tmp_path / "live.duckdb").write_bytes(b"live")
    d = date(2024, 8, 30)
    fake = {"porch_sic": {"as_of": {d: 7372}}, "picks": {"today": {"default": {d: [[CIK, "ACME"]]}}},
            "porch": {"today": {d: "shortlist"}},
            "moves": {"sic_as_of": {"default": {d: {"added": [], "removed": [(CIK, "ACME")]}}}}}
    monkeypatch.setattr(m13_replay, "replay", lambda *a, **k: fake)
    cli.main(["m13-replay", "--db", str(path), "--live", str(tmp_path / "live.duckdb"), "--out", str(tmp_path / "out")])
    got = json.loads((tmp_path / "out" / "replay.json").read_text())
    r = got["result"]
    assert r["porch_sic"]["as_of"] == {"2024-08-30": 7372}
    assert r["picks"]["today"]["default"] == {"2024-08-30": [[CIK, "ACME"]]}
    assert r["porch"]["today"] == {"2024-08-30": "shortlist"}
    assert r["moves"]["sic_as_of"]["default"]["2024-08-30"]["removed"] == [[CIK, "ACME"]]
    assert got["meta"]["db_sha256"] == sha(path)
    assert not list((tmp_path / "out").glob(".tmp*"))


def test_c2_a_strict_mode_moves_no_pick_before_the_common_window():
    base = {date(2022, 12, 30): [[CIK, "ACME"]], date(2023, 1, 31): [[CIK, "ACME"], [2000, "BANK"]]}
    here = {date(2023, 1, 31): [[CIK, "ACME"]]}
    got = m13_replay.pick_moves(base, here, since=date(2023, 1, 31))
    assert got == {date(2023, 1, 31): {"added": [], "removed": [(2000, "BANK")]}}
    assert date(2022, 12, 30) in m13_replay.pick_moves(base, here)          # a full-calendar mode does


def test_c3_a_copy_without_sic_readings_is_refused_before_any_snapshot(tmp_path):
    from tests.test_m13_runner import fixture_file
    path = fixture_file(tmp_path)                                             # priced, no FSN rows
    con = m13.open_read_only(str(path))
    with pytest.raises(ValueError, match="filing_sic"):
        m13_replay.replay(con, START, END, tmp_path / "cache", strict_start=STRICT, draws=50, mature_through=END)
    con.close()
    assert not (tmp_path / "cache").exists()


def test_c3_a_scored_month_with_no_known_sic_is_refused():
    row = lambda d, priced, unknown: {"as_of": d, "priced": priced, "unknown": unknown}
    ok = [row(date(2023, 8, 31), 5, 5), row(date(2023, 9, 29), 5, 1)]
    m13_replay.check_coverage({"as_of": ok, "as_filed": [row(date(2023, 8, 31), 5, 1), ok[1]]}, STRICT)
    with pytest.raises(ValueError, match="as_of.*2023-09-29"):
        m13_replay.check_coverage({"as_of": [ok[0], row(date(2023, 9, 29), 5, 5)]}, STRICT)
    with pytest.raises(ValueError, match="as_filed.*2023-08-31"):
        m13_replay.check_coverage({"as_filed": ok}, STRICT)
