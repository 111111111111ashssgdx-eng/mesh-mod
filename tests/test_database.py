import tempfile
import unittest

from pathlib import Path

from aurum.database import Database
from aurum.consent import ConsentService


class DatabaseTests(unittest.TestCase):

    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()

        self.db = Database(
            Path(self.directory.name) / "test.sqlite3"
        )

    def tearDown(self):
        self.directory.cleanup()

    def test_settings(self):
        self.db.set("dark", "1")

        self.assertEqual(
            self.db.get("dark"),
            "1",
        )

    def test_consent(self):
        service = ConsentService(self.db)

        self.assertFalse(service.ready())

        service.accept()

        self.assertTrue(service.ready())

        service.withdraw()

        self.assertFalse(service.ready())

    def test_new_policy_version(self):
        self.db.consent("privacy", "1.0", True)

        self.assertFalse(
            self.db.accepted("privacy", "2.0")
        )

    def test_local_profile(self):
        self.db.save_profile(
            "Тест",
            "Проверка",
            "9А",
        )

        self.assertEqual(
            self.db.profile()["school_class"],
            "9А",
        )

        self.db.delete_profile()

        self.assertEqual(
            self.db.profile(),
            {},
        )

    def test_notes(self):
        self.db.add_note("Название", "Содержание")

        notes = self.db.notes()

        self.assertEqual(len(notes), 1)

        self.db.delete("notes", notes[0]["id"])

        self.assertEqual(self.db.notes(), [])

    def test_completion(self):
        self.db.toggle("local", "task-1")

        self.assertIn(
            "task-1",
            self.db.completed("local"),
        )

        self.db.toggle("local", "task-1")

        self.assertNotIn(
            "task-1",
            self.db.completed("local"),
        )

    def test_cache_isolation(self):
        self.db.save_snapshot(
            "first",
            {"grades": []},
        )

        self.assertIsNone(
            self.db.snapshot("second", "grades")
        )

        self.assertEqual(
            self.db.snapshot("first", "grades")["data"],
            [],
        )

    def test_erase(self):
        self.db.set("dark", "0")

        self.db.add_note("Тест", "Проверка")

        self.db.erase()

        self.assertEqual(self.db.notes(), [])

        self.assertEqual(
            self.db.get("dark"),
            "",
        )


if __name__ == "__main__":
    unittest.main()
