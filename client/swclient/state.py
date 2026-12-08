"""Lokální stav klienta (kurzor přečtených zpráv) v .sharedworkspace/state.json."""

from __future__ import annotations

import json
from typing import Any

from .config import Config


def load_state(cfg: Config) -> dict[str, Any]:
    path = cfg.local_dir / "state.json"
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}


def save_state(cfg: Config, state: dict[str, Any]) -> None:
    cfg.local_dir.mkdir(parents=True, exist_ok=True)
    path = cfg.local_dir / "state.json"
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(state), encoding="utf-8")
    tmp.replace(path)
