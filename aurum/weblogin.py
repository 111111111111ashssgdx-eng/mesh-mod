import inspect
import re

import flet as ft

from aurum.config import MESH_URL

TOKEN_RE = re.compile(r"^[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+$")
COOKIE_JS = (
    "(function(){try{"
    "var m=document.cookie.match(/(?:^|;\\s*)aupd_token=([^;]+)/);"
    "return m&&m[1]?m[1]:'';"
    "}catch(e){return '';}})()"
)

NOTICE = (
    "Вход выполняется на официальной странице mos.ru внутри приложения. "
    "Приложение локально читает только токен вашей собственной сессии. "
    "Данные не отправляются разработчику или на любые серверы. "
    "Использование неофициального интерфейса может нарушать "
    "пользовательское соглашение МЭШ."
)


def available():
    return hasattr(ft, "WebView")


def create():
    if not available():
        return None
    try:
        return ft.WebView(url=MESH_URL, javascript_enabled=True, expand=True)
    except Exception:
        return None


def valid_token(value):
    return bool(TOKEN_RE.fullmatch(str(value or "").strip()))


async def extract(webview):
    if webview is None:
        return ""
    runner = getattr(webview, "run_javascript_returning_result", None)
    if runner is None:
        return ""
    try:
        result = runner(COOKIE_JS)
        if inspect.isawaitable(result):
            result = await result
    except Exception:
        return ""
    token = str(result or "").strip().strip('"')
    return token if valid_token(token) else ""
