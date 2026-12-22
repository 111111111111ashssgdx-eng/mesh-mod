import asyncio
import json
from collections import defaultdict
from datetime import date, datetime, timedelta

import flet as ft

from aurum import weblogin
from aurum.ai_client import AiClient, AiError
from aurum.config import APP_NAME, EDITION, SLOGAN, VERSION
from aurum.consent import ConsentService, moscow_time
from aurum.database import Database
from aurum.grade_calculator import (
    grade_label, weighted_average, grades_needed, outcome_matrix,
)
from aurum.instructions import INSTRUCTIONS, CONNECTION_NOTICE
from aurum.legal import PRIVACY_POLICY, USER_AGREEMENT, PROFILE_CONSENT
from aurum.mesh_api import MeshApiClient
from aurum.portal import MeshPortal
from aurum.repository import (
    DiaryRepository, UnavailableClient, IntegrationUnavailable,
    NetworkUnavailable, AuthorizationRequired, InvalidResponse,
)
from aurum.security import PinManager
from aurum.session import Session
from aurum.theme import palette

WEEKDAYS = ["Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс"]
MONTHS = [
    "января", "февраля", "марта", "апреля", "мая", "июня",
    "июля", "августа", "сентября", "октября", "ноября", "декабря",
]


class Aurum:
    def __init__(self, page):
        self.page = page
        self.db = Database()
        self.security = PinManager()
        self.consent = ConsentService(self.db)
        self.portal = MeshPortal(page)
        self.session = Session(page)
        self.repo = DiaryRepository(self.db)
        self.dark = self.db.get("dark", "1") == "1"
        self.c = palette(self.dark)
        self.screen = "lessons"
        self.day = date.today()
        self.homework_filter = "active"
        self.dialog = None
        self.drawer = None
        self.unlocked = not self.security.enabled()
        self.alive = True
        self.busy = False
        self.booted = False
        self.render_id = 0
        self.sandbox = []
        self.original_marks = []
        self.target = "4.5"
        self.calculator_title = ""
        self.ai_prefill = ""
        self.ai_task = None
        self.ai_key = ""
        self.ai_provider = "gemini"
        self.proxy = ""
        self._wv = None
        self.page.title = APP_NAME
        self.page.padding = 0
        self.page.spacing = 0
        self.page.on_disconnect = self.disconnect
        self.apply_theme()

    def disconnect(self, event):
        self.alive = False

    def apply_theme(self):
        self.c = palette(self.dark)
        self.page.theme_mode = ft.ThemeMode.DARK if self.dark else ft.ThemeMode.LIGHT
        self.page.bgcolor = self.c["background"]
        self.page.theme = ft.Theme(color_scheme_seed=self.c["gold"], use_material3=True)
        self.page.dark_theme = ft.Theme(color_scheme_seed=self.c["gold"], use_material3=True)

    def txt(self, value, size=15, color=None, bold=False, **kw):
        return ft.Text(
            str(value), size=size, color=color or self.c["text"],
            weight=ft.FontWeight.BOLD if bold else ft.FontWeight.NORMAL, **kw,
        )

    def muted(self, value, size=13):
        return self.txt(value, size, self.c["muted"])

    def title(self, value):
        return self.txt(value, 23, bold=True)

    def icon(self, name, size=24, color=None):
        return ft.Icon(name, size=size, color=color or self.c["gold"])

    def icon_button(self, icon, callback, tooltip=""):
        return ft.IconButton(
            icon=icon, icon_color=self.c["gold"], tooltip=tooltip, on_click=callback,
        )

    def card(self, *controls, color=None, on_click=None):
        return ft.Container(
            bgcolor=color or self.c["surface"], border_radius=22, padding=17,
            on_click=on_click,
            content=ft.Column(
                controls=list(controls), spacing=10,
                horizontal_alignment=ft.CrossAxisAlignment.STRETCH,
            ),
        )

    def button(self, label, callback, icon=None, secondary=False):
        return ft.ElevatedButton(
            text=label, icon=icon, height=49,
            bgcolor=self.c["secondary"] if secondary else self.c["gold"],
            color=self.c["text"] if secondary else self.c["gold_text"],
            on_click=callback,
        )

    def field(self, label, value="", multiline=False, secret=False):
        return ft.TextField(
            label=label, value=value, multiline=multiline,
            min_lines=3 if multiline else 1, max_lines=8 if multiline else 1,
            password=secret, can_reveal_password=secret, border_radius=15,
            border_color=self.c["border"], focused_border_color=self.c["gold"],
            color=self.c["text"], bgcolor=self.c["secondary"],
        )

    def pin_field(self, label):
        field = self.field(label, secret=True)
        field.max_length = 4
        field.keyboard_type = ft.KeyboardType.NUMBER
        return field

    def notify(self, message):
        self.page.open(ft.SnackBar(
            content=ft.Text(str(message), color="#FFFFFF"),
            bgcolor="#303036", duration=3500,
        ))

    def close_sheet(self):
        if self.dialog is not None:
            self.page.close(self.dialog)
            self.dialog = None

    def sheet(self, title, controls):
        self.close_sheet()
        height = self.page.height or 800
        self.dialog = ft.BottomSheet(
            bgcolor=self.c["surface"],
            content=ft.Container(
                padding=20, height=min(650, height * 0.82),
                border_radius=26, bgcolor=self.c["surface"],
                content=ft.Column(
                    controls=[
                        ft.Row(controls=[
                            self.txt(title, 19, bold=True, expand=True),
                            self.icon_button(ft.Icons.CLOSE, lambda e: self.close_sheet()),
                        ]),
                        ft.Divider(color=self.c["border"]),
                        ft.ListView(controls=controls, expand=True, spacing=14),
                    ],
                    expand=True,
                ),
            ),
        )
        self.page.open(self.dialog)

    def document(self, title, content):
        self.sheet(title, [
            self.txt(content.strip(), 15, selectable=True),
            self.button("Понятно", lambda e: self.close_sheet()),
        ])

    def confirm(self, title, message, callback):
        def accept(event):
            self.close_sheet()
            try:
                callback()
            except (ValueError, OSError) as error:
                self.notify(error)
        self.sheet(title, [
            self.muted(message, 15),
            self.button("Подтвердить", accept, ft.Icons.CHECK),
            self.button("Отмена", lambda e: self.close_sheet(), secondary=True),
        ])

    def brand(self, large=True):
        return ft.Column(
            controls=[
                ft.Image(src="avatar.png", width=125 if large else 76,
                         height=125 if large else 76, fit=ft.ImageFit.CONTAIN),
                self.txt(APP_NAME, 26 if large else 20, self.c["gold"], True),
                self.txt(EDITION, 12, self.c["gold"], True),
                self.muted(SLOGAN),
            ],
            spacing=7, horizontal_alignment=ft.CrossAxisAlignment.CENTER,
        )

    def display(self, controls, navigation=False, header=False):
        self.render_id += 1
        content = []
        if header:
            content.append(self.header())
        content.append(ft.ListView(controls=controls, expand=True, padding=16, spacing=14))
        if navigation:
            content.append(self.navigation())
        self.page.controls.clear()
        self.page.add(ft.SafeArea(
            expand=True,
            content=ft.Column(
                controls=content, expand=True, spacing=0,
                horizontal_alignment=ft.CrossAxisAlignment.STRETCH,
            ),
        ))

    def start(self):
        if self.security.enabled() and not self.unlocked:
            self.lock_screen()
        elif not self.consent.ready():
            self.welcome()
        elif self.db.get("registration_finished") != "1":
            self.setup()
        else:
            self.render()
            if not self.booted:
                self.booted = True
                self.page.run_task(self.load_session)

    async def load_session(self):
        self.ai_key = await self.session.ai_key()
        self.ai_provider = await self.session.provider()
        self.proxy = await self.session.proxy()
        token = await self.session.token()
        if token:
            self.repo.client = MeshApiClient(token)
            await self.sync(quiet=True)

    def welcome(self):
        agreement = ft.Checkbox(label="Я принимаю пользовательское соглашение",
                                active_color=self.c["gold"])
        privacy = ft.Checkbox(label="Я ознакомился с политикой конфиденциальности",
                              active_color=self.c["gold"])

        def accept(event):
            if agreement.value and privacy.value:
                self.consent.accept()
                self.setup()

        next_button = self.button("Продолжить", accept, ft.Icons.ARROW_FORWARD)
        next_button.disabled = True

        def changed(event):
            next_button.disabled = not (agreement.value and privacy.value)
            next_button.update()

        agreement.on_change = changed
        privacy.on_change = changed
        self.display([
            ft.Container(height=12), self.brand(),
            self.title("Добро пожаловать"),
            self.card(
                ft.ListTile(
                    leading=self.icon(ft.Icons.PRIVACY_TIP_OUTLINED),
                    title=self.txt("Политика конфиденциальности"),
                    on_click=lambda e: self.document("Конфиденциальность", PRIVACY_POLICY),
                ),
                ft.ListTile(
                    leading=self.icon(ft.Icons.DESCRIPTION_OUTLINED),
                    title=self.txt("Пользовательское соглашение"),
                    on_click=lambda e: self.document("Соглашение", USER_AGREEMENT),
                ),
            ),
            self.card(agreement, privacy),
            next_button,
            self.muted(f"Независимое приложение • Версия {VERSION}"),
        ])

    def setup(self):
        self.display([
            self.brand(False),
            self.title("Настройте Aurum"),
            self.card(
                ft.Switch(
                    label="Тёмная тема", value=self.dark,
                    active_color=self.c["gold"],
                    on_change=lambda e: self.change_theme(),
                ),
            ),
            self.connection_card(),
            self.card(
                ft.ListTile(
                    leading=self.icon(ft.Icons.PERSON_OUTLINE),
                    title=self.txt("Локальный профиль"),
                    subtitle=self.muted("Необязательно"),
                    on_click=lambda e: self.profile_form(),
                ),
            ),
            self.button("Продолжить", lambda e: self.finish_setup(), ft.Icons.ARROW_FORWARD),
        ])

    def finish_setup(self):
        self.db.set("registration_finished", "1")
        self.screen = "lessons"
        self.start()

    def connection_card(self):
        return self.card(
            self.txt("Подключение дневника МЭШ", 17, bold=True),
            self.muted(CONNECTION_NOTICE),
            self.button("Войти через МЭШ (мини-браузер)",
                        lambda e: self.go("weblogin"), ft.Icons.LOGIN),
            self.button("Вставить токен вручную",
                        lambda e: self.manual_token(), ft.Icons.KEY, True),
            self.button("Импорт учебных данных",
                        lambda e: self.import_form(), ft.Icons.UPLOAD_FILE, True),
        )

    def login_screen(self):
        return [
            self.title("Вход в МЭШ"),
            self.connection_card(),
            self.card(
                self.muted(
                    "Токен хранится в приватном хранилище приложения, "
                    "не в базе данных и не в коде. Выход удаляет токен."
                ),
                self.button("Инструкция по входу",
                            lambda e: self.platforms(), ft.Icons.INFO_OUTLINE, True),
                self.button("Выйти (удалить токен)",
                            lambda e: self.page.run_task(self.logout),
                            ft.Icons.LOGOUT, True),
            ),
        ]

    def platforms(self):
        self.sheet("Инструкция по входу", [
            self.muted("Выберите операционную систему."),
            *[
                ft.ListTile(
                    leading=self.icon(ft.Icons.PHONE_ANDROID
                                      if name == "Android" else ft.Icons.COMPUTER),
                    title=self.txt(name),
                    on_click=lambda e, name=name: self.instructions(name),
                )
                for name in INSTRUCTIONS
            ],
            self.muted(CONNECTION_NOTICE),
        ])

    def instructions(self, platform):
        controls = []
        for index, (title, description) in enumerate(INSTRUCTIONS[platform], start=1):
            controls.append(self.card(
                self.txt(f"Шаг {index}", 13, self.c["gold"], True),
                self.txt(title, 17, bold=True),
                self.muted(description, 14),
                color=self.c["secondary"],
            ))
        controls.append(self.button("Понятно", lambda e: self.close_sheet(), secondary=True))
        self.sheet(platform, controls)

    def manual_token(self):
        token = self.field("Токен МЭШ (aupd_token)", secret=True)

        def save(event):
            value = (token.value or "").strip().removeprefix("Bearer ").strip()
            if not weblogin.valid_token(value):
                self.notify("Это не похоже на токен МЭШ (JWT).")
                return
            self.close_sheet()
            self.page.run_task(self.connect, value)

        self.sheet("Токен вручную", [
            self.muted(
                "Скопируйте токен из своей сессии на school.mos.ru. "
                "Не передавайте его другим людям."
            ),
            token,
            self.button("Сохранить и подключиться", save, ft.Icons.CHECK),
        ])

    def weblogin_screen(self):
        self._wv = weblogin.create()
        controls = [
            ft.Row(controls=[
                self.icon_button(ft.Icons.ARROW_BACK, lambda e: self.go("login")),
                self.txt("Вход через МЭШ", 17, bold=True, expand=True),
                self.icon_button(ft.Icons.REFRESH, lambda e: self._reload_wv()),
            ]),
            self.muted(weblogin.NOTICE, 12),
            self.button("Я вошёл — забрать токен",
                        lambda e: self.page.run_task(self.grab_token),
                        ft.Icons.VPN_KEY),
        ]
        if self._wv is None:
            controls.append(self.card(
                self.icon(ft.Icons.CLOUD_OFF_OUTLINED, 35),
                self.txt("Мини-браузер недоступен на этой платформе", 16, bold=True),
                self.muted("Используйте вход по токену вручную."),
                self.button("Вставить токен", lambda e: self.manual_token(), ft.Icons.KEY),
            ))
        else:
            controls.append(ft.Container(
                height=520, border_radius=18, clip_behavior=ft.ClipBehavior.ANTI_ALIAS,
                content=self._wv,
            ))
        return controls

    def _reload_wv(self):
        try:
            if self._wv is not None:
                self._wv.reload()
        except Exception:
            pass

    async def grab_token(self):
        token = await weblogin.extract(self._wv)
        if not token:
            self.notify(
                "Токен пока не виден. Дождитесь загрузки дневника после входа "
                "и нажмите ещё раз, либо вставьте токен вручную."
            )
            return
        await self.connect(token)

    async def connect(self, token):
        await self.session.set_token(token)
        self.repo.client = MeshApiClient(token)
        self.screen = "lessons"
        await self.sync()

    async def logout(self):
        await self.session.logout()
        self.repo.client = UnavailableClient()
        self.notify("Токен удалён. Локальная копия данных сохранена.")
        self.render()

    async def sync(self, quiet=False):
        if self.busy:
            return
        self.busy = True
        try:
            updated = await self.repo.refresh()
            if updated and self.unlocked:
                self.render()
                if not quiet:
                    self.notify("Данные обновлены.")
        except AuthorizationRequired as error:
            self.notify(error)
            if self.unlocked:
                self.go("login")
        except (IntegrationUnavailable, NetworkUnavailable, InvalidResponse) as error:
            self.notify(error)
        finally:
            self.busy = False

    def import_form(self):
        raw = self.field("Учебные данные JSON", multiline=True)

        def save(event):
            try:
                result = self.repo.import_text(raw.value or "")
                self.close_sheet()
                self.render()
                self.notify("Импортировано разделов: " + str(len(result)))
            except (ValueError, TypeError) as error:
                self.notify(error)

        self.sheet("Импорт данных", [
            self.muted("Формат Aurum: schedule, homework, grades, attendance, links."),
            raw,
            self.button("Проверить и импортировать", save, ft.Icons.DOWNLOAD),
        ])

    def export_form(self):
        payload = {}
        for section in ("schedule", "homework", "grades", "attendance"):
            snapshot = self.repo.read(section)
            if snapshot is not None:
                payload[section] = snapshot["data"]
        raw = json.dumps(payload, ensure_ascii=False, indent=1)
        self.sheet("Экспорт локальной копии", [
            self.muted("Секреты не экспортируются. Только учебные данные."),
            self.txt(raw, 12, selectable=True),
            self.button("Копировать", lambda e: self._copy(raw), ft.Icons.COPY),
        ])

    def _copy(self, text):
        try:
            self.page.set_clipboard(text)
            self.notify("Скопировано.")
        except Exception:
            self.notify("Буфер обмена недоступен.")

    def lock_screen(self):
        self.close_sheet()
        self.unlocked = False
        code = self.pin_field("PIN-код")

        def unlock(event):
            try:
                if self.security.verify(code.value or ""):
                    self.unlocked = True
                    self.start()
                    return
                code.value = ""
                code.update()
                self.notify(
                    f"Подождите {self.security.remaining()} сек."
                    if self.security.remaining() else "Неверный PIN-код."
                )
            except ValueError as error:
                self.notify(error)

        code.on_submit = unlock
        self.display([
            ft.Container(height=50), self.brand(),
            self.title("Приложение заблокировано"),
            code,
            self.button("Разблокировать", unlock, ft.Icons.LOCK_OPEN),
            self.muted("PIN приложения не является паролем mos.ru."),
        ])

    def pin_settings(self):
        enabled = self.security.enabled()
        old = self.pin_field("Текущий PIN")
        new = self.pin_field("Новый PIN")
        repeat = self.pin_field("Повторите PIN")

        def save(event):
            try:
                if new.value != repeat.value:
                    raise ValueError("PIN-коды не совпадают.")
                if enabled:
                    self.security.change(old.value or "", new.value or "")
                else:
                    self.security.create(new.value or "")
                self.close_sheet()
                self.render()
                self.notify("Настройки защиты сохранены.")
            except (ValueError, OSError) as error:
                self.notify(error)

        def remove(event):
            try:
                self.security.remove(old.value or "")
                self.close_sheet()
                self.render()
                self.notify("PIN отключён.")
            except (ValueError, OSError) as error:
                self.notify(error)

        controls = [self.muted("Ровно четыре цифры. PIN не шифрует базу.")]
        if enabled:
            controls.append(old)
        controls.extend([new, repeat, self.button("Сохранить PIN", save, ft.Icons.LOCK_OUTLINE)])
        if enabled:
            controls.append(self.button("Отключить PIN", remove, secondary=True))
        self.sheet("Безопасность", controls)

    def header(self):
        info = getattr(self.repo.client, "info", {}) or {}
        profile = self.db.profile()
        name = info.get("name") or " ".join(
            v for v in (profile.get("first_name"), profile.get("last_name")) if v
        )
        subtitle = " • ".join(
            v for v in (name, info.get("class") or profile.get("school_class")) if v
        ) or EDITION
        return ft.Container(
            bgcolor=self.c["surface"], padding=7,
            content=ft.Row(
                controls=[
                    self.icon_button(ft.Icons.MENU, lambda e: self.open_menu(), "Меню"),
                    ft.Column(controls=[
                        self.txt(APP_NAME, 16, self.c["gold"], True),
                        self.muted(subtitle, 11),
                    ], spacing=2, expand=True),
                    self.icon_button(ft.Icons.REFRESH,
                                     lambda e: self.page.run_task(self.sync), "Обновить"),
                    self.icon_button(ft.Icons.NOTIFICATIONS_OUTLINED,
                                     lambda e: self.go("reminders"), "Напоминания"),
                    ft.Container(
                        content=ft.Image(src="avatar.png", width=39, height=39),
                        on_click=lambda e: self.go("profile"),
                    ),
                ],
                spacing=2,
            ),
        )

    def open_menu(self):
        def item(icon, label, callback):
            def selected(event):
                if self.drawer is not None:
                    self.page.close(self.drawer)
                callback()
            return ft.ListTile(leading=self.icon(icon),
                               title=self.txt(label, 15), on_click=selected)

        items = [
            ft.Container(padding=20, content=self.brand(False)),
            ft.Divider(color=self.c["border"]),
            item(ft.Icons.LOGIN, "Вход в МЭШ", lambda: self.go("login")),
            item(ft.Icons.PERSON_OUTLINE, "Мой профиль", lambda: self.go("profile")),
            item(ft.Icons.AUTO_AWESOME, "Учебный ИИ", lambda: self.go("ai")),
            item(ft.Icons.NOTIFICATIONS_OUTLINED, "Напоминания", lambda: self.go("reminders")),
            item(ft.Icons.EDIT_NOTE, "Заметки", lambda: self.go("notes")),
            item(ft.Icons.PALETTE_OUTLINED, "Сменить тему", self.change_theme),
            item(ft.Icons.LOCK_OUTLINED, "Безопасность", self.pin_settings),
            item(ft.Icons.SETTINGS_OUTLINED, "Настройки", lambda: self.go("settings")),
            item(ft.Icons.PRIVACY_TIP_OUTLINED, "Политика приложения",
                 lambda: self.document("Конфиденциальность", PRIVACY_POLICY)),
        ]
        if self.security.enabled():
            items.append(item(ft.Icons.LOCK, "Заблокировать", self.lock_screen))
        items.append(ft.Container(padding=18, content=self.muted(f"Версия {VERSION}")))
        self.drawer = ft.NavigationDrawer(bgcolor=self.c["surface"], controls=items)
        self.page.open(self.drawer)

    def navigation(self):
        sections = [
            ("lessons", "Уроки", ft.Icons.CALENDAR_MONTH),
            ("homework", "ДЗ", ft.Icons.MENU_BOOK),
            ("cdz", "ЦДЗ", ft.Icons.QUIZ_OUTLINED),
            ("grades", "Оценки", ft.Icons.BAR_CHART),
            ("more", "Ещё", ft.Icons.MORE_HORIZ),
        ]
        buttons = []
        for key, label, icon in sections:
            selected = key == self.screen or (
                key == "more" and self.screen not in {"lessons", "homework", "cdz", "grades"}
            )
            color = self.c["gold"] if selected else self.c["muted"]
            buttons.append(ft.Container(
                expand=True, padding=8, border_radius=15,
                bgcolor=self.c["highlight"] if selected else self.c["surface"],
                on_click=lambda e, key=key: self.go(key),
                content=ft.Column(
                    controls=[self.icon(icon, 23, color),
                              self.txt(label, 11, color, selected)],
                    spacing=3, horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                ),
            ))
        return ft.Container(bgcolor=self.c["surface"], padding=7,
                            content=ft.Row(controls=buttons, spacing=3))

    def go(self, screen):
        self.close_sheet()
        if screen == "more":
            self.more_menu()
            return
        self.screen = screen
        self.render()

    def more_menu(self):
        self.sheet("Ещё", [
            ft.ListTile(leading=self.icon(ft.Icons.LOGIN), title=self.txt("Вход в МЭШ"),
                        on_click=lambda e: self.go("login")),
            ft.ListTile(leading=self.icon(ft.Icons.EVENT_AVAILABLE),
                        title=self.txt("Посещаемость"),
                        on_click=lambda e: self.go("attendance")),
            ft.ListTile(leading=self.icon(ft.Icons.EDIT_NOTE), title=self.txt("Заметки"),
                        on_click=lambda e: self.go("notes")),
            ft.ListTile(leading=self.icon(ft.Icons.CALCULATE_OUTLINED),
                        title=self.txt("Калькулятор оценок"),
                        on_click=lambda e: self.open_calculator([])),
            ft.ListTile(leading=self.icon(ft.Icons.UPLOAD_FILE), title=self.txt("Импорт данных"),
                        on_click=lambda e: self.import_form()),
            ft.ListTile(leading=self.icon(ft.Icons.DOWNLOAD), title=self.txt("Экспорт данных"),
                        on_click=lambda e: self.export_form()),
            ft.ListTile(leading=self.icon(ft.Icons.SETTINGS_OUTLINED),
                        title=self.txt("Настройки"),
                        on_click=lambda e: self.go("settings")),
        ])

    def change_theme(self):
        self.dark = not self.dark
        self.db.set("dark", "1" if self.dark else "0")
        self.apply_theme()
        self.start()

    def unavailable(self, section):
        return self.card(
            self.icon(ft.Icons.CLOUD_OFF_OUTLINED, 35),
            self.txt("Нет данных", 18, bold=True),
            self.muted(f"Раздел «{section}» ещё не получил учебные данные."),
            self.button("Подключение", lambda e: self.go("login"), ft.Icons.LOGIN),
            self.button("Открыть официальный дневник",
                        lambda e: self.portal.diary(), ft.Icons.OPEN_IN_NEW, True),
        )

    def cache_caption(self, snapshot):
        return self.muted("Локальная копия • " + moscow_time(snapshot["saved_at"]), 12)

    def link_button(self, url, label="Открыть ссылку"):
        def open_link(event):
            if url.startswith("https://"):
                self.page.launch_url(url)
        return self.button(label, open_link, ft.Icons.OPEN_IN_NEW, True)

    def move_day(self, day):
        self.day = day
        self.render()

    def lessons_screen(self):
        snapshot = self.repo.read("schedule")
        schedule = snapshot["data"] if snapshot is not None else {}
        grades = self.repo.read("grades")
        gpa = None
        if grades is not None and grades["data"]:
            gpa = weighted_average([(g["value"], g["weight"]) for g in grades["data"]])
        info = getattr(self.repo.client, "info", {}) or {}
        profile = self.db.profile()
        name = info.get("name") or profile.get("first_name") or "Ученик"
        start = self.day - timedelta(days=self.day.weekday())
        calendar = []
        for index in range(7):
            day = start + timedelta(days=index)
            selected = day == self.day
            control = any(l["control"] for l in schedule.get(day.isoformat(), []))
            color = self.c["gold_text"] if selected else (
                self.c["red"] if index == 6 else self.c["text"]
            )
            calendar.append(ft.Container(
                expand=True, border_radius=16, padding=7,
                bgcolor=self.c["gold"] if selected else self.c["secondary"],
                on_click=lambda e, day=day: self.move_day(day),
                content=ft.Column(
                    controls=[
                        self.txt(WEEKDAYS[index], 11, color),
                        self.txt(day.day, 17, color, True),
                        ft.Container(width=5, height=5, border_radius=5,
                                     bgcolor=self.c["red"] if control
                                     else ft.Colors.TRANSPARENT),
                    ],
                    spacing=3, horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                ),
            ))
        controls = [
            ft.Container(
                border_radius=24, padding=20,
                gradient=ft.LinearGradient(
                    begin=ft.Alignment(-1, -1), end=ft.Alignment(1, 1),
                    colors=[self.c["highlight"], self.c["surface"]],
                ),
                content=ft.Column(controls=[
                    self.txt(f"Привет, {name}!", 21, self.c["gold"], True),
                    self.muted(" • ".join(v for v in (
                        info.get("class") or profile.get("school_class"),
                        f"Средний балл {gpa:.2f}" if gpa else None,
                    ) if v) or SLOGAN),
                ], spacing=6),
            ),
            self.card(
                ft.Row(controls=[
                    self.icon_button(ft.Icons.CHEVRON_LEFT,
                                     lambda e: self.move_day(self.day - timedelta(days=7))),
                    self.txt(f"{self.day.day} {MONTHS[self.day.month - 1]} {self.day.year}",
                             17, bold=True, expand=True),
                    self.icon_button(ft.Icons.CHEVRON_RIGHT,
                                     lambda e: self.move_day(self.day + timedelta(days=7))),
                ]),
                ft.Row(controls=calendar, spacing=4),
                self.button("Сегодня", lambda e: self.move_day(date.today()), secondary=True),
            ),
        ]
        if snapshot is None:
            controls.append(self.unavailable("Расписание"))
            return controls
        controls.append(self.cache_caption(snapshot))
        lessons = schedule.get(self.day.isoformat())
        if lessons is None:
            controls.append(self.card(self.txt("Данные за выбранный день отсутствуют.")))
            return controls
        if not lessons:
            controls.append(self.card(
                self.icon(ft.Icons.EVENT_AVAILABLE, 40),
                self.txt("Уроков и мероприятий нет", 18, bold=True),
            ))
            return controls
        if lessons[0]["cancelled"]:
            controls.append(self.card(self.txt("Первый урок отменён", 16, self.c["red"], True)))
        control_count = sum(item["control"] for item in lessons)
        if control_count:
            controls.append(self.card(
                self.txt(f"Контрольных работ: {control_count}", 16, self.c["orange"], True)))
        now = datetime.now().strftime("%H:%M")
        for number, lesson in enumerate(lessons, 1):
            current = (self.day == date.today()
                       and lesson["start"] <= now < lesson["end"]
                       and not lesson["cancelled"])
            status = []
            if current:
                status.append("Идёт сейчас")
            if lesson["cancelled"]:
                status.append("Отменён")
            if lesson["replaced"]:
                status.append("Замена")
            if lesson["control"]:
                status.append("Контрольная")
            body = [
                self.txt(f"{number}. {lesson['subject']}", 19, bold=True),
                self.txt(f"{lesson['start']} — {lesson['end']}", 15, self.c["gold"], True),
            ]
            if lesson["room"]:
                body.append(self.muted("Кабинет " + lesson["room"]))
            if lesson["teacher"]:
                body.append(self.muted(lesson["teacher"]))
            if status:
                body.append(self.txt(" • ".join(status), 14, self.c["orange"], True))
            if lesson["homework"]:
                body.extend([self.muted("Домашнее задание"),
                             self.txt(lesson["homework"], selectable=True)])
            controls.append(self.card(
                *body,
                color=self.c["highlight"] if current else self.c["surface"],
                on_click=lambda e, lesson=lesson: self.sheet(
                    lesson["subject"],
                    [
                        self.txt(f"{lesson['start']} — {lesson['end']}", 18,
                                 self.c["gold"], True),
                        self.muted("Кабинет: " + (lesson["room"] or "Не указан")),
                        self.muted("Учитель: " + (lesson["teacher"] or "Не указан")),
                        self.txt(lesson["topic"] or "Тема не указана"),
                        self.txt(lesson["homework"] or "Сведения о ДЗ отсутствуют",
                                 selectable=True),
                    ],
                ),
            ))
            if number < len(lessons):
                end = datetime.strptime(lesson["end"], "%H:%M")
                next_start = datetime.strptime(lessons[number]["start"], "%H:%M")
                minutes = int((next_start - end).total_seconds() // 60)
                if minutes > 0:
                    controls.append(self.muted(f"Перемена • {minutes} мин."))
        return controls

    def set_homework_filter(self, value):
        self.homework_filter = value
        self.render()

    def toggle_homework(self, task_id):
        self.db.toggle(self.repo.profile, task_id)
        self.render()

    def homework_screen(self):
        controls = [self.title("Домашние задания")]
        snapshot = self.repo.read("homework")
        if snapshot is None:
            controls.append(self.unavailable("Домашние задания"))
            return controls
        tasks = snapshot["data"]
        today = date.today().isoformat()
        active = [t for t in tasks if t["deadline"] >= today]
        past = [t for t in tasks if t["deadline"] < today]
        controls.extend([
            self.cache_caption(snapshot),
            ft.Row(controls=[
                ft.Container(expand=True, content=self.button(
                    f"Ближайшие · {len(active)}",
                    lambda e: self.set_homework_filter("active"),
                    secondary=self.homework_filter != "active")),
                ft.Container(expand=True, content=self.button(
                    f"Прошедшие · {len(past)}",
                    lambda e: self.set_homework_filter("past"),
                    secondary=self.homework_filter != "past")),
            ]),
        ])
        selected = active if self.homework_filter == "active" else past
        selected.sort(key=lambda t: t["deadline"],
                      reverse=self.homework_filter == "past")
        if not selected:
            controls.append(self.card(self.txt("Заданий в этой группе нет.")))
            return controls
        completed = self.db.completed(self.repo.profile)
        count = sum(t["id"] in completed for t in selected)
        controls.append(self.card(
            self.txt(f"Отмечено: {count} из {len(selected)}", 15, bold=True),
            ft.ProgressBar(value=count / len(selected),
                           color=self.c["gold"], bgcolor=self.c["secondary"]),
            self.muted("Отметки выполнения сохраняются локально."),
        ))
        group = None
        for item in selected:
            if group != item["deadline"]:
                group = item["deadline"]
                day = date.fromisoformat(group)
                title = ("Завтра" if day == date.today() + timedelta(days=1)
                         else "Сегодня" if day == date.today()
                         else day.strftime("%d.%m.%Y"))
                controls.append(self.txt(title, 18, bold=True))
            controls.append(self.card(
                ft.Row(controls=[
                    self.txt(item["subject"], 18, bold=True, expand=True),
                    ft.Checkbox(value=item["id"] in completed,
                                active_color=self.c["gold"],
                                on_change=lambda e, tid=item["id"]:
                                self.toggle_homework(tid)),
                ]),
                self.txt(item["description"], max_lines=4,
                         overflow=ft.TextOverflow.ELLIPSIS),
                self.muted(f"Материалов: {len(item['materials'])} • "
                           f"Ссылок: {len(item.get('links', []))}"),
                self.button("Открыть задание",
                            lambda e, item=item: self.homework_details(item),
                            ft.Icons.ARROW_FORWARD, True),
            ))
        return controls

    def homework_details(self, item):
        controls = [
            self.muted("Срок: " + item["deadline"]),
            self.txt("Описание", 18, bold=True),
            self.txt(item["description"], selectable=True),
        ]
        for material in item["materials"]:
            controls.append(self.card(
                self.txt(material["title"], 16, bold=True),
                self.button("Перейти к материалу",
                            lambda e, url=material["url"]: self.portal.open_cdz(url),
                            ft.Icons.OPEN_IN_NEW),
                color=self.c["secondary"],
            ))
        for url in item.get("links", []):
            controls.append(self.link_button(url, url[:60]))
        controls.extend([
            self.button("Разобрать с ИИ",
                        lambda e: self.ask_ai_for(item), ft.Icons.AUTO_AWESOME, True),
            self.button("Создать заметку",
                        lambda e: self.note_form(item["subject"], item["description"]),
                        ft.Icons.EDIT_NOTE, True),
        ])
        self.sheet(item["subject"], controls)

    def ask_ai_for(self, item):
        self.ai_prefill = (
            f"Предмет: {item['subject']}\nЗадание: {item['description']}\n"
            "Объясни ход решения по шагам и помоги проверить ответ."
        )
        self.go("ai")

    def cdz_screen(self):
        url = self.field("Официальная ссылка на ЦДЗ")

        def open_link(event):
            try:
                self.portal.open_cdz(url.value or "")
            except ValueError as error:
                self.notify(error)

        controls = [
            self.title("Цифровые задания"),
            self.card(
                self.icon(ft.Icons.QUIZ_OUTLINED, 38),
                self.muted("Выполнение и результаты — на официальном сервисе."),
                url,
                self.button("Открыть ЦДЗ", open_link, ft.Icons.OPEN_IN_NEW),
                self.button("Библиотека", lambda e: self.portal.cdz(), secondary=True),
            ),
        ]
        snapshot = self.repo.read("homework")
        if snapshot is not None:
            for item in snapshot["data"]:
                if item["materials"]:
                    controls.append(self.card(
                        self.txt(item["subject"], 17, bold=True),
                        self.muted(f"Материалов: {len(item['materials'])}"),
                        self.button("Открыть материалы",
                                    lambda e, item=item: self.homework_details(item),
                                    secondary=True),
                    ))
        return controls

    def grade_chip(self, value, weight):
        color = (self.c["green"] if value >= 4
                 else self.c["orange"] if value == 3 else self.c["red"])
        return ft.Container(
            bgcolor=self.c["secondary"], padding=10, border_radius=11,
            content=self.txt(grade_label(value, weight), 21, color, True),
        )

    def grades_screen(self):
        controls = [
            self.title("Оценки"),
            self.button("Калькулятор оценок",
                        lambda e: self.open_calculator([]), ft.Icons.CALCULATE_OUTLINED),
        ]
        snapshot = self.repo.read("grades")
        if snapshot is None:
            controls.append(self.unavailable("Оценки"))
            return controls
        controls.append(self.cache_caption(snapshot))
        records = snapshot["data"]
        if not records:
            controls.append(self.card(self.txt("Оценок пока нет.")))
            return controls
        subjects = defaultdict(list)
        for record in records:
            subjects[(record["subject"], record.get("period", ""))].append(record)
        total = weighted_average([(r["value"], r["weight"]) for r in records])
        controls.append(self.card(
            self.muted("Средневзвешенное по загруженным оценкам"),
            self.txt(f"{total:.2f}", 35, self.c["gold"], True),
            self.muted("Расчёт Aurum не является официальной итоговой оценкой."),
        ))
        for (subject, period), items in sorted(subjects.items()):
            items.sort(key=lambda i: i["date"])
            marks = [(i["value"], i["weight"]) for i in items]
            average = weighted_average(marks)
            need5 = grades_needed(marks, 4.5)
            need4 = grades_needed(marks, 3.5)

            def goal_text(count):
                return ("цель достигнута" if count == 0
                        else "—" if count is None else f"{count}×5")

            controls.append(self.card(
                ft.Row(controls=[
                    self.txt(subject, 18, bold=True, expand=True),
                    self.txt(f"{average:.2f}", 21, self.c["gold"], True),
                ]),
                self.muted(period or "Период не указан"),
                ft.Row(controls=[self.grade_chip(i["value"], i["weight"]) for i in items],
                       wrap=True, spacing=7),
                self.muted(f"До «5»: {goal_text(need5)} • До «4»: {goal_text(need4)}", 12),
                self.button("Спрогнозировать результат",
                            lambda e, marks=marks, subject=subject:
                            self.open_calculator(marks, subject),
                            ft.Icons.CALCULATE_OUTLINED, True),
            ))
        return controls

    def open_calculator(self, marks, subject=""):
        self.original_marks = list(marks)
        self.sandbox = list(marks)
        self.calculator_title = subject
        self.go("calculator")

    def calculator_screen(self):
        target = self.field("Целевой средний балл", self.target)
        weight = self.field("Вес новой оценки", "1")

        def add(value):
            try:
                w = int(weight.value or "1")
                if not 1 <= w <= 100:
                    raise ValueError
                self.sandbox.append((value, w))
                self.render()
            except ValueError:
                self.notify("Вес должен быть от 1 до 100.")

        def remove(index):
            self.sandbox.pop(index)
            self.render()

        def calculate(event):
            try:
                value = float((target.value or "").replace(",", "."))
                if not 1 <= value <= 5:
                    raise ValueError
                self.target = str(value)
                self.render()
            except ValueError:
                self.notify("Цель должна быть от 1 до 5.")

        average = weighted_average(self.sandbox)
        controls = [
            self.title("Калькулятор оценок"),
            self.muted(self.calculator_title or "Свободная песочница"),
            self.card(
                self.muted("Прогнозируемый средний балл"),
                self.txt("—" if average is None else f"{average:.2f}",
                         36, self.c["gold"], True),
                self.muted("Изменения не затрагивают настоящие оценки."),
            ),
            self.card(
                weight,
                ft.Row(controls=[
                    ft.Container(expand=True, content=self.button(
                        str(v), lambda e, v=v: add(v), secondary=True))
                    for v in (2, 3, 4, 5)
                ], spacing=5),
                self.button("Вернуть исходные оценки",
                            lambda e: self.reset_sandbox(), secondary=True),
            ),
        ]
        if self.sandbox:
            controls.append(self.card(
                self.muted("Нажмите на оценку для удаления."),
                ft.Row(controls=[
                    ft.Container(content=self.grade_chip(v, w),
                                 on_click=lambda e, i=i: remove(i))
                    for i, (v, w) in enumerate(self.sandbox)
                ], wrap=True),
            ))
        controls.append(self.card(target, self.button("Рассчитать", calculate,
                                                      ft.Icons.CALCULATE_OUTLINED)))
        if self.sandbox:
            count = grades_needed(self.sandbox, self.target)
            controls.append(self.card(
                self.txt("План достижения цели", 18, bold=True),
                self.txt(
                    "Цель уже достигнута." if count == 0
                    else "Цель недостижима этим способом." if count is None
                    else f"Необходимо пятёрок ×1: {count}",
                    16, self.c["gold"], True,
                ),
                *[
                    self.muted(
                        f"Оценка {item['grade']} с весом {item['weight']} — "
                        + ("недостижимо" if item["needed"] is None
                           else f"{item['needed']} шт.")
                    )
                    for item in outcome_matrix(self.sandbox, self.target)
                ],
            ))
        return controls

    def reset_sandbox(self):
        self.sandbox = list(self.original_marks)
        self.render()

    def attendance_screen(self):
        controls = [self.title("Посещаемость")]
        snapshot = self.repo.read("attendance")
        if snapshot is None:
            controls.append(self.unavailable("Посещаемость"))
            return controls
        controls.append(self.cache_caption(snapshot))
        if not snapshot["data"]:
            controls.append(self.card(self.txt("Записей нет.")))
        for item in sorted(snapshot["data"], key=lambda i: i["date"], reverse=True):
            controls.append(self.card(
                self.txt(item["date"], 17, bold=True),
                self.txt("Вход: " + (item["entry"] or "—"), color=self.c["green"]),
                self.txt("Выход: " + (item["exit"] or "—"), color=self.c["gold"]),
            ))
        return controls

    def note_form(self, initial_title="", initial_content=""):
        title = self.field("Название", initial_title)
        content = self.field("Текст заметки", initial_content, multiline=True)

        def save(event):
            try:
                self.db.add_note(title.value or "", content.value or "")
                self.close_sheet()
                self.go("notes")
            except ValueError as error:
                self.notify(error)

        self.sheet("Новая заметка", [
            title, content, self.button("Сохранить", save, ft.Icons.SAVE_OUTLINED),
        ])

    def notes_screen(self):
        controls = [self.title("Заметки"),
                    self.button("Создать заметку", lambda e: self.note_form(), ft.Icons.ADD)]
        notes = self.db.notes()
        if not notes:
            controls.append(self.card(self.muted("Здесь можно сохранять учебные заметки.")))
        for note in notes:
            controls.append(self.card(
                self.txt(note["title"], 18, bold=True),
                self.txt(note["content"], selectable=True),
                self.muted(moscow_time(note["created_at"])),
                self.button("Удалить",
                            lambda e, rid=note["id"]: self.delete_record("notes", rid),
                            ft.Icons.DELETE_OUTLINE, True),
            ))
        return controls

    def delete_record(self, table, record_id):
        self.db.delete(table, record_id)
        self.render()

    def reminder_form(self):
        title = self.field("Название")
        event_time = self.field(
            "ГГГГ-ММ-ДД ЧЧ:ММ",
            (datetime.now() + timedelta(hours=1)).strftime("%Y-%m-%d %H:%M"),
        )

        def save(event):
            try:
                self.db.add_reminder(title.value or "", event_time.value or "")
                self.close_sheet()
                self.render()
            except ValueError as error:
                self.notify(error)

        self.sheet("Новое напоминание", [
            title, event_time,
            self.muted("Используется местное время устройства."),
            self.button("Сохранить", save, ft.Icons.NOTIFICATIONS_OUTLINED),
        ])

    def reminders_screen(self):
        controls = [
            self.title("Напоминания"),
            self.muted("Показываются во время работы приложения."),
            self.button("Добавить", lambda e: self.reminder_form(), ft.Icons.ADD),
        ]
        for reminder in self.db.reminders():
            controls.append(self.card(
                self.txt(reminder["title"], 17, bold=True),
                self.muted(reminder["event_time"]),
                self.muted("Показано" if reminder["fired"] else "Запланировано"),
                self.button("Удалить",
                            lambda e, rid=reminder["id"]:
                            self.delete_record("reminders", rid), secondary=True),
            ))
        return controls

    async def reminder_loop(self):
        while self.alive:
            await asyncio.sleep(15)
            if (not self.unlocked or not self.consent.ready()
                    or self.db.get("registration_finished") != "1"):
                continue
            reminder = self.db.due_reminder()
            if reminder:
                self.notify("Напоминание: " + reminder["title"])
                self.db.fire_reminder(reminder["id"])

    def ai_screen(self):
        prompt = self.field("Учебный вопрос", self.ai_prefill, multiline=True)
        self.ai_prefill = ""
        key = self.field("API-ключ (хранится только на устройстве)", self.ai_key, secret=True)
        provider = ft.Dropdown(
            label="Провайдер", value=self.ai_provider,
            options=[ft.dropdown.Option("gemini", "Gemini"),
                     ft.dropdown.Option("openai", "OpenAI")],
            border_radius=15,
        )
        proxy = self.field("Прокси для ИИ (необязательно; ключ пройдёт через прокси)",
                           self.proxy)
        consent = ft.Checkbox(
            label="Разрешаю отправить введённый текст внешнему сервису ИИ",
            active_color=self.c["gold"],
        )
        result = ft.Markdown(value="", selectable=True,
                             extension_set=ft.MarkdownExtensionSet.GITHUB_WEB)
        progress = ft.ProgressRing(width=28, height=28, color=self.c["gold"], visible=False)
        send_button = self.button("Получить объяснение", None, ft.Icons.AUTO_AWESOME)
        cancel_button = self.button("Отменить", None, ft.Icons.STOP_CIRCLE_OUTLINED, True)
        cancel_button.visible = False

        async def send(event):
            if not consent.value:
                self.notify("Подтвердите отправку текста.")
                return
            if send_button.disabled:
                return
            self.ai_key = (key.value or "").strip()
            self.ai_provider = provider.value or "gemini"
            self.proxy = (proxy.value or "").strip()
            await self.session.set_ai_key(self.ai_key)
            await self.session.set_provider(self.ai_provider)
            await self.session.set_proxy(self.proxy)
            client = AiClient(self.ai_provider, self.ai_key, self.proxy)
            current_render = self.render_id
            send_button.disabled = True
            progress.visible = True
            cancel_button.visible = True
            result.value = "Готовлю учебный разбор…"
            self.page.update()

            async def run():
                try:
                    answer = await client.ask(prompt.value or "")
                except AiError as error:
                    answer = f"`{error}`"
                except asyncio.CancelledError:
                    answer = "Запрос отменён."
                if self.alive and current_render == self.render_id and self.unlocked:
                    result.value = answer
                    send_button.disabled = False
                    progress.visible = False
                    cancel_button.visible = False
                    self.page.update()

            self.ai_task = asyncio.create_task(run())

        def cancel(event):
            if self.ai_task and not self.ai_task.done():
                self.ai_task.cancel()

        send_button.on_click = send
        cancel_button.on_click = cancel
        return [
            self.title("Учебный ИИ"),
            self.card(
                self.muted(
                    "Отправляется только введённый текст. Не указывайте ФИО, класс, "
                    "данные аккаунта и ссылки. Ключ не попадает в базу и в репозиторий. "
                    "Использование API может быть платным."
                ),
                provider, key, proxy, prompt, consent,
                send_button, cancel_button, progress,
            ),
            self.card(
                self.txt("Объяснение", 18, bold=True),
                result,
                self.muted("Проверяйте ответы самостоятельно."),
            ),
        ]

    def profile_form(self):
        profile = self.db.profile()
        first_name = self.field("Имя", profile.get("first_name", ""))
        last_name = self.field("Фамилия", profile.get("last_name", ""))
        school_class = self.field("Класс", profile.get("school_class", ""))
        consent = ft.Checkbox(label="Разрешаю локальное хранение указанных сведений",
                              active_color=self.c["gold"])

        def save(event):
            if not consent.value:
                self.notify("Подтвердите разрешение на хранение профиля.")
                return
            try:
                self.db.save_profile(first_name.value or "", last_name.value or "",
                                     school_class.value or "")
                self.close_sheet()
                self.start()
            except ValueError as error:
                self.notify(error)

        self.sheet("Локальный профиль", [
            self.muted(PROFILE_CONSENT),
            first_name, last_name, school_class, consent,
            self.button("Сохранить профиль", save, ft.Icons.SAVE_OUTLINED),
        ])

    def profile_screen(self):
        profile = self.db.profile()
        info = getattr(self.repo.client, "info", {}) or {}
        return [
            self.title("Мой профиль"),
            self.card(
                self.brand(False),
                self.txt(info.get("name") or " ".join(
                    v for v in (profile.get("first_name"), profile.get("last_name")) if v
                ) or "Профиль не заполнен", 20, bold=True),
                self.muted("Класс: " + (info.get("class")
                                        or profile.get("school_class") or "Не указан")),
                self.button("Изменить локальный профиль",
                            lambda e: self.profile_form(), ft.Icons.EDIT_OUTLINED),
                self.button("Удалить сведения профиля",
                            lambda e: self.confirm(
                                "Удаление профиля",
                                "Имя, фамилия и класс будут удалены.",
                                self.remove_profile),
                            ft.Icons.DELETE_OUTLINE, True),
                self.button("Отозвать согласия",
                            lambda e: self.confirm(
                                "Отзыв согласий",
                                "Подтверждение документов будет отозвано.",
                                self.withdraw),
                            secondary=True),
            ),
        ]

    def remove_profile(self):
        self.db.delete_profile()
        self.render()

    def withdraw(self):
        self.consent.withdraw()
        self.welcome()

    def erase_form(self):
        pin = self.pin_field("Подтвердите текущий PIN")

        def erase(event):
            try:
                if self.security.enabled():
                    self.security.remove(pin.value or "")
                self.db.erase()
                self.page.run_task(self.session.clear)
                self.repo.client = UnavailableClient()
                self.unlocked = True
                self.sandbox = []
                self.original_marks = []
                self.screen = "lessons"
                self.close_sheet()
                self.welcome()
            except (ValueError, OSError) as error:
                self.notify(error)

        controls = [
            self.txt("Удалить все локальные данные?", 18, bold=True),
            self.muted("Профиль, согласия, учебные данные, заметки, напоминания, "
                       "PIN, токен МЭШ и ключ ИИ будут удалены."),
        ]
        if self.security.enabled():
            controls.append(pin)
        controls.extend([
            self.button("Удалить все данные", erase, ft.Icons.DELETE_OUTLINE),
            self.button("Отмена", lambda e: self.close_sheet(), secondary=True),
        ])
        self.sheet("Сброс приложения", controls)

    def settings_screen(self):
        return [
            self.title("Настройки"),
            self.card(
                ft.Image(src="cover.png", height=155, fit=ft.ImageFit.CONTAIN),
                self.txt(APP_NAME, 21, self.c["gold"], True),
                self.muted(f"{EDITION} • {VERSION}"),
            ),
            self.card(
                ft.Switch(label="Тёмная тема", value=self.dark,
                          active_color=self.c["gold"],
                          on_change=lambda e: self.change_theme()),
                ft.ListTile(leading=self.icon(ft.Icons.LOGIN),
                            title=self.txt("Вход в МЭШ"),
                            on_click=lambda e: self.go("login")),
                ft.ListTile(leading=self.icon(ft.Icons.LOCK_OUTLINE),
                            title=self.txt("Защита приложения"),
                            subtitle=self.muted("PIN установлен" if self.security.enabled()
                                                else "PIN не установлен"),
                            on_click=lambda e: self.pin_settings()),
                ft.ListTile(leading=self.icon(ft.Icons.AUTO_AWESOME),
                            title=self.txt("Учебный ИИ"),
                            on_click=lambda e: self.go("ai")),
            ),
            self.card(
                self.txt("Управление данными", 18, bold=True),
                self.button("Экспорт локальной копии",
                            lambda e: self.export_form(), ft.Icons.DOWNLOAD, True),
                self.button("Очистить учебные данные",
                            lambda e: self.confirm(
                                "Очистить дневник",
                                "Локальные копии и отметки выполнения будут удалены.",
                                self.clear_diary), secondary=True),
                self.button("Удалить все мои данные",
                            lambda e: self.erase_form(), ft.Icons.DELETE_OUTLINE, True),
            ),
            self.card(
                self.muted(
                    "Независимое приложение. Не является официальным продуктом МЭШ. "
                    "Сервер разработчика не подключён: токен, ключ ИИ и учебные "
                    "данные не покидают устройство."
                ),
                self.button("Политика приложения",
                            lambda e: self.document("Конфиденциальность", PRIVACY_POLICY),
                            secondary=True),
            ),
        ]

    def clear_diary(self):
        self.repo.clear()
        self.render()
        self.notify("Учебные данные удалены.")

    def render(self):
        if not self.unlocked:
            self.lock_screen()
            return
        if not self.consent.ready():
            self.welcome()
            return
        if self.db.get("registration_finished") != "1":
            self.setup()
            return
        screens = {
            "lessons": self.lessons_screen,
            "homework": self.homework_screen,
            "cdz": self.cdz_screen,
            "grades": self.grades_screen,
            "calculator": self.calculator_screen,
            "attendance": self.attendance_screen,
            "notes": self.notes_screen,
            "reminders": self.reminders_screen,
            "ai": self.ai_screen,
            "profile": self.profile_screen,
            "settings": self.settings_screen,
            "login": self.login_screen,
            "weblogin": self.weblogin_screen,
        }
        builder = screens.get(self.screen, self.lessons_screen)
        self.display(builder(), navigation=True, header=True)


def main(page: ft.Page):
    application = Aurum(page)
    application.start()
    page.run_task(application.reminder_loop)
