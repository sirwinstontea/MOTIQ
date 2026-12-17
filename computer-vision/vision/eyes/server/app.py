"""Server FastAPI per Visione A ("Occhi"):
- Stream video MJPEG con Set-of-Mark (`/stream/{source}`) e raw (`/stream/{source}/raw`)
- WebSocket con il JSON degli oggetti e telemetria (`/ws/objects`, `/ws/objects/{source}`)
- Endpoint REST per stato istantaneo, target del cane, verifica locale e bridge Grok Voice.
"""
from __future__ import annotations

import asyncio
import json
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import cv2
import numpy as np
from fastapi import Depends, FastAPI, Query, Request, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, Response, StreamingResponse
from pydantic import BaseModel

from vision.grok.voice_tools import TOOLS as VOICE_TOOLS
from vision.grok.voice_tools import dispatch as voice_dispatch

from ..calibration.hand_eye import (
    DEFAULT_MAX_SPREAD_M, FIXED_POSE, FixedTcp, HandEye, aggregate, board_pose, is_stationary, look_pose_and_save,
    solve_and_save,
)
from ..calibration.service import CalibrationService, WorkflowError
from ..calibration.setup_config import CALIB_DIR
from ..pipeline import EyePipeline
from .calibration_api import build_router, require_access, workflow_error_handler
from ..verification.verifier import verify_action_local


class DogTargetRequest(BaseModel):
    target_id: int | None = None
    target_label: str | None = None


class ActionStartRequest(BaseModel):
    action: str = "pick"
    target_id: int
    destination_id: int | None = None


class VoiceToolRequest(BaseModel):
    name: str
    arguments: dict[str, Any] | str = {}


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def encode_jpeg(frame_bgr, quality: int = 80) -> bytes:
    ok, buf = cv2.imencode(".jpg", frame_bgr, [int(cv2.IMWRITE_JPEG_QUALITY), quality])
    if not ok:
        return b""
    return buf.tobytes()


def create_app(pipeline: EyePipeline | None = None, calibration_service: CalibrationService | None = None,
               calib_dir: str | Path | None = None) -> FastAPI:
    """Crea e configura l'applicazione FastAPI collegata alla `EyePipeline`.

    `calibration_service`: backend of Skills -> Calibration (flange hand-eye) and `/localization/snapshot`; by default
    one for the `arm` source, using the read-only `flange_provider` the CLI attached to that node (if any).
    `calib_dir`: the only directory calibration files are read from / written to (default data/calibration)."""
    if pipeline is None:
        pipeline = EyePipeline()
        pipeline.add_source("arm", mode="synthetic")
        pipeline.add_source("dog", mode="synthetic")

    app = FastAPI(
        title="Visione A - Occhi (Grok Hackathon)",
        version="0.1.0",
        description="Percezione locale: MJPEG Set-of-Mark, WebSocket JSON oggetti, calibrazione ArUco e telemetria cane.",
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    app.state.pipeline = pipeline
    app.state.vision_state = pipeline.state
    calib_root = Path(calib_dir) if calib_dir is not None else CALIB_DIR
    if calibration_service is None:
        arm = pipeline.nodes.get("arm")
        calibration_service = CalibrationService(pipeline, "arm", calib_root,
                                                 flange_provider=getattr(arm, "flange_provider", None))
    app.state.calibration = calibration_service
    calibration_service.apply_to_pipeline()  # an approved flange calibration drives live xyz_base_m / GET /locate
    app.add_exception_handler(WorkflowError, workflow_error_handler)
    # registered BEFORE the legacy /calibration/{source} routes, so /calibration/status and /setup are not swallowed
    app.include_router(build_router(lambda: app.state.calibration))

    def _calib_file(name: str) -> Path:
        """Legacy endpoints: a bare *.json file name inside the calibration directory, never an arbitrary path."""
        p = Path(name)
        if p.name != name or p.suffix != ".json" or name.startswith("."):
            raise WorkflowError("bad_request", "file must be a bare .json name inside data/calibration", 400)
        return calib_root / name

    @app.get("/health")
    def health() -> dict:
        return {
            "ok": True,
            "sources": list(pipeline.nodes.keys()),
        }

    @app.get("/state/{source}")
    def get_source_state(source: str) -> dict:
        resolved = source
        if resolved not in pipeline.nodes:
            if resolved in ("webcam", "arm") and ("arm" in pipeline.nodes or "webcam" in pipeline.nodes):
                resolved = "arm" if "arm" in pipeline.nodes else "webcam"
            elif pipeline.nodes:
                resolved = next(iter(pipeline.nodes.keys()))
        if resolved in pipeline.nodes and not pipeline._running:
            pipeline.step(resolved)
        payload = pipeline.state.get_payload(resolved)
        return payload.model_dump()

    @app.get("/frame/{source}.jpg")
    def get_marked_jpeg(source: str, raw: bool = Query(default=False)) -> Response:
        # Se viene richiesta la webcam o arm ma la sorgente attiva ? l'altra, fai fallback su quella disponibile
        resolved = source
        if resolved not in pipeline.nodes:
            if resolved in ("webcam", "arm") and ("arm" in pipeline.nodes or "webcam" in pipeline.nodes):
                resolved = "arm" if "arm" in pipeline.nodes else "webcam"
            elif pipeline.nodes:
                resolved = next(iter(pipeline.nodes.keys()))
        if resolved in pipeline.nodes and not pipeline._running:
            pipeline.step(resolved)
        img = pipeline.state.get_frame(resolved) if raw else pipeline.state.get_marked_frame(resolved)
        return Response(content=encode_jpeg(img), media_type="image/jpeg")

    async def _mjpeg_generator(source: str, raw: bool = False, fps: float = 20.0):
        delay = 1.0 / max(1.0, fps)
        while True:
            if source in pipeline.nodes and not pipeline._running:
                pipeline.step(source)
            img = pipeline.state.get_frame(source) if raw else pipeline.state.get_marked_frame(source)
            jpg = encode_jpeg(img)
            if jpg:
                yield (
                    b"--frame\r\n"
                    b"Content-Type: image/jpeg\r\n\r\n" + jpg + b"\r\n"
                )
            await asyncio.sleep(delay)

    @app.get("/stream/{source}")
    async def stream_marked(source: str, fps: float = Query(default=20.0, ge=1.0, le=60.0)):
        """Stream MJPEG con riquadri e numeri Set-of-Mark per l'app web."""
        return StreamingResponse(
            _mjpeg_generator(source, raw=False, fps=fps),
            media_type="multipart/x-mixed-replace; boundary=frame",
        )

    @app.get("/stream/{source}/raw")
    async def stream_raw(source: str, fps: float = Query(default=20.0, ge=1.0, le=60.0)):
        """Stream MJPEG del frame originale pulito."""
        return StreamingResponse(
            _mjpeg_generator(source, raw=True, fps=fps),
            media_type="multipart/x-mixed-replace; boundary=frame",
        )

    @app.post("/dog/target")
    def set_dog_target(req: DogTargetRequest) -> dict:
        node = pipeline.nodes.get("dog")
        if node and node.dog_navigator:
            node.dog_navigator.set_target(target_id=req.target_id, target_label=req.target_label)
        return {"ok": True, "target_id": req.target_id, "target_label": req.target_label}

    @app.post("/action/{source}/start")
    def start_action(source: str, req: ActionStartRequest) -> dict:
        if source in pipeline.nodes and not pipeline._running:
            pipeline.step(source)
        rec = pipeline.state.record_action_start(
            source=source,
            action=req.action,
            target_id=req.target_id,
            destination_id=req.destination_id,
        )
        return {
            "ok": True,
            "action": rec["action"],
            "target_id": rec["target_id"],
            "destination_id": rec["destination_id"],
            "objects_before_count": len(rec["objects_before"]),
        }

    @app.post("/action/{source}/verify_local")
    def verify_action_endpoint(source: str) -> dict:
        if source in pipeline.nodes and not pipeline._running:
            pipeline.step(source)
        last = pipeline.state.get_last_action(source)
        if last is None:
            return {"ok": False, "error": "Nessuna azione registrata per questa sorgente."}
        res = verify_action_local(
            objects_before=last["objects_before"],
            objects_after=pipeline.state.get_objects(source),
            action=last["action"],
            target_id=last["target_id"],
            destination_id=last.get("destination_id"),
        )
        return {"ok": True} | res.model_dump()

    # --- calibrazione dall'app (skill "Calibra camera braccio") ------------------------------------------------
    # Il foglio ArUco resta fermo sul tavolo. La skill muove il braccio a piccoli passi (bridge) e dopo ogni posa
    # chiama /sample; poi /solve (hand-eye -> markers_mm.json, niente da toccare); poi, dalla posa di osservazione,
    # /look_pose (-> fixed_pose.json, caricata subito). La visione non muove mai il robot.
    calib: dict[str, list[tuple[list[float], Any]]] = {}

    async def _fresh_frame(node, after: float, timeout_s: float = 3.0):
        """Colore (+ profondità) di un frame preso dopo `after`: il braccio si è appena fermato."""
        deadline = time.monotonic() + timeout_s
        while True:
            if not pipeline._running:
                node.reader.read_once()
            if hasattr(node.reader, "get_frames"):
                ok, color, depth, _fid, ts = node.reader.get_frames()
            else:
                (ok, color, _fid, ts), depth = node.reader.get_latest(), None
            if ok and ts >= after:
                return color, depth
            if time.monotonic() > deadline:
                return None, None
            await asyncio.sleep(0.05)

    @app.post("/calibration/{source}/reset", dependencies=[Depends(require_access)])
    def calibration_reset(source: str) -> dict:
        calib[source] = []
        return {"ok": True, "n": 0}

    @app.get("/calibration/{source}")
    def calibration_status(source: str) -> dict:
        node = pipeline.nodes.get(source)
        return {"ok": node is not None, "n": len(calib.get(source, [])),
                "robot_pose_source": getattr(getattr(node, "robot_pose_fn", None), "__class__", type(None)).__name__,
                "calibration_id": getattr(node, "calibration_id", None)}

    @app.post("/calibration/{source}/sample", dependencies=[Depends(require_access)])
    async def calibration_sample(source: str, request: Request) -> dict:
        """Un campione: posa del foglio vista ora + posa del braccio ora. Corpo opzionale `{"tcp_pose": [x, y, z, rx,
        ry, rz]}` (m, rad, frame Base); senza, la posa si legge dalla fonte del server (`run --robot-ip`)."""
        node = pipeline.nodes.get(source)
        if node is None:
            return {"ok": False, "reason": f"sorgente '{source}' non registrata"}
        intr = getattr(node.reader, "intrinsics", None)
        if intr is None:
            return {"ok": False, "reason": "serve la camera con intrinseci (RealSense o RoboDK)"}
        try:
            body = await request.json()
        except Exception:  # noqa: BLE001 - corpo vuoto
            body = {}
        if isinstance(body, dict) and body.get("tcp_pose") is not None:
            pose = [float(v) for v in body["tcp_pose"]]
            if len(pose) != 6:
                return {"ok": False, "reason": "tcp_pose: servono 6 numeri [x, y, z, rx, ry, rz] in m e rad"}
        else:
            fn = getattr(node, "robot_pose_fn", None)
            reading = fn() if fn is not None else None
            if reading is None:
                return {"ok": False, "reason": "posa del braccio non disponibile: avviate il server con --robot-ip "
                        "<IP dell'UR> oppure mandate tcp_pose" + (f" ({fn.last_error})" if getattr(fn, "last_error", None) else "")}
            if reading.moving:
                return {"ok": False, "reason": "il braccio si sta muovendo: aspettate che sia fermo"}
            pose = list(reading.pose)
        color, _depth = await _fresh_frame(node, time.time())
        if color is None:
            return {"ok": False, "reason": "nessun frame dalla camera"}
        found = board_pose(color, intr)
        if found is None:
            return {"ok": False, "reason": "foglio non visto: servono almeno 2 marker interi nell'inquadratura",
                    "n": len(calib.get(source, []))}
        samples = calib.setdefault(source, [])
        if samples and is_stationary(samples[-1][0], pose, tol_m=0.005, tol_deg=2.0):
            return {"ok": False, "reason": "posa uguale alla precedente: il braccio non si è mosso?", "n": len(samples)}
        samples.append((pose, found[0]))
        return {"ok": True, "n": len(samples), "markers_seen": found[1], "reproj_px": round(found[2], 2),
                "advice": "bastano 12-15 pose, ruotate attorno ad assi diversi" if len(samples) < 12 else "abbastanza pose: /solve"}

    @app.post("/calibration/{source}/solve", dependencies=[Depends(require_access)])
    def calibration_solve(source: str, hand_eye_file: str = Query(default="hand_eye.json"),
                          markers_file: str = Query(default="markers_mm.json")) -> dict:
        """LEGACY (TCP frame, ArUco). Hand-eye dai campioni -> hand_eye.json + centri dei marker nel base in
        markers_mm.json. Per la camera sul braccio usate Skills -> Calibration (flangia, /calibration/sessions)."""
        hand_eye_file, markers_file = _calib_file(hand_eye_file), _calib_file(markers_file)
        node = pipeline.nodes.get(source)
        samples = calib.get(source, [])
        if len(samples) < 3:
            return {"ok": False, "reason": f"servono almeno 3 campioni (meglio 12-15), ce ne sono {len(samples)}"}
        src = type(getattr(node, "robot_pose_fn", None)).__name__ if getattr(node, "robot_pose_fn", None) else "app"
        res = solve_and_save([p for p, _ in samples], [b for _, b in samples],
                             getattr(node.reader, "intrinsics", None), src, hand_eye_file, markers_file)
        if not res["reliable"]:
            res.update(ok=False, reason=f"dispersione {res['spread_mm']} mm (> 5): più pose e rotazioni più ampie")
        return res

    @app.post("/calibration/{source}/look_pose", dependencies=[Depends(require_access)])
    async def calibration_look_pose(source: str, table_z_mm: float | None = Query(default=None),
                                    markers_file: str = Query(default="markers_mm.json"),
                                    out: str = Query(default="fixed_pose.json")) -> dict:
        """LEGACY. Dalla posa di osservazione, con il foglio ancora sul tavolo: posa fissa -> fixed_pose.json.
        Rifiutata se è attiva una calibrazione sulla flangia (niente ritorno silenzioso alla posa fissa)."""
        markers_file, out = _calib_file(markers_file), _calib_file(out)
        if source == calibration_service.source and calibration_service.active()[0] is not None:
            return {"ok": False, "status": "flange_calibration_active",
                    "reason": "a flange calibration is active: the fixed look pose would replace it"}
        node = pipeline.nodes.get(source)
        intr = getattr(getattr(node, "reader", None), "intrinsics", None)
        if node is None or intr is None:
            return {"ok": False, "reason": "serve la camera con intrinseci (RealSense o RoboDK)"}
        raw = json.loads(Path(markers_file).read_text(encoding="utf-8"))
        markers = {int(k): (float(v[0]), float(v[1])) for k, v in raw.items() if str(k).isdigit()}
        z = table_z_mm if table_z_mm is not None else float(raw.get("_table_z_mm") or 0.0)
        frames = []
        for _ in range(8):
            color, depth = await _fresh_frame(node, time.time())
            if color is not None:
                frames.append((color, depth))
        res = look_pose_and_save(frames, intr, markers, z / 1000.0, out)
        if Path(out).exists() and res.get("file"):
            node.hand_eye, node.tcp_fn = HandEye.load(out), FixedTcp(FIXED_POSE)  # attiva subito, senza riavvio
            node.calibrator, node.calibration_id = None, Path(out).stem + time.strftime("_%Y%m%d-%H%M")
            node.tcp_readings.clear()
        return res

    @app.post("/empty_table/{source}", dependencies=[Depends(require_access)])
    async def record_empty_table(source: str, timeout_s: float = Query(default=5.0, gt=0, le=30)) -> dict:
        """Registra il tavolo vuoto (sfondo per le maschere dalla profondità). Va fatto con il braccio nella posa di
        osservazione e **niente** sul tavolo: vale solo per quella posa. Ripetere se cambia la luce o la posa."""
        node = pipeline.nodes.get(source)
        if node is None:
            return {"ok": False, "reason": f"sorgente '{source}' non registrata"}
        node.record_empty_table()
        deadline = time.monotonic() + timeout_s
        while node.recording_bg and time.monotonic() < deadline:
            if not pipeline._running:
                pipeline.step(source)
            await asyncio.sleep(0.05)
        ready = bool(node.bg.ready)
        return {"ok": ready, "has_depth": bool(node.bg.has_depth) if ready else False,
                "reason": None if ready else f"tavolo vuoto non registrato in {timeout_s} s (camera collegata?)"}

    @app.get("/locate/{source}")
    async def locate(source: str, label: str | None = Query(default=None), id: int | None = Query(default=None),
                     n: int = Query(default=10, ge=1, le=60), timeout_s: float = Query(default=3.0, gt=0, le=15),
                     max_spread_m: float = Query(default=DEFAULT_MAX_SPREAD_M, gt=0)) -> dict:
        """Posizione di un oggetto nel frame base del robot: mediana di `n` frame nuovi presi a robot fermo.

        Pensato per la look pose: il braccio si ferma sopra il tavolo, si chiama `/locate`, poi si scende.
        Con `label` (classe o nome) prende l'oggetto più sicuro e lo segue per id nei frame successivi.
        """
        def fail(status: str, reason: str, **extra) -> dict:
            return {"ok": False, "status": status, "reason": reason, "position_base_m": None, "xyz_base_m": None,
                    "timestamp_utc": _utc_now(), **extra}

        node = pipeline.nodes.get(source)
        if node is None:
            return fail("unknown_source", f"sorgente '{source}' non registrata")
        if node.hand_eye is None:
            return fail("missing_calibration", "camera sul braccio non calibrata (calibrate-look-pose o calibrate-hand-eye)")
        if label is None and id is None:
            return fail("bad_request", "serve label o id")
        want = (label or "").strip().lower()
        samples, cams, quality, last_fid, track, cls = [], [], [], None, id, None
        seen = no_depth = unsynced = partial = 0
        deadline = time.monotonic() + timeout_s
        while len(samples) < n and time.monotonic() < deadline:
            if not pipeline._running:
                pipeline.step(source)
            payload = pipeline.state.get_payload(source)
            if payload.frame_id != last_fid:
                last_fid = payload.frame_id
                if track is not None:
                    cands = [o for o in payload.objects if o.id == track]
                else:
                    cands = sorted((o for o in payload.objects
                                    if want in (o.label.lower(), (o.name or "").lower())), key=lambda o: -o.conf)
                if cands:
                    seen += 1
                    o = cands[0]
                    x, y, w, h = o.bbox
                    if min(x, y) <= 0.005 or x + w >= 0.995 or y + h >= 0.995:
                        partial += 1  # tagliato dal bordo: il centroide visibile non è il centro dell'oggetto
                    elif o.xyz_cam_m is None:
                        no_depth += 1
                    elif o.xyz_base_m is None:
                        unsynced += 1
                    else:
                        track, cls = o.id, o.label
                        samples.append((o.xyz_base_m, o.yaw_base_deg))
                        cams.append(o.xyz_cam_m)
                        quality.append((o.depth_points or 0, o.depth_valid_ratio or 0.0))
            await asyncio.sleep(0.01)
        if not samples:
            if not seen:
                return fail("object_not_detected", "oggetto non visibile")
            if partial >= max(no_depth, unsynced):
                return fail("object_partially_visible", "oggetto tagliato dal bordo dell'immagine: spostatelo verso il "
                            "centro dell'inquadratura o cambiate la posa di osservazione")
            if no_depth >= unsynced:
                return fail("invalid_depth", "oggetto visto ma senza profondità valida sulla maschera")
            err = getattr(node.tcp_fn, "last_error", None)
            return fail("unsynced_robot_pose", "oggetto visto ma il robot era in moto o la sua posa non è disponibile"
                        + (f" ({err})" if err else ""))
        res = aggregate(samples, max_spread_m)
        status = "ok" if res["ok"] else "unstable_measurement"
        if res["ok"] and len(samples) < n:
            res = {**res, "ok": False, "reason": f"solo {len(samples)}/{n} frame validi in {timeout_s} s"}
            status = "insufficient_frames"
        tcp = node.robot_still
        pts, ratio = np.median([q[0] for q in quality]), float(np.median([q[1] for q in quality]))
        return {**res, "status": status, "timestamp_utc": _utc_now(), "ts": time.time(), "frame_id": "base",
                "source": source, "camera": node.camera_name, "object_class": cls, "id": track, "label": label,
                "point_semantics": "visible_surface_centroid_3d",
                "position_camera_m": [round(float(v), 4) for v in np.median(np.array(cams), axis=0)],
                "position_base_m": res.get("xyz_base_m") if res["ok"] else None,
                "valid_depth_ratio": round(ratio, 3), "num_valid_points": int(pts),
                "calibration_id": node.calibration_id,
                "tcp_pose": [round(v, 4) for v in tcp.pose] if tcp else None}

    @app.get("/voice/tools")
    def voice_tools() -> list[dict]:
        """Strumenti da mettere in session.tools di Grok Voice (così l'app non li copia a mano)."""
        return VOICE_TOOLS

    @app.post("/voice/dispatch")
    def dispatch_voice_tool(req: VoiceToolRequest) -> dict:
        """Esegue uno strumento di Grok Voice (`vision.grok.voice_tools.dispatch`) sullo stato live."""
        return voice_dispatch(req.name, req.arguments, pipeline.state)

    # --- Endpoints per Modelli Dual (Custom + YOLO-World) e Funzionalità Grok ---
    @app.get("/models/status")
    def models_status(source: str = "arm") -> dict:
        node = pipeline.nodes.get(source) or pipeline.nodes.get("arm") or (next(iter(pipeline.nodes.values())) if pipeline.nodes else None)
        ov_active = bool(node and getattr(node, "open_vocab", None) is not None)
        classes = node.open_vocab.classes if (ov_active and hasattr(node.open_vocab, "classes")) else []
        ov_status = getattr(node.open_vocab, "status", None) if ov_active else None
        import os
        grok_ok = bool(os.getenv("XAI_API_KEY") or os.getenv("GROK_MOCK"))
        return {
            "ok": True,
            "source": getattr(node, "source", source) if node else source,
            "available_sources": list(pipeline.nodes.keys()),
            "custom_model": "oggetti_mani.onnx (pezzi demo + mani/braccia)",
            "yolo_world_model": "yolov8s-worldv2.pt (OpenVocab)",
            "yolo_world_active": ov_active,
            "yolo_world_status": ov_status,
            "yolo_classes_count": len(classes),
            "yolo_classes": classes,
            "grok_active": grok_ok,
            "reference_frame_set": bool(node and getattr(node, "ref_frame", None) is not None),
        }

    @app.post("/frame/process")
    async def process_external_frame(
        request: Request,
        source: str = "arm",
        return_image: bool = True,
    ):
        """Elabora un frame (JPEG/PNG) inviato da client/tablet o webcam con entrambi i modelli."""
        node = pipeline.nodes.get(source) or pipeline.nodes.get("webcam") or pipeline.nodes.get("arm") or (next(iter(pipeline.nodes.values())) if pipeline.nodes else None)
        if not node:
            return JSONResponse({"ok": False, "error": "Nessuna sorgente attiva"}, status_code=503)

        body = await request.body()
        if not body:
            return JSONResponse({"ok": False, "error": "Corpo richiesta vuoto"}, status_code=400)

        nparr = np.frombuffer(body, np.uint8)
        frame = cv2.imdecode(nparr, cv2.IMREAD_COLOR)
        if frame is None:
            return JSONResponse({"ok": False, "error": "Immagine non valida"}, status_code=400)

        objects = node.tracker.process_frame(frame, apply_calibration=False)

        if node.open_vocab is not None:
            node.open_vocab.feed(frame)
            live = [dict(o) for o in node.open_vocab.objects]
            seen = {o["label"] for o in live}
            if seen and node.grok_objects:
                node.grok_objects = [o for o in node.grok_objects if o.get("label") not in seen]
            for o in live:
                o.update(node.label_meta.get(o["label"], {}))
            core_boxes = [o.bbox for o in objects]
            from vision.eyes.tracking.tracker import compute_iou
            from vision.eyes.schemas import EyeObject
            live = [o for o in live if not any(compute_iou(o["bbox"], b) > 0.45 for b in core_boxes)]
            for o in live:
                objects.append(EyeObject(
                    id=o["id"],
                    label=o["label"],
                    name=o.get("name"),
                    conf=float(o.get("conf", 0.5)),
                    bbox=tuple(o["bbox"]),
                    color=o.get("color"),
                ))

        if node.grok_objects:
            for g in node.grok_objects:
                objects.append(EyeObject(
                    id=g["id"],
                    label=g["label"],
                    name=g.get("name"),
                    conf=float(g.get("conf", 0.9)),
                    bbox=tuple(g["bbox"]),
                    color=g.get("color"),
                ))

        from vision.eyes.marks.som import draw_marks
        marked = draw_marks(frame.copy(), objects, show_conf=True)

        if return_image:
            jpg = encode_jpeg(marked)
            return Response(content=jpg, media_type="image/jpeg")

        return {
            "ok": True,
            "count": len(objects),
            "objects": [o.model_dump() for o in objects],
        }

    @app.post("/grok/detect")
    def grok_detect(source: str = "arm", focus: str | None = None) -> dict:
        node = pipeline.nodes.get(source)
        if not node:
            return {"ok": False, "error": f"sorgente {source} non trovata"}
        raw = pipeline.state.get_frame(source)
        objs = [o.model_dump() for o in pipeline.state.get_objects(source)]
        core_objs = [o for o in objs if o["id"] < 1000]
        from vision.grok.tasks import detect_objects
        res = detect_objects(raw, known=core_objs, focus=focus, max_objects=4 if focus else 15)
        if not res.ok:
            return {"ok": False, "error": res.error}
        if node.open_vocab:
            node.open_vocab.set_classes([o.label for o in res.objects])
        for o in res.objects:
            node.label_meta[o.label] = {
                "name": o.name,
                "color": o.color,
                "tags": o.tags,
                "size_cm": o.size_cm,
            }
        node.grok_objects = [
            o.model_dump() for o in res.objects
            if not (node.open_vocab and o.label in getattr(node.open_vocab, "classes", []))
        ]
        return {
            "ok": True,
            "count": len(res.objects),
            "objects": [o.model_dump() for o in res.objects],
        }

    @app.post("/grok/describe")
    def grok_describe(source: str = "arm") -> dict:
        node = pipeline.nodes.get(source)
        if not node:
            return {"ok": False, "error": f"sorgente {source} non trovata"}
        raw = pipeline.state.get_frame(source)
        objs = [o.model_dump() for o in pipeline.state.get_objects(source)]
        from vision.grok.tasks import describe_scene
        res = describe_scene(raw, objs)
        return {"ok": res.ok, "description": res.text, "error": res.error if not res.ok else None}

    @app.post("/grok/name")
    def grok_name(source: str = "arm") -> dict:
        node = pipeline.nodes.get(source)
        if not node:
            return {"ok": False, "error": f"sorgente {source} non trovata"}
        marked = pipeline.state.get_marked_frame(source)
        objs = [o.model_dump() for o in pipeline.state.get_objects(source)]
        from vision.grok.tasks import name_objects
        res = name_objects(marked, objs)
        if not res.ok:
            return {"ok": False, "error": res.error}
        for n in res.objects:
            node.meta[n.id] = {"name": n.name}
        return {
            "ok": True,
            "named": [{"id": n.id, "name": n.name, "description": n.description} for n in res.objects]
        }

    @app.post("/grok/changes/reference")
    def grok_ref_frame(source: str = "arm") -> dict:
        node = pipeline.nodes.get(source)
        if not node:
            return {"ok": False, "error": f"sorgente {source} non trovata"}
        raw = pipeline.state.get_frame(source)
        node.ref_frame = raw.copy()
        node.changes = []
        return {"ok": True, "message": "Scena di riferimento salvata."}

    @app.post("/grok/changes/diff")
    def grok_changes_diff(source: str = "arm") -> dict:
        node = pipeline.nodes.get(source)
        if not node or getattr(node, "ref_frame", None) is None:
            return {"ok": False, "error": "Nessuna scena di riferimento salvata in precedenza."}
        raw = pipeline.state.get_frame(source)
        objs = [o.model_dump() for o in pipeline.state.get_objects(source)]
        hands = [o["bbox"] for o in objs if str(o.get("label", "")).lower() in ("mano", "polso", "braccio")]
        from vision.grok.changes import find_changes, draw_changes
        from vision.grok.tasks import explain_changes
        changes, problem = find_changes(node.ref_frame, raw, ignore=hands)
        node.changes = changes
        if problem:
            return {"ok": False, "error": problem}
        if not changes:
            return {"ok": True, "explanation": "Non è cambiato niente rispetto alla scena di riferimento.", "changes": []}
        res = explain_changes(draw_changes(node.ref_frame, changes), draw_changes(raw, changes), changes)
        if not res.ok:
            return {"ok": True, "explanation": f"{len(changes)} cambiamenti rilevati (Grok non disponibile: {res.error})", "changes": changes}
        names = {c.n: c for c in res.changes}
        node.changes = [dict(c, name=names[c["n"]].name) for c in changes if c["n"] not in names or names[c["n"]].real]
        return {"ok": True, "explanation": res.text, "changes": node.changes, "discarded": len(changes) - len(node.changes)}

    @app.post("/grok/reset")
    def grok_reset(source: str = "arm") -> dict:
        node = pipeline.nodes.get(source)
        if not node:
            return {"ok": False}
        node.grok_objects = []
        node.label_meta = {}
        node.meta = {}
        node.changes = []
        if getattr(node, "open_vocab", None):
            node.open_vocab.forget()
        return {"ok": True, "message": "Memoria oggetti resettata."}

    @app.websocket("/ws/objects")
    @app.websocket("/ws/objects/{source}")
    @app.websocket("/ws/telemetry")
    async def ws_objects(websocket: WebSocket, source: str = "arm", hz: float = 15.0):
        """WebSocket che invia il JSON continuo degli oggetti rilevati e telemetria."""
        await websocket.accept()
        delay = 1.0 / max(1.0, min(60.0, hz))
        try:
            while True:
                if source in pipeline.nodes and not pipeline._running:
                    pipeline.step(source)
                payload = pipeline.state.get_payload(source)
                await websocket.send_json(payload.model_dump())
                await asyncio.sleep(delay)
        except WebSocketDisconnect:
            return

    return app
