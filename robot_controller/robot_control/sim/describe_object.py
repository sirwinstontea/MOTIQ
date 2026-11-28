"""Turn a short description into a box or cylinder on the simulated table.

Grok fills in the shape, the colour, the size and a free spot. The cell only draws those two
shapes, so a request for a banana becomes a yellow cylinder rather than a new mesh.
"""
from __future__ import annotations

import json
import os
import urllib.request
from pathlib import Path

COLORS = {
    "red": [0.90, 0.15, 0.12],
    "orange": [1.00, 0.38, 0.02],
    "yellow": [0.95, 0.80, 0.10],
    "green": [0.10, 0.75, 0.20],
    "blue": [0.10, 0.35, 0.90],
    "purple": [0.50, 0.20, 0.70],
    "white": [0.93, 0.93, 0.93],
    "black": [0.12, 0.12, 0.12],
    "brown": [0.45, 0.28, 0.12],
    "pink": [0.95, 0.45, 0.60],
    "grey": [0.55, 0.55, 0.58],
    "gray": [0.55, 0.55, 0.58],
}

_ENV = Path(__file__).resolve().parents[3] / "computer-vision" / ".env"
_PROMPT = (
    "Place one simple object on a robot table. Reply with JSON only, no markdown, with keys "
    "name, shape, size_m, color, xy_m. "
    "shape is box or cylinder. size_m is [width, depth, height] in metres, each between 0.02 and 0.12. "
    "A cube, block or box is a box. A can, cup, bottle, ball or rod is a cylinder. "
    "color is one word: red, orange, yellow, green, blue, purple, white, black, brown, pink or grey. "
    "xy_m is [x, y] in metres. The arm camera looks straight down at one row of parts. "
    "Put the new object where that camera can see it: x from -0.70 to -0.52 and y from -0.40 to 0.02. "
    "These spots are taken: blue bucket [-0.62, -0.24], green ring [-0.62, -0.07], "
    "orange screw [-0.62, 0.08] (right edge of the picture), white lid [-0.62, 0.24] (outside the picture). "
    "The open spot in the picture is between the bucket and the ring, around [-0.62, -0.16]. "
    "Keep the new object at least 0.10 m away from the taken spots. "
    "Left means a smaller y, right means a larger y, and y must stay at or below 0.02 so it stays in the picture. "
    "name is a short English label such as Red_cube."
)


def _env_value(name: str) -> str:
    if os.environ.get(name):
        return os.environ[name]
    try:
        for line in _ENV.read_text(encoding="utf-8").splitlines():
            if line.startswith(name + "="):
                return line.split("=", 1)[1].strip().strip('"')
    except OSError:
        pass
    return ""


def rgba_for(color: str) -> list[float]:
    return list(COLORS.get(str(color or "").strip().lower(), COLORS["red"])) + [1.0]


def spec_from_reply(data: dict) -> dict:
    if not isinstance(data, dict):
        raise ValueError("Grok did not return an object")
    shape = "cylinder" if str(data.get("shape") or "").lower() == "cylinder" else "box"
    size = data.get("size_m") or [0.04, 0.04, 0.04]
    xy = data.get("xy_m") or [-0.45, 0.40]
    if not isinstance(size, list) or len(size) < 3 or not isinstance(xy, list) or len(xy) < 2:
        raise ValueError("Grok left out the size or the place")
    return {
        "name": str(data.get("name") or "Object"),
        "shape": shape,
        "size_m": [float(v) for v in size[:3]],
        "rgba": rgba_for(str(data.get("color") or "red")),
        "xy_m": [float(xy[0]), float(xy[1])],
        "color": str(data.get("color") or "red"),
    }


def describe(text: str) -> dict:
    """Ask Grok for one primitive. Raises ValueError when the reply cannot be used."""
    key = _env_value("XAI_API_KEY")
    if not key:
        raise ValueError("XAI_API_KEY is not set, so Grok cannot add an object")
    payload = json.dumps({
        "model": _env_value("XAI_MODEL") or "grok-4.7",
        "temperature": 0,
        "response_format": {"type": "json_object"},
        "messages": [
            {"role": "system", "content": _PROMPT},
            {"role": "user", "content": text.strip()},
        ],
    }).encode()
    req = urllib.request.Request(
        (_env_value("XAI_BASE_URL") or "https://api.x.ai/v1").rstrip("/") + "/chat/completions",
        data=payload,
        headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=60) as res:
            body = json.loads(res.read().decode())
        content = body["choices"][0]["message"]["content"]
    except Exception as exc:  # noqa: BLE001 - the caller shows this to the person
        raise ValueError(f"Grok could not place that ({exc.__class__.__name__})") from exc
    try:
        return spec_from_reply(json.loads(content))
    except (json.JSONDecodeError, TypeError, ValueError) as exc:
        raise ValueError("Grok's reply was not a usable object") from exc
