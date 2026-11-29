"""Locate the on-disk robot_controller tree (objects/, config/, runs/).

Non-editable installs copy `robot_control` into site-packages, so `__file__`-relative
parents no longer point at the bundled Motiq tree. Prefer MOTIQ_ROBOT_CONTROLLER /
MOTIQ_ROOT (set by the desktop stack), then fall back to the source layout.
"""
from __future__ import annotations

import os
from pathlib import Path


def robot_controller_root() -> Path:
    for key in ("MOTIQ_ROBOT_CONTROLLER", "MOTIQ_ROOT"):
        raw = (os.environ.get(key) or "").strip()
        if not raw:
            continue
        base = Path(raw).expanduser().resolve()
        candidates = [base]
        if key == "MOTIQ_ROOT":
            candidates.append(base / "robot_controller")
        for cand in candidates:
            if (cand / "objects").is_dir() or (cand / "config").is_dir() or (cand / "pyproject.toml").is_file():
                return cand

    # Editable / source: .../robot_controller/robot_control/paths.py → parents[1]
    via = Path(__file__).resolve().parents[1]
    if (via / "objects").is_dir() or (via / "pyproject.toml").is_file():
        return via
    return via
