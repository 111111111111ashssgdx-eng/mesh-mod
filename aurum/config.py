import os
from pathlib import Path

APP_NAME = "MESH AURUM"
EDITION = "BLACK GOLD - INTEGRATION"
SLOGAN = "Учёба. Возможности. Результат."
VERSION = "3.0.0"
POLICY_VERSION = "1.1"
AGREEMENT_VERSION = "1.1"

MESH_URL = "https://school.mos.ru/"
CDZ_URL = "https://uchebnik.mos.ru/"
MESH_API = "https://school.mos.ru/api/family/web/v1"
ENTRANCES_URL = "https://school.mos.ru/api/pass/entrances/v1/visit_durations"

HTTP_TIMEOUT = 25.0
MAX_IMPORT_SIZE = 2_000_000

AI_PROVIDERS = ("gemini", "openai")
GEMINI_URL = (
    "https://generativelanguage.googleapis.com/v1beta/"
    "models/{model}:generateContent"
)
GEMINI_MODELS = ("gemini-2.5-flash", "gemini-2.0-flash")
AI_HOST = "api.openai.com"
AI_PATH = "/v1/chat/completions"
AI_MODEL = "gpt-4o-mini"

PIN_LENGTH = 4
PIN_ROUNDS = 310_000
MAX_PIN_ATTEMPTS = 5
PIN_BLOCK_SECONDS = 30

SESSION_TOKEN = "aurum.mesh_token"
SESSION_AI_KEY = "aurum.ai_key"
SESSION_AI_PROVIDER = "aurum.ai_provider"
SESSION_PROXY = "aurum.proxy"


def storage_directory():
    location = (
        os.environ.get("FLET_APP_STORAGE_DATA")
        or os.environ.get("FLET_APP_STORAGE")
    )
    directory = (
        Path(location) / "aurum" if location
        else Path.home() / ".mesh_aurum"
    )
    directory.mkdir(parents=True, exist_ok=True)
    return directory


DATA_DIR = storage_directory()
DATABASE = DATA_DIR / "aurum.sqlite3"
PIN_FILE = DATA_DIR / "pin.json"
