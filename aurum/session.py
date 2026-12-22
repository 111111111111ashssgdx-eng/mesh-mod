from aurum.config import (
    SESSION_TOKEN, SESSION_AI_KEY, SESSION_AI_PROVIDER, SESSION_PROXY,
)


class Session:
    # Токен МЭШ и ключ ИИ - только в приватном client_storage приложения.
    # Никогда не пишутся в SQLite, в код и не отправляются на серверы разработчика.

    def __init__(self, page):
        self.page = page

    async def _get(self, key):
        try:
            return await self.page.client_storage.get_async(key) or ""
        except Exception:
            return ""

    async def _set(self, key, value):
        try:
            if value:
                await self.page.client_storage.set_async(key, value)
            else:
                await self.page.client_storage.remove_async(key)
        except Exception:
            pass

    async def token(self):
        return await self._get(SESSION_TOKEN)

    async def set_token(self, value):
        await self._set(SESSION_TOKEN, value.strip())

    async def ai_key(self):
        return await self._get(SESSION_AI_KEY)

    async def set_ai_key(self, value):
        await self._set(SESSION_AI_KEY, value.strip())

    async def provider(self):
        return await self._get(SESSION_AI_PROVIDER) or "gemini"

    async def set_provider(self, value):
        await self._set(SESSION_AI_PROVIDER, value)

    async def proxy(self):
        return await self._get(SESSION_PROXY)

    async def set_proxy(self, value):
        await self._set(SESSION_PROXY, value.strip())

    async def logout(self):
        await self._set(SESSION_TOKEN, "")

    async def clear(self):
        for key in (SESSION_TOKEN, SESSION_AI_KEY, SESSION_AI_PROVIDER, SESSION_PROXY):
            await self._set(key, "")
