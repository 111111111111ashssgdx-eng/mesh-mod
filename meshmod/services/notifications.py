from __future__ import annotations
import json
import os
import time
import uuid
from dataclasses import asdict, dataclass
from typing import Any, Callable

from meshmod.config import CACHE_DIR

REMINDERS = os.path.join(CACHE_DIR, "reminders.json")
PREF = os.path.join(CACHE_DIR, "notif_pref.json")


@dataclass
class Reminder:
    id: str
    title: str
    body: str
    fire_at: float
    kind: str = "custom"
    done: bool = False


def _load_list() -> list[Reminder]:
    os.makedirs(CACHE_DIR, exist_ok=True)
    if not os.path.exists(REMINDERS):
        return []
    try:
        raw = json.load(open(REMINDERS, encoding="utf-8"))
        out = []
        for i in raw if isinstance(raw, list) else []:
            if isinstance(i, dict):
                out.append(Reminder(
                    id=str(i.get("id") or uuid.uuid4()),
                    title=str(i.get("title") or "Напоминание"),
                    body=str(i.get("body") or ""),
                    fire_at=float(i.get("fire_at") or 0),
                    kind=str(i.get("kind") or "custom"),
                    done=bool(i.get("done")),
                ))
        return out
    except Exception:
        return []


def _save_list(items: list[Reminder]) -> None:
    os.makedirs(CACHE_DIR, exist_ok=True)
    json.dump([asdict(x) for x in items], open(REMINDERS, "w", encoding="utf-8"), ensure_ascii=False, indent=2)


def add_reminder(title: str, body: str, fire_at: float, kind: str = "custom") -> Reminder:
    items = _load_list()
    r = Reminder(str(uuid.uuid4()), title, body, fire_at, kind)
    items.append(r)
    _save_list(items)
    return r


def due_reminders() -> list[Reminder]:
    now = time.time()
    return [r for r in _load_list() if not r.done and 0 < r.fire_at <= now]


def mark_done(rid: str) -> None:
    items = _load_list()
    for r in items:
        if r.id == rid:
            r.done = True
    _save_list(items)


def notif_pref_get() -> dict:
    if not os.path.exists(PREF):
        return {"asked": False, "enabled": True}
    try:
        return json.load(open(PREF, encoding="utf-8"))
    except Exception:
        return {"asked": False, "enabled": True}


def notif_pref_set(**kw) -> None:
    p = notif_pref_get()
    p.update(kw)
    json.dump(p, open(PREF, "w", encoding="utf-8"), ensure_ascii=False)


def seed_demo_reminders_if_empty() -> None:
    if _load_list():
        return
    add_reminder("Mesh Mod", "Проверка уведомлений", time.time() + 60)



def schedule_homework(subject: str, text: str, due_ts: float | None = None) -> Reminder:
    """Напоминание о ДЗ. due_ts — unix time сдачи; иначе через 24ч."""
    import time as _t
    if due_ts is None:
        due_ts = _t.time() + 86400
    fire = due_ts - 86400
    if fire < _t.time():
        fire = due_ts - 2 * 3600
    if fire < _t.time():
        fire = _t.time() + 45
    return add_reminder(
        title=f"ДЗ: {subject}",
        body=(text or "Сдать работу")[:160],
        fire_at=fire,
        kind="hw",
    )


def schedule_control(subject: str, when_ts: float, days_before: int = 7) -> Reminder:
    import time as _t
    fire = when_ts - days_before * 86400
    if fire < _t.time():
        fire = _t.time() + 30
    return add_reminder(
        title=f"Контрольная: {subject}",
        body=f"Через {days_before} дн.",
        fire_at=fire,
        kind="control",
    )


class NotificationHub:
    def __init__(self, page: Any, on_snack: Callable | None = None):
        self.page = page
        self.on_snack = on_snack or (lambda m, e=False: None)

    def request_permission_dialog(self) -> None:
        import flet as ft
        if notif_pref_get().get("asked"):
            return

        def accept(_=None):
            notif_pref_set(asked=True, enabled=True)
            dlg.open = False
            self.page.update()
            seed_demo_reminders_if_empty()
            self.on_snack("Уведомления включены")

        def decline(_=None):
            notif_pref_set(asked=True, enabled=False)
            dlg.open = False
            self.page.update()

        dlg = ft.AlertDialog(
            modal=True,
            title=ft.Text("Уведомления"),
            content=ft.Text(
                "Разрешить напоминания о ДЗ?\n"
                "На Android 13+ подтверди системный запрос."
            ),
            actions=[
                ft.TextButton("Позже", on_click=decline),
                ft.FilledButton("Разрешить", on_click=accept),
            ],
        )
        self.page.overlay.append(dlg)
        dlg.open = True
        self.page.update()

    def show_banner(self, title: str, body: str) -> None:
        import flet as ft
        sb = ft.SnackBar(
            content=ft.Column([
                ft.Text(title, weight=ft.FontWeight.BOLD),
                ft.Text(body, size=12),
            ], tight=True, spacing=2),
            bgcolor=ft.Colors.PRIMARY,
            duration=7000,
        )
        self.page.overlay.append(sb)
        sb.open = True
        self.page.update()

    def poll_once(self) -> None:
        if not notif_pref_get().get("enabled", True):
            return
        for r in due_reminders():
            self.show_banner(r.title, r.body)
            mark_done(r.id)

    def start_polling(self, interval_sec: int = 30) -> None:
        import threading
        def loop():
            while True:
                time.sleep(interval_sec)
                try:
                    self.poll_once()
                except Exception:
                    break
        threading.Thread(target=loop, daemon=True).start()
