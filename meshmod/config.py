import os

APP_NAME = "Mesh Mod"
APP_VERSION = "2.2.0"

MESH_BASE = "https://school.mos.ru"
UCHEBNIK_BASE = "https://uchebnik.mos.ru"
MESH_LOGIN_URL = "https://school.mos.ru"
USER_AGENT = (
    "Mozilla/5.0 (Linux; Android 13) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/120.0.0.0 Mobile Safari/537.36"
)

# Хранилище рядом с приложением / writable data
def _data_dir() -> str:
    for key in ("FLET_APP_STORAGE_DATA", "FLET_APP_STORAGE"):
        v = os.environ.get(key)
        if v:
            os.makedirs(v, exist_ok=True)
            return v
    d = os.path.join(os.path.expanduser("~"), ".mesh_mod")
    os.makedirs(d, exist_ok=True)
    return d

DATA_DIR = _data_dir()
CACHE_DIR = os.path.join(DATA_DIR, "cache")
SESSION_FILE = os.path.join(DATA_DIR, "mesh_session.json")
TOKEN_FILE = os.path.join(DATA_DIR, "mesh_token.txt")
APP_LOCK_FILE = os.path.join(DATA_DIR, "app_lock.json")
AI_CONFIG_FILE = os.path.join(DATA_DIR, "ai_config.json")
HW_DONE_FILE = os.path.join(DATA_DIR, "hw_done.json")

DEFAULT_AI_BASE_URL = "https://api.openai.com/v1"
DEFAULT_AI_MODEL = "gpt-4o-mini"

os.makedirs(CACHE_DIR, exist_ok=True)
