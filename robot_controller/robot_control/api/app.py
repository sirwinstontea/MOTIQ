"""Optional FastAPI transport.

By default it binds to 127.0.0.1 only, with no authentication. Binding to another
address (e.g. 0.0.0.0 in a container) is refused by the CLI unless
ROBOT_API_PASSWORD is set. Every route except /health then requires HTTP Basic
auth (the browser prompts once for the dashboard) or ``Authorization: Bearer <password>``.
Health means "the process is up", not "safe to move".
"""
from __future__ import annotations

import asyncio
import base64
import binascii
import hmac
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse
from pydantic import BaseModel, ConfigDict

from ..action_registry import tool_specs
from ..models import ErrorCode, RobotControlError
from ..task_executor import TaskExecutor
from ..simulation_scenes import SimulationScenes


class StationChoice(BaseModel):
    model_config = ConfigDict(extra="forbid")
    scene: str
    revision: str
    robot: str | None = None

_HTTP = {ErrorCode.BUSY: 409, ErrorCode.FAULT_LATCHED: 409, ErrorCode.DUPLICATE_TASK: 409,
         ErrorCode.UNKNOWN_ID: 404, ErrorCode.VALIDATION_ERROR: 422, ErrorCode.UNKNOWN_ACTION: 422}


def _authorized(header: str, user: str, password: str) -> bool:
    scheme, _, value = header.partition(" ")
    scheme = scheme.lower()
    if scheme == "bearer":
        return hmac.compare_digest(value.strip().encode(), password.encode())
    if scheme == "basic":
        try:
            u, sep, p = base64.b64decode(value.strip(), validate=True).decode("utf-8").partition(":")
        except (binascii.Error, UnicodeDecodeError):
            return False
        ok_user = hmac.compare_digest(u.encode(), user.encode())
        ok_pass = hmac.compare_digest(p.encode(), password.encode())
        return bool(sep) and ok_user and ok_pass
    return False


def create_app(ex: TaskExecutor, *, auth: tuple[str, str] | None = None, stations: SimulationScenes | None = None) -> FastAPI:
    """``auth=(user, password)`` protects every route except /health."""
    app = FastAPI(title="robot_control (simulation only)", version="0.1.0")
    if ex.c.backend_name == "robodk_sim":
        stations = stations or SimulationScenes(ex)
        ex = stations.current
    if stations:
        # RoboDK item lookups and collision queries depend on a global active station.
        # Drain in-flight requests before opening a file, and reject overlapping commands.
        changing = False
        requests = 0
        drained = asyncio.Event()
        drained.set()

        @app.middleware("http")
        async def station_access(request: Request, call_next):
            nonlocal changing, requests
            if changing:
                if request.url.path == "/health" and request.method == "GET":
                    return JSONResponse({**health(), "scene_changing": True})
                return JSONResponse({"error": {"message": "station change in progress"}}, status_code=409)
            if request.method == "POST" and request.url.path.startswith(("/simulation/scenes/", "/simulation/desktop/")):
                if ex.task_active:
                    return JSONResponse({"error": {"message": "a robot task is running"}}, status_code=409)
                changing = True
                try:
                    await drained.wait()
                    return await call_next(request)
                finally:
                    changing = False
            requests += 1
            drained.clear()
            try:
                return await call_next(request)
            finally:
                requests -= 1
                if not requests:
                    drained.set()

    @app.get("/simulation/scenes")
    def station_list():
        if not stations:
            raise HTTPException(409, "scene selection requires RoboDK simulation")
        return {**stations.listing(), "scene_config": ex.scene.cfg.model_dump(mode="json")}

    @app.post("/simulation/desktop/{action}")
    def desktop_change(action: Literal["open", "close"], request: Request):
        nonlocal ex
        if not stations or not stations.desktop or not request.client or request.client.host not in ("127.0.0.1", "::1"):
            raise HTTPException(403, "RoboDK desktop controls require the local Windows launcher")
        try:
            if action == "open":
                stations.open_desktop()
                message = "RoboDK connected."
            else:
                message = stations.close_desktop()
        except RobotControlError:
            raise
        except Exception as e:
            raise HTTPException(409, f"Could not {action} RoboDK: {e}") from e
        finally:
            ex = stations.current
        return {**station_list(), "message": message}

    @app.post("/simulation/scenes/{action}")
    def station_change(action: Literal["inspect", "connect", "reset"], choice: StationChoice, request: Request):
        nonlocal ex
        if not stations or not request.client or request.client.host not in ("127.0.0.1", "::1"):
            raise HTTPException(403, "scene changes require the local RoboDK simulation")
        try:
            result = stations.change(action, choice.scene, choice.robot, choice.revision)
        except RobotControlError:
            raise
        except Exception as e:
            raise HTTPException(409, f"Could not load station: {e}") from e
        finally:
            ex = stations.current
        if action != "inspect":
            result["scene_config"] = ex.scene.cfg.model_dump(mode="json")
        return result

    if auth:
        user, password = auth

        @app.middleware("http")
        async def _require_auth(request: Request, call_next):
            if request.url.path == "/health" or _authorized(request.headers.get("authorization", ""), user, password):
                return await call_next(request)
            return JSONResponse(status_code=401,
                                content={"error": {"code": "UNAUTHORIZED", "message": "credentials required",
                                                   "recoverable": True}},
                                headers={"WWW-Authenticate": 'Basic realm="robot_control", charset="UTF-8"'})

    @app.exception_handler(RobotControlError)
    async def _err(_req: Request, e: RobotControlError):
        return JSONResponse(status_code=_HTTP.get(e.code, 400),
                            content={"error": {"code": e.code.value, "message": e.message, "recoverable": e.recoverable}})

    @app.get("/health")
    def health():
        return {"process": "ok", "backend": ex.c.backend_name, "executor_state": ex.state.value,
                "model": ex.robot_cfg.model, "dof": ex.robot_cfg.dof,
                "simulation": ex.c.backend_name in ("mock", "robodk_sim", "ursim_sync"),
                "task_active": ex.task_active, "speed_percent": ex.speed_percent,
                "workspace": ex.safety_cfg.workspace.model_dump(mode="json"),
                "scene_revision": stations.revision if stations else None,
                "robodk_desktop": stations.desktop_status() if stations else None,
                "note": "health is not a claim of physical motion readiness"}

    @app.get("/", response_class=HTMLResponse)
    def dashboard():
        return (Path(__file__).with_name("dashboard.html")).read_text(encoding="utf-8")

    @app.get("/status")
    def status():
        """Live: what the robot is doing now, what is next, where it is."""
        return ex.live_status()

    @app.get("/robot/state")
    def robot_state():
        return ex.robot_state()

    @app.get("/scene")
    def scene():
        return ex.scene_snapshot()

    @app.get("/scene/placement")
    def placement(object_id: str, destination_id: str):
        ex.scene.object(object_id)
        ex.scene.destination(destination_id)
        if ex.c.backend_name != "robodk_sim":
            raise RobotControlError(ErrorCode.UNSUPPORTED, "live placement verification requires RoboDK simulation")
        return ex.c.verify_placement(object_id, destination_id)

    @app.get("/tools")
    def tools():
        return tool_specs()

    @app.post("/tasks", status_code=202)
    async def submit(request: Request):
        try:
            body = await request.body()
        except Exception:
            raise HTTPException(400, "unreadable body")
        st = ex.submit(body.decode("utf-8"))
        return st.model_dump(mode="json", exclude={"events"})

    @app.get("/tasks/{task_id}")
    def task(task_id: str):
        return ex.get_task(task_id).model_dump(mode="json")

    @app.post("/tasks/{task_id}/cancel")
    def cancel(task_id: str):
        return ex.cancel(task_id).model_dump(mode="json", exclude={"events"})

    @app.get("/robot/speed")
    def get_speed():
        return ex.speed_info()

    @app.post("/robot/speed")
    async def set_speed(request: Request):
        """Body: {"percent": 25}. Speed/accel as % of the model maximums; refused (409) while a task runs."""
        try:
            body = await request.json()
        except Exception:
            body = None
        if not isinstance(body, dict) or "percent" not in body:
            raise RobotControlError(ErrorCode.VALIDATION_ERROR, 'body must be {"percent": <number>}')
        return ex.set_speed_percent(body["percent"])

    @app.post("/robot/stop")
    def stop():
        ex.stop_robot()
        return {"requested": "controlled_stop", "note": "software stop request; NOT an emergency stop"}

    @app.post("/operator/reset")
    async def operator_reset(request: Request):
        """Operator clears a latched FAULT/CANCELLED state. Same-PC only; not an AI tool,
        and the LAN bridge never forwards it."""
        if not request.client or request.client.host not in ("127.0.0.1", "::1", "testclient"):
            raise HTTPException(403, "operator reset is only accepted from the robot PC itself")
        try:
            operator = str((await request.json()).get("operator", ""))
        except Exception:
            operator = ""
        ex.reset_fault(operator=operator)
        return {"reset": True, "operator": operator, "executor_state": ex.state.value}

    @app.post("/robot/simulation/reset")
    def simulation_reset(request: Request):
        if not request.client or request.client.host not in ("127.0.0.1", "::1", "testclient"):
            raise HTTPException(403, "simulation reset is accepted only from the local Bridge/operator")
        return ex.reset_simulation_fault()

    return app
