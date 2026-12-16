"""HTTP-клиент school.mos.ru (семейный API)."""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

import httpx

from meshmod.config import MESH_BASE, USER_AGENT


class MeshClient:
    def __init__(self, auth_token: str, profile_id: str = ""):
        self.auth_token = auth_token.strip()
        if self.auth_token.lower().startswith("bearer "):
            self.auth_token = self.auth_token[7:].strip()
        self.profile_id = str(profile_id or "").strip()
        self._http = httpx.Client(
            timeout=25.0,
            follow_redirects=True,
            headers={
                "User-Agent": USER_AGENT,
                "Accept": "application/json",
                "Authorization": f"Bearer {self.auth_token}",
                "X-Mes-Subsystem": "familymp",
                "client-type": "diary-mobile",
            },
        )
        if self.profile_id:
            self._http.headers["Profile-Id"] = self.profile_id

    def close(self) -> None:
        try:
            self._http.close()
        except Exception:
            pass

    def _get(self, path: str, params: dict | None = None) -> Any:
        url = path if path.startswith("http") else f"{MESH_BASE}{path}"
        r = self._http.get(url, params=params or {})
        r.raise_for_status()
        if not r.content:
            return None
        return r.json()

    def get_profile(self) -> dict:
        # Несколько возможных эндпоинтов
        for path in (
            "/api/family/web/v1/profile",
            "/api/family/mobile/v1/profile",
            "/v1/profiles/related-profiles",
        ):
            try:
                data = self._get(path)
                if data:
                    return data if isinstance(data, dict) else {"raw": data}
            except Exception:
                continue
        return {}

    def resolve_ids(self) -> dict[str, str]:
        """Достаёт profile_id / student_id / person_id из профиля."""
        out = {"profile_id": self.profile_id, "student_id": "", "person_id": "", "name": "", "class": "", "school": ""}
        data = self.get_profile()
        if not data:
            return out

        # related-profiles style
        children = data.get("children") or data.get("profiles") or []
        if isinstance(children, list) and children:
            ch = children[0] if isinstance(children[0], dict) else {}
            out["profile_id"] = str(ch.get("id") or ch.get("profile_id") or out["profile_id"])
            out["student_id"] = str(ch.get("id") or ch.get("student_id") or "")
            out["person_id"] = str(ch.get("person_id") or ch.get("contingent_guid") or "")
            out["name"] = " ".join(
                x for x in [ch.get("last_name"), ch.get("first_name"), ch.get("middle_name")] if x
            ).strip()
            out["class"] = str(ch.get("class_name") or ch.get("className") or "")
            out["school"] = str(ch.get("school_name") or ch.get("organization_name") or "")
            if out["profile_id"]:
                self.profile_id = out["profile_id"]
                self._http.headers["Profile-Id"] = self.profile_id
            return out

        # flat profile
        out["profile_id"] = str(data.get("id") or data.get("profile_id") or out["profile_id"])
        out["student_id"] = str(data.get("student_id") or data.get("id") or "")
        out["person_id"] = str(data.get("person_id") or "")
        out["name"] = " ".join(
            x for x in [data.get("last_name"), data.get("first_name"), data.get("middle_name")] if x
        ).strip() or str(data.get("name") or "")
        out["class"] = str(data.get("class_name") or "")
        out["school"] = str(data.get("school_name") or "")
        if out["profile_id"]:
            self.profile_id = out["profile_id"]
            self._http.headers["Profile-Id"] = self.profile_id
        return out

    def get_schedule(self, student_id: str, day: date) -> list:
        d = day.isoformat()
        params = {"student_ids": student_id, "dates": d}
        for path in (
            "/api/family/web/v1/schedule",
            "/api/family/mobile/v1/schedule",
            "/api/ej/core/family/v1/schedule",
        ):
            try:
                data = self._get(path, params=params)
                if isinstance(data, list):
                    return data
                if isinstance(data, dict):
                    for key in ("data", "response", "schedule", d):
                        if key in data and isinstance(data[key], list):
                            return data[key]
            except Exception:
                continue
        return []

    def get_homeworks(self, student_id: str, from_d: date, to_d: date) -> list:
        params = {
            "student_ids": student_id,
            "from": from_d.isoformat(),
            "to": to_d.isoformat(),
        }
        for path in (
            "/api/family/web/v1/homeworks",
            "/api/family/mobile/v1/homeworks",
        ):
            try:
                data = self._get(path, params=params)
                if isinstance(data, list):
                    return data
                if isinstance(data, dict):
                    for key in ("data", "response", "homeworks"):
                        if key in data and isinstance(data[key], list):
                            return data[key]
            except Exception:
                continue
        return []

    def get_marks(self, student_id: str) -> list:
        params = {"student_ids": student_id}
        for path in (
            "/api/family/web/v1/marks",
            "/api/family/mobile/v1/marks",
        ):
            try:
                data = self._get(path, params=params)
                if isinstance(data, list):
                    return data
                if isinstance(data, dict):
                    for key in ("data", "response", "marks"):
                        if key in data and isinstance(data[key], list):
                            return data[key]
            except Exception:
                continue
        return []

    def get_visits(self, contract_id: str | None = None, from_d: date | None = None, to_d: date | None = None) -> list:
        to_d = to_d or date.today()
        from_d = from_d or (to_d - timedelta(days=30))
        params: dict[str, Any] = {"from": from_d.isoformat(), "to": to_d.isoformat()}
        if contract_id:
            params["contract_id"] = contract_id
        for path in (
            "/api/family/mobile/v1/visits",
            "/api/family/web/v1/visits",
            "/api/ej/ispp/v1/visits",
        ):
            try:
                data = self._get(path, params=params)
                if isinstance(data, list):
                    return data
                if isinstance(data, dict):
                    for key in ("data", "response", "visits", "items"):
                        if key in data and isinstance(data[key], list):
                            return data[key]
            except Exception:
                continue
        return []
