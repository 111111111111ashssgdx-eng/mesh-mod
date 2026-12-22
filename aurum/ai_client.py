import asyncio
import re

import httpx

from aurum.config import GEMINI_URL, GEMINI_MODELS, AI_HOST, AI_PATH, AI_MODEL


class AiError(Exception):
    pass


SECRET_RE = re.compile(
    r"(?i)(https?://|www\.|authorization\s*:|cookie\s*:|"
    r"bearer\s+|auth-token|eyJ[\w-]+\.[\w-]+\.|sk-[\w-]{15,})"
)


def sanitize(text):
    text = str(text or "").strip()
    if not text or len(text) > 12000:
        raise AiError("Введите учебный текст до 12000 символов.")
    if SECRET_RE.search(text):
        raise AiError("Удалите ссылки и конфиденциальные сведения из текста.")
    return text


SYSTEM_PROMPT = (
    "Ты учебный помощник MESH AURUM. Отвечай на русском языке. "
    "Объясняй тему последовательно, показывай ход решения, "
    "помогай ученику проверить себя. Ответы могут содержать ошибки — "
    "напоминай о самостоятельной проверке."
)


class AiClient:
    def __init__(self, provider, api_key, proxy=""):
        self.provider = provider if provider in ("gemini", "openai") else "gemini"
        self.api_key = str(api_key or "").strip()
        self.proxy = str(proxy or "").strip()

    async def ask(self, text):
        text = sanitize(text)
        if not 20 <= len(self.api_key) <= 512 or any(
            c.isspace() for c in self.api_key
        ):
            raise AiError("Проверьте API-ключ.")
        async with httpx.AsyncClient(
            timeout=40.0, proxy=self.proxy or None, follow_redirects=False,
        ) as http:
            if self.provider == "gemini":
                return await self._gemini(http, text)
            return await self._openai(http, text)

    async def _gemini(self, http, text):
        payload = {
            "systemInstruction": {"parts": [{"text": SYSTEM_PROMPT}]},
            "contents": [{"parts": [{"text": text}]}],
            "generationConfig": {"temperature": 0.3},
        }
        last = "Неизвестная ошибка"
        for model in GEMINI_MODELS:
            for attempt in range(2):
                try:
                    response = await http.post(
                        GEMINI_URL.format(model=model),
                        headers={"x-goog-api-key": self.api_key},
                        json=payload,
                    )
                except httpx.HTTPError as error:
                    last = f"Ошибка сети: {error}"
                    await asyncio.sleep(0.8)
                    continue
                if response.status_code == 200:
                    data = response.json()
                    candidates = data.get("candidates") or []
                    parts = (
                        candidates[0].get("content", {}).get("parts", [])
                        if candidates else []
                    )
                    answer = parts[0].get("text", "") if parts else ""
                    if not answer.strip():
                        raise AiError("Модель не вернула текст.")
                    return answer.strip()
                last = f"Gemini {model}: HTTP {response.status_code}"
                if response.status_code in (401, 403):
                    raise AiError("Gemini не принял ключ.")
                if response.status_code not in (429, 500, 502, 503, 504):
                    break
                await asyncio.sleep(1.2)
        raise AiError(last)

    async def _openai(self, http, text):
        try:
            response = await http.post(
                f"https://{AI_HOST}{AI_PATH}",
                headers={"Authorization": f"Bearer {self.api_key}"},
                json={
                    "model": AI_MODEL,
                    "messages": [
                        {"role": "system", "content": SYSTEM_PROMPT},
                        {"role": "user", "content": text},
                    ],
                    "temperature": 0.3,
                },
            )
        except httpx.HTTPError as error:
            raise AiError(f"Ошибка сети: {error}") from error
        if response.status_code == 401:
            raise AiError("OpenAI не принял ключ.")
        if response.status_code == 429:
            raise AiError("Превышен лимит запросов.")
        if response.status_code != 200:
            raise AiError(f"Сервис вернул ошибку {response.status_code}.")
        try:
            answer = response.json()["choices"][0]["message"]["content"]
        except (ValueError, KeyError, IndexError, TypeError) as error:
            raise AiError("Сервис не вернул текст.") from error
        if not isinstance(answer, str) or not answer.strip():
            raise AiError("Сервис не вернул текст.")
        return answer.strip()
