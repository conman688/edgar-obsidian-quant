"""Rate-limited SEC HTTP client shared by every ingestion job."""
from __future__ import annotations

import hashlib
import json
import os
import re
import threading
import time
from pathlib import Path

import requests

# Whole-file attempts in download(). A break mid-body restarts the file from byte 0.
DOWNLOAD_ATTEMPTS = 3
# Failures while reading a streamed body: urllib3 read timeouts surface as ConnectionError,
# a peer hanging up mid-file as ChunkedEncodingError.
_BODY_ERRORS = (requests.ConnectionError, requests.Timeout, requests.exceptions.ChunkedEncodingError)
# Server errors retried with the same back-off: the 2026-12-05 weekend 13dg load lost 320 filings
# to one 502 or 504 each (177 504, 143 502). 503 is SEC's throttle and counted as such.
_SERVER_ERRORS = (500, 502, 504)


class TruncatedDownload(IOError):
    """The body ended before its Content-Length."""


class Throttled(RuntimeError):
    """SEC answered 403/429/503 on every attempt (its fair-access refusal)."""


class SecClient:
    """Process-wide token bucket. SEC fair access caps at 10 req/s; we stay at 8."""

    def __init__(self, user_agent: str, rate_per_s: float = 8.0):
        if "@" not in user_agent:
            raise ValueError("SEC User-Agent must include a contact email")
        self._session = requests.Session()
        self._session.headers.update({"User-Agent": user_agent, "Accept-Encoding": "gzip, deflate"})
        self._interval = 1.0 / rate_per_s
        self._lock = threading.Lock()
        self._next = 0.0
        self.throttled = 0          # 403/429/503 responses, for the health report
        self.dropped = 0            # connections SEC closed or timed out, and 500/502/504; retried
        self.timeout = 60           # seconds, for the connect and for each read

    def _send(self, url: str, headers: dict | None = None, stream: bool = False,
              retries: int = 5, timeout: float | None = None) -> requests.Response:
        for attempt in range(retries):
            with self._lock:
                wait = self._next - time.monotonic()
                if wait > 0:
                    time.sleep(wait)
                self._next = max(self._next, time.monotonic()) + self._interval
            try:
                r = self._session.get(url, headers=headers, stream=stream,
                                      timeout=self.timeout if timeout is None else min(timeout, self.timeout))
            except _BODY_ERRORS:
                # One dropped connection killed the first live weekly run (RemoteDisconnected).
                # Without stream=True the body is read here too, so a mid-body hangup lands here.
                self.dropped += 1
                if attempt == retries - 1:
                    raise
                time.sleep(min(60, 2 ** attempt * 5))
                continue
            if r.status_code == 403 and _no_such_file(r):
                # A file the Archives do not hold: S3 answers 403 AccessDenied, not 404 (SEC's daily
                # form.20261207.idx, never published, 2026-12-12). Not a refusal: no retry, no count.
                r.close()
                raise requests.HTTPError(f"403 AccessDenied (no such file): {url}", response=r)
            if r.status_code in (403, 429, 503):
                self.throttled += 1
                r.close()
                if attempt < retries - 1:               # no wait when no attempt is left (M12-11 C6)
                    time.sleep(min(60, 2 ** attempt * 5))  # SEC 403 = throttled; back off hard
                continue
            if r.status_code in _SERVER_ERRORS and attempt < retries - 1:
                # A gateway error at SEC's edge, not a refusal: retried like a dropped connection.
                # On the last attempt it raises below as an HTTPError (one failed request), never
                # Throttled, which stops a whole facts phase.
                self.dropped += 1
                r.close()
                time.sleep(min(60, 2 ** attempt * 5))
                continue
            if r.status_code in _SERVER_ERRORS:
                self.dropped += 1
            if r.status_code != 304:
                r.raise_for_status()
            return r
        raise Throttled(f"SEC throttled after {retries} attempts: {url}")

    def get(self, url: str, retries: int = 5, timeout: float | None = None) -> bytes:
        """`timeout` bounds the whole call (M12-11, Codex C6): the request runs in a daemon thread
        and the call returns, or raises TimeoutError, by `timeout` seconds after it starts, whether
        the time goes on the connect, the headers or the body. An abandoned request keeps its
        socket timeouts (each wait at most `timeout`) and ends on its own; its result is dropped."""
        if timeout is None:
            return self._send(url, retries=retries).content
        end = time.monotonic() + timeout
        box: dict = {}

        def work() -> None:
            try:
                box["body"] = self._read_until(url, retries, timeout, end)
            except BaseException as e:                       # noqa: BLE001 - handed to the caller
                box["error"] = e
        t = threading.Thread(target=work, daemon=True, name="sec-get")
        t.start()
        t.join(max(0.0, end - time.monotonic()))
        if t.is_alive():
            raise TimeoutError(f"SEC response not complete within {timeout:.2f} s: {url}")
        if "error" in box:
            raise box["error"]
        return box["body"]

    def get_exact(self, url: str, retries: int = 5) -> tuple[bytes, dict]:
        """The body as sent, never content-decoded, with the response headers: for a caller that
        proves the body whole itself (its Content-Length, its own checksum)."""
        r = self._send(url, retries=retries, stream=True)
        with r:
            return r.raw.read(decode_content=False), dict(r.headers)

    def _read_until(self, url: str, retries: int, timeout: float, end: float) -> bytes:
        r = self._send(url, retries=retries, timeout=timeout, stream=True)
        body = []
        with r:
            while True:
                # read1: whatever has arrived (at most 64 KiB), so a slow body is checked as it drips.
                chunk = r.raw.read1(1 << 16, decode_content=True)
                if not chunk:
                    break
                body.append(chunk)
                if time.monotonic() > end:
                    raise TimeoutError(f"SEC response not complete within {timeout:.2f} s: {url}")
        return b"".join(body)

    def download(self, url: str, dest: Path, force: bool = False) -> dict:
        """Stream `url` to `dest` with a conditional GET. Returns the file's metadata.

        Metadata (ETag, Last-Modified, sha256) lives in `<dest>.meta.json` and outlives
        the file, so raw zips can be deleted after loading and still be skipped next
        run. `changed` is False when the server answered 304 Not Modified.
        `force` skips the conditional headers, for when the local copy is gone.
        """
        meta_path = dest.with_name(dest.name + ".meta.json")
        old = {} if force else _cached_meta(meta_path)
        headers = {}
        if _usable_validator(old.get("etag")):
            headers["If-None-Match"] = old["etag"]
        if _usable_validator(old.get("last_modified")):
            headers["If-Modified-Since"] = old["last_modified"]
        dest.parent.mkdir(parents=True, exist_ok=True)
        tmp = dest.with_name(dest.name + ".part")
        for attempt in range(DOWNLOAD_ATTEMPTS):
            r = self._send(url, headers=headers, stream=True)
            if r.status_code == 304:
                r.close()
                return {**old, "changed": False, "path": None}
            sha, n = hashlib.sha256(), 0
            try:
                with r, open(tmp, "wb") as f:
                    for chunk in r.iter_content(chunk_size=1 << 20):
                        f.write(chunk)
                        sha.update(chunk)
                        n += len(chunk)
                expected = r.headers.get("Content-Length")
                if expected and not r.headers.get("Content-Encoding") and int(expected) != n:
                    raise TruncatedDownload(f"truncated download {url}: {n} of {expected} bytes")
                break
            except (*_BODY_ERRORS, TruncatedDownload):
                # A stalled or broken body (the 2026-11-29 FSN ReadTimeout) is fetched again.
                tmp.unlink(missing_ok=True)
                self.dropped += 1
                if attempt == DOWNLOAD_ATTEMPTS - 1:
                    raise
                time.sleep(min(60, 2 ** attempt * 5))
        os.replace(tmp, dest)
        meta = {"url": url, "etag": r.headers.get("ETag"), "last_modified": r.headers.get("Last-Modified"),
                "sha256": sha.hexdigest(), "bytes": n}
        meta_path.write_text(json.dumps(meta, indent=2))
        return {**meta, "changed": True, "path": str(dest)}


def _no_such_file(r: requests.Response) -> bool:
    """S3's own AccessDenied error document, which the Archives send for a key they do not hold.
    SEC's fair-access refusal is an HTML page, so it stays a throttle."""
    head = r.content[:512]
    return head.lstrip().startswith(b"<?xml") and b"<Code>AccessDenied</Code>" in head


def _cached_meta(meta_path: Path) -> dict:
    """The last download's metadata, or {} when it is missing or unusable (review M12-B9 C3).

    It is only a hint for the conditional GET: without it the file is fetched in full and the
    response writes fresh metadata, so a damaged sidecar cannot stop a scheduled run.
    """
    try:
        meta = json.loads(meta_path.read_text())
    except (OSError, ValueError):
        return {}
    return meta if isinstance(meta, dict) else {}


# An ETag or HTTP-date as SEC sends them: visible ASCII and spaces, no leading space, no CR/LF.
_VALIDATOR = re.compile(r"[\x21-\x7e][\x20-\x7e]*")


def _usable_validator(v) -> bool:
    """A cached ETag/Last-Modified that is safe to send back (re-check C2): requests raises
    InvalidHeader on leading whitespace or CR/LF before any request goes out."""
    return isinstance(v, str) and _VALIDATOR.fullmatch(v) is not None


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()
