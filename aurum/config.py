import os

from pathlib import Path


APP_NAME = "MESH AURUM"

EDITION = "BLACK GOLD EDITION"

VERSION = "3.0.0"

SLOGAN = "Учёба. Возможности. Результат."

MESH_URL = "https://school.mos.ru/"

CDZ_URL = "https://uchebnik.mos.ru/"

AI_HOST = "api.openai.com"

AI_PATH = "/v1/chat/completions"

AI_MODEL = "gpt-4o-mini"


def get_storage():

    root = (
        os.environ.get("FLET_APP_STORAGE_DATA")
        or os.environ.get("FLET_APP_STORAGE")
    )

    if root:
        directory = Path(root) / "aurum"
    else:
        directory = Path.home() / ".mesh_aurum"

    directory.mkdir(
        parents=True,
        exist_ok=True,
    )

    return directory


DATA_DIR = get_storage()

DATABASE = DATA_DIR / "aurum.sqlite3"

PIN_FILE = DATA_DIR / "pin.json"
