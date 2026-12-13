"""Codex review of PR #130, C2 and C3: the shared SEC client keeps its 403 behavior.

S3 answers AccessDenied both for a key it does not hold (when listing is not allowed) and for an
object the caller may not read, so the client cannot tell absence from refusal and does not try:
every 403 stays a throttle, retried and counted, and its body is never read. The daily facts step
avoids the missing December form indexes by reading SEC's company index (facts_daily.INDEX_URL).
"""
from __future__ import annotations

import pytest
import requests

from src.ingestion import sec as s
from src.ingestion.sec import SecClient, Throttled

S3_DENIED = (b'<?xml version="1.0" encoding="UTF-8"?>\n<Error><Code>AccessDenied</Code><Message>Access Denied'
             b'</Message><RequestId>TVV9PSJ9SHKE9DX9</RequestId><HostId>/kZREJ...</HostId></Error>')


class R:
    """A response whose body is S3's AccessDenied, or, `cut`, a body the server drops mid-way."""
    def __init__(self, status, body=b"", cut=False):
        self.status_code, self._body, self.cut, self.closed, self.headers = status, body, cut, False, {}

    @property
    def content(self):
        if self.cut:
            raise requests.exceptions.ChunkedEncodingError("Connection broken: IncompleteRead(5 bytes read)")
        return self._body

    def close(self):
        self.closed = True

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(f"{self.status_code}", response=self)


def client(monkeypatch, *answers):
    c, calls, sent = SecClient("test test@example.com"), [], list(answers)
    c._session.get = lambda url, **k: calls.append(url) or sent.pop(0)
    monkeypatch.setattr(s.time, "sleep", lambda x: None)
    return c, calls


@pytest.mark.parametrize("url", ["https://www.sec.gov/Archives/edgar/data/1234/0000001234-26-000001.txt",
                                 "https://data.sec.gov/api/xbrl/companyfacts/CIK0000001234.json"])
def test_c3_an_s3_access_denied_stays_a_retried_throttle(monkeypatch, url):
    answers = [R(403, S3_DENIED) for _ in range(3)]
    c, calls = client(monkeypatch, *answers)
    with pytest.raises(Throttled):
        c.get(url, retries=3)
    assert (c.throttled, len(calls), all(r.closed for r in answers)) == (3, 3, True)


def test_c2_a_403_whose_body_breaks_is_closed_and_retried(monkeypatch):
    cut, ok = R(403, cut=True), R(200, b"ok")
    c, calls = client(monkeypatch, cut, ok)
    assert c._send("https://www.sec.gov/Archives/x.idx", stream=True, retries=2) is ok
    assert (cut.closed, len(calls), c.throttled) == (True, 2, 1)
