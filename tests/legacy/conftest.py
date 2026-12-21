from __future__ import annotations

import os
from pathlib import Path

_SRC_DIR = str(Path(__file__).resolve().parents[2] / "src")
_existing = os.environ.get("PYTHONPATH", "")
_parts = [p for p in _existing.split(os.pathsep) if p]
if _SRC_DIR not in _parts:
    os.environ["PYTHONPATH"] = os.pathsep.join([_SRC_DIR, *_parts])
