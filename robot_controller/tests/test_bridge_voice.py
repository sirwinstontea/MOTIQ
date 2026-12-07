import os
import sys
from pathlib import Path

import httpx
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "bridge"))
import motiq_bridge as mb
import xai_voice


HEADERS = {"X-Bridge-Key": "test-bridge-key", "Origin": "http://localhost:8081"}


def make_client(*, key=HEADERS["X-Bridge-Key"], host="127.0.0.1", client_host="127.0.0.1"):
    return TestClient(mb.create_app(object(), key), base_url=f"http://{host}:8080", client=(client_host, 51000))


def test_saved_voice_key_survives_restart_and_can_be_deleted(tmp_path, monkeypatch):
    path = tmp_path / ".secrets" / "xai-voice.key"
    monkeypatch.setattr(mb, "VOICE_KEY_FILE", path)
    test_key = "xai-fake-credential-for-testing"
    calls = []

    def xai(request):
        calls.append(request.url.path)
        if request.headers["authorization"] != f"Bearer {test_key}":
            return httpx.Response(401, json={"error": request.headers["authorization"]})
        return httpx.Response(200, json={"value": "temporary-voice-token"})

    async_client = httpx.AsyncClient
    monkeypatch.setattr(xai_voice.httpx, "AsyncClient",
                        lambda **opts: async_client(transport=httpx.MockTransport(xai), **opts))

    with make_client() as first:
        assert first.get("/voice/key", headers=HEADERS).json() == {"configured": False}
        assert first.post("/voice/session", headers=HEADERS).status_code == 404
        saved = first.put("/voice/key", headers=HEADERS, json={"key": test_key})
        assert saved.status_code == 200 and saved.json() == {"configured": True}
        rejected = first.put("/voice/key", headers=HEADERS, json={"key": "bad-test-key"})
        assert rejected.status_code == 422 and "bad-test-key" not in rejected.text
        if os.name == "nt":
            assert test_key.encode() not in path.read_bytes()
        else:
            assert path.stat().st_mode & 0o077 == 0

    with make_client() as restarted:
        assert restarted.get("/voice/key", headers=HEADERS).json() == {"configured": True}
        session = restarted.post("/voice/session", headers=HEADERS)
        assert session.json() == {"value": "temporary-voice-token"}
        assert session.headers["Cache-Control"] == "no-store"
        assert restarted.delete("/voice/key", headers=HEADERS).json() == {"configured": False}
        assert restarted.post("/voice/session", headers=HEADERS).status_code == 404
    assert not path.exists()
    assert calls == ["/v1/realtime/client_secrets"] * 3


def test_voice_routes_require_an_authenticated_local_request():
    with make_client() as local:
        assert local.get("/voice/key").status_code == 401
        remote_origin = {**HEADERS, "Origin": "https://example.test"}
        for method, route in (("GET", "/voice/key"), ("PUT", "/voice/key"),
                              ("DELETE", "/voice/key"), ("POST", "/voice/session")):
            assert local.request(method, route, headers=remote_origin).status_code == 403
    with make_client(client_host="192.0.2.10") as remote:
        assert remote.get("/voice/key", headers=HEADERS).status_code == 403
    with make_client(host="example.test") as wrong_host:
        assert wrong_host.get("/voice/key", headers=HEADERS).status_code == 403
    with make_client(key="") as no_auth:
        assert no_auth.get("/voice/key", headers=HEADERS).status_code == 403
