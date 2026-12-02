"""Checkpoint save/load (JSON).  Pure logic apart from file IO."""
from __future__ import annotations

import json
import time
from pathlib import Path

from ..config import SAVE_DIR, VERSION

SAVE_FILE = "checkpoint.json"


def save_checkpoint(data: dict, directory: Path = SAVE_DIR) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    payload = dict(data)
    payload["version"] = VERSION
    payload["saved_at"] = time.strftime("%Y-%m-%d %H:%M:%S")
    p = directory / SAVE_FILE
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(payload, indent=1))
    tmp.replace(p)
    return p


def load_checkpoint(directory: Path = SAVE_DIR) -> dict | None:
    p = directory / SAVE_FILE
    if not p.exists():
        return None
    try:
        return json.loads(p.read_text())
    except (ValueError, OSError):
        return None


def clear_checkpoint(directory: Path = SAVE_DIR) -> None:
    p = directory / SAVE_FILE
    if p.exists():
        p.unlink()
