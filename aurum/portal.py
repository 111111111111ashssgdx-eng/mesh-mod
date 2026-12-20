from urllib.parse import urlsplit

from aurum.config import MESH_URL, CDZ_URL


def validate_cdz_url(value):

    url = (value or "").strip()

    if not url or len(url) > 16384:
        raise ValueError(
            "Проверьте ссылку ЦДЗ."
        )

    if "\\" in url:
        raise ValueError(
            "Некорректная ссылка."
        )

    if any(
        ch.isspace()
        or ord(ch) < 32
        or ord(ch) == 127
        for ch in url
    ):
        raise ValueError(
            "Недопустимые символы в ссылке."
        )

    try:
        parsed = urlsplit(url)

        valid = (
            parsed.scheme.lower() == "https"
            and parsed.netloc.lower()
            == "uchebnik.mos.ru"
            and parsed.hostname
            == "uchebnik.mos.ru"
            and parsed.username is None
            and parsed.password is None
        )

    except ValueError:
        valid = False

    if not valid:
        raise ValueError(
            "Разрешены только официальные "
            "HTTPS-ссылки uchebnik.mos.ru."
        )

    return url


class MeshPortal:

    def __init__(self, page):
        self.page = page

    def diary(self):
        self.page.launch_url(MESH_URL)

    def schedule(self):
        self.diary()

    def homework(self):
        self.diary()

    def grades(self):
        self.diary()

    def attendance(self):
        self.diary()

    def cdz(self):
        self.page.launch_url(CDZ_URL)

    def open_cdz(self, value):
        self.page.launch_url(
            validate_cdz_url(value)
        )
