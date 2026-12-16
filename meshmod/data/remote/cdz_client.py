"""
ЦДЗ: bootstrap сессии uchebnik.mos.ru + каркас загрузки challenge.

Архитектура как в МЭШ Expressive (cookie → SSO → Session-Id-External / EOM),
но своя реализация на httpx, без копирования их UI.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import parse_qs, urlparse

import httpx

from meshmod.config import MESH_BASE, UCHEBNIK_BASE, USER_AGENT


@dataclass
class CdzSession:
    cookies: dict[str, str] = field(default_factory=dict)
    access_token: str = ""
    user_id: str = ""
    profile_id: str = ""
    ok: bool = False
    message: str = ""


@dataclass
class CdzChallengeRef:
    kind: str  # exam | app_player | unknown
    challenge_id: str = ""
    raw_url: str = ""


def parse_cdz_url(url: str) -> CdzChallengeRef:
    u = urlparse(url.strip())
    path = u.path or ""
    if "/exam/challenge/" in path:
        m = re.search(r"/exam/challenge/(\d+)", path)
        return CdzChallengeRef("exam", m.group(1) if m else "", url)
    if "/app_player/" in path:
        m = re.search(r"/app_player/(\d+)", path)
        return CdzChallengeRef("app_player", m.group(1) if m else "", url)
    qs = parse_qs(u.query)
    act = (qs.get("activityId") or [""])[0]
    if "challenge" in act:
        m = re.search(r"/challenge/(\d+)", act)
        if m:
            return CdzChallengeRef("exam", m.group(1), url)
    return CdzChallengeRef("unknown", "", url)


class CdzClient:
    def __init__(self, mesh_token: str = "", mesh_cookies: dict[str, str] | None = None):
        self.mesh_token = mesh_token.strip()
        self.mesh_cookies = dict(mesh_cookies or {})
        self.session = CdzSession()
        self._http = httpx.Client(
            timeout=30.0,
            follow_redirects=False,
            headers={"User-Agent": USER_AGENT, "Accept": "application/json, text/html,*/*"},
        )

    def close(self) -> None:
        try:
            self._http.close()
        except Exception:
            pass

    def _cookie_header(self, jar: dict[str, str]) -> str:
        return "; ".join(f"{k}={v}" for k, v in jar.items() if v)

    def bootstrap(self) -> CdzSession:
        """
        Пытается поднять сессию uchebnik.
        1) Если уже есть Session-Id-External в cookie — refresh.
        2) Иначе SSO через school.mos.ru (по token/cookie).
        """
        jar = dict(self.mesh_cookies)
        if self.mesh_token and "aupd_token" not in jar:
            jar["aupd_token"] = self.mesh_token

        # Уже есть uchebnik-cookies
        if jar.get("Session-Id-External") or jar.get("Session-Eom-Profile"):
            refreshed = self._refresh(jar)
            if refreshed.ok:
                self.session = refreshed
                return refreshed

        # SSO bootstrap (упрощённый): authorize → follow Location, собрать Set-Cookie
        try:
            boot = self._sso_bootstrap(jar)
            if boot.ok:
                self.session = boot
                return boot
        except Exception as ex:
            self.session = CdzSession(message=f"SSO: {ex}")
            return self.session

        self.session = CdzSession(message="Не удалось получить сессию uchebnik. Вставьте cookie после входа.")
        return self.session

    def _sso_bootstrap(self, jar: dict[str, str]) -> CdzSession:
        # Типичная точка входа — auth на school с redirect на uchebnik
        start_urls = [
            f"{UCHEBNIK_BASE}/",
            f"{MESH_BASE}/v3/auth/sudir/auth",
        ]
        headers = {
            "User-Agent": USER_AGENT,
            "Accept": "text/html,application/xhtml+xml,application/json",
            "Referer": MESH_BASE + "/",
        }
        if self.mesh_token:
            headers["Authorization"] = f"Bearer {self.mesh_token}"
        if jar:
            headers["Cookie"] = self._cookie_header(jar)

        for url in start_urls:
            try:
                r = self._http.get(url, headers=headers)
                self._merge_set_cookie(r, jar)
                # follow up to 8 redirects manually
                hops = 0
                while r.status_code in (301, 302, 303, 307, 308) and hops < 8:
                    loc = r.headers.get("Location") or ""
                    if not loc:
                        break
                    if loc.startswith("/"):
                        base = f"{urlparse(str(r.url)).scheme}://{urlparse(str(r.url)).netloc}"
                        loc = base + loc
                    r = self._http.get(loc, headers={**headers, "Cookie": self._cookie_header(jar)})
                    self._merge_set_cookie(r, jar)
                    hops += 1
            except Exception:
                continue

        if jar.get("Session-Id-External") or jar.get("Session-Eom-Profile"):
            refreshed = self._refresh(jar)
            if refreshed.ok:
                return refreshed
            return CdzSession(cookies=jar, ok=True, message="Cookies собраны")

        return CdzSession(cookies=jar, ok=False, message="Нет Session-Id-External")

    def _refresh(self, jar: dict[str, str]) -> CdzSession:
        headers = {
            "User-Agent": USER_AGENT,
            "Accept": "application/json;charset=UTF-8",
            "Content-Type": "application/json",
            "X-Mes-Subsystem": "testw",
            "Origin": UCHEBNIK_BASE,
            "Referer": UCHEBNIK_BASE + "/",
            "Cookie": self._cookie_header(jar),
        }
        try:
            r = self._http.post(f"{UCHEBNIK_BASE}/api/v1/auth/refresh", headers=headers, content=b"null")
            self._merge_set_cookie(r, jar)
            token = ""
            if r.status_code < 400 and r.content:
                text = r.text.strip()
                if text.startswith("eyJ"):
                    token = text.strip('"')
                else:
                    try:
                        data = r.json()
                        if isinstance(data, dict):
                            token = str(data.get("access_token_eom") or data.get("accessTokenEom") or data.get("token") or "")
                        elif isinstance(data, str):
                            token = data
                    except Exception:
                        pass
            ok = bool(token or jar.get("Session-Id-External"))
            return CdzSession(cookies=jar, access_token=token, ok=ok, message="OK" if ok else f"HTTP {r.status_code}")
        except Exception as ex:
            return CdzSession(cookies=jar, ok=False, message=str(ex))

    def _merge_set_cookie(self, response: httpx.Response, jar: dict[str, str]) -> None:
        for raw in response.headers.get_list("set-cookie"):
            pair = raw.split(";", 1)[0]
            if "=" in pair:
                k, v = pair.split("=", 1)
                k, v = k.strip(), v.strip()
                if k and v:
                    jar[k] = v

    def fetch_challenge_meta(self, url: str) -> dict[str, Any]:
        """Каркас: метаданные по URL (id, kind). Полный разбор tasks — следующий шаг."""
        ref = parse_cdz_url(url)
        if not self.session.ok:
            self.bootstrap()
        return {
            "kind": ref.kind,
            "challenge_id": ref.challenge_id,
            "url": ref.raw_url or url,
            "session_ok": self.session.ok,
            "session_message": self.session.message,
            "has_token": bool(self.session.access_token),
            "cookie_keys": list(self.session.cookies.keys()),
        }

    def open_authenticated_url(self, url: str) -> str:
        """Возвращает URL; cookies уже в session — вызывающий открывает браузер/WebView."""
        if not self.session.ok:
            self.bootstrap()
        return url
