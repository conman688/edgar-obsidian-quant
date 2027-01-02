"""Overlap check: which of the user's holdings share a line of business or depend on the same thing."""
import hashlib

import pytest

from src import cli, config
from src.db.schema import connect
from src.overlap import DRIVERS, overlaps, render

FIRMS = {"DINO": (1, 4610, "Pipe Lines"), "VLO": (2, 2911, "Petroleum Refining"), "LPG": (3, 4412, "Deep Sea Freight"),
         "FRO": (4, 4412, "Deep Sea Freight"), "GIII": (5, 2300, "Apparel"), "AAPL": (6, 3571, "Electronic Computers"),
         "GOOG": (7, 7370, "Computer Services"), "GOOGL": (7, 7370, "Computer Services"), "SPY": (8, None, None),
         "BRK-B": (9, 6331, "Insurance"), "MSFT": (10, 7372, "Prepackaged Software"),
         "TMUS": (11, 4812, "Radiotelephone"), "ZERO": (12, 0, None)}


def fill(con):
    for ticker, (cik, sic, what) in FIRMS.items():
        con.execute("INSERT OR IGNORE INTO companies BY NAME SELECT ? AS cik, ? AS name, CAST(? AS INTEGER) AS sic, "
                    "? AS sic_description, false AS is_financial, false AS is_shell", [cik, f"{ticker} Corp", sic, what])
        con.execute("INSERT INTO tickers BY NAME SELECT ? AS ticker, ? AS cik, 'NYSE' AS exchange, current_date AS fetched_on",
                    [ticker, cik])
    return con


@pytest.fixture
def con():
    return fill(connect(":memory:"))


def test_the_same_line_of_business_is_named(con):
    o = overlaps(con, ["LPG", "FRO", "GIII"])
    assert o["business"] == [("Deep Sea Freight", ["FRO", "LPG"])]
    assert overlaps(con, ["GOOG", "MSFT"])["business"] == [("Computer Services / Prepackaged Software", ["GOOG", "MSFT"])]


def test_companies_in_different_industries_can_depend_on_the_same_thing(con):
    o = overlaps(con, ["DINO", "LPG", "VLO", "GIII"])
    assert o["business"] == [] and ("Oil, gas and fuel prices", ["DINO", "LPG", "VLO"]) in o["drivers"]


def test_a_thing_only_one_holding_depends_on_is_not_an_overlap(con):
    o = overlaps(con, ["DINO", "GIII", "AAPL"])
    assert o["drivers"] == [] and o["alone"] == ["AAPL", "DINO", "GIII"]


def test_two_tickers_of_one_company_are_one_holding(con):
    o = overlaps(con, ["GOOG", "GOOGL", "GIII"])
    assert o["same_company"] == [["GOOG", "GOOGL"]] and o["business"] == [] and o["alone"] == ["GIII", "GOOG"]


def test_what_could_not_be_looked_up_is_said_and_not_called_unlinked(con):
    o = overlaps(con, ["LPG", "SPY", "NOPE"])
    assert o["unknown"] == {"NOPE": "not a ticker the SEC lists", "SPY": "no industry on file, such as a fund"}
    assert o["alone"] == ["LPG"]


def test_an_industry_the_list_does_not_cover_is_said(con):
    text = render(overlaps(con, ["TMUS", "GIII", "ZERO"]))
    assert "- No link found: GIII\n" in text
    assert "- No link found, but the list has nothing on this industry: TMUS" in text
    assert "- Not checked: ZERO (no industry on file" in text


def test_tickers_are_read_as_people_type_them(con):
    assert overlaps(con, ["lpg,", " fro", "LPG", "brk.b"])["industries"].keys() == {"LPG", "FRO", "BRK-B"}


def test_the_answer_shows_each_industry_and_never_claims_independence(con):
    text = render(overlaps(con, ["DINO", "LPG", "GIII", "NOPE"]))
    assert "- Oil, gas and fuel prices: DINO, LPG" in text
    assert "- No link found: GIII" in text and "- Not checked: NOPE (not a ticker the SEC lists)" in text
    assert "- DINO: Pipe Lines (SIC 4610)" in text                       # so a wrong label can be seen
    assert "does not mean they are independent" in text


def test_a_bus_line_does_not_depend_on_drug_approvals():
    """Codex C1: SIC 4100 is local and interurban passenger transport; it was listed under health care."""
    from src.overlap import _drivers
    health = "Drug approvals and what governments and insurers pay for care"
    assert health in _drivers(2834) and health in _drivers(8062) and health not in _drivers(4100)


def test_waste_collection_does_not_depend_on_power_demand():
    from src.overlap import _drivers
    power = "Power demand and regulated rates"
    assert power in _drivers(4911) and power in _drivers(4991) and not any(power in _drivers(s) for s in (4950, 4953, 4955))


def test_the_ranges_are_sic_codes_in_order():
    for name, ranges in DRIVERS.items():
        assert ranges and all(100 <= lo <= hi <= 9999 for lo, hi in ranges), name
        assert list(ranges) == sorted(ranges) and all(a[1] < b[0] for a, b in zip(ranges, ranges[1:])), name


def test_the_command_reads_the_database_and_changes_nothing(tmp_path, monkeypatch, capsys):
    db = tmp_path / "edgar.duckdb"
    fill(connect(str(db))).close()
    monkeypatch.setattr(config, "DB_PATH", db)
    before = hashlib.sha256(db.read_bytes()).hexdigest()
    cli.main(["overlap", "DINO", "LPG"])
    assert "Oil, gas and fuel prices: DINO, LPG" in capsys.readouterr().out
    assert hashlib.sha256(db.read_bytes()).hexdigest() == before
    with pytest.raises(SystemExit, match="two or more"):
        cli.main(["overlap", "DINO"])
