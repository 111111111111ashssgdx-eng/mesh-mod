import asyncio
import json
import tempfile
import unittest

from pathlib import Path

from aurum.database import Database

from aurum.importer import parse_export

from aurum.repository import (
    DiaryRepository,
    IntegrationUnavailable,
)


class RepositoryTests(unittest.TestCase):

    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()

        self.db = Database(
            Path(self.directory.name) / "test.sqlite3"
        )

        self.repository = DiaryRepository(self.db)

    def tearDown(self):
        self.directory.cleanup()

    def test_missing_is_not_empty(self):
        self.assertIsNone(
            self.repository.read("schedule")
        )

        self.repository.import_text(
            '{"schedule":{"2026-01-01":[]}}'
        )

        self.assertEqual(
            self.repository.read("schedule")["data"],
            {"2026-01-01": []},
        )

    def test_invalid_import_keeps_cache(self):
        self.repository.import_text(
            '{"grades":[]}'
        )

        before = self.repository.read("grades")

        with self.assertRaises(ValueError):
            self.repository.import_text(
                '{"grades":[{"value":99}]}'
            )

        after = self.repository.read("grades")

        self.assertEqual(before, after)

    def test_unsupported_section(self):
        with self.assertRaises(ValueError):
            parse_export(
                '{"unsupported":"data"}'
            )

    def test_unsupported_field(self):
        with self.assertRaises(ValueError):
            parse_export(
                '{"schedule":{},"credentials":"not-supported"}'
            )

    def test_valid_lesson(self):
        payload = {
            "schedule": {
                "2026-01-01": [
                    {
                        "subject": "Тестовый предмет",
                        "start": "09:00",
                        "end": "09:45",
                    }
                ]
            }
        }

        result = parse_export(
            json.dumps(payload)
        )

        self.assertEqual(
            len(result["schedule"]["2026-01-01"]),
            1,
        )

    def test_invalid_time(self):
        payload = {
            "schedule": {
                "2026-01-01": [
                    {
                        "subject": "Проверка",
                        "start": "11:00",
                        "end": "10:00",
                    }
                ]
            }
        }

        with self.assertRaises(ValueError):
            parse_export(json.dumps(payload))

    def test_unavailable_integration_keeps_data(self):
        self.repository.import_text(
            '{"grades":[]}'
        )

        before = self.repository.read("grades")

        with self.assertRaises(IntegrationUnavailable):
            asyncio.run(self.repository.refresh())

        self.assertEqual(
            before,
            self.repository.read("grades"),
        )


if __name__ == "__main__":
    unittest.main()
