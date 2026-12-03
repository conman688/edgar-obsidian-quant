"""M13 item 3c: SIC as filed (backtest `--sic as_filed`), a second dating rule beside strict `as_of`.

SEC's FSN data dictionary (section 5.1, figure 2) defines `sub.sic` as the EDGAR header's
assignment as of the filing date, and our full load shows it: one zip can carry two SIC values for
one company, one per filing. So the first reading of a submission is known from the day after its
filing date (filed < as_of), when the filing and its header were public on EDGAR, and no later
than its zip's own date. A later reading of the same submission (a republished zip) is never
backdated: it counts from its own zip's date, as in `as_of`.

`as_of` is unchanged. The live screen keeps `companies.sic`.
"""
from datetime import date, datetime, timezone

import pytest

from src import backtest, cli
from src.db.queries import sic_as_of_sql
from src.db.schema import connect
from src.screen import metrics_sql
from tests.test_failure_modes import CIK
from tests.test_m4_screen import AS_OF, add_company, cheap_company
from src.ingestion import going_concern as gc
from tests.test_m13_sic_as_of import PORCH, load, make_zip, sub


@pytest.fixture
def con():
    return connect(":memory:")


def sic(con, d, mode, cik=PORCH):
    rows = con.sql(f"SELECT sic FROM ({sic_as_of_sql(mode)}) WHERE cik = {cik}", params={"as_of": d}).fetchall()
    return rows[0][0] if rows else None


def test_a_reading_is_known_the_day_after_its_filing_not_from_its_zip(con, tmp_path):
    """Filed 2026-07-29, zip published 2026-11-04: as_filed knows it on 07-30, as_of on 11-04."""
    load(con, tmp_path, "2026_10_notes", [sub("p1", PORCH, "7372", "2026-07-29")], "2026-11-04")
    assert sic(con, date(2026, 7, 29), "as_filed") is None          # the filing day itself: not yet
    assert sic(con, date(2026, 7, 30), "as_filed") == 7372
    assert sic(con, date(2026, 11, 3), "as_of") is None
    assert sic(con, date(2026, 11, 4), "as_of") == 7372


def test_a_real_sic_change_inside_one_zip_moves_at_the_filing(con, tmp_path):
    """CIK 1050446's shape: 2025q1_notes (published 2026-04-07) has 7372 on a January 8-K and 6199
    on a March 8-K."""
    load(con, tmp_path, "2025q1_notes", [sub("j", 1050446, "7372", "2025-01-27", form="8-K"),
                                         sub("m", 1050446, "6199", "2025-03-03", form="8-K")], "2026-04-07")
    assert sic(con, date(2025, 2, 28), "as_filed", 1050446) == 7372
    assert sic(con, date(2025, 3, 3), "as_filed", 1050446) == 7372
    assert sic(con, date(2025, 3, 4), "as_filed", 1050446) == 6199
    assert sic(con, date(2025, 3, 4), "as_of", 1050446) is None


def test_a_republished_reading_with_a_new_sic_is_never_backdated(con, tmp_path):
    """Review C2: a later conflicting edition makes the submission ambiguous, so neither edition is
    dated by the filing; each counts from its own zip, as in as_of."""
    load(con, tmp_path, "2026_07_notes", [sub("a1", PORCH, "7372", "2026-07-29")], "2026-08-05", sha="v1")
    load(con, tmp_path, "2026_07_notes", [sub("a1", PORCH, "6321", "2026-07-29")], "2026-09-10", sha="v2")
    assert sic(con, date(2026, 7, 30), "as_filed") is None
    assert sic(con, date(2026, 8, 5), "as_filed") == 7372
    assert sic(con, date(2026, 9, 9), "as_filed") == 7372
    assert sic(con, date(2026, 9, 10), "as_filed") == 6321


def test_as_filed_mode_reads_the_filing_sic_and_excludes_unknown(con, tmp_path):
    add_company(con, PORCH, "PRCH", cheap_company())
    con.execute("UPDATE companies SET sic = 6321, is_financial = TRUE WHERE cik = ?", [PORCH])
    add_company(con, CIK, "ACME", cheap_company())                    # no reading: unknown
    load(con, tmp_path, "2026_10_notes", [sub("p1", PORCH, "7372", "2024-08-01")], "2026-11-04")
    rows = {r[0] for r in con.sql(f"SELECT ticker FROM ({metrics_sql(90, 'as_first_reported', sic='as_filed')})",
                                  params={"as_of": AS_OF}).fetchall()}
    assert rows == {"PRCH"}


def test_a_new_reading_moves_the_as_filed_fingerprint_from_the_day_after_filing(con, tmp_path):
    add_company(con, CIK, "ACME", cheap_company())
    days = (date(2024, 8, 1), date(2024, 8, 2), date(2024, 9, 3))
    at = backtest._input_hashes(con, "as_first_reported", sic="as_filed")
    before = {d: at(d) for d in days}
    load(con, tmp_path, "2026_10_notes", [sub("a1", CIK, "3571", "2024-08-01")], "2026-11-04")
    at = backtest._input_hashes(con, "as_first_reported", sic="as_filed")
    assert at(date(2024, 8, 1)) == before[date(2024, 8, 1)]
    assert at(date(2024, 8, 2)) != before[date(2024, 8, 2)]
    assert at(date(2024, 9, 3)) != before[date(2024, 9, 3)]


def test_each_mode_has_its_own_snapshot_folder(tmp_path):
    dirs = {backtest._snapshot_dir(tmp_path, "as_first_reported", s, lin)
            for s in ("today", "as_of", "as_filed") for lin in (False, True)}
    assert len(dirs) == 6


def test_coverage_counts_by_the_mode_asked(con, tmp_path):
    add_company(con, CIK, "ACME", cheap_company())
    load(con, tmp_path, "2026_10_notes", [sub("a1", CIK, "3571", "2024-08-01")], "2026-11-04")
    assert backtest.sic_coverage(con, [AS_OF])[0]["unknown"] == 1                     # as_of by default
    assert backtest.sic_coverage(con, [AS_OF], sic="as_filed")[0]["unknown"] == 0


def test_as_filed_mode_refuses_without_readings(con, tmp_path):
    add_company(con, CIK, "ACME", cheap_company())
    with pytest.raises(RuntimeError, match="filing_sic"):
        backtest.run(con, date(2024, 8, 31), date(2024, 9, 30), tmp_path / "cache", leak_check=False, sic="as_filed")


def test_the_cli_offers_as_filed():
    args = cli.build_parser().parse_args(["backtest", "--sic", "as_filed"])
    assert args.sic == "as_filed"


# --- review round 1 (Codex) ---------------------------------------------------------------

def edition(con, tmp_path, name, subs, when, sha):
    """One zip edition published at an exact UTC time."""
    path = make_zip(tmp_path / f"{name}-{sha}.zip", subs)
    return gc.load_zip(con, path, name, sha, datetime.fromisoformat(when).replace(tzinfo=timezone.utc))


def test_c1_a_zip_published_on_the_filing_day_counts_only_from_the_next_day(con, tmp_path):
    """First reading: a zip dated the filing day does not prove the header was public before that
    day's close."""
    edition(con, tmp_path, "2025q1_notes", [sub("j", PORCH, "7372", "2025-01-27", form="8-K")],
            "2025-01-27T23:00:00", "s1")
    assert sic(con, date(2025, 1, 27), "as_filed") is None
    assert sic(con, date(2025, 1, 28), "as_filed") == 7372
    assert sic(con, date(2025, 1, 27), "as_of") == 7372                 # strict as_of unchanged


def test_c1_a_zip_dated_fallback_reading_also_waits_for_the_next_day(con, tmp_path):
    """Two conflicting editions, both on the filing day at different times: the zip-dated path."""
    edition(con, tmp_path, "2025q1_notes", [sub("j", PORCH, "7372", "2025-01-27")], "2025-01-27T13:00:00", "s1")
    edition(con, tmp_path, "2025q1_notes", [sub("j", PORCH, "6199", "2025-01-27")], "2025-01-27T20:00:00", "s2")
    assert sic(con, date(2025, 1, 27), "as_filed") is None
    assert sic(con, date(2025, 1, 28), "as_filed") == 6199


@pytest.mark.parametrize("shas", [("a", "b"), ("b", "a")])
def test_c2_conflicting_editions_published_together_stay_unknown(con, tmp_path, shas):
    """Same accession, same publication time, two SICs: the hash order proves nothing, so the
    submission gives no SIC (unknown), never an early or a hash-chosen value."""
    load(con, tmp_path, "2024q4_notes", [sub("old", PORCH, "3571", "2024-12-02")], "2025-01-05")
    edition(con, tmp_path, "2025q1_notes", [sub("j", PORCH, "6199", "2025-01-27")], "2026-04-07T13:31:41", shas[0])
    edition(con, tmp_path, "2025q1_notes", [sub("j", PORCH, "7372", "2025-01-27")], "2026-04-07T13:31:41", shas[1])
    assert sic(con, date(2025, 1, 28), "as_filed") == 3571                 # the conflict is not dated early
    assert sic(con, date(2026, 4, 7), "as_filed") is None                  # newest submission ambiguous


def test_c2_adding_conflicting_evidence_moves_the_fingerprint_back_to_the_filing(con, tmp_path):
    add_company(con, CIK, "ACME", cheap_company())
    load(con, tmp_path, "2026_10_notes", [sub("a1", CIK, "3571", "2024-08-01")], "2026-11-04", sha="v1")
    at = backtest._input_hashes(con, "as_first_reported", sic="as_filed")
    before = at(date(2024, 8, 2))
    load(con, tmp_path, "2026_10_notes", [sub("a1", CIK, "6022", "2024-08-01")], "2026-11-20", sha="v2")
    at = backtest._input_hashes(con, "as_first_reported", sic="as_filed")
    assert at(date(2024, 8, 2)) != before
    assert sic(con, date(2024, 8, 2), "as_filed", CIK) is None


# --- review round 2 (Codex) ---------------------------------------------------------------

def test_c2r2_a_same_time_conflict_with_a_changed_filing_date_is_unknown(con, tmp_path):
    load(con, tmp_path, "2024q4_notes", [sub("old", PORCH, "3571", "2024-12-02")], "2025-01-05")
    edition(con, tmp_path, "2025q1_notes", [sub("j", PORCH, "7372", "2025-01-27")], "2026-04-07T13:31:41", "a")
    edition(con, tmp_path, "2025q1_notes", [sub("j", PORCH, "6321", "2025-01-28")], "2026-04-07T13:31:41", "b")
    assert sic(con, date(2025, 1, 29), "as_filed") == 3571                # not dated early
    assert sic(con, date(2026, 4, 7), "as_filed") is None


def test_c2r2_a_same_time_conflict_with_a_changed_cik_leaves_both_companies_unknown(con, tmp_path):
    edition(con, tmp_path, "2025q1_notes", [sub("j", PORCH, "7372", "2025-01-27")], "2026-04-07T13:31:41", "a")
    edition(con, tmp_path, "2025q1_notes", [sub("j", 1050446, "6321", "2025-01-27")], "2026-04-07T13:31:41", "b")
    assert sic(con, date(2026, 4, 7), "as_filed") is None
    assert sic(con, date(2026, 4, 7), "as_filed", 1050446) is None


def test_c2r2_an_agreeing_sic_with_a_disputed_filing_date_is_not_dated_early(con, tmp_path):
    edition(con, tmp_path, "2025q1_notes", [sub("j", PORCH, "7372", "2025-01-27")], "2026-04-07T13:31:41", "a")
    edition(con, tmp_path, "2025q1_notes", [sub("j", PORCH, "7372", "2025-01-28")], "2026-05-01T13:31:41", "b")
    assert sic(con, date(2025, 1, 29), "as_filed") is None
    assert sic(con, date(2026, 4, 7), "as_filed") == 7372                 # from its own zip
    assert sic(con, date(2026, 5, 1), "as_filed") == 7372


def test_c2r2_a_later_unambiguous_edition_resolves_the_conflict(con, tmp_path):
    edition(con, tmp_path, "2025q1_notes", [sub("j", PORCH, "7372", "2025-01-27")], "2026-04-07T13:31:41", "a")
    edition(con, tmp_path, "2025q1_notes", [sub("j", PORCH, "6321", "2025-01-28")], "2026-04-07T13:31:41", "b")
    edition(con, tmp_path, "2025q1_notes", [sub("j", PORCH, "7372", "2025-01-27")], "2026-06-01T13:31:41", "c")
    assert sic(con, date(2026, 5, 15), "as_filed") is None
    assert sic(con, date(2026, 6, 1), "as_filed") == 7372
