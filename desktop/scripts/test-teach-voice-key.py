"""Teach accepts a voice key on the running process. The process stays up."""
from __future__ import annotations

import json
import os
import sys
import threading
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "computer-vision"))
sys.path.insert(0, str(ROOT / "computer-vision-to-app"))

os.environ["MOTIQ_SESSION_TOKEN"] = "session-test"
os.environ["XAI_API_KEY"] = "blocked-before-import"
os.environ["GROK_MOCK"] = "1"

import teach_server  # noqa: E402
from http.server import ThreadingHTTPServer  # noqa: E402


def post(port: int, path: str, body: dict, session: str | None) -> tuple[int, dict]:
    data = json.dumps(body).encode()
    headers = {"Content-Type": "application/json"}
    if session is not None:
        headers["X-Motiq-Session"] = session
    req = urllib.request.Request(f"http://127.0.0.1:{port}{path}", data=data, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=5) as res:
            return res.status, json.loads(res.read().decode())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read().decode())


def get(port: int, path: str) -> tuple[int, dict]:
    with urllib.request.urlopen(f"http://127.0.0.1:{port}{path}", timeout=5) as res:
        return res.status, json.loads(res.read().decode())


def main() -> None:
    secret = "xai-teach-test-key"
    teach_server.apply_voice_key("")
    assert teach_server.GROK.is_mock is True
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), teach_server.Handler)
    port = httpd.server_address[1]
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    try:
        status, body = post(port, "/voice_key", {"key": secret}, None)
        assert status == 401, body
        assert teach_server.GROK.is_mock is True
        assert secret not in json.dumps(body)

        status, body = post(port, "/voice_key", {"key": secret}, "wrong")
        assert status == 401, body
        assert teach_server.GROK.is_mock is True

        status, body = post(port, "/voice_key", {"key": secret}, "session-test")
        assert status == 200, body
        assert body["mock"] is False
        assert teach_server.GROK.is_mock is False
        assert secret not in json.dumps(body)
        assert thread.is_alive()

        health, health_body = get(port, "/health")
        assert health == 200 and health_body["mock"] is False

        status, body = post(port, "/skills", {"nope": True}, None)
        assert status == 401, body
        status, body = post(port, "/skills", {"nope": True}, "wrong")
        assert status == 401, body
        status, body = post(port, "/skills", {"nope": True}, "session-test")
        assert status == 400, body
        teach = urllib.request.Request(
            f"http://127.0.0.1:{port}/teach", data=b"", headers={"Content-Type": "video/mp4"}, method="POST")
        try:
            urllib.request.urlopen(teach, timeout=5)
            raise AssertionError("teach without a session was accepted")
        except urllib.error.HTTPError as e:
            assert e.code == 401, e.code
        health, _ = get(port, "/health")
        assert health == 200

        status, body = post(port, "/voice_key", {"key": ""}, "session-test")
        assert status == 200 and body["mock"] is True
        assert teach_server.GROK.is_mock is True
        health, health_body = get(port, "/health")
        assert health_body["mock"] is True
    finally:
        httpd.shutdown()
    print("teach voice key ok")


if __name__ == "__main__":
    main()
