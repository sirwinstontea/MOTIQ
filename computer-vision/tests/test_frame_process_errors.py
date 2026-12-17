"""POST /frame/process: every error path must answer with its JSON error, not raise NameError.

The heavy imports (cv2, the pipeline, the calibration service, the voice tools) are stubbed, so only the route code in
vision/eyes/server/app.py runs."""
from __future__ import annotations

import importlib.util
import sys
import types
from pathlib import Path
from unittest.mock import MagicMock

import pytest
from fastapi import APIRouter
from fastapi.testclient import TestClient

APP_PY = Path(__file__).resolve().parents[1] / "vision" / "eyes" / "server" / "app.py"


def _module(name: str, **attrs) -> types.ModuleType:
    m = types.ModuleType(name)
    m.__path__ = []
    m.__dict__.update(attrs)
    return m


@pytest.fixture
def app_module(monkeypatch):
    class WorkflowError(Exception):
        pass

    cv2 = _module("cv2", IMREAD_COLOR=1, IMWRITE_JPEG_QUALITY=1, imdecode=lambda buf, flag: None)
    stubs = {
        "cv2": cv2,
        "vision": _module("vision"),
        "vision.eyes": _module("vision.eyes"),
        "vision.eyes.server": _module("vision.eyes.server"),
        "vision.eyes.calibration": _module("vision.eyes.calibration"),
        "vision.eyes.verification": _module("vision.eyes.verification"),
        "vision.grok": _module("vision.grok"),
        "vision.grok.voice_tools": _module("vision.grok.voice_tools", TOOLS=[], dispatch=MagicMock()),
        "vision.eyes.calibration.hand_eye": _module(
            "vision.eyes.calibration.hand_eye", DEFAULT_MAX_SPREAD_M=0.0, FIXED_POSE=None, FixedTcp=MagicMock,
            HandEye=MagicMock, aggregate=MagicMock(), board_pose=MagicMock(), is_stationary=MagicMock(),
            look_pose_and_save=MagicMock(), solve_and_save=MagicMock()),
        "vision.eyes.calibration.service": _module(
            "vision.eyes.calibration.service", CalibrationService=MagicMock, WorkflowError=WorkflowError),
        "vision.eyes.calibration.setup_config": _module("vision.eyes.calibration.setup_config", CALIB_DIR=Path(".")),
        "vision.eyes.pipeline": _module("vision.eyes.pipeline", EyePipeline=MagicMock),
        "vision.eyes.server.calibration_api": _module(
            "vision.eyes.server.calibration_api", build_router=lambda getter: APIRouter(),
            require_access=lambda: None, workflow_error_handler=lambda request, exc: None),
        "vision.eyes.verification.verifier": _module(
            "vision.eyes.verification.verifier", verify_action_local=MagicMock()),
    }
    for name, mod in stubs.items():
        monkeypatch.setitem(sys.modules, name, mod)
    spec = importlib.util.spec_from_file_location("vision.eyes.server.app", APP_PY)
    mod = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(sys.modules, "vision.eyes.server.app", mod)
    spec.loader.exec_module(mod)
    return mod


def _client(app_module, nodes: dict) -> TestClient:
    pipeline = MagicMock()
    pipeline.nodes = nodes
    return TestClient(app_module.create_app(pipeline=pipeline, calibration_service=MagicMock()))


def test_no_source_is_503_json(app_module):
    r = _client(app_module, {}).post("/frame/process", content=b"x")
    assert r.status_code == 503
    assert r.json()["ok"] is False


def test_empty_body_is_400_json(app_module):
    r = _client(app_module, {"arm": MagicMock()}).post("/frame/process", content=b"")
    assert r.status_code == 400
    assert r.json() == {"ok": False, "error": "Corpo richiesta vuoto"}


def test_undecodable_image_is_400_json(app_module):
    r = _client(app_module, {"arm": MagicMock()}).post("/frame/process", content=b"not an image")
    assert r.status_code == 400
    assert r.json() == {"ok": False, "error": "Immagine non valida"}


@pytest.mark.parametrize("source", ["arm", "webcam", "nonexistent", ""])
def test_error_paths_for_other_source_names(app_module, source):
    c = _client(app_module, {"arm": MagicMock()})
    for body, status in ((b"", 400), (b"\x00\xff" * 50, 400)):
        r = c.post("/frame/process", params={"source": source}, content=body)
        assert r.status_code == status and r.json()["ok"] is False


def test_stress_many_error_responses(app_module):
    c = _client(app_module, {"arm": MagicMock()})
    for i in range(200):
        r = c.post("/frame/process", content=b"" if i % 2 else bytes([i % 256]) * (i + 1))
        assert r.status_code == 400
