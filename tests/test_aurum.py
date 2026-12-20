import tempfile
import unittest

from pathlib import Path

from aurum.database import Database

from aurum.portal import validate_cdz_url


class DatabaseTests(unittest.TestCase):

    def setUp(self):

        self.temp = tempfile.TemporaryDirectory()

        self.db = Database(
            Path(self.temp.name) / "test.sqlite3"
        )

    def tearDown(self):

        self.temp.cleanup()

    def test_homework(self):

        item_id = self.db.add_homework(
            "Subject",
            "Local task",
            "2030-01-01",
        )

        self.assertEqual(
            len(self.db.homework()),
            1,
        )

        self.db.toggle_homework(item_id)

        self.assertEqual(
            self.db.homework()[0]["completed"],
            1,
        )

        self.db.delete(
            "homework",
            item_id,
        )

        self.assertEqual(
            self.db.homework(),
            [],
        )

    def test_notes(self):

        self.db.add_note(
            "Title",
            "Content",
        )

        self.assertEqual(
            self.db.notes()[0]["content"],
            "Content",
        )

        self.db.clear_local_data()

        self.assertEqual(
            self.db.notes(),
            [],
        )

    def test_lessons(self):

        self.db.add_lesson(
            "2030-01-01",
            "Subject",
            "08:30",
            "09:15",
            "101",
        )

        self.assertEqual(
            len(
                self.db.lessons("2030-01-01")
            ),
            1,
        )

        self.assertEqual(
            self.db.lessons("2030-01-02"),
            [],
        )

    def test_invalid_lesson(self):

        with self.assertRaises(ValueError):

            self.db.add_lesson(
                "2030-01-01",
                "Subject",
                "09:30",
                "08:30",
                "",
            )

    def test_settings(self):

        self.db.set_setting(
            "theme",
            "dark",
        )

        self.assertEqual(
            self.db.get_setting("theme"),
            "dark",
        )


class PortalTests(unittest.TestCase):

    def test_valid_link(self):

        url = "https://uchebnik.mos.ru/"

        self.assertEqual(
            validate_cdz_url(url),
            url,
        )

    def test_invalid_links(self):

        invalid = [
            "",
            "https://example.org/",
            "http://uchebnik.mos.ru/",
            "https://uchebnik.mos.ru.example.org/",
            "https://uchebnik.mos.ru@invalid.example/",
            "javascript:alert(1)",
            "file:///tmp/test",
        ]

        for url in invalid:

            with self.subTest(url=url):

                with self.assertRaises(ValueError):
                    validate_cdz_url(url)


if __name__ == "__main__":
    unittest.main()
