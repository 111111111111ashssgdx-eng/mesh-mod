"""HTTP-клиент school.mos.ru (семейный API) — с понятными ошибками."""

from __future__ import annotations

import base64
import json
from datetime import date, timedelta
from typing import Any

import httpx

from meshmod.config import MESH_BASE, USER_AGENT


def _b64url_json(part: str) -> dict:
    try:
        pad = "=" * ((4 - len(part) % 4) % 4)
        raw = base64.urlsafe_b64decode(part + pad)
        return json.loads(raw.decode("utf-8", errors="ignore"))
    except Exception:
        return {}


def decode_jwt_payload(token: str) -> dict:
    token = (token or "").strip()
    if token.lower().startswith("bearer "):
        token = token[7:].strip()
    parts = token.split(".")
    if len(parts) < 2:
        return {}
    return _b64url_json(parts[1])


class MeshClient:
    def __init__(self, auth_token: str, profile_id: str = ""):
        self.auth_token = (auth_token or "").strip()
        if self.auth_token.lower().startswith("bearer "):
            self.auth_token = self.auth_token[7:].strip()
        self.profile_id = str(profile_id or "").strip()
        self.last_error: str = ""

        # JWT часто содержит pid / profile
        if not self.profile_id:
            payload = decode_jwt_payload(self.auth_token)
            for k in ("pid", "profile_id", "profileId", "sub", "user_id"):
                v = payload.get(k)
                if v:
                    self.profile_id = str(v)
                    break

        headers = {
            "User-Agent": USER_AGENT,
            "Accept": "application/json, text/plain, */*",
            "Accept-Language": "ru-RU,ru;q=0.9",
            "Authorization": f"Bearer {self.auth_token}",
            "Auth-Token": self.auth_token,
            "X-Mes-Subsystem": "familymp",
            "client-type": "diary-mobile",
            "Origin": MESH_BASE,
            "Referer": f"{MESH_BASE}/",
        }
        if self.profile_id:
            headers["Profile-Id"] = self.profile_id
            headers["x-mes-profile-id"] = self.profile_id

        self._http = httpx.Client(timeout=30.0, follow_redirects=True, headers=headers)

    def close(self) -> None:
        try:
            self._http.close()
        except Exception:
            pass

    def _get(self, path: str, params: dict | None = None) -> Any:
        url = path if path.startswith("http") else f"{MESH_BASE}{path}"
        r = self._http.get(url, params=params or {})
        if r.status_code >= 400:
            body = (r.text or "")[:300]
            self.last_error = f"HTTP {r.status_code} {path}: {body}"
            r.raise_for_status()
        if not r.content:
            return None
        try:
            return r.json()
        except Exception:
            self.last_error = f"Не JSON от {path}: {(r.text or '')[:120]}"
            return None

    @staticmethod
    def _as_list(data: Any, keys: tuple[str, ...] = ("data", "response", "items", "payload")) -> list:
        if data is None:
            return []
        if isinstance(data, list):
            return data
        if isinstance(data, dict):
            for k in keys:
                v = data.get(k)
                if isinstance(v, list):
                    return v
            # иногда сам dict — один день
            if any(x in data for x in ("date", "activities", "lessons", "schedule")):
                return [data]
        return []

    def get_profile(self) -> dict:
        errors = []
        for path in (
            "/api/family/web/v1/profile",
            "/api/family/mobile/v1/profile",
            "/api/family/web/v1/profiles",
            "/v1/profiles/related-profiles",
            "/api/family/mobile/v1/profiles/related",
        ):
            try:
                data = self._get(path)
                if data:
                    return data if isinstance(data, dict) else {"raw": data}
            except Exception as ex:
                errors.append(f"{path}: {ex}")
                continue
        if errors:
            self.last_error = " | ".join(errors[-3:])
        return {}

    def resolve_ids(self) -> dict[str, str]:
        out = {
            "profile_id": self.profile_id,
            "student_id": "",
            "person_id": "",
            "name": "",
            "class": "",
            "school": "",
        }
        data = self.get_profile()
        if not data:
            # fallback JWT
            payload = decode_jwt_payload(self.auth_token)
            if payload:
                out["name"] = str(payload.get("name") or payload.get("preferred_username") or "")
                for k in ("pid", "profile_id", "sub"):
                    if payload.get(k):
                        out["profile_id"] = str(payload[k])
                        self.profile_id = out["profile_id"]
                        self._http.headers["Profile-Id"] = self.profile_id
            return out

        children = data.get("children") or data.get("profiles") or data.get("profile") or []
        if isinstance(children, dict):
            children = [children]
        if isinstance(children, list) and children:
            ch = children[0] if isinstance(children[0], dict) else {}
            out["profile_id"] = str(ch.get("id") or ch.get("profile_id") or out["profile_id"])
            out["student_id"] = str(
                ch.get("id") or ch.get("student_id") or ch.get("contingent_id") or ch.get("user_id") or ""
            )
            out["person_id"] = str(ch.get("person_id") or ch.get("contingent_guid") or "")
            out["name"] = " ".join(
                x for x in [ch.get("last_name"), ch.get("first_name"), ch.get("middle_name")] if x
            ).strip() or str(ch.get("name") or "")
            out["class"] = str(ch.get("class_name") or ch.get("className") or ch.get("parallel") or "")
            school = ch.get("school") or ch.get("organization") or {}
            if isinstance(school, dict):
                out["school"] = str(school.get("name") or school.get("short_name") or "")
            else:
                out["school"] = str(ch.get("school_name") or ch.get("organization_name") or "")
            if out["profile_id"]:
                self.profile_id = out["profile_id"]
                self._http.headers["Profile-Id"] = self.profile_id
                self._http.headers["x-mes-profile-id"] = self.profile_id
            return out

        out["profile_id"] = str(data.get("id") or data.get("profile_id") or out["profile_id"])
        out["student_id"] = str(data.get("student_id") or data.get("id") or "")
        out["person_id"] = str(data.get("person_id") or "")
        out["name"] = " ".join(
            x for x in [data.get("last_name"), data.get("first_name"), data.get("middle_name")] if x
        ).strip() or str(data.get("name") or data.get("display_name") or "")
        out["class"] = str(data.get("class_name") or "")
        out["school"] = str(data.get("school_name") or "")
        if out["profile_id"]:
            self.profile_id = out["profile_id"]
            self._http.headers["Profile-Id"] = self.profile_id
        return out

    def get_schedule(self, student_id: str, day: date) -> list:
        d = day.isoformat()
        sid = str(student_id or self.profile_id or "").strip()
        errors = []
        attempts = [
            ("/api/family/web/v1/schedule", {"student_ids": sid, "dates": d}),
            ("/api/family/mobile/v1/schedule", {"student_ids": sid, "dates": d}),
            ("/api/family/web/v1/schedule", {"student_id": sid, "date": d}),
            ("/api/family/mobile/v1/schedule", {"student_id": sid, "date": d}),
            ("/api/ej/core/family/v1/schedule", {"student_ids": sid, "dates": d}),
        ]
        for path, params in attempts:
            if not sid and "student" in str(params):
                continue
            try:
                data = self._get(path, params=params)
                items = self._as_list(data, ("response", "data", "schedule", "items"))
                # разворачиваем activities/lessons
                lessons: list = []
                for block in items:
                    if not isinstance(block, dict):
                        continue
                    # день с activities
                    acts = block.get("activities") or block.get("lessons") or block.get("schedule")
                    if isinstance(acts, list) and acts:
                        for a in acts:
                            if isinstance(a, dict):
                                a.setdefault("date", block.get("date") or d)
                                lessons.append(a)
                        continue
                    # уже урок
                    if any(k in block for k in ("subject_name", "subject", "lesson_name", "begin_time", "start_time")):
                        lessons.append(block)
                if lessons:
                    return lessons
                if items:
                    return items
            except Exception as ex:
                errors.append(str(ex)[:120])
                continue
        if errors:
            self.last_error = " | ".join(errors[-2:])
        return []

    def get_homeworks(self, student_id: str, from_d: date, to_d: date) -> list:
        sid = str(student_id or self.profile_id or "").strip()
        params_variants = [
            {"student_ids": sid, "from": from_d.isoformat(), "to": to_d.isoformat()},
            {"student_id": sid, "begin_date": from_d.isoformat(), "end_date": to_d.isoformat()},
            {"student_ids": sid, "start_at": from_d.isoformat(), "end_at": to_d.isoformat()},
        ]
        paths = (
            "/api/family/web/v1/homeworks",
            "/api/family/mobile/v1/homeworks",
            "/api/ej/core/family/v1/homeworks",
        )
        errors = []
        for path in paths:
            for params in params_variants:
                try:
                    data = self._get(path, params=params)
                    items = self._as_list(data, ("response", "data", "homeworks", "items"))
                    if items:
                        return items
                except Exception as ex:
                    errors.append(str(ex)[:100])
                    continue
        if errors:
            self.last_error = " | ".join(errors[-2:])
        return []

    def get_marks(self, student_id: str, from_d: date | None = None, to_d: date | None = None) -> list:
        to_d = to_d or date.today()
        from_d = from_d or (to_d - timedelta(days=90))
        sid = str(student_id or self.profile_id or "").strip()
        params_list = [
            {"student_ids": sid, "from": from_d.isoformat(), "to": to_d.isoformat()},
            {"student_id": sid, "begin_date": from_d.isoformat(), "end_date": to_d.isoformat()},
        ]
        paths = (
            "/api/family/web/v1/marks",
            "/api/family/mobile/v1/marks",
            "/api/ej/core/family/v1/marks",
        )
        errors = []
        for path in paths:
            for params in params_list:
                try:
                    data = self._get(path, params=params)
                    items = self._as_list(data, ("response", "data", "marks", "items"))
                    if items:
                        return items
                except Exception as ex:
                    errors.append(str(ex)[:100])
                    continue
        if errors:
            self.last_error = " | ".join(errors[-2:])
        return []

    def get_visits(self, contract_id: str | None = None, from_d: date | None = None, to_d: date | None = None) -> list:
        to_d = to_d or date.today()
        from_d = from_d or (to_d - timedelta(days=30))
        params: dict[str, Any] = {"from": from_d.isoformat(), "to": to_d.isoformat()}
        if contract_id:
            params["contract_id"] = contract_id
        errors = []
        for path in (
            "/api/family/mobile/v1/visits",
            "/api/family/web/v1/visits",
            "/api/ej/ispp/v1/visits",
        ):
            try:
                data = self._get(path, params=params)
                items = self._as_list(data, ("response", "data", "visits", "items"))
                if items:
                    return items
            except Exception as ex:
                errors.append(str(ex)[:100])
                continue
        if errors:
            self.last_error = " | ".join(errors[-2:])
        return []
