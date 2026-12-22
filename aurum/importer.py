import json
import re
from datetime import date
from urllib.parse import urlsplit

from aurum.config import MAX_IMPORT_SIZE
from aurum.portal import validate_cdz_url

ALLOWED_SECTIONS = {"schedule", "homework", "grades", "attendance"}


def checked_object(value, allowed, required=()):
    if not isinstance(value, dict):
        raise ValueError("Ожидался объект JSON.")
    if set(value) - set(allowed):
        raise ValueError("Документ содержит неподдерживаемые поля.")
    if set(required) - set(value):
        raise ValueError("Отсутствуют обязательные поля.")


def text(value, maximum=500, required=False):
    if not isinstance(value, str):
        raise ValueError("Ожидалось текстовое значение.")
    value = value.strip()
    if required and not value:
        raise ValueError("Обязательное поле не заполнено.")
    if len(value) > maximum:
        raise ValueError("Превышена допустимая длина текста.")
    if any(ord(c) < 32 and c not in "\n\r\t" for c in value):
        raise ValueError("Недопустимые символы.")
    if re.search(
        r"(?i)(authorization\s*:|bearer\s+|cookie\s*:|"
        r"auth-token|https?://|eyJ[\w-]+\.[\w-]+\.)",
        value,
    ):
        raise ValueError(
            "Не вставляйте ссылки или сведения авторизации "
            "в текст учебных данных. Ссылки выносите в поле links."
        )
    return value


def day_value(value):
    if not isinstance(value, str):
        raise ValueError("Некорректная дата.")
    parsed = date.fromisoformat(value)
    if parsed.isoformat() != value:
        raise ValueError("Используйте формат ГГГГ-ММ-ДД.")
    return value


def clock(value):
    if not isinstance(value, str) or not re.fullmatch(
        r"(?:[01]\d|2[0-3]):[0-5]\d", value
    ):
        raise ValueError("Используйте формат времени ЧЧ:ММ.")
    return value


def flag(value):
    if type(value) is not bool:
        raise ValueError("Ожидалось логическое значение.")
    return value


def integer(value, lower, upper):
    if type(value) is not int or not lower <= value <= upper:
        raise ValueError("Некорректное числовое значение.")
    return value


def link(value):
    if not isinstance(value, str) or not value or len(value) > 2048:
        raise ValueError("Некорректная ссылка.")
    if "\\" in value or any(c.isspace() or ord(c) < 32 for c in value):
        raise ValueError("Некорректная ссылка.")
    parts = urlsplit(value)
    if (
        parts.scheme.lower() != "https"
        or not parts.hostname
        or parts.username
        or parts.password
        or parts.port not in (None, 443)
    ):
        raise ValueError("Разрешены только чистые https-ссылки.")
    return value


def material(value):
    checked_object(value, {"title", "url"}, {"title", "url"})
    url = value["url"]
    if not isinstance(url, str):
        raise ValueError("Некорректная ссылка материала.")
    url = validate_cdz_url(url)
    if not re.fullmatch(
        r"https://uchebnik\.mos\.ru/"
        r"(?:exam/challenge/[0-9]{1,20}|app_player/[0-9a-fA-F-]{8,64})/?",
        url,
    ):
        raise ValueError(
            "В импорте допускаются только публичные адреса материалов "
            "без параметров авторизации."
        )
    return {"title": text(value["title"], 300, True), "url": url}


def lesson(value):
    checked_object(
        value,
        {"subject", "start", "end", "room", "teacher", "topic",
         "control", "cancelled", "replaced", "homework"},
        {"subject", "start", "end"},
    )
    start = clock(value["start"])
    end = clock(value["end"])
    if end <= start:
        raise ValueError("Проверьте время урока.")
    return {
        "subject": text(value["subject"], 150, True),
        "start": start,
        "end": end,
        "room": text(value.get("room", ""), 80),
        "teacher": text(value.get("teacher", ""), 150),
        "topic": text(value.get("topic", ""), 1000),
        "homework": text(value.get("homework", ""), 3000),
        "control": flag(value.get("control", False)),
        "cancelled": flag(value.get("cancelled", False)),
        "replaced": flag(value.get("replaced", False)),
    }


def homework(value):
    checked_object(
        value,
        {"id", "subject", "deadline", "description", "materials", "links"},
        {"id", "subject", "deadline", "description"},
    )
    materials = value.get("materials", [])
    if not isinstance(materials, list) or len(materials) > 100:
        raise ValueError("Проверьте список материалов.")
    links = value.get("links", [])
    if not isinstance(links, list) or len(links) > 10:
        raise ValueError("Проверьте список ссылок.")
    return {
        "id": text(value["id"], 100, True),
        "subject": text(value["subject"], 150, True),
        "deadline": day_value(value["deadline"]),
        "description": text(value["description"], 12000, True),
        "materials": [material(item) for item in materials],
        "links": [link(item) for item in links],
    }


def grade(value):
    checked_object(
        value,
        {"subject", "date", "value", "weight", "period", "work"},
        {"subject", "date", "value"},
    )
    return {
        "subject": text(value["subject"], 150, True),
        "date": day_value(value["date"]),
        "value": integer(value["value"], 1, 5),
        "weight": integer(value.get("weight", 1), 1, 100),
        "period": text(value.get("period", ""), 100),
        "work": text(value.get("work", ""), 300),
    }


def attendance(value):
    checked_object(value, {"date", "entry", "exit"}, {"date"})
    result = {"date": day_value(value["date"]), "entry": "", "exit": ""}
    for key in ("entry", "exit"):
        if value.get(key):
            result[key] = clock(value[key])
    return result


def validate_sections(payload):
    checked_object(payload, ALLOWED_SECTIONS)
    if not payload:
        raise ValueError("Не найдены учебные данные.")
    result = {}
    if "schedule" in payload:
        schedule = payload["schedule"]
        if not isinstance(schedule, dict) or len(schedule) > 730:
            raise ValueError("Некорректное расписание.")
        result["schedule"] = {}
        for day, lessons in schedule.items():
            day = day_value(day)
            if not isinstance(lessons, list) or len(lessons) > 40:
                raise ValueError("Некорректный список уроков.")
            result["schedule"][day] = sorted(
                [lesson(item) for item in lessons],
                key=lambda item: item["start"],
            )
    for section, parser in (
        ("homework", homework), ("grades", grade), ("attendance", attendance),
    ):
        if section not in payload:
            continue
        records = payload[section]
        if not isinstance(records, list) or len(records) > 5000:
            raise ValueError("Некорректный объём данных.")
        result[section] = [parser(item) for item in records]
    if "homework" in result:
        identifiers = [item["id"] for item in result["homework"]]
        if len(set(identifiers)) != len(identifiers):
            raise ValueError("Повторяющиеся идентификаторы заданий.")
    return result


def parse_export(raw):
    if not isinstance(raw, str):
        raise ValueError("Ожидался текст JSON.")
    if len(raw.encode("utf-8")) > MAX_IMPORT_SIZE:
        raise ValueError("Максимальный размер — 2 МБ.")
    try:
        payload = json.loads(raw)
    except (json.JSONDecodeError, RecursionError):
        raise ValueError("Не удалось прочитать JSON.")
    return validate_sections(payload)
