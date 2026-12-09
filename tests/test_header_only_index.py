"""A header-only form.idx for a quarter that has ended is not that quarter's index.

Live fact (2026-12-05, edgar-obsidian-quant-checks/nt8k-live/2012-empty.out): since SEC's
regeneration that morning (Last-Modified 07:13 GMT), 2012q2, 2012q3 and 2012q4 form.idx, form.gz
and company.gz are header only: 0 lines, "Last Data Received: June 30, 2012". 2012q1 is whole
(309,519 lines). Read as 0 lines, the weekend 13dg load deleted those quarters' sched13_index
rows. A quarter that has ended lists filings (EDGAR takes thousands a day), so such a body
raises and changes nothing, as an HTML error page does. A quarter still running may list none
yet, and is read as before.
"""
from datetime import date, datetime

import pytest

from src.db.schema import connect
from src.ingestion import form144, form4_sources, sched13
from src.ingestion import nt8k_index as nx
from tests.test_m12_13dg import form_idx, idx_line
from tests.test_m13_nt8k_index import gz, headers

HEADER_ONLY = form_idx([]).removesuffix("\n")  # header, rule and its newline: SEC's 2012q2 bytes
AFTER = datetime(2026, 12, 5, 8, 8)           # the weekend 13dg load read 2012q2 then


@pytest.fixture
def con():
    return connect(":memory:")


def kept(con, table: str) -> list:
    return con.execute(f"SELECT * FROM {table} ORDER BY ALL").fetchall()


@pytest.mark.parametrize("mod, form", [(sched13, "SC 13D"), (form144, "144")])
def test_a_header_only_index_of_an_ended_quarter_changes_nothing(con, mod, form):
    p = mod.SOURCE.prefix
    line = idx_line(form, "ACME CORP", 1_000_001, date(2012, 5, 1), "0001000001-12-000001")
    assert mod.load_index(con, "2012q2", form_idx([line], through=date(2012, 6, 29)), now=AFTER) == 1
    before = kept(con, f"{p}_index"), kept(con, f"{p}_quarters")
    with pytest.raises(ValueError, match="2012q2: the form.idx lists no filing"):
        mod.load_index(con, "2012q2", HEADER_ONLY, now=AFTER)
    assert (kept(con, f"{p}_index"), kept(con, f"{p}_quarters")) == before


def test_a_header_only_form4_index_of_an_ended_quarter_changes_nothing(con):
    line = idx_line("4", "ACME CORP", 1_000_001, date(2012, 5, 1), "0001000001-12-000001")
    assert form4_sources.load_index(con, "2012q2", form_idx([line]), now=AFTER) == 1
    before = kept(con, "form4_index"), kept(con, "form4_quarters")
    with pytest.raises(ValueError, match="2012q2: the form.idx lists no filing"):
        form4_sources.load_index(con, "2012q2", HEADER_ONLY, now=AFTER)
    assert (kept(con, "form4_index"), kept(con, "form4_quarters")) == before


def test_a_header_only_form_gz_of_an_ended_quarter_changes_nothing(con):
    line = idx_line("8-K", "ACME CORP", 1_000_001, date(2012, 5, 1), "0001000001-12-000001")
    good = gz(form_idx([line], through=date(2012, 6, 29)))
    assert nx.load_quarter(con, "2012q2", good, headers(good), AFTER) == 1
    before = kept(con, "nt8k_index"), kept(con, "nt8k_quarters")
    empty = gz(HEADER_ONLY)
    with pytest.raises(nx.BadIndex, match="2012q2: the form.idx lists no filing"):
        nx.load_quarter(con, "2012q2", empty, headers(empty), AFTER)
    assert (kept(con, "nt8k_index"), kept(con, "nt8k_quarters")) == before


def test_a_quarter_still_running_may_list_nothing_yet(con):
    """Read on its first day, before EDGAR's first nightly index: 0 lines, covering none of it."""
    first_day = datetime(2026, 10, 1, 6, 0)
    assert sched13.load_index(con, "2026q4", HEADER_ONLY, now=first_day) == 0
    assert kept(con, "sched13_quarters") == [("2026q4", 0, datetime(2026, 10, 1))]
    raw = gz(HEADER_ONLY)
    assert nx.load_quarter(con, "2026q4", raw, headers(raw), first_day) == 0
    assert con.execute("SELECT indexed_at FROM nt8k_quarters").fetchall() == [(datetime(2026, 10, 1),)]


def test_ingest_13dg_keeps_going_past_a_refused_quarter_and_fails_at_the_end(con, monkeypatch, capsys):
    """One refused quarter no longer stops the others or the filing fetch; the run still fails."""
    from types import SimpleNamespace

    from src import cli
    line = idx_line("SC 13D", "ACME CORP", 1_000_001, date(2024, 8, 1), "0001000001-24-000001")

    class Client:
        def get_exact(self, url):
            assert url.endswith("form.gz")
            raw = gz(HEADER_ONLY if "QTR2" in url else form_idx([line]))
            return raw, headers(raw)

        def get(self, url):          # the daily-index rebuild finds no daily file either
            assert url.endswith("/daily-index/2024/QTR2/index.json"), url
            return b'{"directory": {"item": []}}'
    monkeypatch.setattr(cli, "_client", Client)
    with pytest.raises(RuntimeError, match="13dg: 1 quarters failed: 2024q2"):
        cli.ingest_13dg(con, SimpleNamespace(since="2024q2", until="2024q3", limit=None))
    out = capsys.readouterr().out
    assert "13dg 2024q2: FAILED, earlier lines kept: 2024q2: no daily form file for 2024-04-01" in out
    assert "13dg 2024q3: index, 1 lines" in out and "13dg: 0 filings loaded" in out
