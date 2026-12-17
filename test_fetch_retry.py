import io, urllib.error
import ict_alerts as ia


class _R:
    def __init__(self, body): self.b = body
    def read(self): return self.b
    def __enter__(self): return self
    def __exit__(self, *a): return False


def test_connection_reset_is_retried_then_succeeds(monkeypatch):
    monkeypatch.setenv("FETCH_RETRIES", "2")
    calls = {"n": 0}
    def fake(req, timeout=0):
        calls["n"] += 1
        if calls["n"] < 3:
            raise urllib.error.URLError(ConnectionResetError(104, "Connection reset by peer"))
        return _R(b'{"ok": 1}')
    monkeypatch.setattr(ia.urllib.request, "urlopen", fake)
    monkeypatch.setattr(ia.time, "sleep", lambda s: None)
    assert ia.fetch_json("http://x") == {"ok": 1} and calls["n"] == 3


def test_gives_up_after_the_retries(monkeypatch):
    monkeypatch.setenv("FETCH_RETRIES", "2")
    calls = {"n": 0}
    def fake(req, timeout=0):
        calls["n"] += 1
        raise ConnectionResetError(104, "reset")
    monkeypatch.setattr(ia.urllib.request, "urlopen", fake)
    monkeypatch.setattr(ia.time, "sleep", lambda s: None)
    try:
        ia.fetch_json("http://x")
        assert False
    except ConnectionResetError:
        pass
    assert calls["n"] == 3


def test_http_errors_are_not_retried(monkeypatch):
    monkeypatch.setenv("FETCH_RETRIES", "2")
    calls = {"n": 0}
    def fake(req, timeout=0):
        calls["n"] += 1
        raise urllib.error.HTTPError("http://x", 404, "Not Found", {}, io.BytesIO(b""))
    monkeypatch.setattr(ia.urllib.request, "urlopen", fake)
    monkeypatch.setattr(ia.time, "sleep", lambda s: None)
    try:
        ia.fetch_json("http://x")
        assert False
    except urllib.error.HTTPError:
        pass
    assert calls["n"] == 1


def test_yahoo_empty_result_gives_a_readable_reason():
    import pytest
    with pytest.raises(ValueError, match="no data"):
        ia.parse_yahoo({"chart": {"result": [], "error": None}})
    with pytest.raises(ValueError, match="Not Found"):
        ia.parse_yahoo({"chart": {"result": None, "error": {"code": "Not Found", "description": "No data found, symbol may be delisted"}}})
