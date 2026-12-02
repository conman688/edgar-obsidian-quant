"""M13 item 3, part A: SIC as of the date, from the FSN `sub` table (plan #72, resolved).

SEC's FSN documentation: `sic` is the Commission's assignment as of the filing date. A reading is
public from the later of its filing date and the publication (Last-Modified) of the zip bytes it
came from, as for going-concern readings. As of D, a company's SIC is that of its newest submission
(by filed, then adsh) with a reading public by D, in that submission's newest reading public by D.
With none, SIC is unknown: never today's `companies.sic`.

Used by the backtest only, with `sic="as_of"`. The live screen keeps `companies.sic`.
"""
import zipfile
from datetime import date, datetime, timezone

import pytest

from src import backtest
from src.db.queries import sic_as_of_sql
from src.db.schema import connect
from src.ingestion import going_concern as gc
from src.screen import metrics_sql
from tests.test_failure_modes import CIK
from tests.test_m4_screen import AS_OF, add_company, cheap_company, screen_rows
from tests.test_m12_going_concern import SUB_COLS, TXT_COLS

PORCH = 1784535


def sub(adsh, cik, sic, filed, form="10-Q"):
    return {"adsh": adsh, "cik": cik, "sic": sic, "filed": filed, "form": form}


def make_zip(path, subs):
    rows = ["\t".join(SUB_COLS)]
    for s in subs:
        r = dict.fromkeys(SUB_COLS, "")
        r.update(adsh=s["adsh"], cik=str(s["cik"]), name="CO", sic=s["sic"], form=s["form"],
                 period=s["filed"].replace("-", "")[:6] + "01", filed=s["filed"].replace("-", ""),
                 accepted=f"{s['filed']} 16:05:00.0")
        rows.append("\t".join(r[c] for c in SUB_COLS))
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("sub.tsv", "\n".join(rows) + "\n")
        z.writestr("txt.tsv", "\t".join(TXT_COLS) + "\n")
        z.writestr("num.tsv", "adsh\ttag\n")
    return path


def lm(day):
    return datetime.fromisoformat(f"{day}T13:31:41").replace(tzinfo=timezone.utc)


def load(con, tmp_path, name, subs, published, sha=None):
    path = make_zip(tmp_path / f"{name}-{sha or 'a'}.zip", subs)
    return gc.load_zip(con, path, name, sha or f"sha-{name}", lm(published))


def sic(con, d, cik=PORCH):
    rows = con.sql(f"SELECT sic FROM ({sic_as_of_sql()}) WHERE cik = {cik}", params={"as_of": d}).fetchall()
    return rows[0][0] if rows else None


def frozen(monkeypatch, when):
    """The loader's clock (load time is the publication time when there is no Last-Modified)."""
    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime.fromisoformat(when).replace(tzinfo=timezone.utc)
    monkeypatch.setattr(gc, "datetime", Clock)

@pytest.fixture
def con():
    return connect(":memory:")


def porch(con, tmp_path):
    """Codex's saved rows: 7372 in 2026_07_notes (published 08-05), 6321 in 2026_10_notes (11-04)."""
    load(con, tmp_path, "2026_07_notes", [sub("0001784535-26-000048", PORCH, "7372", "2026-07-29")], "2026-08-05")
    load(con, tmp_path, "2026_10_notes", [sub("0001784535-26-000059", PORCH, "6321", "2026-10-28")], "2026-11-04")


# --- readings ------------------------------------------------------------------------

def test_porch_is_unknown_then_7372_then_6321(con, tmp_path):
    porch(con, tmp_path)
    assert sic(con, date(2026, 8, 4)) is None
    assert sic(con, date(2026, 8, 5)) == 7372
    assert sic(con, date(2026, 11, 3)) == 7372
    assert sic(con, date(2026, 11, 4)) == 6321


def test_every_form_is_evidence_and_a_blank_or_zero_sic_is_not_stored(con, tmp_path):
    load(con, tmp_path, "2026_07_notes", [sub("a1", PORCH, "7372", "2026-07-01", form="10-Q/A"),
                                          sub("a2", 2000, "", "2026-07-02", form="10-K"),
                                          sub("a3", 3000, "0000", "2026-07-03", form="8-K")], "2026-08-05")
    assert con.sql("SELECT adsh, cik, sic, form FROM filing_sic ORDER BY adsh").fetchall() == \
        [("a1", PORCH, 7372, "10-Q/A")]


def test_a_republished_reading_with_a_new_sic_counts_from_its_own_bytes(con, tmp_path):
    load(con, tmp_path, "2026_07_notes", [sub("a1", PORCH, "7372", "2026-07-29")], "2026-08-05", sha="v1")
    load(con, tmp_path, "2026_07_notes", [sub("a1", PORCH, "6321", "2026-07-29")], "2026-09-10", sha="v2")
    assert sic(con, date(2026, 9, 9)) == 7372
    assert sic(con, date(2026, 9, 10)) == 6321


def test_the_newest_submission_decides_not_the_newest_publication(con, tmp_path):
    """An older filing in a later-published zip does not override a newer filing."""
    load(con, tmp_path, "2026_10_notes", [sub("new", PORCH, "6321", "2026-10-28")], "2026-11-04")
    load(con, tmp_path, "2026q2_notes", [sub("old", PORCH, "7372", "2026-05-01")], "2026-11-20")
    assert sic(con, date(2026, 11, 25)) == 6321


def test_a_zip_loaded_before_sic_readings_loads_them_once(con, tmp_path):
    """A zip whose going-concern part is loaded (fsn_files, PARSER) loads its SIC readings once; its
    going-concern rows are not read or touched again (they keep their parser, so the screen keeps
    reading them)."""
    path = make_zip(tmp_path / "z.zip", [sub("k1", PORCH, "7372", "2026-07-29", form="10-K")])
    gc.load_zip(con, path, "2026_07_notes", "sha-z", lm("2026-08-05"))
    con.execute("DELETE FROM filing_sic"); con.execute("DELETE FROM fsn_sic_files")     # before this change
    gcr = con.sql("SELECT * FROM going_concern_readings ORDER BY ALL").fetchall()
    gc.load_zip(con, path, "2026_07_notes", "sha-z", lm("2026-08-05"))
    assert sic(con, date(2026, 8, 5)) == 7372
    assert con.sql("SELECT * FROM going_concern_readings ORDER BY ALL").fetchall() == gcr
    assert gc.load_zip(con, path, "2026_07_notes", "sha-z", lm("2026-08-05")) == 0
    assert con.sql("SELECT count(*) FROM filing_sic").fetchall()[0][0] == 1


# --- the backtest's universe --------------------------------------------------------------

def universe(con, d, mode):
    return {r[0] for r in con.sql(f"SELECT ticker FROM ({metrics_sql(90, 'as_first_reported', sic=mode)})",
                                  params={"as_of": d}).fetchall()}


def test_as_of_mode_uses_the_reading_not_todays_sic(con, tmp_path):
    """Today Porch is 6321 (financial); on 2024-09-03 its only reading says 7372."""
    add_company(con, PORCH, "PRCH", cheap_company())
    con.execute("UPDATE companies SET sic = 6321, is_financial = TRUE WHERE cik = ?", [PORCH])
    load(con, tmp_path, "2024_08_notes", [sub("p1", PORCH, "7372", "2024-08-01")], "2024-08-07")
    assert "PRCH" not in universe(con, AS_OF, "today")
    assert "PRCH" in universe(con, AS_OF, "as_of")


def test_as_of_mode_excludes_unknown_and_known_financial_or_shell(con, tmp_path):
    add_company(con, CIK, "ACME", cheap_company())                 # no reading: unknown
    add_company(con, 2000, "BANK", cheap_company())                # today non-financial, 6022 then
    add_company(con, 3000, "SPAC", cheap_company())                # 6770 then
    load(con, tmp_path, "2024_08_notes", [sub("b1", 2000, "6022", "2024-08-01"),
                                          sub("s1", 3000, "6770", "2024-08-01")], "2024-08-07")
    assert universe(con, AS_OF, "today") == {"ACME", "BANK", "SPAC"}
    assert universe(con, AS_OF, "as_of") == set()


def test_the_live_screen_is_unchanged(con, tmp_path):
    add_company(con, CIK, "ACME", cheap_company())
    before = screen_rows(con)
    load(con, tmp_path, "2024_08_notes", [sub("b1", CIK, "6022", "2024-08-01")], "2024-08-07")
    assert list(screen_rows(con)) == list(before)


# --- backtest cache, coverage and refusal ---------------------------------------------------

def test_a_new_reading_moves_the_fingerprint_from_its_known_date_only(con, tmp_path):
    add_company(con, CIK, "ACME", cheap_company())
    at = backtest._input_hashes(con, "as_first_reported", sic="as_of")
    before = {d: at(d) for d in (date(2024, 8, 6), date(2024, 8, 7), date(2024, 9, 3))}
    load(con, tmp_path, "2024_08_notes", [sub("a1", CIK, "3571", "2024-08-01")], "2024-08-07")
    at = backtest._input_hashes(con, "as_first_reported", sic="as_of")
    assert at(date(2024, 8, 6)) == before[date(2024, 8, 6)]
    assert at(date(2024, 8, 7)) != before[date(2024, 8, 7)]
    assert at(date(2024, 9, 3)) != before[date(2024, 9, 3)]
    today = backtest._input_hashes(con, "as_first_reported")
    assert len(today(date(2024, 9, 3))) == len(before[date(2024, 9, 3)]) - 1   # today mode ignores it


def test_monthly_sic_coverage_counts_the_priced_cohort(con, tmp_path):
    add_company(con, CIK, "ACME", cheap_company())
    add_company(con, 2000, "BANK", cheap_company())
    add_company(con, 3000, "NEW", cheap_company())
    load(con, tmp_path, "2024_08_notes", [sub("a1", CIK, "3571", "2024-08-01"),
                                          sub("b1", 2000, "6022", "2024-08-01")], "2024-08-07")
    cov = backtest.sic_coverage(con, [AS_OF])
    assert cov == [{"as_of": AS_OF, "priced": 3, "unknown": 1, "known_nonfinancial": 1, "known_excluded": 1,
                    "unknown_share": pytest.approx(1 / 3)}]


def test_as_of_mode_refuses_without_readings(con, tmp_path):
    add_company(con, CIK, "ACME", cheap_company())
    with pytest.raises(RuntimeError, match="filing_sic"):
        backtest.run(con, date(2024, 8, 31), date(2024, 9, 30), tmp_path / "cache", leak_check=False, sic="as_of")


# --- review round 1 (Codex) ---------------------------------------------------------------

def test_c1_coverage_counts_the_investable_cohort_the_panel_sees(con, tmp_path):
    """A $12 last close before as_of with an ended span and no SIC is in the panel; a $0.50 quote with
    a known SIC is not (the $1 floor)."""
    add_company(con, CIK, "ACME", cheap_company())
    con.execute("UPDATE price_status SET last_date = DATE '2024-08-30' WHERE cik = ?", [CIK])
    con.execute("DELETE FROM prices WHERE cik = ? AND price_date = ?", [CIK, AS_OF])
    add_company(con, 2000, "PENNY", cheap_company(), price_now=0.5)
    load(con, tmp_path, "2024_08_notes", [sub("p1", 2000, "3571", "2024-08-01")], "2024-08-07")
    cov = backtest.sic_coverage(con, [AS_OF])
    assert (cov[0]["priced"], cov[0]["unknown"], cov[0]["unknown_share"]) == (1, 1, 1.0)


def test_c1_the_report_gives_each_months_unknown_share(con, tmp_path):
    md = backtest.render_report({}, {"run_date": AS_OF, "start": AS_OF, "end": AS_OF, "cost_bps": 50,
                                     "sic_coverage": [{"as_of": AS_OF, "priced": 4, "unknown": 1,
                                                       "known_nonfinancial": 2, "known_excluded": 1,
                                                       "unknown_share": 0.25}]})
    assert "2024-09-03: 1 of 4 unknown (25.0%)" in md


def test_c2_adding_sic_to_bytes_without_last_modified_republishes_no_going_concern_reading(con, tmp_path, monkeypatch):
    """Monthly A (no Last-Modified, loaded 2024-09-10) reads `none`; quarterly B (2024-10-15) reads
    `gc` for the same 10-K. Loading A's SIC readings later must not give A a new publication."""
    from tests.test_m12_going_concern import make_zip as gc_zip, tenk, GC_TEXT, NEUTRAL
    a = gc_zip(tmp_path / "a.zip", [tenk("k1", "2024-08-01", NEUTRAL)])
    frozen(monkeypatch, "2024-09-10T18:00:00")                    # the load day and time agree
    gc.load_zip(con, a, "2024_08_notes", "sha-a", None, today=date(2024, 9, 10))
    b = gc_zip(tmp_path / "b.zip", [tenk("k1", "2024-08-01", GC_TEXT)])
    gc.load_zip(con, b, "2024q3_notes", "sha-b", lm("2024-10-15"))
    con.execute("DELETE FROM filing_sic"); con.execute("DELETE FROM fsn_sic_files")     # before this change
    before = con.sql("SELECT * FROM going_concern_readings ORDER BY ALL").fetchall()
    gc.load_zip(con, a, "2024_08_notes", "sha-a", None, today=date(2024, 11, 20))
    assert con.sql("SELECT * FROM going_concern_readings ORDER BY ALL").fetchall() == before
    newest = con.sql("SELECT label FROM going_concern_readings WHERE adsh = 'k1' "
                     "ORDER BY known_at DESC, published_at DESC LIMIT 1").fetchall()[0][0]
    assert newest == "gc"
    assert con.sql("SELECT count(*), min(known_at) FROM filing_sic WHERE sha256 = 'sha-a'").fetchall() == \
        [(1, date(2024, 9, 10))]
    assert con.sql("SELECT published_at FROM filing_sic WHERE sha256 = 'sha-a'").fetchall() == \
        con.sql("SELECT published_at FROM going_concern_readings WHERE sha256 = 'sha-a'").fetchall()


def test_c3_an_out_of_range_sic_is_unknown(con, tmp_path):
    add_company(con, CIK, "ACME", cheap_company())
    load(con, tmp_path, "2024_08_notes", [sub("a1", CIK, "10000", "2024-08-01")], "2024-08-07")
    assert con.sql("SELECT count(*) FROM filing_sic").fetchall()[0][0] == 0
    assert "ACME" not in universe(con, AS_OF, "as_of")


# --- review round 2 (Codex) ---------------------------------------------------------------

def test_c4_sic_for_newer_bytes_never_takes_older_bytes_date(con, tmp_path, monkeypatch):
    """Same archive name: A loaded 09-10, B loaded 10-15, both without Last-Modified, both before SIC
    readings existed. Adding B's SIC must date it 10-15, not the name's earliest 09-10."""
    from tests.test_m12_going_concern import tenk, NEUTRAL
    from tests.test_m12_going_concern import make_zip as gc_zip
    a = gc_zip(tmp_path / "a.zip", [tenk("k1", "2024-08-01", NEUTRAL, cik=PORCH)])
    b = gc_zip(tmp_path / "b.zip", [tenk("k1", "2024-08-01", NEUTRAL, cik=PORCH)])
    frozen(monkeypatch, "2024-09-10T18:00:00")
    gc.load_zip(con, a, "2024_08_notes", "sha-a", None, today=date(2024, 9, 10))
    frozen(monkeypatch, "2024-10-15T18:00:00")
    gc.load_zip(con, b, "2024_08_notes", "sha-b", None, today=date(2024, 10, 15))
    frozen(monkeypatch, "2024-12-01T18:00:00")
    con.execute("DELETE FROM filing_sic"); con.execute("DELETE FROM fsn_sic_files")     # as on upgrade
    gc.load_zip(con, b, "2024_08_notes", "sha-b", None, today=date(2024, 12, 1))
    assert sic(con, date(2024, 10, 14)) is None
    assert sic(con, date(2024, 10, 15)) == 3571


def test_c4_bytes_without_a_10k_take_their_own_load_time(con, tmp_path, monkeypatch):
    path = make_zip(tmp_path / "q.zip", [sub("q1", PORCH, "7372", "2024-08-01", form="10-Q")])
    frozen(monkeypatch, "2024-10-15T18:00:00")
    gc.load_zip(con, path, "2024_08_notes", "sha-q", None, today=date(2024, 10, 15))
    # The ledger's load time is DuckDB's own clock (local time): set it to that load, 18:00 UTC.
    con.execute("""UPDATE fsn_files SET loaded_at = CAST(timezone(current_setting('TimeZone'),
                   TIMESTAMPTZ '2024-10-15 18:00:00+00') AS TIMESTAMP) WHERE sha256 = 'sha-q'""")
    frozen(monkeypatch, "2024-12-01T18:00:00")
    con.execute("DELETE FROM filing_sic"); con.execute("DELETE FROM fsn_sic_files")
    gc.load_zip(con, path, "2024_08_notes", "sha-q", None, today=date(2024, 12, 1))
    assert sic(con, date(2024, 10, 14)) is None
    assert sic(con, date(2024, 10, 15)) == 7372


def test_c5_a_republication_of_earlier_bytes_becomes_current(con, tmp_path):
    a = make_zip(tmp_path / "a.zip", [sub("p1", PORCH, "7372", "2026-07-29")])
    b = make_zip(tmp_path / "b.zip", [sub("p1", PORCH, "6321", "2026-07-29")])
    gc.load_zip(con, a, "2026_07_notes", "sha-a", lm("2026-09-10"))
    gc.load_zip(con, b, "2026_07_notes", "sha-b", lm("2026-10-15"))
    gc.load_zip(con, a, "2026_07_notes", "sha-a", lm("2026-11-20"))
    assert con.sql("SELECT count(*) FROM filing_sic").fetchall()[0][0] == 3
    assert sic(con, date(2026, 11, 19)) == 6321
    assert sic(con, date(2026, 11, 20)) == 7372
    assert gc.load_zip(con, a, "2026_07_notes", "sha-a", lm("2026-11-20")) == 0
    assert con.sql("SELECT count(*) FROM filing_sic").fetchall()[0][0] == 3
