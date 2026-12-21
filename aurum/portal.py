from urllib.parse import urlsplit

from aurum.config import MESH_URL, CDZ_URL


def validate_cdz_url(value):
    value = value.strip()

    if not value:
        raise ValueError("Введите ссылку на ЦДЗ.")

    if len(value) > 16384:
        raise ValueError("Ссылка слишком длинная.")

    if "\\" in value or any(
        character.isspace()
        or ord(character) < 32
        or ord(character) == 127
        for character in value
    ):
        raise ValueError("Некорректная ссылка.")

    try:
        parts = urlsplit(value)

        if (
            parts.scheme.lower() != "https"
            or parts.hostname != "uchebnik.mos.ru"
            or parts.netloc.lower() != "uchebnik.mos.ru"
        ):
            raise ValueError

    except ValueError:
        raise ValueError(
            "Разрешены только ссылки https://uchebnik.mos.ru/"
        )

    return value


class MeshPortal:

    def __init__(self, page):
        self.page = page

    def diary(self):
        self.page.launch_url(MESH_URL)

    def cdz(self):
        self.page.launch_url(CDZ_URL)

    def open_cdz(self, value):
        url = validate_cdz_url(value)
        self.page.launch_url(url)
