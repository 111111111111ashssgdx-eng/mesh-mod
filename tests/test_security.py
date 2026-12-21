import tempfile
import unittest

from pathlib import Path

from aurum.security import PinManager, validate_pin
from aurum.portal import validate_cdz_url


class SecurityTests(unittest.TestCase):

    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()

        self.manager = PinManager(
            Path(self.directory.name) / "pin.json"
        )

    def tearDown(self):
        self.directory.cleanup()

    def test_pin_length(self):
        validate_pin("0000")
        validate_pin("1234")

        for pin in (
            "",
            "12",
            "123",
            "12345",
            "123456",
            "abcd",
            "１２３４",
            "12 4",
        ):
            with self.assertRaises(ValueError):
                validate_pin(pin)

    def test_pin_lifecycle(self):
        self.assertFalse(self.manager.enabled())

        self.manager.create("1234")

        self.assertTrue(self.manager.enabled())
        self.assertTrue(self.manager.verify("1234"))

        self.assertFalse(self.manager.verify("9999"))

        self.manager.change("1234", "4321")

        self.assertTrue(self.manager.verify("4321"))

        self.manager.remove("4321")

        self.assertFalse(self.manager.enabled())

    def test_cannot_replace_existing_pin(self):
        self.manager.create("1234")

        with self.assertRaises(ValueError):
            self.manager.create("4321")

    def test_wrong_pin_cannot_remove(self):
        self.manager.create("1234")

        with self.assertRaises(ValueError):
            self.manager.remove("4321")

        self.assertTrue(self.manager.enabled())

    def test_lockout(self):
        self.manager.create("1234")

        for _ in range(5):
            self.manager.verify("8888")

        self.assertGreater(self.manager.remaining(), 0)

    def test_cdz_domain(self):
        url = "https://uchebnik.mos.ru/"

        self.assertEqual(
            validate_cdz_url(url),
            url,
        )

    def test_invalid_cdz_domains(self):
        for url in (
            "http://uchebnik.mos.ru/",
            "https://example.com/",
            "https://uchebnik.mos.ru.example.com/",
            "https://uchebnik.mos.ru:9000/",
            "https://user@uchebnik.mos.ru/",
            "javascript:alert(1)",
            "",
        ):
            with self.assertRaises(ValueError):
                validate_cdz_url(url)


if __name__ == "__main__":
    unittest.main()
