"""Сессия: токен/cookie один раз, без повторной «регистрации» при каждом запуске."""

from __future__ import annotations

import hashlib
import json
import os
from dataclasses import asdict, dataclass, field
from typing import Any

from meshmod.config import APP_LOCK_FILE, SESSION_FILE, TOKEN_FILE


@dataclass
class SessionData:
    auth_token: str = ""
    profile_id: str = ""
    person_id: str = ""
    student_id: str = ""
    cookies: dict[str, str] = field(default_factory=dict)
    display_name: str = ""
    class_name: str = ""
    school_name: str = ""
    # Уже прошли экран входа mos.ru хотя бы раз
    registered: bool = False

    def is_valid(self) -> bool:
        return bool(self.auth_token.strip()) and self.registered


def _ensure_parent(path: str) -> None:
    d = os.path.dirname(path)
    if d and not os.path.isdir(d):
        os.makedirs(d, exist_ok=True)


def load_session() -> SessionData:
    # Новый формат
    if os.path.exists(SESSION_FILE):
        try:
            with open(SESSION_FILE, "r", encoding="utf-8") as f:
                raw = json.load(f)
            if isinstance(raw, dict):
                return SessionData(
                    auth_token=str(raw.get("auth_token") or ""),
                    profile_id=str(raw.get("profile_id") or ""),
                    person_id=str(raw.get("person_id") or ""),
                    student_id=str(raw.get("student_id") or ""),
                    cookies=dict(raw.get("cookies") or {}),
                    display_name=str(raw.get("display_name") or ""),
                    class_name=str(raw.get("class_name") or ""),
                    school_name=str(raw.get("school_name") or ""),
                    registered=bool(raw.get("registered")),
                )
        except Exception:
            pass
    # Миграция со старого mesh_token.txt
    if os.path.exists(TOKEN_FILE):
        try:
            with open(TOKEN_FILE, "r", encoding="utf-8") as f:
                tok = f.read().strip()
            if tok:
                s = SessionData(auth_token=tok, registered=True)
                save_session(s)
                return s
        except Exception:
            pass
    return SessionData()


def save_session(session: SessionData) -> None:
    _ensure_parent(SESSION_FILE)
    with open(SESSION_FILE, "w", encoding="utf-8") as f:
        json.dump(asdict(session), f, ensure_ascii=False, indent=2)
    # Дублируем токен для совместимости
    try:
        with open(TOKEN_FILE, "w", encoding="utf-8") as f:
            f.write(session.auth_token or "")
    except Exception:
        pass


def clear_session() -> None:
    for p in (SESSION_FILE, TOKEN_FILE):
        try:
            if os.path.exists(p):
                os.remove(p)
        except Exception:
            pass


def _hash_password(password: str) -> str:
    return hashlib.sha256(("mesh_mod|" + password).encode("utf-8")).hexdigest()


def app_lock_set(password: str) -> None:
    with open(APP_LOCK_FILE, "w", encoding="utf-8") as f:
        f.write(_hash_password(password))


def app_lock_clear() -> None:
    try:
        if os.path.exists(APP_LOCK_FILE):
            os.remove(APP_LOCK_FILE)
    except Exception:
        pass


def app_lock_exists() -> bool:
    return os.path.exists(APP_LOCK_FILE) and os.path.getsize(APP_LOCK_FILE) > 0


def app_lock_check(password: str) -> bool:
    if not app_lock_exists():
        return True
    try:
        with open(APP_LOCK_FILE, "r", encoding="utf-8") as f:
            saved = f.read().strip()
        return _hash_password(password) == saved
    except Exception:
        return False


def load_json_file(path: str, default: Any = None) -> Any:
    try:
        if os.path.exists(path):
            with open(path, "r", encoding="utf-8") as f:
                return json.load(f)
    except Exception:
        pass
    return default


def save_json_file(path: str, data: Any) -> None:
    _ensure_parent(path)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
