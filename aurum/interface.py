import asyncio

from collections import defaultdict
from datetime import date, datetime, timedelta

import flet as ft

from aurum.ai_client import AiError, explain_task

from aurum.config import (
    APP_NAME,
    EDITION,
    SLOGAN,
    VERSION,
)

from aurum.consent import ConsentService, moscow_time

from aurum.database import Database

from aurum.grade_calculator import (
    grade_label,
    weighted_average,
    grades_needed,
    outcome_matrix,
)

from aurum.instructions import (
    INSTRUCTIONS,
    CONNECTION_NOTICE,
)

from aurum.legal import (
    PRIVACY_POLICY,
    USER_AGREEMENT,
    PROFILE_CONSENT,
)

from aurum.portal import MeshPortal

from aurum.repository import (
    DiaryRepository,
    IntegrationUnavailable,
    NetworkUnavailable,
    AuthorizationRequired,
    InvalidResponse,
)

from aurum.security import PinManager

from aurum.theme import palette


WEEKDAYS = [
    "Пн",
    "Вт",
    "Ср",
    "Чт",
    "Пт",
    "Сб",
    "Вс",
]

MONTHS = [
    "января",
    "февраля",
    "марта",
    "апреля",
    "мая",
    "июня",
    "июля",
    "августа",
    "сентября",
    "октября",
    "ноября",
    "декабря",
]


class Aurum:

    def __init__(self, page):
        self.page = page

        self.db = Database()
        self.security = PinManager()
        self.consent = ConsentService(self.db)
        self.portal = MeshPortal(page)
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
        self.render_id = 0

        self.sandbox = []
        self.original_marks = []
        self.target = "4.5"
        self.calculator_title = ""

        self.page.title = APP_NAME
        self.page.padding = 0
        self.page.spacing = 0

        self.page.on_disconnect = self.disconnect

        self.apply_theme()

    def disconnect(self, event):
        self.alive = False

    def apply_theme(self):
        self.c = palette(self.dark)

        self.page.theme_mode = (
            ft.ThemeMode.DARK
            if self.dark
            else ft.ThemeMode.LIGHT
        )

        self.page.bgcolor = self.c["background"]

        self.page.theme = ft.Theme(
            color_scheme_seed=self.c["gold"],
            use_material3=True,
        )

        self.page.dark_theme = ft.Theme(
            color_scheme_seed=self.c["gold"],
            use_material3=True,
        )

    def txt(self, value, size=15, color=None, bold=False, **kwargs):
        return ft.Text(
            str(value),
            size=size,
            color=color or self.c["text"],
            weight=(
                ft.FontWeight.BOLD
                if bold
                else ft.FontWeight.NORMAL
            ),
            **kwargs,
        )

    def muted(self, value, size=13):
        return self.txt(
            value,
            size,
            self.c["muted"],
        )

    def title(self, value):
        return self.txt(
            value,
            23,
            bold=True,
        )

    def icon(self, name, size=24, color=None):
        return ft.Icon(
            name,
            size=size,
            color=color or self.c["gold"],
        )

    def icon_button(self, icon, callback, tooltip=""):
        return ft.IconButton(
            icon=icon,
            icon_color=self.c["gold"],
            tooltip=tooltip,
            on_click=callback,
        )

    def card(self, *controls, color=None, on_click=None):
        return ft.Container(
            bgcolor=color or self.c["surface"],
            border_radius=22,
            padding=17,
            on_click=on_click,
            content=ft.Column(
                controls=list(controls),
                spacing=10,
                horizontal_alignment=ft.CrossAxisAlignment.STRETCH,
            ),
        )

    def button(self, label, callback, icon=None, secondary=False):
        return ft.ElevatedButton(
            text=label,
            icon=icon,
            height=49,
            bgcolor=(
                self.c["secondary"]
                if secondary
                else self.c["gold"]
            ),
            color=(
                self.c["text"]
                if secondary
                else self.c["gold_text"]
            ),
            on_click=callback,
        )

    def field(self, label, value="", multiline=False, secret=False):
        return ft.TextField(
            label=label,
            value=value,
            multiline=multiline,
            min_lines=3 if multiline else 1,
            max_lines=8 if multiline else 1,
            password=secret,
            can_reveal_password=secret,
            border_radius=15,
            border_color=self.c["border"],
            focused_border_color=self.c["gold"],
            color=self.c["text"],
            bgcolor=self.c["secondary"],
        )

    def pin_field(self, label):
        field = self.field(label, secret=True)

        field.max_length = 4
        field.keyboard_type = ft.KeyboardType.NUMBER

        return field

    def action(self, icon, title, callback, subtitle=None):
        return ft.ListTile(
            leading=self.icon(icon),
            title=self.txt(title, 15, bold=True),
            subtitle=self.muted(subtitle) if subtitle else None,
            trailing=self.icon(
                ft.Icons.CHEVRON_RIGHT,
                21,
                self.c["muted"],
            ),
            on_click=callback,
        )

    def notify(self, message):
        self.page.open(
            ft.SnackBar(
                content=ft.Text(
                    str(message),
                    color="#FFFFFF",
                ),
                bgcolor="#303036",
                duration=3500,
            )
        )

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
                padding=20,
                height=min(650, height * 0.82),
                border_radius=26,
                bgcolor=self.c["surface"],
                content=ft.Column(
                    controls=[
                        ft.Row(
                            controls=[
                                self.txt(
                                    title,
                                    19,
                                    bold=True,
                                    expand=True,
                                ),
                                self.icon_button(
                                    ft.Icons.CLOSE,
                                    lambda e: self.close_sheet(),
                                ),
                            ]
                        ),
                        ft.Divider(color=self.c["border"]),
                        ft.ListView(
                            controls=controls,
                            expand=True,
                            spacing=14,
                        ),
                    ],
                    expand=True,
                ),
            ),
        )

        self.page.open(self.dialog)

    def document(self, title, content):
        self.sheet(
            title,
            [
                self.txt(content.strip(), 15, selectable=True),
                self.button(
                    "Понятно",
                    lambda e: self.close_sheet(),
                ),
            ],
        )

    def confirm(self, title, message, callback):
        def accept(event):
            self.close_sheet()

            try:
                callback()
            except (ValueError, OSError) as error:
                self.notify(error)

        self.sheet(
            title,
            [
                self.muted(message, 15),
                self.button(
                    "Подтвердить",
                    accept,
                    ft.Icons.CHECK,
                ),
                self.button(
                    "Отмена",
                    lambda e: self.close_sheet(),
                    secondary=True,
                ),
            ],
        )

    def brand(self, large=True):
        return ft.Column(
            controls=[
                ft.Image(
                    src="avatar.png",
                    width=125 if large else 76,
                    height=125 if large else 76,
                    fit=ft.ImageFit.CONTAIN,
                ),
                self.txt(
                    APP_NAME,
                    26 if large else 20,
                    self.c["gold"],
                    True,
                ),
                self.txt(
                    EDITION,
                    12,
                    self.c["gold"],
                    True,
                ),
                self.muted(SLOGAN),
            ],
            spacing=7,
            horizontal_alignment=ft.CrossAxisAlignment.CENTER,
        )

    def display(self, controls, navigation=False, header=False):
        self.render_id += 1

        content = []

        if header:
            content.append(self.header())

        content.append(
            ft.ListView(
                controls=controls,
                expand=True,
                padding=16,
                spacing=14,
            )
        )

        if navigation:
            content.append(self.navigation())

        self.page.controls.clear()

        self.page.add(
            ft.SafeArea(
                expand=True,
                content=ft.Column(
                    controls=content,
                    expand=True,
                    spacing=0,
                    horizontal_alignment=ft.CrossAxisAlignment.STRETCH,
                ),
            )
        )

    def start(self):
        if self.security.enabled() and not self.unlocked:
            self.lock_screen()
        elif not self.consent.ready():
            self.welcome()
        elif self.db.get("registration_finished") != "1":
            self.setup()
        else:
            self.render()

    # -------------------------------------------------------------------------
    # ПЕРВЫЙ ЗАПУСК
    # -------------------------------------------------------------------------

    def welcome(self):
        agreement = ft.Checkbox(
            label="Я принимаю пользовательское соглашение",
            active_color=self.c["gold"],
        )

        privacy = ft.Checkbox(
            label="Я ознакомился с политикой конфиденциальности",
            active_color=self.c["gold"],
        )

        def accept(event):
            if not agreement.value or not privacy.value:
                return

            self.consent.accept()
            self.setup()

        next_button = self.button(
            "Продолжить регистрацию",
            accept,
            ft.Icons.ARROW_FORWARD,
        )

        next_button.disabled = True

        def changed(event):
            next_button.disabled = not (
                agreement.value and privacy.value
            )

            next_button.update()

        agreement.on_change = changed
        privacy.on_change = changed

        self.display([
            ft.Container(height=12),
            self.brand(),
            self.title("Добро пожаловать"),
            self.muted(
                "Перед началом работы ознакомьтесь "
                "с документами приложения.",
                15,
            ),
            self.card(
                self.action(
                    ft.Icons.PRIVACY_TIP_OUTLINED,
                    "Политика конфиденциальности",
                    lambda e: self.document(
                        "Конфиденциальность",
                        PRIVACY_POLICY,
                    ),
                ),
                self.action(
                    ft.Icons.DESCRIPTION_OUTLINED,
                    "Правила пользования",
                    lambda e: self.document(
                        "Пользовательское соглашение",
                        USER_AGREEMENT,
                    ),
                ),
                self.action(
                    ft.Icons.PERSON_OUTLINE,
                    "Обработка данных профиля",
                    lambda e: self.document(
                        "Локальный профиль",
                        PROFILE_CONSENT,
                    ),
                ),
            ),
            self.card(
                agreement,
                privacy,
            ),
            next_button,
            ft.TextButton(
                text="Отказаться",
                on_click=lambda e: self.refused(),
            ),
            self.muted(
                f"Независимое приложение • Версия {VERSION}"
            ),
        ])

    def refused(self):
        self.display([
            self.brand(),
            self.title("Регистрация остановлена"),
            self.muted(
                "Вы можете закрыть приложение или вернуться "
                "к ознакомлению с документами.",
                15,
            ),
            self.button(
                "Вернуться",
                lambda e: self.welcome(),
            ),
        ])

    # -------------------------------------------------------------------------
    # ПЕРВОНАЧАЛЬНАЯ НАСТРОЙКА
    # -------------------------------------------------------------------------

    def setup(self):
        self.display([
            ft.Row(
                controls=[
                    self.icon_button(
                        ft.Icons.MENU,
                        lambda e: self.open_menu(True),
                        "Меню",
                    ),
                    self.txt(
                        "Первоначальная настройка",
                        17,
                        bold=True,
                        expand=True,
                    ),
                    self.icon_button(
                        ft.Icons.INFO_OUTLINE,
                        lambda e: self.platforms(),
                    ),
                ],
            ),
            self.brand(False),
            self.title("Настройте Aurum"),
            self.card(
                self.txt("Оформление", 17, bold=True),
                ft.Switch(
                    label=(
                        "Тёмная тема"
                        if self.dark
                        else "Светлая тема"
                    ),
                    value=self.dark,
                    active_color=self.c["gold"],
                    on_change=lambda e: self.change_theme(),
                ),
                self.muted(
                    "Вы сможете изменить оформление позднее."
                ),
            ),
            self.connection_card(),
            self.card(
                self.action(
                    ft.Icons.PERSON_OUTLINE,
                    "Локальный профиль",
                    lambda e: self.profile_form(),
                    "Необязательно",
                ),
                self.muted(
                    "Имя, фамилия и класс сохраняются "
                    "только на этом устройстве."
                ),
            ),
            self.card(
                self.icon(ft.Icons.LOCK_OUTLINE),
                self.txt("Защита приложения", 17, bold=True),
                self.muted(
                    "Четырёхзначный PIN можно будет установить "
                    "позднее в настройках."
                ),
            ),
            self.button(
                "Продолжить без синхронизации",
                lambda e: self.finish_setup(),
                ft.Icons.ARROW_FORWARD,
            ),
            self.button(
                "Назад",
                lambda e: self.welcome(),
                secondary=True,
            ),
        ])

    def finish_setup(self):
        self.db.set("registration_finished", "1")
        self.screen = "lessons"
        self.render()

    def connection_card(self):
        return self.card(
            ft.Row(
                controls=[
                    self.icon(ft.Icons.SCHOOL_OUTLINED),
                    self.txt(
                        "Подключение дневника",
                        17,
                        bold=True,
                        expand=True,
                    ),
                    self.icon_button(
                        ft.Icons.INFO_OUTLINE,
                        lambda e: self.platforms(),
                    ),
                ],
            ),
            self.txt(
                "Источник не подключён",
                14,
                self.c["orange"],
                True,
            ),
            self.muted(CONNECTION_NOTICE),
            self.button(
                "Открыть официальный дневник",
                lambda e: self.portal.diary(),
                ft.Icons.OPEN_IN_NEW,
            ),
            self.button(
                "Импорт учебных данных",
                lambda e: self.import_form(),
                ft.Icons.UPLOAD_FILE,
                True,
            ),
        )

    def platforms(self):
        icons = {
            "Windows": ft.Icons.COMPUTER,
            "Android": ft.Icons.ANDROID,
            "iOS": ft.Icons.PHONE_IPHONE,
            "macOS": ft.Icons.LAPTOP_MAC,
        }

        self.sheet(
            "Инструкция по входу",
            [
                self.muted(
                    "Выберите операционную систему."
                ),
                *[
                    self.action(
                        icons[name],
                        name,
                        lambda e, name=name: self.instructions(name),
                    )
                    for name in INSTRUCTIONS
                ],
                self.muted(CONNECTION_NOTICE),
            ],
        )

    def instructions(self, platform):
        controls = []

        for index, (title, description) in enumerate(
            INSTRUCTIONS[platform],
            start=1,
        ):
            controls.append(
                self.card(
                    self.txt(
                        f"Шаг {index}",
                        13,
                        self.c["gold"],
                        True,
                    ),
                    self.txt(title, 17, bold=True),
                    self.muted(description, 14),
                    color=self.c["secondary"],
                )
            )

        controls.extend([
            self.muted(CONNECTION_NOTICE),
            self.button(
                "Открыть МЭШ",
                lambda e: self.portal.diary(),
            ),
            self.button(
                "Выбрать другую систему",
                lambda e: self.platforms(),
                secondary=True,
            ),
            self.button(
                "Понятно",
                lambda e: self.close_sheet(),
                secondary=True,
            ),
        ])

        self.sheet(platform, controls)

    def import_form(self):
        raw = self.field(
            "Учебные данные в формате JSON",
            multiline=True,
        )

        hint = self.muted(
            "Поддерживается собственный формат Aurum: "
            "schedule, homework, grades, attendance. "
            "Это не форма авторизации. Не вставляйте "
            "пароли, cookie или данные сессии."
        )

        def save(event):
            try:
                result = self.repo.import_text(raw.value or "")

                raw.value = ""

                self.close_sheet()
                self.start()

                self.notify(
                    "Импортировано разделов: "
                    + str(len(result))
                )

            except (ValueError, TypeError) as error:
                self.notify(error)

        self.sheet(
            "Импорт учебных данных",
            [
                hint,
                raw,
                self.muted(
                    "Переданные разделы заменят их локальные копии. "
                    "Данные остаются на текущем устройстве."
                ),
                self.button(
                    "Проверить и импортировать",
                    save,
                    ft.Icons.DOWNLOAD,
                ),
            ],
        )

    # -------------------------------------------------------------------------
    # ЗАЩИТА
    # -------------------------------------------------------------------------

    def lock_screen(self):
        self.close_sheet()

        self.unlocked = False

        code = self.pin_field("PIN-код")

        def unlock(event):
            try:
                if self.security.verify(code.value or ""):
                    code.value = ""
                    self.unlocked = True
                    self.start()
                    return

                code.value = ""
                code.update()

                if self.security.remaining():
                    self.notify(
                        "Слишком много попыток. Подождите 30 секунд."
                    )
                else:
                    self.notify("Неверный PIN-код.")

            except ValueError as error:
                self.notify(error)

        code.on_submit = unlock

        self.display([
            ft.Container(height=50),
            self.brand(),
            self.title("Приложение заблокировано"),
            self.muted("Введите четыре цифры PIN-кода."),
            code,
            self.button(
                "Разблокировать",
                unlock,
                ft.Icons.LOCK_OPEN,
            ),
            self.muted(
                "PIN приложения не является паролем mos.ru."
            ),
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
                    self.security.change(
                        old.value or "",
                        new.value or "",
                    )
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

        controls = [
            self.muted(
                "Используйте ровно четыре цифры. "
                "PIN ограничивает доступ к интерфейсу, "
                "но не шифрует локальную базу."
            )
        ]

        if enabled:
            controls.append(old)

        controls.extend([
            new,
            repeat,
            self.button(
                "Сохранить PIN",
                save,
                ft.Icons.LOCK_OUTLINE,
            ),
        ])

        if enabled:
            controls.append(
                self.button(
                    "Отключить PIN",
                    remove,
                    secondary=True,
                )
            )

        self.sheet("Безопасность", controls)

    # -------------------------------------------------------------------------
    # ШАПКА И НАВИГАЦИЯ
    # -------------------------------------------------------------------------

    def header(self):
        profile = self.db.profile()

        name = profile.get("first_name", "")

        school_class = profile.get("school_class", "")

        return ft.Container(
            bgcolor=self.c["surface"],
            padding=7,
            content=ft.Row(
                controls=[
                    self.icon_button(
                        ft.Icons.MENU,
                        lambda e: self.open_menu(),
                        "Меню",
                    ),
                    ft.Column(
                        controls=[
                            self.txt(
                                APP_NAME,
                                16,
                                self.c["gold"],
                                True,
                            ),
                            self.muted(
                                " • ".join(
                                    value
                                    for value in (
                                        name,
                                        school_class,
                                    )
                                    if value
                                ) or EDITION,
                                11,
                            ),
                        ],
                        spacing=2,
                        expand=True,
                    ),
                    self.icon_button(
                        ft.Icons.REFRESH,
                        self.refresh,
                        "Обновление",
                    ),
                    self.icon_button(
                        ft.Icons.NOTIFICATIONS_OUTLINED,
                        lambda e: self.go("reminders"),
                        "Напоминания",
                    ),
                    ft.Container(
                        content=ft.Image(
                            src="avatar.png",
                            width=39,
                            height=39,
                        ),
                        on_click=lambda e: self.go("profile"),
                    ),
                ],
                spacing=2,
            ),
        )

    def open_menu(self, setup=False):
        def item(icon, label, callback):
            def selected(event):
                if self.drawer is not None:
                    self.page.close(self.drawer)

                callback()

            return ft.ListTile(
                leading=self.icon(icon),
                title=self.txt(label, 15),
                on_click=selected,
            )

        items = [
            ft.Container(
                padding=20,
                content=self.brand(False),
            ),
            ft.Divider(color=self.c["border"]),
        ]

        if not setup:
            items.extend([
                item(
                    ft.Icons.PERSON_OUTLINE,
                    "Мой профиль",
                    lambda: self.go("profile"),
                ),
                item(
                    ft.Icons.SCHOOL_OUTLINED,
                    "Подключение дневника",
                    lambda: self.go("connection"),
                ),
            ])

        items.extend([
            item(
                ft.Icons.HELP_OUTLINE,
                "Инструкция по входу",
                self.platforms,
            ),
            item(
                ft.Icons.PALETTE_OUTLINED,
                "Изменить тему",
                self.change_theme,
            ),
        ])

        if not setup:
            items.extend([
                item(
                    ft.Icons.LOCK_OUTLINE,
                    "Безопасность",
                    self.pin_settings,
                ),
                item(
                    ft.Icons.AUTO_AWESOME,
                    "Учебный ИИ",
                    lambda: self.go("ai"),
                ),
                item(
                    ft.Icons.NOTIFICATIONS_OUTLINED,
                    "Напоминания",
                    lambda: self.go("reminders"),
                ),
                item(
                    ft.Icons.SETTINGS_OUTLINED,
                    "Настройки",
                    lambda: self.go("settings"),
                ),
            ])

        items.extend([
            item(
                ft.Icons.PRIVACY_TIP_OUTLINED,
                "Политика приложения",
                lambda: self.document(
                    "Политика конфиденциальности",
                    PRIVACY_POLICY,
                ),
            ),
            item(
                ft.Icons.DESCRIPTION_OUTLINED,
                "Пользовательское соглашение",
                lambda: self.document(
                    "Соглашение",
                    USER_AGREEMENT,
                ),
            ),
            item(
                ft.Icons.INFO_OUTLINE,
                "О приложении",
                self.about,
            ),
        ])

        if self.security.enabled() and not setup:
            items.append(
                item(
                    ft.Icons.LOCK,
                    "Заблокировать приложение",
                    self.lock_screen,
                )
            )

        items.append(
            ft.Container(
                padding=18,
                content=self.muted(f"Версия {VERSION}"),
            )
        )

        self.drawer = ft.NavigationDrawer(
            bgcolor=self.c["surface"],
            controls=items,
        )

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
            selected = (
                key == self.screen
                or (
                    key == "more"
                    and self.screen not in {
                        "lessons",
                        "homework",
                        "cdz",
                        "grades",
                    }
                )
            )

            color = (
                self.c["gold"]
                if selected
                else self.c["muted"]
            )

            buttons.append(
                ft.Container(
                    expand=True,
                    padding=8,
                    border_radius=15,
                    bgcolor=(
                        self.c["highlight"]
                        if selected
                        else self.c["surface"]
                    ),
                    on_click=lambda e, key=key: self.go(key),
                    content=ft.Column(
                        controls=[
                            self.icon(icon, 23, color),
                            self.txt(
                                label,
                                11,
                                color,
                                selected,
                            ),
                        ],
                        spacing=3,
                        horizontal_alignment=(
                            ft.CrossAxisAlignment.CENTER
                        ),
                    ),
                )
            )

        return ft.Container(
            bgcolor=self.c["surface"],
            padding=7,
            content=ft.Row(
                controls=buttons,
                spacing=3,
            ),
        )

    def go(self, screen):
        self.close_sheet()

        if screen == "more":
            self.more_menu()
            return

        self.screen = screen
        self.render()

    def more_menu(self):
        self.sheet(
            "Ещё",
            [
                self.action(
                    ft.Icons.SCHOOL_OUTLINED,
                    "Учёба",
                    lambda e: self.go("study"),
                ),
                self.action(
                    ft.Icons.LOCATION_CITY,
                    "Школа",
                    lambda e: self.go("school"),
                ),
                self.action(
                    ft.Icons.EVENT_AVAILABLE,
                    "Посещаемость",
                    lambda e: self.go("attendance"),
                ),
                self.action(
                    ft.Icons.EDIT_NOTE,
                    "Заметки",
                    lambda e: self.go("notes"),
                ),
                self.action(
                    ft.Icons.NOTIFICATIONS_OUTLINED,
                    "Напоминания",
                    lambda e: self.go("reminders"),
                ),
                self.action(
                    ft.Icons.CALCULATE_OUTLINED,
                    "Калькулятор оценок",
                    lambda e: self.open_calculator([]),
                ),
                self.action(
                    ft.Icons.AUTO_AWESOME,
                    "Учебный ИИ",
                    lambda e: self.go("ai"),
                ),
                self.action(
                    ft.Icons.SETTINGS_OUTLINED,
                    "Настройки",
                    lambda e: self.go("settings"),
                ),
            ],
        )

    def change_theme(self):
        self.dark = not self.dark

        self.db.set("dark", "1" if self.dark else "0")

        self.apply_theme()
        self.start()

    async def refresh(self, event):
        if self.busy:
            return

        self.busy = True

        try:
            updated = await self.repo.refresh()

            if updated and self.unlocked:
                self.render()
                self.notify("Данные обновлены.")

        except (
            IntegrationUnavailable,
            NetworkUnavailable,
            AuthorizationRequired,
            InvalidResponse,
        ) as error:
            self.notify(error)

        finally:
            self.busy = False

    def unavailable(self, section):
        return self.card(
            self.icon(ft.Icons.CLOUD_OFF_OUTLINED, 35),
            self.txt(
                "Нет подключённого источника",
                18,
                bold=True,
            ),
            self.muted(
                f"Раздел «{section}» пока не получил учебные данные. "
                "Это не означает, что записей нет."
            ),
            self.button(
                "Подключение и импорт",
                lambda e: self.go("connection"),
                ft.Icons.SETTINGS_OUTLINED,
            ),
            self.button(
                "Открыть официальный дневник",
                lambda e: self.portal.diary(),
                ft.Icons.OPEN_IN_NEW,
                True,
            ),
        )

    def cache_caption(self, snapshot):
        return self.muted(
            "Локальная копия • "
            + moscow_time(snapshot["saved_at"]),
            12,
        )

    # -------------------------------------------------------------------------
    # РАСПИСАНИЕ
    # -------------------------------------------------------------------------

    def move_day(self, day):
        self.day = day
        self.render()

    def lessons_screen(self):
        snapshot = self.repo.read("schedule")

        schedule = (
            snapshot["data"]
            if snapshot is not None
            else {}
        )

        start = self.day - timedelta(
            days=self.day.weekday()
        )

        calendar = []

        for index in range(7):
            day = start + timedelta(days=index)

            selected = day == self.day

            control = any(
                lesson["control"]
                for lesson in schedule.get(
                    day.isoformat(),
                    [],
                )
            )

            color = (
                self.c["gold_text"]
                if selected
                else (
                    self.c["red"]
                    if index == 6
                    else self.c["text"]
                )
            )

            calendar.append(
                ft.Container(
                    expand=True,
                    border_radius=16,
                    padding=7,
                    bgcolor=(
                        self.c["gold"]
                        if selected
                        else self.c["secondary"]
                    ),
                    on_click=lambda e, day=day: self.move_day(day),
                    content=ft.Column(
                        controls=[
                            self.txt(WEEKDAYS[index], 11, color),
                            self.txt(day.day, 17, color, True),
                            ft.Container(
                                width=5,
                                height=5,
                                border_radius=5,
                                bgcolor=(
                                    self.c["red"]
                                    if control
                                    else ft.Colors.TRANSPARENT
                                ),
                            ),
                        ],
                        spacing=3,
                        horizontal_alignment=(
                            ft.CrossAxisAlignment.CENTER
                        ),
                    ),
                )
            )

        controls = [
            self.title("Расписание"),
            self.card(
                ft.Row(
                    controls=[
                        self.icon_button(
                            ft.Icons.CHEVRON_LEFT,
                            lambda e: self.move_day(
                                self.day - timedelta(days=7)
                            ),
                        ),
                        self.txt(
                            f"{self.day.day} "
                            f"{MONTHS[self.day.month - 1]} "
                            f"{self.day.year}",
                            17,
                            bold=True,
                            expand=True,
                        ),
                        self.icon_button(
                            ft.Icons.CHEVRON_RIGHT,
                            lambda e: self.move_day(
                                self.day + timedelta(days=7)
                            ),
                        ),
                    ],
                ),
                ft.Row(controls=calendar, spacing=4),
                self.button(
                    "Сегодня",
                    lambda e: self.move_day(date.today()),
                    secondary=True,
                ),
            ),
        ]

        if snapshot is None:
            controls.append(self.unavailable("Расписание"))
            return controls

        controls.append(self.cache_caption(snapshot))

        key = self.day.isoformat()

        if key not in schedule:
            controls.append(
                self.card(
                    self.txt(
                        "Данные за выбранный день отсутствуют",
                        17,
                        bold=True,
                    ),
                    self.muted(
                        "В загруженном файле нет этой даты."
                    ),
                )
            )
            return controls

        lessons = schedule[key]

        if not lessons:
            controls.append(
                self.card(
                    self.icon(ft.Icons.EVENT_AVAILABLE, 40),
                    self.txt(
                        "Уроков и мероприятий нет",
                        18,
                        bold=True,
                    ),
                )
            )
            return controls

        if lessons[0]["cancelled"]:
            controls.append(
                self.card(
                    self.txt(
                        "Первый урок отменён",
                        16,
                        self.c["red"],
                        True,
                    ),
                )
            )

        control_count = sum(
            item["control"]
            for item in lessons
        )

        if control_count:
            controls.append(
                self.card(
                    self.txt(
                        f"Контрольных работ: {control_count}",
                        16,
                        self.c["orange"],
                        True,
                    ),
                )
            )

        for number, lesson in enumerate(lessons, 1):
            controls.append(
                self.lesson_card(number, lesson)
            )

            if number < len(lessons):
                following = lessons[number]

                end = datetime.strptime(
                    lesson["end"],
                    "%H:%M",
                )

                next_start = datetime.strptime(
                    following["start"],
                    "%H:%M",
                )

                minutes = int(
                    (next_start - end).total_seconds() // 60
                )

                if minutes > 0:
                    controls.append(
                        self.muted(
                            f"Перемена • {minutes} мин."
                        )
                    )

        return controls

    def lesson_card(self, number, lesson):
        now = datetime.now().strftime("%H:%M")

        current = (
            self.day == date.today()
            and lesson["start"] <= now < lesson["end"]
            and not lesson["cancelled"]
        )

        status = []

        if current:
            status.append("Идёт сейчас")

        if lesson["cancelled"]:
            status.append("Отменён")

        if lesson["replaced"]:
            status.append("Замена")

        if lesson["control"]:
            status.append("Контрольная")

        controls = [
            self.txt(
                f"{number}. {lesson['subject']}",
                19,
                bold=True,
            ),
            self.txt(
                f"{lesson['start']} — {lesson['end']}",
                15,
                self.c["gold"],
                True,
            ),
        ]

        if lesson["room"]:
            controls.append(
                self.muted("Кабинет " + lesson["room"])
            )

        if lesson["teacher"]:
            controls.append(self.muted(lesson["teacher"]))

        if status:
            controls.append(
                self.txt(
                    " • ".join(status),
                    14,
                    self.c["orange"],
                    True,
                )
            )

        if lesson["topic"]:
            controls.append(self.txt(lesson["topic"]))

        if lesson["homework"]:
            controls.extend([
                self.muted("Домашнее задание"),
                self.txt(
                    lesson["homework"],
                    selectable=True,
                ),
            ])

        return self.card(
            *controls,
            color=(
                self.c["highlight"]
                if current
                else self.c["surface"]
            ),
            on_click=lambda e: self.sheet(
                lesson["subject"],
                [
                    self.txt(
                        f"{lesson['start']} — {lesson['end']}",
                        18,
                        self.c["gold"],
                        True,
                    ),
                    self.muted(
                        "Кабинет: "
                        + (lesson["room"] or "Не указан")
                    ),
                    self.muted(
                        "Учитель: "
                        + (lesson["teacher"] or "Не указан")
                    ),
                    self.txt(
                        lesson["topic"] or "Тема не указана"
                    ),
                    self.txt(
                        lesson["homework"]
                        or "Сведения о ДЗ отсутствуют",
                        selectable=True,
                    ),
                ],
            ),
        )

    # -------------------------------------------------------------------------
    # ДОМАШНИЕ ЗАДАНИЯ
    # -------------------------------------------------------------------------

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

        active = [
            item for item in tasks
            if item["deadline"] >= today
        ]

        past = [
            item for item in tasks
            if item["deadline"] < today
        ]

        controls.extend([
            self.cache_caption(snapshot),
            ft.Row(
                controls=[
                    ft.Container(
                        expand=True,
                        content=self.button(
                            f"Ближайшие · {len(active)}",
                            lambda e: self.set_homework_filter("active"),
                            secondary=self.homework_filter != "active",
                        ),
                    ),
                    ft.Container(
                        expand=True,
                        content=self.button(
                            f"Прошедшие · {len(past)}",
                            lambda e: self.set_homework_filter("past"),
                            secondary=self.homework_filter != "past",
                        ),
                    ),
                ],
            ),
        ])

        selected = (
            active
            if self.homework_filter == "active"
            else past
        )

        selected.sort(
            key=lambda item: item["deadline"],
            reverse=self.homework_filter == "past",
        )

        completed = self.db.completed(self.repo.profile)

        if not selected:
            controls.append(
                self.card(
                    self.txt("Заданий в этой группе нет.")
                )
            )
            return controls

        count = sum(
            item["id"] in completed
            for item in selected
        )

        controls.append(
            self.card(
                self.txt(
                    f"Отмечено: {count} из {len(selected)}",
                    15,
                    bold=True,
                ),
                ft.ProgressBar(
                    value=count / len(selected),
                    color=self.c["gold"],
                    bgcolor=self.c["secondary"],
                ),
                self.muted(
                    "Отметки выполнения сохраняются локально."
                ),
            )
        )

        group = None

        for item in selected:
            if group != item["deadline"]:
                group = item["deadline"]

                day = date.fromisoformat(group)

                if day == date.today() + timedelta(days=1):
                    title = "Завтра"
                elif day == date.today():
                    title = "Сегодня"
                else:
                    title = day.strftime("%d.%m.%Y")

                controls.append(
                    self.txt(title, 18, bold=True)
                )

            controls.append(
                self.card(
                    ft.Row(
                        controls=[
                            self.txt(
                                item["subject"],
                                18,
                                bold=True,
                                expand=True,
                            ),
                            ft.Checkbox(
                                value=item["id"] in completed,
                                active_color=self.c["gold"],
                                on_change=(
                                    lambda e, task_id=item["id"]:
                                    self.toggle_homework(task_id)
                                ),
                            ),
                        ],
                    ),
                    self.txt(
                        item["description"],
                        max_lines=4,
                        overflow=ft.TextOverflow.ELLIPSIS,
                    ),
                    self.muted(
                        f"Материалов: {len(item['materials'])}"
                    ),
                    self.button(
                        "Открыть задание",
                        lambda e, item=item: self.homework_details(item),
                        ft.Icons.ARROW_FORWARD,
                        True,
                    ),
                )
            )

        return controls

    def homework_details(self, item):
        controls = [
            self.muted("Срок: " + item["deadline"]),
            self.txt("Описание", 18, bold=True),
            self.txt(item["description"], selectable=True),
            self.txt("Материалы", 18, bold=True),
        ]

        if not item["materials"]:
            controls.append(
                self.muted("Материалы не указаны.")
            )

        for material in item["materials"]:
            controls.append(
                self.card(
                    self.txt(material["title"], 16, bold=True),
                    self.button(
                        "Перейти к материалу",
                        lambda e, url=material["url"]:
                        self.portal.open_cdz(url),
                        ft.Icons.OPEN_IN_NEW,
                    ),
                    color=self.c["secondary"],
                )
            )

        controls.extend([
            self.button(
                "Учебный ИИ",
                lambda e: self.go("ai"),
                ft.Icons.AUTO_AWESOME,
                True,
            ),
            self.button(
                "Создать заметку",
                lambda e: self.note_form(
                    item["subject"],
                    item["description"],
                ),
                ft.Icons.EDIT_NOTE,
                True,
            ),
            self.button(
                "Открыть официальный дневник",
                lambda e: self.portal.diary(),
                ft.Icons.OPEN_IN_NEW,
                True,
            ),
        ])

        self.sheet(item["subject"], controls)

    # -------------------------------------------------------------------------
    # ЦДЗ
    # -------------------------------------------------------------------------

    def cdz_screen(self):
        url = self.field("Официальная ссылка на ЦДЗ")

        def open_link(event):
            try:
                value = url.value or ""

                url.value = ""
                url.update()

                self.portal.open_cdz(value)

            except ValueError as error:
                self.notify(error)

        controls = [
            self.title("Цифровые задания"),
            self.card(
                self.icon(ft.Icons.QUIZ_OUTLINED, 38),
                self.txt(
                    "Рабочее пространство ЦДЗ",
                    18,
                    bold=True,
                ),
                self.muted(
                    "Открытие, выполнение, попытки и результат "
                    "обрабатываются официальным сервисом."
                ),
                url,
                self.button(
                    "Открыть ЦДЗ",
                    open_link,
                    ft.Icons.OPEN_IN_NEW,
                ),
                self.button(
                    "Перейти в библиотеку",
                    lambda e: self.portal.cdz(),
                    secondary=True,
                ),
            ),
        ]

        snapshot = self.repo.read("homework")

        if snapshot is not None:
            for item in snapshot["data"]:
                if item["materials"]:
                    controls.append(
                        self.card(
                            self.txt(
                                item["subject"],
                                17,
                                bold=True,
                            ),
                            self.muted(
                                f"Материалов: {len(item['materials'])}"
                            ),
                            self.button(
                                "Открыть материалы",
                                lambda e, item=item:
                                self.homework_details(item),
                                secondary=True,
                            ),
                        )
                    )

        return controls

    # -------------------------------------------------------------------------
    # ОЦЕНКИ
    # -------------------------------------------------------------------------

    def grade_chip(self, value, weight):
        color = (
            self.c["green"]
            if value >= 4
            else (
                self.c["orange"]
                if value == 3
                else self.c["red"]
            )
        )

        return ft.Container(
            bgcolor=self.c["secondary"],
            padding=10,
            border_radius=11,
            content=self.txt(
                grade_label(value, weight),
                21,
                color,
                True,
            ),
        )

    def grades_screen(self):
        controls = [
            self.title("Оценки"),
            self.button(
                "Калькулятор оценок",
                lambda e: self.open_calculator([]),
                ft.Icons.CALCULATE_OUTLINED,
            ),
        ]

        snapshot = self.repo.read("grades")

        if snapshot is None:
            controls.append(self.unavailable("Оценки"))
            return controls

        controls.append(self.cache_caption(snapshot))

        records = snapshot["data"]

        if not records:
            controls.append(
                self.card(self.txt("Оценок пока нет."))
            )
            return controls

        subjects = defaultdict(list)

        for record in records:
            subjects[
                (
                    record["subject"],
                    record.get("period", ""),
                )
            ].append(record)

        total = weighted_average([
            (record["value"], record["weight"])
            for record in records
        ])

        controls.append(
            self.card(
                self.muted("Средневзвешенное по загруженным оценкам"),
                self.txt(
                    f"{total:.2f}",
                    35,
                    self.c["gold"],
                    True,
                ),
                self.muted(
                    "Расчёт Aurum не является официальной "
                    "итоговой оценкой."
                ),
            )
        )

        for (subject, period), items in sorted(subjects.items()):
            items.sort(key=lambda item: item["date"])

            marks = [
                (item["value"], item["weight"])
                for item in items
            ]

            average = weighted_average(marks)

            controls.append(
                self.card(
                    ft.Row(
                        controls=[
                            self.txt(
                                subject,
                                18,
                                bold=True,
                                expand=True,
                            ),
                            self.txt(
                                f"{average:.2f}",
                                21,
                                self.c["gold"],
                                True,
                            ),
                        ],
                    ),
                    self.muted(period or "Период не указан"),
                    ft.Row(
                        controls=[
                            self.grade_chip(
                                item["value"],
                                item["weight"],
                            )
                            for item in items
                        ],
                        wrap=True,
                        spacing=7,
                    ),
                    self.button(
                        "Подробности",
                        lambda e, items=items, subject=subject:
                        self.grade_details(subject, items),
                        secondary=True,
                    ),
                    self.button(
                        "Спрогнозировать результат",
                        lambda e, marks=marks, subject=subject:
                        self.open_calculator(marks, subject),
                        ft.Icons.CALCULATE_OUTLINED,
                        True,
                    ),
                )
            )

        return controls

    def grade_details(self, subject, items):
        controls = []

        for item in reversed(items):
            controls.append(
                self.card(
                    self.grade_chip(
                        item["value"],
                        item["weight"],
                    ),
                    self.txt(
                        item["work"] or "Учебная работа",
                        bold=True,
                    ),
                    self.muted(
                        f"{item['date']} • Вес {item['weight']}"
                    ),
                    color=self.c["secondary"],
                )
            )

        self.sheet(subject, controls)

    def open_calculator(self, marks, subject=""):
        self.original_marks = list(marks)
        self.sandbox = list(marks)
        self.calculator_title = subject
        self.go("calculator")

    def calculator_screen(self):
        target = self.field(
            "Целевой средний балл",
            self.target,
        )

        weight = self.field("Вес новой оценки", "1")

        def add(value):
            try:
                selected_weight = int(weight.value or "1")

                if not 1 <= selected_weight <= 100:
                    raise ValueError

                self.sandbox.append(
                    (value, selected_weight)
                )

                self.render()

            except ValueError:
                self.notify("Вес должен быть от 1 до 100.")

        def remove(index):
            self.sandbox.pop(index)
            self.render()

        def reset(event):
            self.sandbox = list(self.original_marks)
            self.render()

        def calculate(event):
            try:
                value = float(
                    (target.value or "").replace(",", ".")
                )

                if not 1 <= value <= 5:
                    raise ValueError

                self.target = str(value)
                self.render()

            except ValueError:
                self.notify("Цель должна быть от 1 до 5.")

        average = weighted_average(self.sandbox)

        controls = [
            self.title("Калькулятор оценок"),
            self.muted(
                self.calculator_title
                or "Свободная песочница"
            ),
            self.card(
                self.muted("Прогнозируемый средний балл"),
                self.txt(
                    "—" if average is None else f"{average:.2f}",
                    36,
                    self.c["gold"],
                    True,
                ),
                self.muted(
                    "Изменения не затрагивают настоящие оценки."
                ),
            ),
            self.card(
                weight,
                ft.Row(
                    controls=[
                        ft.Container(
                            expand=True,
                            content=self.button(
                                str(value),
                                lambda e, value=value: add(value),
                                secondary=True,
                            ),
                        )
                        for value in (2, 3, 4, 5)
                    ],
                    spacing=5,
                ),
                self.button(
                    "Вернуть исходные оценки",
                    reset,
                    secondary=True,
                ),
            ),
        ]

        if self.sandbox:
            controls.append(
                self.card(
                    self.muted("Нажмите на оценку для удаления."),
                    ft.Row(
                        controls=[
                            ft.Container(
                                content=self.grade_chip(value, weight),
                                on_click=lambda e, index=index:
                                remove(index),
                            )
                            for index, (value, weight)
                            in enumerate(self.sandbox)
                        ],
                        wrap=True,
                    ),
                )
            )

        controls.append(
            self.card(
                target,
                self.button(
                    "Рассчитать",
                    calculate,
                    ft.Icons.CALCULATE_OUTLINED,
                ),
            )
        )

        if self.sandbox:
            count = grades_needed(
                self.sandbox,
                self.target,
            )

            controls.append(
                self.card(
                    self.txt(
                        "План достижения цели",
                        18,
                        bold=True,
                    ),
                    self.txt(
                        (
                            "Цель уже достигнута."
                            if count == 0
                            else (
                                "Цель недостижима этим способом."
                                if count is None
                                else f"Необходимо пятёрок ×1: {count}"
                            )
                        ),
                        16,
                        self.c["gold"],
                        True,
                    ),
                    *[
                        self.muted(
                            f"Оценка {item['grade']} "
                            f"с весом {item['weight']} — "
                            + (
                                "недостижимо"
                                if item["needed"] is None
                                else f"{item['needed']} шт."
                            )
                        )
                        for item in outcome_matrix(
                            self.sandbox,
                            self.target,
                        )
                    ],
                )
            )

        return controls

    # -------------------------------------------------------------------------
    # ПОСЕЩАЕМОСТЬ
    # -------------------------------------------------------------------------

    def attendance_screen(self):
        controls = [self.title("Посещаемость")]

        snapshot = self.repo.read("attendance")

        if snapshot is None:
            controls.append(self.unavailable("Посещаемость"))
            return controls

        controls.append(self.cache_caption(snapshot))

        if not snapshot["data"]:
            controls.append(
                self.card(self.txt("Записей нет."))
            )

        for item in sorted(
            snapshot["data"],
            key=lambda item: item["date"],
            reverse=True,
        ):
            controls.append(
                self.card(
                    self.txt(item["date"], 17, bold=True),
                    self.txt(
                        "Вход: " + (item["entry"] or "—"),
                        color=self.c["green"],
                    ),
                    self.txt(
                        "Выход: " + (item["exit"] or "—"),
                        color=self.c["gold"],
                    ),
                )
            )

        return controls

    # -------------------------------------------------------------------------
    # ЗАМЕТКИ
    # -------------------------------------------------------------------------

    def note_form(self, initial_title="", initial_content=""):
        title = self.field("Название", initial_title)

        content = self.field(
            "Текст заметки",
            initial_content,
            multiline=True,
        )

        def save(event):
            try:
                self.db.add_note(
                    title.value or "",
                    content.value or "",
                )

                self.close_sheet()
                self.go("notes")

            except ValueError as error:
                self.notify(error)

        self.sheet(
            "Новая заметка",
            [
                title,
                content,
                self.button(
                    "Сохранить",
                    save,
                    ft.Icons.SAVE_OUTLINED,
                ),
            ],
        )

    def delete_record(self, table, record_id):
        self.db.delete(table, record_id)
        self.render()

    def notes_screen(self):
        controls = [
            self.title("Заметки"),
            self.button(
                "Создать заметку",
                lambda e: self.note_form(),
                ft.Icons.ADD,
            ),
        ]

        notes = self.db.notes()

        if not notes:
            controls.append(
                self.card(
                    self.muted(
                        "Здесь можно сохранять собственные "
                        "учебные заметки."
                    )
                )
            )

        for note in notes:
            controls.append(
                self.card(
                    self.txt(
                        note["title"],
                        18,
                        bold=True,
                    ),
                    self.txt(
                        note["content"],
                        selectable=True,
                    ),
                    self.muted(
                        moscow_time(note["created_at"])
                    ),
                    self.button(
                        "Удалить",
                        lambda e, record_id=note["id"]:
                        self.delete_record("notes", record_id),
                        ft.Icons.DELETE_OUTLINE,
                        True,
                    ),
                )
            )

        return controls

    # -------------------------------------------------------------------------
    # НАПОМИНАНИЯ
    # -------------------------------------------------------------------------

    def reminder_form(self):
        title = self.field("Название")

        event_time = self.field(
            "ГГГГ-ММ-ДД ЧЧ:ММ",
            (datetime.now() + timedelta(hours=1)).strftime(
                "%Y-%m-%d %H:%M"
            ),
        )

        def save(event):
            try:
                self.db.add_reminder(
                    title.value or "",
                    event_time.value or "",
                )

                self.close_sheet()
                self.render()

            except ValueError as error:
                self.notify(error)

        self.sheet(
            "Новое напоминание",
            [
                title,
                event_time,
                self.muted(
                    "Используется местное время устройства."
                ),
                self.button(
                    "Сохранить",
                    save,
                    ft.Icons.NOTIFICATIONS_OUTLINED,
                ),
            ],
        )

    def reminders_screen(self):
        controls = [
            self.title("Напоминания"),
            self.muted(
                "Напоминания отображаются во время работы "
                "приложения. Фоновые системные уведомления "
                "в этой редакции не подключены."
            ),
            self.button(
                "Добавить напоминание",
                lambda e: self.reminder_form(),
                ft.Icons.ADD,
            ),
        ]

        for reminder in self.db.reminders():
            controls.append(
                self.card(
                    self.txt(
                        reminder["title"],
                        17,
                        bold=True,
                    ),
                    self.muted(reminder["event_time"]),
                    self.muted(
                        "Показано"
                        if reminder["fired"]
                        else "Запланировано"
                    ),
                    self.button(
                        "Удалить",
                        lambda e, record_id=reminder["id"]:
                        self.delete_record(
                            "reminders",
                            record_id,
                        ),
                        secondary=True,
                    ),
                )
            )

        return controls

    async def reminder_loop(self):
        while self.alive:
            await asyncio.sleep(15)

            if (
                not self.unlocked
                or not self.consent.ready()
                or self.db.get("registration_finished") != "1"
            ):
                continue

            reminder = self.db.due_reminder()

            if reminder:
                self.notify(
                    "Напоминание: " + reminder["title"]
                )

                self.db.fire_reminder(reminder["id"])

    # -------------------------------------------------------------------------
    # ИСКУССТВЕННЫЙ ИНТЕЛЛЕКТ
    # -------------------------------------------------------------------------

    def ai_screen(self):
        prompt = self.field(
            "Введите учебный вопрос",
            multiline=True,
        )

        key = self.field(
            "Собственный API-ключ OpenAI",
            secret=True,
        )

        consent = ft.Checkbox(
            label=(
                "Разрешаю отправить введённый текст "
                "внешнему сервису OpenAI"
            ),
            active_color=self.c["gold"],
        )

        result = self.txt("", selectable=True)

        progress = ft.ProgressRing(
            width=28,
            height=28,
            color=self.c["gold"],
            visible=False,
        )

        async def send(event):
            if not consent.value:
                self.notify("Подтвердите отправку текста.")
                return

            if send_button.disabled:
                return

            token = key.value or ""
            question = prompt.value or ""

            if not token or not question.strip():
                self.notify("Введите вопрос и собственный ключ.")
                return

            current_render = self.render_id

            key.value = ""
            consent.value = False
            send_button.disabled = True
            progress.visible = True
            result.value = "Подготавливается учебный разбор…"

            self.page.update()

            try:
                answer = await asyncio.to_thread(
                    explain_task,
                    question,
                    token,
                )

            except AiError as error:
                answer = str(error)

            finally:
                token = ""

            if (
                self.alive
                and current_render == self.render_id
                and self.unlocked
            ):
                result.value = answer
                send_button.disabled = False
                progress.visible = False
                self.page.update()

        send_button = self.button(
            "Получить объяснение",
            send,
            ft.Icons.AUTO_AWESOME,
        )

        return [
            self.title("Учебный ИИ"),
            self.card(
                self.muted(
                    "Отправляется только введённый ниже текст. "
                    "Не указывайте ФИО, класс, данные аккаунта "
                    "или персональные ссылки."
                ),
                self.muted(
                    "Использование API может быть платным. "
                    "Ключ не записывается в локальную базу."
                ),
                prompt,
                key,
                consent,
                send_button,
                progress,
            ),
            self.card(
                self.txt("Объяснение", 18, bold=True),
                result,
                self.muted(
                    "Проверяйте ответы самостоятельно."
                ),
            ),
        ]

    # -------------------------------------------------------------------------
    # ПРОФИЛЬ
    # -------------------------------------------------------------------------

    def profile_form(self):
        profile = self.db.profile()

        first_name = self.field(
            "Имя",
            profile.get("first_name", ""),
        )

        last_name = self.field(
            "Фамилия",
            profile.get("last_name", ""),
        )

        school_class = self.field(
            "Класс",
            profile.get("school_class", ""),
        )

        consent = ft.Checkbox(
            label=(
                "Добровольно разрешаю локальное хранение "
                "указанных сведений"
            ),
            active_color=self.c["gold"],
        )

        def save(event):
            if not consent.value:
                self.notify(
                    "Подтвердите разрешение на хранение профиля."
                )
                return

            try:
                self.db.save_profile(
                    first_name.value or "",
                    last_name.value or "",
                    school_class.value or "",
                )

                self.close_sheet()
                self.start()
                self.notify("Профиль сохранён на устройстве.")

            except ValueError as error:
                self.notify(error)

        self.sheet(
            "Локальный профиль",
            [
                self.muted(PROFILE_CONSENT),
                first_name,
                last_name,
                school_class,
                consent,
                self.button(
                    "Сохранить профиль",
                    save,
                    ft.Icons.SAVE_OUTLINED,
                ),
                self.button(
                    "Пропустить",
                    lambda e: self.close_sheet(),
                    secondary=True,
                ),
            ],
        )

    def remove_profile(self):
        self.db.delete_profile()
        self.render()
        self.notify("Локальный профиль удалён.")

    def profile_screen(self):
        profile = self.db.profile()

        summary = self.consent.local_summary()

        controls = [
            self.title("Мой профиль"),
            self.card(
                self.brand(False),
                self.muted("Локальный профиль"),
                self.txt(
                    " ".join(
                        value for value in (
                            profile.get("first_name"),
                            profile.get("last_name"),
                        )
                        if value
                    ) or "Профиль не заполнен",
                    20,
                    bold=True,
                ),
                self.muted(
                    "Класс: "
                    + (profile.get("school_class") or "Не указан")
                ),
                self.button(
                    "Изменить профиль",
                    lambda e: self.profile_form(),
                    ft.Icons.EDIT_OUTLINED,
                ),
            ),
        ]

        for key, title in (
            ("privacy", "Политика конфиденциальности"),
            ("agreement", "Пользовательское соглашение"),
            ("profile", "Хранение локального профиля"),
        ):
            event = summary[key]

            if event:
                controls.append(
                    self.card(
                        self.txt(title, 16, bold=True),
                        self.txt(
                            (
                                "Подтверждено"
                                if event["accepted"]
                                else "Отозвано"
                            ),
                            15,
                            (
                                self.c["green"]
                                if event["accepted"]
                                else self.c["orange"]
                            ),
                            True,
                        ),
                        self.muted(
                            "Редакция " + event["version"]
                        ),
                        self.muted(
                            moscow_time(event["created_at"])
                        ),
                    )
                )

        if profile:
            controls.append(
                self.button(
                    "Удалить сведения профиля",
                    lambda e: self.confirm(
                        "Удаление профиля",
                        "Имя, фамилия и класс будут удалены.",
                        self.remove_profile,
                    ),
                    ft.Icons.DELETE_OUTLINE,
                    True,
                )
            )

        controls.extend([
            self.button(
                "Политика приложения",
                lambda e: self.document(
                    "Конфиденциальность",
                    PRIVACY_POLICY,
                ),
                secondary=True,
            ),
            self.button(
                "Прекратить использование",
                lambda e: self.confirm(
                    "Прекращение использования",
                    "Подтверждение документов будет отозвано. "
                    "Для удаления всех локальных записей "
                    "используйте отдельную функцию в настройках.",
                    self.withdraw,
                ),
                secondary=True,
            ),
        ])

        return controls

    def withdraw(self):
        self.consent.withdraw()
        self.welcome()

    # -------------------------------------------------------------------------
    # НАСТРОЙКИ
    # -------------------------------------------------------------------------

    def about(self):
        self.sheet(
            "О приложении",
            [
                ft.Image(
                    src="cover.jpg",
                    fit=ft.ImageFit.CONTAIN,
                    height=160,
                ),
                self.txt(APP_NAME, 22, self.c["gold"], True),
                self.txt(EDITION, 14, bold=True),
                self.muted(SLOGAN),
                self.muted(f"Версия {VERSION}"),
                self.muted(
                    "Независимый образовательный помощник. "
                    "Не является официальным продуктом МЭШ."
                ),
                self.muted(
                    "Автоматическая синхронизация "
                    "в этой редакции не подключена."
                ),
                self.button(
                    "Закрыть",
                    lambda e: self.close_sheet(),
                ),
            ],
        )

    def clear_diary(self):
        self.repo.clear()
        self.render()
        self.notify("Учебные данные удалены.")

    def erase_form(self):
        pin = self.pin_field("Подтвердите текущий PIN")

        def erase(event):
            try:
                if self.security.enabled():
                    self.security.remove(pin.value or "")

                self.db.erase()

                self.unlocked = True
                self.dark = True
                self.apply_theme()

                self.sandbox = []
                self.original_marks = []
                self.screen = "lessons"

                self.close_sheet()
                self.welcome()

            except (ValueError, OSError) as error:
                self.notify(error)

        controls = [
            self.txt(
                "Удалить все локальные данные?",
                18,
                bold=True,
            ),
            self.muted(
                "Будут удалены профиль, настройки, журнал "
                "согласий, учебные данные, заметки, "
                "напоминания и PIN-код."
            ),
        ]

        if self.security.enabled():
            controls.append(pin)

        controls.extend([
            self.button(
                "Удалить все данные",
                erase,
                ft.Icons.DELETE_OUTLINE,
            ),
            self.button(
                "Отмена",
                lambda e: self.close_sheet(),
                secondary=True,
            ),
        ])

        self.sheet("Сброс приложения", controls)

    def settings_screen(self):
        return [
            self.title("Настройки"),
            self.card(
                ft.Image(
                    src="cover.jpg",
                    height=155,
                    fit=ft.ImageFit.CONTAIN,
                ),
                self.txt(
                    APP_NAME,
                    21,
                    self.c["gold"],
                    True,
                ),
                self.muted(f"{EDITION} • {VERSION}"),
            ),
            self.card(
                ft.Switch(
                    label="Тёмная тема",
                    value=self.dark,
                    active_color=self.c["gold"],
                    on_change=lambda e: self.change_theme(),
                ),
                self.action(
                    ft.Icons.PERSON_OUTLINE,
                    "Профиль",
                    lambda e: self.go("profile"),
                ),
                self.action(
                    ft.Icons.LOCK_OUTLINE,
                    "Защита приложения",
                    lambda e: self.pin_settings(),
                    (
                        "PIN установлен"
                        if self.security.enabled()
                        else "PIN не установлен"
                    ),
                ),
                self.action(
                    ft.Icons.SCHOOL_OUTLINED,
                    "Источник учебных данных",
                    lambda e: self.go("connection"),
                ),
                self.action(
                    ft.Icons.AUTO_AWESOME,
                    "Учебный ИИ",
                    lambda e: self.go("ai"),
                ),
            ),
            self.card(
                self.txt(
                    "Конфиденциальность",
                    18,
                    bold=True,
                ),
                self.action(
                    ft.Icons.PRIVACY_TIP_OUTLINED,
                    "Политика приложения",
                    lambda e: self.document(
                        "Конфиденциальность",
                        PRIVACY_POLICY,
                    ),
                ),
                self.action(
                    ft.Icons.DESCRIPTION_OUTLINED,
                    "Пользовательское соглашение",
                    lambda e: self.document(
                        "Соглашение",
                        USER_AGREEMENT,
                    ),
                ),
                self.muted(
                    "Сервер разработчика не подключён. "
                    "Сведения профиля и журнал согласий "
                    "хранятся локально."
                ),
            ),
            self.card(
                self.txt(
                    "Управление данными",
                    18,
                    bold=True,
                ),
                self.button(
                    "Очистить учебные данные",
                    lambda e: self.confirm(
                        "Очистить дневник",
                        "Локальные копии учебных записей "
                        "и отметки выполнения будут удалены.",
                        self.clear_diary,
                    ),
                    secondary=True,
                ),
                self.button(
                    "Удалить все мои данные",
                    lambda e: self.erase_form(),
                    ft.Icons.DELETE_OUTLINE,
                    True,
                ),
            ),
            self.button(
                "О приложении",
                lambda e: self.about(),
                ft.Icons.INFO_OUTLINE,
                True,
            ),
        ]

    def services_screen(self, school=False):
        if school:
            title = "Школа"

            services = [
                "Кружки",
                "Питание",
                "Мероприятия",
                "Информация о школе",
            ]
        else:
            title = "Учёба"

            services = [
                "Предметы",
                "Контрольные работы",
                "Подготовка к ЕГЭ",
                "Академическая задолженность",
                "Учебники",
                "Проектная деятельность",
                "Олимпиады",
            ]

        return [
            self.title(title),
            self.card(
                self.muted(
                    "Эти сервисы доступны на образовательном портале. "
                    "Прямое получение данных не подключено."
                ),
                *[
                    self.txt("• " + item, 15)
                    for item in services
                ],
                self.button(
                    "Открыть портал МЭШ",
                    lambda e: self.portal.diary(),
                    ft.Icons.OPEN_IN_NEW,
                ),
            ),
        ]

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
            "study": lambda: self.services_screen(False),
            "school": lambda: self.services_screen(True),
            "connection": lambda: [
                self.title("Подключение"),
                self.connection_card(),
            ],
        }

        builder = screens.get(
            self.screen,
            self.lessons_screen,
        )

        self.display(
            builder(),
            navigation=True,
            header=True,
        )


def main(page: ft.Page):
    application = Aurum(page)

    application.start()

    page.run_task(application.reminder_loop)
