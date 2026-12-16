from __future__ import annotations
import json
import os
import time
from typing import Any

from meshmod.config import CACHE_DIR, HW_DONE_FILE


def _path(key: str) -> str:
    safe = "".join(c if c.isalnum() or c in "-_" else "_" for c in key)[:80]
    return os.path.join(CACHE_DIR, f"{safe}.json")


def cache_save(key: str, data: Any, ttl_sec: int = 86400) -> None:
    os.makedirs(CACHE_DIR, exist_ok=True)
    payload = {"ts": time.time(), "ttl": ttl_sec, "data": data}
    with open(_path(key), "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False)


def cache_load(key: str) -> Any | None:
    p = _path(key)
    if not os.path.exists(p):
        return None
    try:
        with open(p, "r", encoding="utf-8") as f:
            payload = json.load(f)
        if time.time() - float(payload.get("ts", 0)) > float(payload.get("ttl", 86400)):
            return payload.get("data")  # offline: still return stale
        return payload.get("data")
    except Exception:
        return None


def hw_done_load() -> set[str]:
    if not os.path.exists(HW_DONE_FILE):
        return set()
    try:
        with open(HW_DONE_FILE, "r", encoding="utf-8") as f:
            raw = json.load(f)
        if isinstance(raw, list):
            return set(str(x) for x in raw)
    except Exception:
        pass
    return set()


def hw_done_save(ids: set[str]) -> None:
    with open(HW_DONE_FILE, "w", encoding="utf-8") as f:
        json.dump(sorted(ids), f, ensure_ascii=False)


def hw_toggle(hw_id: str) -> bool:
    """Toggle done; return new state (True=done)."""
    s = hw_done_load()
    if hw_id in s:
        s.remove(hw_id)
        hw_done_save(s)
        return False
    s.add(hw_id)
    hw_done_save(s)
    return True


def hw_is_done(hw_id: str) -> bool:
    return hw_id in hw_done_load()
