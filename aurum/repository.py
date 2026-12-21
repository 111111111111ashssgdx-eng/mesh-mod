import asyncio

from typing import Protocol

from aurum.importer import parse_export, validate_sections


class IntegrationUnavailable(Exception):
    pass


class AuthorizationRequired(Exception):
    pass


class NetworkUnavailable(Exception):
    pass


class InvalidResponse(Exception):
    pass


class SupportedDiaryClient(Protocol):

    async def fetch_sections(self, profile: str) -> dict:
        ...


class UnavailableClient:

    async def fetch_sections(self, profile):
        raise IntegrationUnavailable(
            "Автоматическая интеграция ещё не подключена."
        )


class DiaryRepository:

    def __init__(self, database, client=None, profile="local"):
        self.db = database
        self.client = client or UnavailableClient()
        self.profile = profile
        self._generation = 0

    def read(self, section):
        return self.db.snapshot(self.profile, section)

    def import_text(self, raw):
        sections = parse_export(raw)

        self.db.save_snapshot(
            self.profile,
            sections,
        )

        return {
            section: len(items)
            for section, items in sections.items()
        }

    async def refresh(self):
        self._generation += 1
        generation = self._generation

        result = await self.client.fetch_sections(self.profile)

        try:
            validated = validate_sections(result)
        except (ValueError, TypeError) as error:
            raise InvalidResponse(
                "Источник вернул неподдерживаемые данные."
            ) from error

        if generation != self._generation:
            return False

        await asyncio.to_thread(
            self.db.save_snapshot,
            self.profile,
            validated,
        )

        return True

    def clear(self):
        self._generation += 1
        self.db.clear_diary(self.profile)
