"""A bulk download that breaks mid-body is fetched again, not left to the next run.

The 2026-11-29 FSN ingest died on urllib3 ReadTimeoutError inside iter_content: _send retries
dropped connections only while waiting for headers, so a stall in the body killed the run.
"""
import http.server
import threading

import pytest

from src.ingestion import sec
from src.ingestion.sec import SecClient

BODY = b"z" * 200_000


def serve(fail_first: int, mode: str):
    """Serve BODY; the first `fail_first` requests send half of it, then stall or hang up."""
    state = {"n": 0}

    class H(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a, **k):
            pass

        def do_GET(self):
            state["n"] += 1
            self.send_response(200)
            self.send_header("Content-Length", str(len(BODY)))
            self.send_header("Last-Modified", "Mon, 02 Nov 2026 10:00:00 GMT")
            self.end_headers()
            if state["n"] <= fail_first:
                self.wfile.write(BODY[: len(BODY) // 2])
                self.wfile.flush()
                if mode == "stall":
                    # Longer than the client's read timeout. Not time.sleep: no_backoff patches
                    # the shared time module, which would end the stall at once (review C1).
                    threading.Event().wait(1.5)
                self.close_connection = True
                return
            self.wfile.write(BODY)

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    srv.daemon_threads = True
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, state, f"http://127.0.0.1:{srv.server_address[1]}/sub.zip"


@pytest.fixture(autouse=True)
def no_backoff(monkeypatch):
    monkeypatch.setattr(sec.time, "sleep", lambda s: None)


def client():
    c = SecClient("test test@example.com", rate_per_s=1000)
    c.timeout = 0.5
    return c


@pytest.mark.parametrize("mode", ["stall", "hangup"])
def test_body_failure_is_retried(tmp_path, mode):
    srv, state, url = serve(fail_first=1, mode=mode)
    try:
        c = client()
        dest = tmp_path / "raw" / "sub.zip"
        got = c.download(url, dest)
        assert got["changed"] and got["bytes"] == len(BODY) and dest.read_bytes() == BODY
        assert state["n"] == 2 and c.dropped == 1
        assert not list(dest.parent.glob("*.part"))
    finally:
        srv.shutdown()


def test_body_failure_gives_up_and_leaves_nothing(tmp_path):
    srv, state, url = serve(fail_first=99, mode="hangup")
    try:
        c = client()
        dest = tmp_path / "raw" / "sub.zip"
        with pytest.raises((IOError, ConnectionError)):
            c.download(url, dest)
        assert state["n"] == sec.DOWNLOAD_ATTEMPTS
        assert not dest.exists() and not list(dest.parent.glob("*.part"))
        assert not dest.with_name("sub.zip.meta.json").exists()
    finally:
        srv.shutdown()


@pytest.mark.parametrize("mode", ["stall", "hangup"])
def test_get_body_failure_is_retried(mode):
    srv, state, url = serve(fail_first=1, mode=mode)
    try:
        c = client()
        assert c.get(url) == BODY
        assert state["n"] == 2 and c.dropped == 1
    finally:
        srv.shutdown()


def test_stall_is_a_read_timeout_and_hangup_is_not(tmp_path):
    """Review C1: the stall mode must really stall. A read timeout and a hangup are different
    errors, so each branch of the retry is exercised on its own."""
    import requests
    for mode, want in (("stall", "Read timed out"), ("hangup", "IncompleteRead")):
        srv, state, url = serve(fail_first=99, mode=mode)
        try:
            with pytest.raises(requests.RequestException) as e:
                client().download(url, tmp_path / mode / "sub.zip")
            assert want in str(e.value), (mode, repr(e.value))
            assert isinstance(e.value, requests.ConnectionError) == (mode == "stall")
            with pytest.raises(requests.RequestException) as e:
                client().get(url)
            assert want in str(e.value), (mode, repr(e.value))
        finally:
            srv.shutdown()


@pytest.mark.parametrize("cached", ["[]", "{unterminated", '"text"', '{"etag": 5, "last_modified": []}', "",
                                    # re-check C2: valid JSON strings that are not valid header values
                                    '{"etag": " x"}', '{"etag": "a\\nb"}', '{"last_modified": "Mon\\r, 02 Nov"}',
                                    '{"etag": "caf\\u00e9"}'])
def test_unusable_cached_metadata_is_ignored(tmp_path, cached):
    """#51 re-check C3: a malformed .meta.json must not stop the scheduled fetch. The cache is
    only a hint for the conditional GET; the full response writes fresh metadata."""
    import json
    srv, state, url = serve(fail_first=0, mode="hangup")
    try:
        dest = tmp_path / "raw" / "sub.zip"
        dest.parent.mkdir(parents=True)
        dest.with_name("sub.zip.meta.json").write_text(cached)
        got = client().download(url, dest)
        assert got["changed"] and dest.read_bytes() == BODY and state["n"] == 1
        meta = json.loads(dest.with_name("sub.zip.meta.json").read_text())
        assert meta["sha256"] == got["sha256"] and meta["last_modified"] == "Mon, 02 Nov 2026 10:00:00 GMT"
    finally:
        srv.shutdown()
