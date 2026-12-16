"""
Локальные уведомления Mesh Mod.

На Android 13+ в APK нужны разрешения POST_NOTIFICATIONS —
они прописаны в pyproject.toml, система сама покажет диалог.

Пока приложение запущено / вернулось из фона — проверяем напоминания
и показываем системный banner (через page, если платформа даёт) + диалог.
Фоновый push при убитом процессе = FCM (следующий этап).
"""

from __future__ import annotations

import json
import os
import time
import uuid
from dataclasses import asdict, dataclass
from datetime import datetime
from typing import Any, Callable

from meshmod.config import CACHE_DIR

REMINDERS_FILE = os.path.join(CACHE_DIR, "reminders.json")
NOTIF_PREF_FILE = os.path.join(CACHE_DIR, "notif_pref.json")


@dataclass
class Reminder:
    id: str
    title: str
    body: str
    # unix seconds when to fire
    fire_at: float
    kind: str = "hw"  # hw | control | custom
    done: bool = False


def _ensure() -> None:
    os.makedirs(CACHE_DIR, exist_ok=True)


def load_reminders() -> list[Reminder]:
    _ensure()
    if not os.path.exists(REMINDERS_FILE):
        return []
    try:
        with open(REMINDERS_FILE, "r", encoding="utf-8") as f:
            raw = json.load(f)
        out: list[Reminder] = []
        for item in raw if isinstance(raw, list) else []:
            if not isinstance(item, dict):
                continue
            out.append(
                Reminder(
                    id=str(item.get("id") or uuid.uuid4()),
                    title=str(item.get("title") or "Напоминание"),
                    body=str(item.get("body") or ""),
                    fire_at=float(item.get("fire_at") or 0),
                    kind=str(item.get("kind") or "custom"),
                    done=bool(item.get("done")),
                )
            )
        return out
    except Exception:
        return []


def save_reminders(items: list[Reminder]) -> None:
    _ensure()
    with open(REMINDERS_FILE, "w", encoding="utf-8") as f:
        json.dump([asdict(x) for x in items], f, ensure_ascii=False, indent=2)


def add_reminder(title: str, body: str, fire_at: float, kind: str = "custom") -> Reminder:
    items = load_reminders()
    r = Reminder(id=str(uuid.uuid4()), title=title, body=body, fire_at=fire_at, kind=kind)
    items.append(r)
    save_reminders(items)
    return r


def due_reminders(now: float | None = None) -> list[Reminder]:
    now = now if now is not None else time.time()
    return [r for r in load_reminders() if not r.done and 0 < r.fire_at <= now]


def mark_done(reminder_id: str) -> None:
    items = load_reminders()
    for r in items:
        if r.id == reminder_id:
            r.done = True
    save_reminders(items)


def notif_pref_get() -> dict[str, Any]:
    _ensure()
    if not os.path.exists(NOTIF_PREF_FILE):
        return {"asked": False, "enabled": True}
    try:
        with open(NOTIF_PREF_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {"asked": False, "enabled": True}


def notif_pref_set(asked: bool | None = None, enabled: bool | None = None) -> None:
    pref = notif_pref_get()
    if asked is not None:
        pref["asked"] = asked
    if enabled is not None:
        pref["enabled"] = enabled
    _ensure()
    with open(NOTIF_PREF_FILE, "w", encoding="utf-8") as f:
        json.dump(pref, f, ensure_ascii=False)


def seed_demo_reminders_if_empty() -> None:
    """Если напоминаний нет — контрольная через 1 мин (проверка, что пуш доходит)."""
    if load_reminders():
        return
    add_reminder(
        title="Mesh Mod · проверка уведомлений",
        body="Если видишь это — уведомления работают. Дальше придут ДЗ и контрольные.",
        fire_at=time.time() + 60,
        kind="custom",
    )


def schedule_control(subject: str, when: datetime, days_before: int = 7) -> Reminder:
    fire = when.timestamp() - days_before * 86400
    if fire < time.time():
        fire = time.time() + 30  # уже прошло — напомнить скоро
    return add_reminder(
        title=f"Контрольная: {subject}",
        body=f"Через {days_before} дн. · {when.strftime('%d.%m.%Y %H:%M')}",
        fire_at=fire,
        kind="control",
    )


def schedule_homework(subject: str, text: str, due: datetime) -> Reminder:
    # за день до сдачи вечером 18:00, иначе за 2 часа
    fire = due.timestamp() - 86400
    if fire < time.time():
        fire = due.timestamp() - 2 * 3600
    if fire < time.time():
        fire = time.time() + 45
    return add_reminder(
        title=f"ДЗ: {subject}",
        body=(text or "Сдать работу")[:160],
        fire_at=fire,
        kind="hw",
    )


class NotificationHub:
    """Привязка к Flet page: диалог разрешения + показ due-напоминаний."""

    def __init__(self, page: Any, on_snack: Callable[[str, bool], None] | None = None):
        self.page = page
        self.on_snack = on_snack or (lambda m, e=False: None)
        self._timer = None

    def request_permission_dialog(self) -> None:
        pref = notif_pref_get()
        if pref.get("asked"):
            return

        def accept(_=None):
            notif_pref_set(asked=True, enabled=True)
            dlg.open = False
            self.page.update()
            self.on_snack("Уведомления включены. На Android подтверди разрешение системы.", False)
            seed_demo_reminders_if_empty()
            # Android 13+: открыть настройки приложения, если система ещё не спросила
            try:
                import os as _os

                if _os.environ.get("FLET_PLATFORM") == "android" or self.page.platform == "android":
                    # soft hint — система покажет POST_NOTIFICATIONS при первой нотификации / из манифеста
                    pass
            except Exception:
                pass
            self.poll_once()

        def decline(_=None):
            notif_pref_set(asked=True, enabled=False)
            dlg.open = False
            self.page.update()
            self.on_snack("Уведомления выключены. Включить можно в Настройках.", False)

        dlg = self.page.dialog if False else None  # noqa — создаём ниже
        import flet as ft

        dlg = ft.AlertDialog(
            modal=True,
            title=ft.Text("Уведомления Mesh Mod"),
            content=ft.Text(
                "Разрешить напоминания о ДЗ и контрольных?\n\n"
                "На Android 13+ после «Разрешить» система покажет свой запрос уведомлений — "
                "нажми «Разрешить», иначе пуши не придут."
            ),
            actions=[
                ft.TextButton("Не сейчас", on_click=decline),
                ft.FilledButton("Разрешить", on_click=accept),
            ],
            actions_alignment=ft.MainAxisAlignment.END,
        )
        self.page.overlay.append(dlg)
        dlg.open = True
        self.page.update()

    def show_banner(self, title: str, body: str) -> None:
        import flet as ft

        # Яркий snack = «пришло на телефон» пока приложение открыто
        banner = ft.SnackBar(
            content=ft.Column(
                spacing=2,
                tight=True,
                controls=[
                    ft.Text(title, weight=ft.FontWeight.BOLD, color=ft.Colors.WHITE),
                    ft.Text(body, size=12, color=ft.Colors.WHITE),
                ],
            ),
            bgcolor=ft.Colors.PRIMARY,
            duration=8000,
            show_close_icon=True,
        )
        self.page.overlay.append(banner)
        banner.open = True
        self.page.update()
        self.on_snack(f"{title}: {body}", False)

        # Диалог поверх — чтобы точно увидели
        def close(_=None):
            alert.open = False
            self.page.update()

        alert = ft.AlertDialog(
            title=ft.Text(title),
            content=ft.Text(body),
            actions=[ft.FilledButton("OK", on_click=close)],
        )
        self.page.overlay.append(alert)
        alert.open = True
        self.page.update()

    def poll_once(self) -> None:
        pref = notif_pref_get()
        if not pref.get("enabled", True):
            return
        for r in due_reminders():
            self.show_banner(r.title, r.body)
            mark_done(r.id)

    def start_polling(self, interval_sec: int = 30) -> None:
        """Периодическая проверка due-напоминаний, пока приложение живо."""
        import flet as ft

        def tick(_=None):
            try:
                self.poll_once()
            finally:
                self.page.run_thread(lambda: None)  # keep page alive pattern
                # reschedule via page timer if available
                try:
                    self.page.call_later(interval_sec, lambda: self.poll_once() or self.start_polling(interval_sec))
                except Exception:
                    pass

        try:
            # Flet 0.25+: page.run_task / call_later may vary
            if hasattr(self.page, "call_later"):
                self.page.call_later(interval_sec, lambda: (self.poll_once(), self._rearm(interval_sec)))
            else:
                import threading

                def loop():
                    while True:
                        time.sleep(interval_sec)
                        try:
                            self.poll_once()
                        except Exception:
                            break

                t = threading.Thread(target=loop, daemon=True)
                t.start()
        except Exception:
            pass

    def _rearm(self, interval_sec: int) -> None:
        try:
            self.page.call_later(interval_sec, lambda: (self.poll_once(), self._rearm(interval_sec)))
        except Exception:
            pass
