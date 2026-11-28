"""Load torchvision once, on the calling thread, before any worker starts.

YOLO warmup does ``import torchvision`` while YOLO-World (and CLIP) imports
``torchvision.transforms`` on another thread. Those two imports overlap inside
``torchvision.transforms`` and raise::

    ImportError: cannot import name 'InterpolationMode'
    from partially initialized module 'torchvision.transforms'

Import the whole chain here, under one lock, before any worker is started.
A finished import is only a dict lookup, so later threads are safe.
"""
from __future__ import annotations

import threading

_lock = threading.Lock()
_done = False


def load_torchvision() -> None:
    global _done
    if _done:
        return
    with _lock:
        if _done:
            return
        # InterpolationMode lives in functional. Publish it on the package before anything
        # else (CLIP, ultralytics) does `from torchvision.transforms import InterpolationMode`.
        import torchvision.transforms.functional as functional
        import torchvision.transforms as transforms

        transforms.InterpolationMode = functional.InterpolationMode
        import torchvision  # noqa: F401
        import ultralytics  # noqa: F401
        from ultralytics import YOLO, YOLOWorld  # noqa: F401

        try:
            import clip  # noqa: F401  # YOLO-World's class list imports this
        except ImportError:
            pass
        _done = True
