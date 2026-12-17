"""teach_server: a bad Content-Length, fps or audio gets a 400 with a short message, never an unhandled exception.

Run with pytest. cv2 / cv_teach are stubbed (not needed here); the handler runs in a real local HTTP server."""
import base64
import http.client
import json
import subprocess
import sys
import threading
import types
from http.server import ThreadingHTTPServer
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent


@pytest.fixture(scope="module")
def ts():
    saved = {k: sys.modules.get(k) for k in ("cv2", "cv_teach")}
    sys.modules.setdefault("cv2", types.ModuleType("cv2"))
    sys.modules["cv_teach"] = types.ModuleType("cv_teach")
    sys.path.insert(0, str(HERE))
    import teach_server
    yield teach_server
    sys.path.remove(str(HERE))
    for k, v in saved.items():
        if v is None:
            sys.modules.pop(k, None)
        else:
            sys.modules[k] = v
    sys.modules.pop("teach_server", None)


@pytest.fixture
def server(ts, monkeypatch):
    monkeypatch.delenv("MOTIQ_SESSION_TOKEN", raising=False)
    learned = []
    monkeypatch.setattr(ts.Handler, "_learn", lambda self, path, goal, tmp: (learned.append(goal), self._send(200, {"ok": True}))[1])
    cmds = []
    import vision.planner.frames as frames
    monkeypatch.setattr(frames, "ffmpeg_exe", lambda: "ffmpeg-stub")
    monkeypatch.setattr(subprocess, "run", lambda cmd, **kw: (cmds.append(cmd), types.SimpleNamespace(returncode=0, stderr=""))[1])
    srv = ThreadingHTTPServer(("127.0.0.1", 0), ts.Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    srv.learned, srv.cmds = learned, cmds
    yield srv
    srv.shutdown()
    srv.server_close()


def post(srv, path, body=b"", headers=None):
    c = http.client.HTTPConnection("127.0.0.1", srv.server_address[1], timeout=5)
    c.putrequest("POST", path)
    for k, v in (headers or {}).items():
        c.putheader(k, v)
    if "Content-Length" not in (headers or {}):
        c.putheader("Content-Length", str(len(body)))
    c.endheaders(body)
    r = c.getresponse()
    data = r.read()
    c.close()
    return r.status, json.loads(data)


def frames_body(**kw):
    jpg = base64.b64encode(b"\xff\xd8jpeg").decode()
    return json.dumps({"frames": [jpg, jpg], **kw}).encode()


@pytest.mark.parametrize("path", ["/voice_key", "/skills", "/teach_frames", "/teach"])
@pytest.mark.parametrize("bad", ["abc", "1.5", "0x10", "12 34", "--1"])
def test_bad_content_length_is_400(server, path, bad):
    status, out = post(server, path, b"{}", {"Content-Length": bad})
    assert status == 400 and out["ok"] is False and "Content-Length" in out["error"]


@pytest.mark.parametrize("path", ["/voice_key", "/skills", "/teach_frames", "/teach"])
def test_negative_and_zero_content_length_still_400(server, path):
    for n in ("-5", "0"):
        status, out = post(server, path, b"", {"Content-Length": n})
        assert status == 400 and out["ok"] is False


@pytest.mark.parametrize("fps", ["abc", "", [], {}, True])
def test_bad_fps_is_400(server, fps):
    body = json.loads(frames_body())
    body["fps"] = fps
    raw = json.dumps(body).encode()
    status, out = post(server, "/teach_frames", raw)
    assert status == 400 and out["ok"] is False
    assert server.cmds == []


@pytest.mark.parametrize("audio", ["!!not base64!!", "abc", "a" * 5])
def test_bad_audio_is_400(server, audio):
    status, out = post(server, "/teach_frames", frames_body(audio=audio))
    assert status == 400 and out["ok"] is False
    assert server.cmds == []


@pytest.mark.parametrize("raw", [b"[]", b"5", b"null", b'"x"', b"{", b'{"frames": 5}', b'{"frames": [1, 2]}'])
def test_bad_body_shapes_are_400(server, raw):
    status, out = post(server, "/teach_frames", raw)
    assert status == 400 and out["ok"] is False


def test_goal_must_be_text(server):
    status, out = post(server, "/teach_frames", frames_body(goal=5))
    assert status == 400 and out["ok"] is False


def test_good_requests_still_work(server):
    status, out = post(server, "/teach_frames", frames_body(fps=10, goal=" stack ",
                                                           audio=base64.b64encode(b"snd").decode()))
    assert status == 200 and out["ok"] is True
    cmd = server.cmds[-1]
    assert cmd[cmd.index("-framerate") + 1] == "10"
    assert any(str(p).endswith(".m4a") for p in cmd)
    assert server.learned[-1] == "stack"


def test_fps_zero_is_kept_then_clamped_and_missing_is_default(server):
    post(server, "/teach_frames", frames_body(fps=0))
    post(server, "/teach_frames", frames_body())
    post(server, "/teach_frames", frames_body(fps=None))
    post(server, "/teach_frames", frames_body(fps=999))
    rates = [c[c.index("-framerate") + 1] for c in server.cmds]
    assert rates == ["0.5", "5", "5", "30"]


def test_stress_many_bad_requests_server_stays_up(server):
    for i in range(150):
        status, _ = post(server, "/teach_frames", frames_body(audio="%%%"))
        assert status == 400
        status, _ = post(server, "/skills", b"{}", {"Content-Length": "x" * (i % 7 + 1)})
        assert status == 400
    assert post(server, "/teach_frames", frames_body())[0] == 200
