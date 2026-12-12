"""A file SEC's Archives do not hold answers 403 with S3's AccessDenied XML, not 404, and is not a
throttle (Codex LINE 2026-12-12: the throttling investigation).

Evidence, read 2026-12-12: SEC stopped publishing daily form.YYYYMMDD.idx after Dec 4 (the
QTR4 daily-index listing has company.20261207.idx through company.20261211.idx and no form.* for
those days). form.20261207.idx answered 403 with the body below; company.20261207.idx answered
200 one second later. The client counted each such 403 as a throttle, so the Dec 9, 10 and 11
daily runs reported "SEC throttled 3 requests" and facts-daily stopped "throttled" before it
reached a day that exists.
"""
from __future__ import annotations

import pytest
import requests

from src.ingestion import sec as s
from src.ingestion.sec import SecClient, Throttled

S3_DENIED = (b'<?xml version="1.0" encoding="UTF-8"?>\n<Error><Code>AccessDenied</Code><Message>Access Denied'
             b'</Message><RequestId>TVV9PSJ9SHKE9DX9</RequestId><HostId>/kZREJ...</HostId></Error>')
SEC_REFUSAL = (b"<!DOCTYPE html><html><head><title>SEC.gov | Request Rate Threshold Exceeded</title></head>"
               b"<body><h1>Your Request Originates from an Undeclared Automated Tool</h1></body></html>")


class R:
    def __init__(self, status, body):
        self.status_code, self.content, self.closed = status, body, False

    def close(self):
        self.closed = True

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(f"{self.status_code}", response=self)


def client(monkeypatch, status, body):
    c, calls, slept = SecClient("test test@example.com"), [], []
    c._session.get = lambda url, **k: calls.append(url) or R(status, body)
    monkeypatch.setattr(s.time, "sleep", lambda x: slept.append(x))
    return c, calls, slept


@pytest.mark.parametrize("timeout", [None, 5.0])
def test_a_missing_file_is_not_a_throttle(monkeypatch, timeout):
    c, calls, slept = client(monkeypatch, 403, S3_DENIED)
    url = "https://www.sec.gov/Archives/edgar/daily-index/2026/QTR4/form.20261207.idx"
    with pytest.raises(requests.HTTPError, match="no such file") as e:
        c.get(url, retries=5, timeout=timeout)
    assert not isinstance(e.value, Throttled)
    assert (c.throttled, len(calls), [x for x in slept if x >= 1]) == (0, 1, [])   # one request, no back-off


def test_sec_s_own_refusal_is_still_a_throttle(monkeypatch):
    c, calls, slept = client(monkeypatch, 403, SEC_REFUSAL)
    with pytest.raises(Throttled):
        c.get("https://www.sec.gov/Archives/edgar/daily-index/2026/QTR4/company.20261207.idx", retries=3)
    assert (c.throttled, len(calls), [x for x in slept if x >= 1]) == (3, 3, [5, 10])     # backed off
