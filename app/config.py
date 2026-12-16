"""Конфигурация приложения Mesh Mod (не 1:1 МЭШ Expressive)."""

APP_NAME = "Mesh Mod"
APP_VERSION = "2.1.0"
APP_PACKAGE = "ru.mesh.mod"

# school.mos.ru
MESH_BASE = "https://school.mos.ru"
MESH_LOGIN_URL = f"{MESH_BASE}/"
MESH_AUTH_CALLBACK = f"{MESH_BASE}/auth/callback"
MESH_HOMEWORKS_URL = f"{MESH_BASE}/diary/homeworks"

# uchebnik (ЦДЗ)
UCHEBNIK_BASE = "https://uchebnik.mos.ru"

# Локальные файлы
CACHE_DIR = "mesh_cache"
TOKEN_FILE = "mesh_token.txt"
SESSION_FILE = "mesh_session.json"
AI_CONFIG_FILE = "ai_config.json"
APP_LOCK_FILE = "app_lock.hash"
AVATAR_FILE = "avatar_path.txt"
HW_DONE_FILE = f"{CACHE_DIR}/hw_done.json"
TEST_NOTES_FILE = "test_notes.txt"

# OpenAI-совместимый ИИ (GigaChat proxy / локальные шлюзы / любой /v1)
# Без прокси-блока в UI — только base_url + key + model
DEFAULT_AI_BASE_URL = "https://api.openai.com/v1"
DEFAULT_AI_MODEL = "gpt-4o-mini"

USER_AGENT = (
    "Mozilla/5.0 (Linux; Android 13) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/120.0.0.0 Mobile Safari/537.36"
)
