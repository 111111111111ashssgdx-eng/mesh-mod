"""Офлайн-кэш JSON (расписание, ДЗ, оценки, визиты)."""

from __future__ import annotations

import json
import os
import time
from typing import Any

from meshmod.config import CACHE_DIR


def ensure_cache_dir() -> None:
    os.makedirs(CACHE_DIR, exist_ok=True)


def cache_path(name: str) -> str:
    ensure_cache_dir()
    return os.path.join(CACHE_DIR, name)


def cache_save(name: str, data: Any) -> None:
    path = cache_path(name)
    payload = {"ts": time.time(), "data": data}
    with open(path, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False)


def cache_load(name: str, max_age_sec: float | None = None) -> Any | None:
    path = cache_path(name)
    if not os.path.exists(path):
        return None
    try:
        with open(path, "r", encoding="utf-8") as f:
            payload = json.load(f)
        if not isinstance(payload, dict):
            return payload
        ts = float(payload.get("ts") or 0)
        if max_age_sec is not None and ts > 0 and (time.time() - ts) > max_age_sec:
            return None
        return payload.get("data", payload)
    except Exception:
        return None
