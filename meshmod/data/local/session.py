from __future__ import annotations
import hashlib
import json
import os
from dataclasses import asdict, dataclass, field
from typing import Any

from meshmod.config import APP_LOCK_FILE, SESSION_FILE, TOKEN_FILE


def load_json_file(path: str, default: Any = None) -> Any:
    if not os.path.exists(path):
        return default if default is not None else {}
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default if default is not None else {}


def save_json_file(path: str, data: Any) -> None:
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


@dataclass
class SessionData:
    auth_token: str = ""
    profile_id: str = ""
    student_id: str = ""
    person_id: str = ""
    display_name: str = ""
    class_name: str = ""
    school_name: str = ""
    registered: bool = False
    extra: dict = field(default_factory=dict)

    def is_valid(self) -> bool:
        """Есть сохранённый токен — сессия считается валидной (вход один раз)."""
        return bool(self.auth_token and self.auth_token.strip())


def load_session() -> SessionData:
    raw = load_json_file(SESSION_FILE, {})
    if not isinstance(raw, dict):
        return SessionData()
    return SessionData(
        auth_token=str(raw.get("auth_token") or ""),
        profile_id=str(raw.get("profile_id") or ""),
        student_id=str(raw.get("student_id") or ""),
        person_id=str(raw.get("person_id") or ""),
        display_name=str(raw.get("display_name") or ""),
        class_name=str(raw.get("class_name") or ""),
        school_name=str(raw.get("school_name") or ""),
        registered=bool(raw.get("registered")),
        extra=raw.get("extra") if isinstance(raw.get("extra"), dict) else {},
    )


def save_session(s: SessionData) -> None:
    save_json_file(SESSION_FILE, asdict(s))
    if s.auth_token:
        try:
            with open(TOKEN_FILE, "w", encoding="utf-8") as f:
                f.write(s.auth_token)
        except Exception:
            pass


def clear_session() -> None:
    for p in (SESSION_FILE, TOKEN_FILE):
        try:
            if os.path.exists(p):
                os.remove(p)
        except Exception:
            pass


def app_lock_exists() -> bool:
    d = load_json_file(APP_LOCK_FILE, {})
    return bool(isinstance(d, dict) and d.get("hash"))


def app_lock_set(pin: str) -> None:
    h = hashlib.sha256(pin.encode("utf-8")).hexdigest()
    save_json_file(APP_LOCK_FILE, {"hash": h})


def app_lock_check(pin: str) -> bool:
    d = load_json_file(APP_LOCK_FILE, {})
    if not isinstance(d, dict) or not d.get("hash"):
        return True
    return hashlib.sha256(pin.encode("utf-8")).hexdigest() == d["hash"]


def app_lock_clear() -> None:
    try:
        if os.path.exists(APP_LOCK_FILE):
            os.remove(APP_LOCK_FILE)
    except Exception:
        pass
