"""
OpenAI-совместимый клиент ИИ без прокси-блока.

Подходит для:
- GigaChat (через совместимый gateway)
- YandexGPT proxy / локальные шлюзы
- любой endpoint .../v1/chat/completions
"""

from __future__ import annotations

from dataclasses import dataclass

import httpx

from meshmod.config import AI_CONFIG_FILE, DEFAULT_AI_BASE_URL, DEFAULT_AI_MODEL
from meshmod.data.local.session import load_json_file, save_json_file


@dataclass
class AiConfig:
    base_url: str = DEFAULT_AI_BASE_URL
    api_key: str = ""
    model: str = DEFAULT_AI_MODEL

    def is_ready(self) -> bool:
        return bool(self.api_key.strip() and self.base_url.strip())


def load_ai_config() -> AiConfig:
    raw = load_json_file(AI_CONFIG_FILE, {}) or {}
    if not isinstance(raw, dict):
        return AiConfig()
    return AiConfig(
        base_url=str(raw.get("base_url") or DEFAULT_AI_BASE_URL).rstrip("/"),
        api_key=str(raw.get("api_key") or ""),
        model=str(raw.get("model") or DEFAULT_AI_MODEL),
    )


def save_ai_config(cfg: AiConfig) -> None:
    save_json_file(
        AI_CONFIG_FILE,
        {"base_url": cfg.base_url.rstrip("/"), "api_key": cfg.api_key, "model": cfg.model},
    )


class AiClient:
    def __init__(self, cfg: AiConfig | None = None):
        self.cfg = cfg or load_ai_config()

    def complete(self, user_prompt: str, system_prompt: str = "") -> str:
        if not self.cfg.is_ready():
            raise RuntimeError("ИИ не настроен: укажи API key и Base URL в настройках")

        base = self.cfg.base_url.rstrip("/")
        url = base if base.endswith("/chat/completions") else f"{base}/chat/completions"
        messages = []
        if system_prompt:
            messages.append({"role": "system", "content": system_prompt})
        messages.append({"role": "user", "content": user_prompt})

        headers = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {self.cfg.api_key.strip()}",
        }
        body = {
            "model": self.cfg.model,
            "messages": messages,
            "temperature": 0.2,
        }
        with httpx.Client(timeout=120.0, follow_redirects=True) as http:
            r = http.post(url, headers=headers, json=body)
            if r.status_code >= 400:
                raise RuntimeError(f"ИИ HTTP {r.status_code}: {r.text[:300]}")
            data = r.json()
            # OpenAI style
            choices = data.get("choices") or []
            if choices:
                msg = choices[0].get("message") or {}
                content = msg.get("content")
                if isinstance(content, str) and content.strip():
                    return content.strip()
                if isinstance(content, list):
                    parts = [p.get("text", "") for p in content if isinstance(p, dict)]
                    text = "".join(parts).strip()
                    if text:
                        return text
            # fallback
            for key in ("output_text", "text", "result"):
                if isinstance(data.get(key), str) and data[key].strip():
                    return data[key].strip()
            raise RuntimeError("Пустой ответ модели")
