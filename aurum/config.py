import os
from pathlib import Path


APP_NAME = "MESH AURUM"

EDITION = "BLACK GOLD EDITION"

SLOGAN = "Учёба. Возможности. Результат."

VERSION = "3.0.0"

POLICY_VERSION = "1.0"

AGREEMENT_VERSION = "1.0"

MESH_URL = "https://school.mos.ru/"

CDZ_URL = "https://uchebnik.mos.ru/"

AI_HOST = "api.openai.com"

AI_PATH = "/v1/chat/completions"

AI_MODEL = "gpt-4o-mini"

MAX_IMPORT_SIZE = 2_000_000

PIN_LENGTH = 4

PIN_ROUNDS = 310_000

MAX_PIN_ATTEMPTS = 5

PIN_BLOCK_SECONDS = 30


def storage_directory():
    location = (
        os.environ.get("FLET_APP_STORAGE_DATA")
        or os.environ.get("FLET_APP_STORAGE")
    )

    if location:
        directory = Path(location) / "aurum"
    else:
        directory = Path.home() / ".mesh_aurum"

    directory.mkdir(parents=True, exist_ok=True)

    return directory


DATA_DIR = storage_directory()

DATABASE = DATA_DIR / "aurum.sqlite3"

PIN_FILE = DATA_DIR / "pin.json"
