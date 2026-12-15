"""ROADMAP order item 15: macro context in the M13 forward record, descriptive only.

Each forward month-end records T10Y2Y and NFCI as known before the decision, through the macro
owner (src/ingestion/macro.py). FRED vintages are date-only, so the cutoff is conservative: a
vintage dated the decision day counts as published after it, and an observation dated the
decision day or later is never used. Picks, order and the publish-once record are unchanged.
"""
import json
from datetime import date

import duckdb
import pytest

from src import m13
from src.db.schema import connect
from src.ingestion import macro
from tests.test_m12_macro import FakeFred
from tests.test_m13_runner import AS_OF, fixture_file, sha

D = date(2020, 4, 8)                                       # the decision day (an NFCI Wednesday)


def load(con, vintages):
    stats = macro.load_fred(con, FakeFred(vintages))
    assert not stats.failed


def series(con, as_of=D):
    return macro.forward_macro(con, as_of)["series"]


@pytest.fixture
def con():
    return connect(":memory:")


def test_a_future_observation_is_never_used(con):
    """An observation dated on or after the decision is unknowable then, whatever its vintage."""
    load(con, {"T10Y2Y": {date(2020, 4, 6): {date(2020, 4, 3): 0.40, D: 0.55, date(2020, 4, 9): 0.60}}})
    got = series(con)["T10Y2Y"]
    assert (got["obs_date"], got["value"], got["vintage"]) == (date(2020, 4, 3), 0.40, date(2020, 4, 6))


def test_a_future_revision_is_never_used(con):
    """F1 is printed -0.17 on W1 and revised on the decision day and after: the record keeps W1's."""
    f1, w1 = date(2020, 3, 27), date(2020, 4, 1)
    load(con, {"NFCI": {w1: {f1: -0.17}, D: {f1: -0.30}, date(2020, 4, 15): {f1: -0.40}}})
    got = series(con)["NFCI"]
    assert (got["obs_date"], got["value"], got["vintage"]) == (f1, -0.17, w1)


def test_a_vintage_dated_the_decision_day_counts_as_after_it(con):
    """Date-only feed: a same-day vintage is not proved earlier than the decision. The dashboard's
    as-known-on view (macro_regime) still reads it."""
    f0, f1, w0 = date(2020, 3, 27), date(2020, 4, 3), date(2020, 4, 1)
    load(con, {"NFCI": {w0: {f0: -0.20}, D: {f0: -0.20, f1: -0.25}}})
    got = series(con)["NFCI"]
    assert (got["obs_date"], got["value"], got["vintage"]) == (f0, -0.20, w0)
    assert macro.macro_regime(con, D)["NFCI"] == (f1, -0.25, D)
    assert macro.forward_macro(con, date(2020, 4, 9))["series"]["NFCI"]["obs_date"] == f1


def test_a_stale_series_and_a_missing_series_are_flagged(con):
    old = date(2020, 3, 20)
    load(con, {"T10Y2Y": {date(2020, 3, 23): {old: 0.30}}})
    s = series(con)
    assert s["T10Y2Y"]["status"] == "stale" and s["T10Y2Y"]["age_days"] == (D - old).days
    assert s["T10Y2Y"]["value"] == 0.30                                   # stale values are still shown
    assert s["NFCI"] == {"source": "FRED/ALFRED NFCI", "status": "missing", "obs_date": None,
                         "value": None, "vintage": None, "age_days": None}


def test_fresh_series_are_ok_and_name_their_source_and_cutoff(con):
    load(con, {"T10Y2Y": {date(2020, 4, 7): {date(2020, 4, 6): 0.45}},
               "NFCI": {date(2020, 4, 1): {date(2020, 3, 27): -0.20}}})
    out = macro.forward_macro(con, D)
    assert out["cutoff"] == "vintages dated before 2020-04-08; observations dated before 2020-04-08"
    assert out["series"]["T10Y2Y"] == {"source": "FRED/ALFRED T10Y2Y", "status": "ok", "obs_date": date(2020, 4, 6),
                                       "value": 0.45, "vintage": date(2020, 4, 7), "age_days": 2}
    assert out["series"]["NFCI"]["status"] == "ok" and out["series"]["NFCI"]["age_days"] == 12


def test_the_stale_limits_allow_each_series_normal_publication_lag():
    """NFCI: week ending Friday, published the next Wednesday, so up to 12 days old the day before
    the next release (13 under the strict cutoff), more with a holiday. T10Y2Y: daily, a long weekend."""
    assert macro.FORWARD_STALE_DAYS["NFCI"] >= 13 and macro.FORWARD_STALE_DAYS["T10Y2Y"] >= 5
    assert set(macro.FORWARD_STALE_DAYS) == set(macro.SERIES)


def add_macro(path, as_of):
    c = duckdb.connect(str(path))
    c.execute("INSERT INTO macro_vintages VALUES ('T10Y2Y', ?, ?, 0.5, now()), ('NFCI', ?, ?, -0.4, now())",
              [as_of.replace(day=1), as_of.replace(day=2), as_of.replace(day=1), as_of.replace(day=2)])
    c.close()


def test_the_record_carries_the_macro_context_and_the_picks_and_order_are_identical(tmp_path):
    bare, ctx = tmp_path / "bare", tmp_path / "ctx"
    bare.mkdir()
    ctx.mkdir()
    fixture_file(bare)
    add_macro(fixture_file(ctx), AS_OF)
    recs = []
    for d in (bare, ctx):
        con = m13.open_read_only(str(d / "copy.duckdb"))
        recs.append(m13.forward(con, AS_OF, [], commit="c", db_sha256="d"))
        con.close()
    without, with_ = recs
    assert without["macro"]["series"]["NFCI"]["status"] == "missing"
    assert with_["macro"]["series"]["T10Y2Y"]["value"] == 0.5
    assert with_["macro"]["series"]["NFCI"]["vintage"] == AS_OF.replace(day=2)
    for k in ("default", "candidate", "top5", "labels", "helped", "filters"):
        assert with_[k] == without[k]
    assert with_["default"]


def test_the_record_with_macro_context_is_still_written_once(tmp_path):
    path = fixture_file(tmp_path)
    add_macro(path, AS_OF)
    con = m13.open_read_only(str(path))
    rec = m13.forward(con, AS_OF, [], commit="c", db_sha256=sha(path))
    con.close()
    p = m13.write_forward(rec, tmp_path)
    first = p.read_bytes()
    assert json.loads(first)["macro"]["series"]["T10Y2Y"]["obs_date"] == AS_OF.replace(day=1).isoformat()
    with pytest.raises(FileExistsError):
        m13.write_forward({**rec, "macro": {}}, tmp_path)
    assert p.read_bytes() == first
