"""ROADMAP item 10, fix 6: 13dg, 144 and Form 4 read each quarter's form.gz as sent (`get_exact`)
and prove it whole with `nt8k_index.verified_text` (Content-Length, the gzip trailer, every line
parsing and dated in the quarter), as `ingest nt8k-index` does.

They read form.idx with content decoding before, which never checks a gzip trailer. A transfer cut
short fails on Content-Length, so the gap left was a short body SEC itself sends. form.idx is
sorted by form, so early forms would still reach the quarter's end and later forms would read as a
known 0.
"""
from datetime import date
from types import SimpleNamespace

import pytest

from src import cli
from src.db.schema import connect
from src.ingestion import form4_sources
from src.ingestion import nt8k_index as nx
from tests.test_m12_13dg import form_idx, idx_line
from tests.test_m13_nt8k_index import gz, headers


@pytest.fixture
def con():
    return connect(":memory:")


def gz_url(q: str) -> str:
    return nx.GZ_URL.format(year=q[:4], n=q[-1])


def cut(raw: bytes) -> bytes:
    """The same stream without its trailer (CRC-32 and length), sent with a matching length."""
    return raw[:-8]


class Client:
    def __init__(self, bodies: dict[str, bytes]):
        self.bodies, self.urls = bodies, []

    def get(self, url: str) -> bytes:
        if url == form4_sources.DATASETS_PAGE:
            return b"<html></html>"
        raise AssertionError(f"read with content decoding: {url}")

    def get_exact(self, url: str) -> tuple[bytes, dict]:
        self.urls.append(url)
        raw = self.bodies[url]
        return raw, headers(raw)


@pytest.mark.parametrize("job, form", [("13dg", "SC 13D"), ("144", "144")])
def test_a_form_gz_cut_short_fails_its_quarter_and_the_others_load(con, monkeypatch, capsys, job, form):
    def body(filed: date, accn: str) -> bytes:
        return gz(form_idx([idx_line(form, "ACME CORP", 1_000_001, filed, accn)]))
    client = Client({gz_url("2024q2"): cut(body(date(2024, 5, 1), "0001000001-24-000002")),
                     gz_url("2024q3"): body(date(2024, 8, 1), "0001000001-24-000001")})
    monkeypatch.setattr(cli, "_client", lambda: client)
    with pytest.raises(RuntimeError, match=f"{job}: 1 quarters failed: 2024q2"):
        cli.INGEST_JOBS[job][0](con, SimpleNamespace(since="2024q2", until="2024q3", limit=None))
    out = capsys.readouterr().out
    assert f"{job} 2024q2: FAILED, earlier lines kept: 2024q2: not a whole gzip stream" in out
    assert f"{job} 2024q3: index, 1 lines" in out
    assert client.urls == [gz_url("2024q2"), gz_url("2024q3")]


def test_a_form4_form_gz_cut_short_fails_the_step_and_keeps_the_quarter(con, monkeypatch):
    q = form4_sources.quarter_of(date.today())
    start = date(int(q[:4]), 3 * int(q[-1]) - 2, 1)
    line = idx_line("4", "ACME CORP", 1_000_001, start, "0001000001-26-000001")
    assert form4_sources.load_index(con, q, form_idx([line])) == 1
    before = con.execute("SELECT * FROM form4_index ORDER BY ALL").fetchall()
    client = Client({gz_url(q): cut(gz(form_idx([line])))})
    monkeypatch.setattr(cli, "_client", lambda: client)
    with pytest.raises(nx.BadIndex, match=f"{q}: not a whole gzip stream"):
        cli.ingest_form4(con, SimpleNamespace(since=q, xml_limit=None, strict=True, keep_raw=False))
    assert con.execute("SELECT * FROM form4_index ORDER BY ALL").fetchall() == before
    assert client.urls == [gz_url(q)]
