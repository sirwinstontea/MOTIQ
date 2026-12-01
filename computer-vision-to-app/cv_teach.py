"""Show Motion with the local computer vision: run YOLO-World (computer-vision/yolov8s-worldv2.pt, open vocabulary:
it is told the names of the objects to look for) over the recorded demonstration, see which object moved where, and
turn that into action tokens. Grok never looks at the video: it only transcribes the speech (optional) and rewrites
the YOLO report into a clear task description (rewrite()).

Same idea as the app's live "watch" (groky-app/src/skills/fromVision.ts, Watcher + summarize), on a video file.
"""
from __future__ import annotations

import ctypes
import gc
import json
import os
import signal
import subprocess
import sys
import tempfile
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Optional

import cv2

from pydantic import BaseModel

from vision.planner import frames as fr
from vision.planner.schemas import ActionToken, SceneObject, TokenObject, VideoTokens
from vision.planner.tokenizer import TokenizerConfig
from vision.planner.voice import DEFAULT_KEYTERMS

FPS = 2.0            # frames per second read from the video (YOLO-World is ~1.4 s/frame on this CPU)
WIDTH = 640          # frames are scaled to this width before detection
MOVE = 0.05          # a move smaller than this (fraction of the image) is tracker noise
NEAR = 0.2           # an object that ends up this close to one that stayed put went into / onto it
STT_WAIT_S = 45.0    # the transcript is optional: don't hold the skill for longer than this
# body parts: the oggetti_mani model detects braccio / mano / polso (arm, hand, wrist); never task objects
HANDS = {"mano", "mani", "polso", "braccio", "hand", "wrist", "person", "persona"}
COLORS = {"rosso": "red", "arancione": "orange", "giallo": "yellow", "verde": "green", "blu": "blue",
          "viola": "purple", "bianco": "white", "nero": "black", "grigio": "grey"}
NOUNS = {"tappo": "bucket lid", "anello": "ring", "vite": "screw", "secchio": "bucket"}

MODEL = Path(__file__).resolve().parent.parent / "computer-vision" / "yolov8s-worldv2.pt"
# A flat colored block has almost one hue and no edges inside it. A photographed object has both,
# so those frames stay with YOLO-World.
HUE_STD = 12.0
EDGE_FRAC = 0.02
# The synthetic preview is a flat gray field (JPEG noise stays under this). A camera
# background varies more, so a smooth colored thing in that frame is left for YOLO-World.
BG_STD = 4.0
# A block on the table is a small part of the frame. A smooth object filmed up close
# covers most of it and is left for YOLO-World.
FILL_FRAC = 0.45
# what YOLO-World looks for: the four demo pieces first, then everyday things a person might use instead
CLASSES = ["orange screw", "blue bucket", "green ring", "white bucket lid", "cup", "bowl", "box", "bottle",
           "pen", "hand"]
CONF = 0.15          # YOLO-World scores are lower than a trained detector's
REWRITE_WAIT_S = 45.0  # Grok's rewrite is optional too: past this, the plain YOLO report is used

Log = Callable[[str, str], None]


@dataclass
class Seen:
    label: str
    color: Optional[str]
    conf: float
    bbox: tuple  # (x, y, w, h) normalised 0-1


class WorldDetector:
    """YOLO-World with the CLASSES vocabulary; loaded once (setting the classes runs CLIP, which is slow)."""
    _model = None
    _users = 0
    _lock = threading.RLock()

    @classmethod
    def model(cls):
        with cls._lock:
            if cls._model is None:
                from ultralytics import YOLO
                m = YOLO(str(MODEL))
                m.set_classes(CLASSES)
                cls._model = m
            return cls._model

    def __enter__(self):
        with self._lock:
            type(self)._users += 1
            self._live = self.model()
        return self

    def __exit__(self, *exc):
        self._live = None
        drop = None
        with self._lock:
            type(self)._users = max(0, type(self)._users - 1)
            if type(self)._users == 0 and os.environ.get("MOTIQ_KEEP_DETECTOR") != "1":
                drop = type(self)._model
                type(self)._model = None
        if drop is not None:
            del drop
            gc.collect()
            try:
                ctypes.CDLL("libc.so.6").malloc_trim(0)
            except OSError:
                pass
        return False

    def process_frame(self, img) -> list[Seen]:
        model = getattr(self, "_live", None) or self.model()
        r = model.predict(img, conf=CONF, verbose=False)[0]
        best: dict[str, Seen] = {}  # one per class: the most confident
        for (x1, y1, x2, y2), c, k in zip(r.boxes.xyxyn.tolist(), r.boxes.conf.tolist(), r.boxes.cls.tolist()):
            name = r.names[int(k)]
            if name not in best or c > best[name].conf:
                best[name] = Seen(name, None, float(c), (x1, y1, x2 - x1, y2 - y1))
        return list(best.values())


def warm_up(log: Log = lambda k, m: None) -> None:
    """Load YOLO-World in the background when the server starts, so the first video doesn't wait for it."""
    def run():
        try:
            WorldDetector.model()
            log("cv", f"YOLO-World ready ({MODEL.name})")
        except Exception as e:  # noqa: BLE001
            log("cv", f"YOLO-World failed to load: {e}")
    threading.Thread(target=run, daemon=True).start()


def english(label: str, color: Optional[str]) -> tuple[str, Optional[str]]:
    """"vite_arancione" -> ("screw", "orange")."""
    words = [w for w in label.lower().replace("_", " ").split() if w]
    col = color or next((w for w in words if w in COLORS), None)
    noun = " ".join(NOUNS.get(w, w) for w in words if w not in COLORS) or label
    return noun, (COLORS.get(col, col) if col else None)


@dataclass
class Track:
    label: str
    color: Optional[str]
    seen: list[tuple[float, float, float, tuple]] = field(default_factory=list)  # (t, x, y, bbox)

    def pos(self, part: list) -> tuple[float, float]:
        xs = sorted(p[1] for p in part)
        ys = sorted(p[2] for p in part)
        return xs[len(xs) // 2], ys[len(ys) // 2]

    @property
    def first(self):  # median of the first sightings: one bad box doesn't count as a move
        return self.pos(self.seen[:3])

    @property
    def last(self):
        return self.pos(self.seen[-3:])

    def moved(self) -> bool:
        (x0, y0), (x1, y1) = self.first, self.last
        return ((x1 - x0) ** 2 + (y1 - y0) ** 2) ** 0.5 > MOVE

    def placed(self, duration: float) -> bool:
        """Missing from the opening and still in frame at the end: it was put down during the video."""
        if len(self.seen) < 2 or duration <= 0:
            return False
        return self.seen[0][0] >= 0.5 and self.seen[-1][0] >= duration - 0.75

    def started_moving(self) -> float:
        x0, y0 = self.first
        for t, x, y, _ in self.seen:
            if ((x - x0) ** 2 + (y - y0) ** 2) ** 0.5 > MOVE:
                return t
        return self.seen[0][0]


def _hue_name(hue: float, sat: float, val: float) -> str | None:
    if sat < 40:
        if val > 190:
            return "bianco"
        return None
    if hue < 10 or hue >= 165:
        return "rosso"
    if hue < 22:
        return "arancione"
    if hue < 36:
        return "giallo"
    if hue < 85:
        return "verde"
    if hue < 135:
        return "blu"
    if hue < 165:
        return "viola"
    return None


def _interior_edge_frac(edges, x: int, y: int, w: int, h: int) -> float | None:
    """Edges inside the blob, away from its outline. None when the blob is too small to judge."""
    margin = max(2, int(round(min(w, h) * 0.18)))
    if w <= 2 * margin or h <= 2 * margin:
        return None
    interior = edges[y + margin:y + h - margin, x + margin:x + w - margin]
    if interior.size == 0:
        return None
    return cv2.countNonZero(interior) / interior.size


def _textured_background(hsv, color_mask) -> bool:
    """True when the uncolored part of the frame varies like a camera picture, not a flat preview."""
    vals = hsv[:, :, 2][color_mask == 0]
    if vals.size < 50:
        return False
    return float(vals.std()) > BG_STD


def _fills_frame(color_mask) -> bool:
    """True when the colored region is a close-up rather than a block on the table."""
    total = color_mask.size
    if total == 0:
        return False
    return cv2.countNonZero(color_mask) / total > FILL_FRAC


def color_blobs(img) -> list[Seen]:
    """Flat colored blocks on a flat preview. A mark, a varied hue, or a camera background stays with YOLO-World."""
    if img is None or img.size == 0:
        return []
    hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
    edges = cv2.Canny(cv2.cvtColor(img, cv2.COLOR_BGR2GRAY), 40, 120)
    mask = cv2.inRange(hsv, (0, 50, 40), (180, 255, 255))
    if _textured_background(hsv, mask) or _fills_frame(mask):
        return []
    kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (5, 5))
    mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, kernel)
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, kernel)
    contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    height, width = img.shape[:2]
    min_area = width * height * 0.003
    found: list[Seen] = []
    for cnt in contours:
        if cv2.contourArea(cnt) < min_area:
            continue
        x, y, w, h = cv2.boundingRect(cnt)
        frac = _interior_edge_frac(edges, x, y, w, h)
        if frac is None or frac > EDGE_FRAC:
            continue
        roi = hsv[y:y + h, x:x + w]
        sat = cv2.inRange(roi, (0, 40, 40), (180, 255, 255))
        hues = roi[:, :, 0][sat > 0]
        if hues.size < 20 or float(hues.std()) > HUE_STD:
            continue
        hue, saturation, value, _ = cv2.mean(roi, sat)
        name = _hue_name(hue, saturation, value)
        if not name or name not in COLORS:
            continue
        found.append(Seen("object", COLORS[name], 0.9, (x / width, y / height, w / width, h / height)))
    return found


def die_with_parent() -> None:
    """Linux: this process is signaled when its parent exits, including SIGKILL."""
    if sys.platform != "linux":
        return
    libc = ctypes.CDLL("libc.so.6", use_errno=True)
    if libc.prctl(1, signal.SIGTERM) != 0:
        return
    if os.getppid() == 1:
        os._exit(0)


def reap_descendants(pid: int) -> None:
    """Stop workers this process started. A vision-model child can outlive a plain SIGTERM."""
    if sys.platform == "win32":
        subprocess.call(
            ["taskkill", "/pid", str(pid), "/T", "/F"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        return
    kids: list[int] = []

    def walk(parent: int) -> None:
        proc = Path("/proc")
        if not proc.is_dir():
            return
        for entry in proc.iterdir():
            if not entry.name.isdigit():
                continue
            try:
                stat = (entry / "stat").read_text(encoding="utf-8")
            except OSError:
                continue
            tail = stat[stat.rfind(")") + 2:].split()
            if len(tail) > 1 and int(tail[1]) == parent:
                child = int(entry.name)
                kids.append(child)
                walk(child)

    walk(pid)
    for item in reversed(kids):
        try:
            os.kill(item, signal.SIGKILL)
        except OSError:
            pass


def install_child_reaper() -> None:
    """On SIGTERM, stop workers and exit. The parent-death signal is SIGTERM."""
    def on_term(_signum, _frame):
        reap_descendants(os.getpid())
        os._exit(143)

    signal.signal(signal.SIGTERM, on_term)


def _child_kwargs() -> dict:
    if sys.platform == "win32":
        return {}
    return {"preexec_fn": die_with_parent}


def read_frames(video: Path, out: Path) -> list[Path]:
    cmd = [fr.ffmpeg_exe(), "-hide_banner", "-loglevel", "error", "-y", "-i", str(video),
           "-vf", f"fps={FPS:g},scale={WIDTH}:-2", str(out / "f_%05d.jpg")]
    r = subprocess.run(cmd, capture_output=True, text=True, **_child_kwargs())
    if r.returncode != 0:
        raise RuntimeError(f"ffmpeg could not read the video: {r.stderr.strip()[-300:]}")
    return sorted(out.glob("f_*.jpg"))


def transcribe(grok, video: Path, tmp: Path, log: Log) -> str:
    """Grok speech-to-text of what the person said; '' if there is no audio, no key, or it takes too long."""
    if getattr(grok, "is_mock", False):
        return ""
    wav = fr.extract_audio(video, tmp / "audio.wav")
    if wav is None:
        return ""
    box: dict = {}

    def run():
        try:
            box["text"] = grok.transcribe(wav, TokenizerConfig().language, DEFAULT_KEYTERMS).text
        except Exception as e:  # noqa: BLE001 - the speech is a bonus, never a failure
            box["err"] = e

    th = threading.Thread(target=run, daemon=True)
    th.start()
    th.join(STT_WAIT_S)
    if th.is_alive():
        log("voice", f"speech-to-text took over {STT_WAIT_S:.0f} s, continuing without it")
        return ""
    if "err" in box:
        log("voice", f"speech-to-text skipped: {box['err']}")
        return ""
    return (box.get("text") or "").strip()


def detect_tracks(files: list[Path]) -> tuple[dict[str, "Track"], int]:
    """Run YOLO-World in a child process. The child exits, so the weights do not stay in the teach server."""
    worker = Path(__file__).with_name("cv_detect_once.py")
    env = os.environ.copy()
    cv = str(Path(__file__).resolve().parents[1] / "computer-vision")
    env["PYTHONPATH"] = cv + (os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")
    proc = subprocess.run(
        [sys.executable, str(worker)],
        input=json.dumps([str(f) for f in files]),
        capture_output=True,
        text=True,
        timeout=180,
        cwd=str(Path(__file__).parent),
        env=env,
        **_child_kwargs(),
    )
    if proc.returncode != 0:
        err = (proc.stderr or proc.stdout or "detector failed").strip().splitlines()
        raise RuntimeError(err[-1] if err else "detector failed")
    line = next((ln for ln in reversed(proc.stdout.splitlines()) if ln.startswith("{")), "")
    data = json.loads(line)
    tracks: dict[str, Track] = {}
    for key, raw in data.get("tracks", {}).items():
        track = Track(raw["label"], raw.get("color"))
        track.seen = [tuple(item) for item in raw.get("seen", [])]
        tracks[key] = track
    return tracks, int(data.get("hands") or 0)


def analyze(video: Path, grok, goal: Optional[str] = None, log: Log = lambda k, m: None) -> VideoTokens:
    """Detect and track the objects in every sampled frame, then one token per object that changed place."""
    with tempfile.TemporaryDirectory(prefix="motiq-cv-") as d:
        tmp = Path(d)
        # the transcript runs on Grok while the detector works locally
        speech: dict = {}
        stt = threading.Thread(target=lambda: speech.update(text=transcribe(grok, video, tmp, log)), daemon=True)
        stt.start()

        files = read_frames(video, tmp)
        if len(files) < 2:
            raise RuntimeError("the video is too short or could not be read")
        tracks: dict[str, Track] = {}
        hands = 0
        try:
            tracks, hands = detect_tracks(files)
        except Exception as e:  # noqa: BLE001 — no weights / no ultralytics: still allow goal fallback
            log("cv", f"detector unavailable ({e}); continuing with speech/goal only")
        duration = len(files) / FPS
        stt.join(STT_WAIT_S + 5)
        transcript = speech.get("text", "")

    # flickers are not objects: seen in at least 3 frames or 10% of them
    min_seen = max(3, round(len(files) * 0.1))
    objs = [t for t in tracks.values() if len(t.seen) >= min_seen]
    def changed(track: Track) -> bool:
        return track.moved() or track.placed(duration)

    movers = sorted((t for t in objs if changed(t)), key=lambda t: t.started_moving())
    still = [t for t in objs if not changed(t)]
    log("cv", f"{len(files)} frames, {hands} with a hand, objects: "
              + (", ".join(f"{(t.color + ' ') if t.color else ''}{t.label}{' (moved)' if t in movers else ''}"
                           for t in objs) or "none"))

    tokens: list[ActionToken] = []
    for m in movers:
        lx, ly = m.last
        dest, best = None, NEAR
        for s in still:
            sx, sy = s.last
            dd = ((lx - sx) ** 2 + (ly - sy) ** 2) ** 0.5
            if dd < best:
                dest, best = s, dd
        hidden = m.seen[-1][0] < duration - 1.5  # disappeared before the end: went into the destination
        objects = [TokenObject(name=m.label, color=m.color, role="target", bbox_norm=list(m.seen[0][3]))]
        if dest:
            objects.append(TokenObject(name=dest.label, color=dest.color, role="dest", bbox_norm=list(dest.seen[-1][3])))
        where = (f"into the {dest.label}" if hidden else f"onto / next to the {dest.label}") if dest else \
            f"from ({m.first[0]:.2f}, {m.first[1]:.2f}) to ({lx:.2f}, {ly:.2f}) of the image"
        tokens.append(ActionToken(
            verb=("pick and put into" if dest and hidden else "pick and place onto" if dest else "pick and move"),
            canonical="move", objects=objects, gripper="closed",
            motion=None, t_start=round(m.started_moving(), 2), t_end=round(m.seen[-1][0], 2),
            confidence=0.8, notes=f"computer vision: the {m.label} was moved {where}"))
    if not tokens and transcript:
        # nothing moved on camera, but the person explained the task: let the skill writer work from that
        tokens.append(ActionToken(verb="described the task", canonical="unknown", speech=transcript,
                                  objects=[TokenObject(name=t.label, color=t.color, role="other") for t in objs],
                                  t_start=0.0, t_end=round(duration, 2), confidence=0.4))
    if not tokens and goal:
        # Spoken/typed goal from the app (Show Motion note or teach_frames.goal) is enough to draft a skill
        # when the detector sees nothing — common on synthetic cameras and first-run setups.
        tokens.append(ActionToken(
            verb="described the task",
            canonical="unknown",
            speech=goal,
            objects=[TokenObject(name=t.label, color=t.color, role="other") for t in objs],
            t_start=0.0,
            t_end=round(duration, 2),
            confidence=0.35,
            notes="computer vision did not track a clear move; using the user's goal text",
        ))
    if not tokens:
        if not objs:
            raise RuntimeError("YOLO did not recognise any objects in the video (it looks for: "
                               + ", ".join(c for c in CLASSES if c != "hand") + "). Check the camera shows the table.")
        seen = ", ".join(t.label for t in objs)
        raise RuntimeError(f"The computer vision saw {seen} but nothing changed place. Keep the objects in view "
                           "and move them clearly from one place to another.")
    for i, t in enumerate(tokens, 1):
        t.id = f"tok_{i:03d}"
    return VideoTokens(
        video=str(video), fps=FPS, duration_s=duration, transcript=transcript, goal_hint=goal, tokens=tokens,
        scene_objects=[SceneObject(name=t.label, color=t.color, source="video") for t in objs])


class _Task(BaseModel):
    task: str


REWRITE_SYSTEM = """You turn the report of a YOLO object detector, which watched a person demonstrate a task to a
robot arm, into a short, clear task description for the robot. Use only what the report and the person's words say;
don't invent objects or steps. Write numbered steps in plain English (e.g. "1. Pick up the orange screw. 2. Put it
into the blue bucket."). If the report is unsure, say what is most likely. Answer as JSON: {"task": "..."}"""


def rewrite(grok, report: str, log: Log = lambda k, m: None) -> Optional[str]:
    """Grok (text only, no images) rewrites the YOLO report as a clear task; None if it fails or is too slow."""
    if getattr(grok, "is_mock", False):
        # Keep a usable task line in mock mode so video→skill still drafts a skill from the goal/report.
        for line in report.splitlines():
            if "goal" in line.lower() or line.strip().startswith("The task"):
                return line.strip()
        if "put" in report.lower() or "pick" in report.lower():
            return report.strip().split("\n")[0][:240]
        return None
    box: dict = {}

    def run():
        try:
            box["task"] = grok.chat_json("rewrite_yolo", REWRITE_SYSTEM, report, _Task).task.strip()
        except Exception as e:  # noqa: BLE001
            box["err"] = e

    th = threading.Thread(target=run, daemon=True)
    th.start()
    th.join(REWRITE_WAIT_S)
    if th.is_alive() or "err" in box or not box.get("task"):
        log("rewrite", "Grok rewrite skipped (" + (str(box.get("err")) if "err" in box else "too slow") + "): using the YOLO report")
        return None
    log("rewrite", box["task"])
    return box["task"]
