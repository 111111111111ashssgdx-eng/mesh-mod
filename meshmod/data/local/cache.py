from __future__ import annotations
import json, os, time
from typing import Any
from meshmod.config import CACHE_DIR, HW_DONE_FILE


def _path(key: str) -> str:
    safe = "".join(c if c.isalnum() or c in "-_" else "_" for c in key)[:80]
    return os.path.join(CACHE_DIR, f"{safe}.json")


def cache_save(key: str, data: Any, ttl_sec: int = 86400) -> None:
    os.makedirs(CACHE_DIR, exist_ok=True)
    try:
        with open(_path(key), "w", encoding="utf-8") as f:
            json.dump({"ts": time.time(), "ttl": ttl_sec, "data": data}, f, ensure_ascii=False)
    except Exception:
        pass


def cache_load(key: str, allow_stale: bool = True) -> Any | None:
    p = _path(key)
    if not os.path.exists(p):
        return None
    try:
        with open(p, "r", encoding="utf-8") as f:
            payload = json.load(f)
        age = time.time() - float(payload.get("ts", 0))
        if age > float(payload.get("ttl", 86400)) and not allow_stale:
            return None
        return payload.get("data")
    except Exception:
        return None


def hw_done_load() -> set[str]:
    if not os.path.exists(HW_DONE_FILE):
        return set()
    try:
        with open(HW_DONE_FILE, "r", encoding="utf-8") as f:
            raw = json.load(f)
        return set(str(x) for x in raw) if isinstance(raw, list) else set()
    except Exception:
        return set()


def hw_done_save(ids: set[str]) -> None:
    try:
        with open(HW_DONE_FILE, "w", encoding="utf-8") as f:
            json.dump(sorted(ids), f, ensure_ascii=False)
    except Exception:
        pass


def hw_toggle(hw_id: str) -> bool:
    s = hw_done_load()
    if hw_id in s:
        s.remove(hw_id); hw_done_save(s); return False
    s.add(hw_id); hw_done_save(s); return True


def hw_is_done(hw_id: str) -> bool:
    return hw_id in hw_done_load()
