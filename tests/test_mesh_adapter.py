import base64
import json
import unittest

from aurum.importer import parse_export
from aurum.mesh_api import (
    adapt_grades, adapt_homeworks, adapt_lessons,
    strip_links, token_expired,
)


def jwt(claims):
    payload = base64.urlsafe_b64encode(
        json.dumps(claims).encode()
    ).decode().rstrip("=")
    return f"aaa.{payload}.bbb"


class AdapterTests(unittest.TestCase):
    def test_strip_links(self):
        text, links = strip_links("Реши https://example.com/task и проверь")
        self.assertEqual(links, ["https://example.com/task"])
        self.assertNotIn("https", text)

    def test_homework_link_only(self):
        items = adapt_homeworks([{
            "homework_entry_id": 1,
            "subject_name": "Алгебра",
            "date": "2026-01-10",
            "description": "https://example.com/oge",
        }])
        self.assertEqual(items[0]["description"], "Задание по ссылке")
        self.assertEqual(items[0]["links"], ["https://example.com/oge"])

    def test_homework_skips_empty(self):
        items = adapt_homeworks([{
            "homework_entry_id": 2, "subject_name": "Физкультура",
            "date": "2026-01-10", "description": "Не задано",
        }])
        self.assertEqual(items, [])

    def test_material_uuid(self):
        items = adapt_homeworks([{
            "homework_entry_id": 3, "subject_name": "Русский язык",
            "date": "2026-01-10", "description": "Выполни ЦДЗ",
            "materials": [{
                "uuid": "f3ebf718-05f3-5f0b-9505-f71f4a6c280a",
                "title": "Тест",
            }],
        }])
        self.assertTrue(items[0]["materials"][0]["url"].startswith(
            "https://uchebnik.mos.ru/app_player/"
        ))

    def test_grades_filters(self):
        payload = [{
            "subject_name": "Алгебра",
            "periods": [{
                "title": "I триместр",
                "marks": [
                    {"value": "5", "weight": 2, "date": "2026-09-10",
                     "original_grade_system_type": "five"},
                    {"value": "Зч", "date": "2026-09-11"},
                    {"value": "1", "date": "2026-09-12", "is_point": True},
                ],
            }],
        }]
        result = adapt_grades(payload)
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["weight"], 2)

    def test_lessons(self):
        lessons = adapt_lessons({"activities": [{
            "type": "LESSON", "begin_time": "08:30:00", "end_time": "09:15",
            "lesson": {"subject_name": "Алгебра", "is_cancelled": True},
        }]})
        self.assertEqual(lessons[0]["start"], "08:30")
        self.assertTrue(lessons[0]["cancelled"])

    def test_adapter_output_passes_importer(self):
        sections = {
            "homework": adapt_homeworks([{
                "homework_entry_id": 7, "subject_name": "История",
                "date": "2026-01-12",
                "description": "Читать §5 https://example.com/p5",
            }]),
            "grades": adapt_grades([{
                "subject_name": "История",
                "periods": [{"title": "I", "marks": [
                    {"value": "4", "weight": 1, "date": "2026-01-12"},
                ]}],
            }]),
        }
        parse_export(json.dumps(sections, ensure_ascii=False))

    def test_token_expiry(self):
        self.assertTrue(token_expired(jwt({"exp": 1})))
        self.assertFalse(token_expired(jwt({"exp": 4102444800})))
        self.assertFalse(token_expired(jwt({"sub": "test"})))

    def test_import_rejects_bad_link(self):
        with self.assertRaises(ValueError):
            parse_export(json.dumps({"homework": [{
                "id": "1", "subject": "Тест", "deadline": "2026-01-01",
                "description": "Текст", "links": ["javascript:alert(1)"],
            }]}))

    def test_import_accepts_good_link(self):
        result = parse_export(json.dumps({"homework": [{
            "id": "1", "subject": "Тест", "deadline": "2026-01-01",
            "description": "Текст", "links": ["https://example.com/p"],
        }]}))
        self.assertEqual(result["homework"][0]["links"], ["https://example.com/p"])


if __name__ == "__main__":
    unittest.main()
