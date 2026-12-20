import asyncio
import sqlite3
import time

from datetime import date, timedelta

import flet as ft

from aurum.config import (
    APP_NAME,
    EDITION,
    VERSION,
    SLOGAN,
)

from aurum.theme import palette

from aurum.database import Database

from aurum.portal import (
    MeshPortal,
    validate_cdz_url,
)

from aurum.security import (
    pin_enabled,
    create_pin,
    verify_pin,
    remove_pin,
)

from aurum.ai_client import (
    explain_task,
    AiError,
)

from aurum.notifications import NotificationService


class Aurum:

    def __init__(self, page):

        self.page = page

        page.title = APP_NAME
        page.padding = 0
        page.spacing = 0

        self.db = Database()

        self.portal = MeshPortal(page)

        self.dark = (
            self.db.get_setting(
                "theme",
                "dark",
            ) == "dark"
        )

        self.c = palette(self.dark)

        self.day = date.today()

        self.screen = "lessons"

        self.unlocked = not pin_enabled()

        self.dialog = None

        self.attempts = 0

        self.blocked_until = 0

        self.ai_busy = False

        self.apply_theme()

        self.notifications = NotificationService(
            self.db,
            self.notify,
            lambda: (
                self.unlocked
                and self.db.get_setting(
                    "welcome",
                    "0",
                ) == "1"
            ),
        )

        self.page.run_task(
            self.notifications.run
        )

        self.page.on_disconnect = (
            lambda e: self.notifications.stop()
        )

        self.start()

    # --------------------------------------------------------
    # COMMON CONTROLS
    # --------------------------------------------------------

    def apply_theme(self):

        self.c = palette(self.dark)

        self.page.bgcolor = self.c["background"]

        self.page.theme_mode = (
            ft.ThemeMode.DARK
            if self.dark
            else ft.ThemeMode.LIGHT
        )

        self.page.theme = ft.Theme(
            color_scheme_seed=self.c["gold"],
            use_material3=True,
        )

    def text(
        self,
        value,
        size=14,
        bold=False,
        color=None,
        **kwargs,
    ):

        return ft.Text(
            str(value),
            size=size,
            color=color or self.c["text"],
            weight=(
                ft.FontWeight.W_600
                if bold
                else ft.FontWeight.W_400
            ),
            **kwargs,
        )

    def muted(self, value):

        return self.text(
            value,
            13,
            color=self.c["muted"],
        )

    def title(self, value):

        return self.text(
            value,
            25,
            True,
        )

    def card(self, *controls):

        return ft.Container(
            bgcolor=self.c["surface"],
            padding=16,
            border_radius=22,
            content=ft.Column(
                controls=list(controls),
                spacing=12,
                horizontal_alignment=(
                    ft.CrossAxisAlignment.STRETCH
                ),
            ),
        )

    def button(
        self,
        label,
        icon,
        callback,
        primary=True,
    ):

        color = (
            self.c["gold_text"]
            if primary
            else self.c["text"]
        )

        return ft.Container(
            padding=15,
            border_radius=16,
            bgcolor=(
                self.c["gold"]
                if primary
                else self.c["secondary"]
            ),
            on_click=callback,
            content=ft.Row(
                controls=[
                    ft.Icon(
                        icon,
                        size=22,
                        color=color,
                    ),
                    self.text(
                        label,
                        14,
                        True,
                        color=color,
                        expand=True,
                        text_align=ft.TextAlign.CENTER,
                    ),
                ],
            ),
        )

    def field(
        self,
        label,
        value="",
        multiline=False,
        password=False,
        **kwargs,
    ):

        return ft.TextField(
            label=label,
            value=value,
            multiline=multiline,
            min_lines=3 if multiline else 1,
            max_lines=8 if multiline else 1,
            password=password,
            can_reveal_password=password,
            border_radius=15,
            border_color=self.c["border"],
            focused_border_color=self.c["gold"],
            bgcolor=self.c["secondary"],
            color=self.c["text"],
            cursor_color=self.c["gold"],
            **kwargs,
        )

    def action(self, label, icon, callback):

        return ft.Container(
            padding=12,
            border_radius=14,
            on_click=callback,
            content=ft.Row(
                controls=[
                    ft.Icon(
                        icon,
                        color=self.c["gold"],
                    ),
                    self.text(
                        label,
                        15,
                        True,
                        expand=True,
                    ),
                    ft.Icon(
                        ft.Icons.CHEVRON_RIGHT,
                        color=self.c["muted"],
                    ),
                ],
            ),
        )

    def empty(self, icon, title, subtitle):

        return self.card(
            ft.Icon(
                icon,
                color=self.c["gold"],
                size=48,
            ),
            self.text(
                title,
                17,
                True,
                text_align=ft.TextAlign.CENTER,
            ),
            self.text(
                subtitle,
                13,
                color=self.c["muted"],
                text_align=ft.TextAlign.CENTER,
            ),
        )

    def image(self, filename, height):

        return ft.Image(
            src=filename,
            height=height,
            fit=ft.ImageFit.CONTAIN,
        )

    def notify(self, message):

        self.page.open(
            ft.SnackBar(
                content=ft.Text(
                    str(message),
                    color=self.c["gold_text"],
                ),
                bgcolor=self.c["gold"],
                duration=3500,
            )
        )

    def open_site(self, callback):

        try:
            callback()

        except ValueError as error:
            self.notify(str(error))

        except Exception:
            self.notify(
                "Не удалось открыть браузер."
            )

    def official_button(self, label, callback):

        return self.button(
            label,
            ft.Icons.OPEN_IN_NEW,
            lambda e: self.open_site(callback),
        )

    def close_dialog(self):

        if self.dialog is not None:

            dialog = self.dialog

            self.dialog = None

            if dialog.open:
                self.page.close(dialog)

    def sheet(self, title, controls):

        self.close_dialog()

        dialog = ft.BottomSheet(
            is_scroll_controlled=True,
            bgcolor=self.c["surface"],
            content=ft.Container(
                padding=20,
                height=min(
                    610,
                    int(
                        (self.page.height or 760)
                        * 0.80
                    ),
                ),
                content=ft.Column(
                    spacing=14,
                    controls=[
                        ft.Row(
                            controls=[
                                self.text(
                                    title,
                                    21,
                                    True,
                                    expand=True,
                                ),
                                ft.IconButton(
                                    icon=ft.Icons.CLOSE,
                                    icon_color=self.c["muted"],
                                    on_click=lambda e: (
                                        self.close_dialog()
                                    ),
                                ),
                            ],
                        ),
                        ft.Column(
                            expand=True,
                            scroll=ft.ScrollMode.AUTO,
                            spacing=12,
                            horizontal_alignment=(
                                ft.CrossAxisAlignment.STRETCH
                            ),
                            controls=controls,
                        ),
                    ],
                ),
            ),
        )

        self.dialog = dialog

        self.page.open(dialog)

    def form(self, title, fields, save):

        error = self.text(
            "",
            color=self.c["red"],
        )

        def submit(e):

            try:
                save()

            except ValueError as exc:

                error.value = str(exc)
                error.update()
                return

            except (OSError, sqlite3.Error):

                error.value = (
                    "Ошибка сохранения."
                )

                error.update()
                return

            self.close_dialog()

            self.render()

            self.notify("Сохранено.")

        self.sheet(
            title,
            [
                *fields,
                error,
                self.button(
                    "Сохранить",
                    ft.Icons.CHECK,
                    submit,
                ),
            ],
        )

    def delete(self, table, item_id):

        def confirm(e):

            try:
                self.db.delete(
                    table,
                    item_id,
                )

            except sqlite3.Error:
                self.notify(
                    "Ошибка удаления."
                )
                return

            self.close_dialog()

            self.render()

        self.sheet(
            "Удалить запись?",
            [
                self.muted(
                    "Это действие нельзя отменить."
                ),
                self.button(
                    "Удалить",
                    ft.Icons.DELETE_OUTLINE,
                    confirm,
                ),
                self.button(
                    "Отмена",
                    ft.Icons.CLOSE,
                    lambda e: self.close_dialog(),
                    False,
                ),
            ],
        )

    def delete_button(self, table, item_id):

        return ft.IconButton(
            icon=ft.Icons.DELETE_OUTLINE,
            icon_color=self.c["muted"],
            on_click=lambda e: self.delete(
                table,
                item_id,
            ),
        )

    # --------------------------------------------------------
    # WELCOME SCREEN
    # --------------------------------------------------------

    def start(self):

        if not self.unlocked:
            self.lock_screen()
            return

        if self.db.get_setting(
            "welcome",
            "0",
        ) != "1":

            self.welcome()
            return

        self.render()

    def welcome(self):

        def finish(e):

            self.db.set_setting(
                "welcome",
                "1",
            )

            self.render()

        def login(e):

            finish(e)

            self.open_site(
                self.portal.diary
            )

        self.page.controls.clear()

        self.page.add(
            ft.SafeArea(
                expand=True,
                content=ft.ListView(
                    expand=True,
                    padding=24,
                    spacing=20,
                    controls=[
                        ft.Container(height=30),
                        self.image(
                            "avatar.png",
                            140,
                        ),
                        self.text(
                            APP_NAME,
                            30,
                            True,
                            color=self.c["gold"],
                            text_align=ft.TextAlign.CENTER,
                        ),
                        self.text(
                            EDITION,
                            13,
                            True,
                            color=self.c["muted"],
                            text_align=ft.TextAlign.CENTER,
                        ),
                        self.text(
                            SLOGAN,
                            17,
                            text_align=ft.TextAlign.CENTER,
                        ),
                        self.card(
                            self.text(
                                "Добро пожаловать",
                                20,
                                True,
                            ),
                            self.muted(
                                "Ваш персональный помощник "
                                "для организации учёбы."
                            ),
                            self.muted(
                                "Для входа в МЭШ откроется "
                                "официальный сайт. "
                                "Aurum не получает ваши "
                                "данные авторизации."
                            ),
                        ),
                        self.button(
                            "Открыть дневник МЭШ",
                            ft.Icons.OPEN_IN_NEW,
                            login,
                        ),
                        self.button(
                            "Продолжить без входа",
                            ft.Icons.ARROW_FORWARD,
                            finish,
                            False,
                        ),
                        self.muted(
                            "Независимый образовательный "
                            "помощник · " + VERSION
                        ),
                    ],
                ),
            )
        )

    # --------------------------------------------------------
    # PIN SCREEN
    # --------------------------------------------------------

    def lock_screen(self):

        self.close_dialog()

        self.unlocked = False

        pin = self.field(
            "PIN-код приложения",
            password=True,
            max_length=12,
        )

        error = self.text(
            "",
            color=self.c["red"],
        )

        def unlock(e):

            now = time.monotonic()

            if now < self.blocked_until:

                error.value = (
                    "Подождите перед следующей попыткой."
                )

                error.update()

                return

            if verify_pin(pin.value or ""):

                self.attempts = 0

                self.unlocked = True

                pin.value = ""

                self.start()

                return

            self.attempts += 1

            if self.attempts >= 5:

                self.blocked_until = now + 30

                self.attempts = 0

            pin.value = ""

            error.value = "Неверный PIN-код."

            self.page.update()

        self.page.controls.clear()

        self.page.add(
            ft.SafeArea(
                expand=True,
                content=ft.ListView(
                    expand=True,
                    padding=25,
                    spacing=20,
                    controls=[
                        ft.Container(height=65),
                        self.image(
                            "avatar.png",
                            130,
                        ),
                        self.text(
                            APP_NAME,
                            28,
                            True,
                            color=self.c["gold"],
                            text_align=ft.TextAlign.CENTER,
                        ),
                        pin,
                        error,
                        self.button(
                            "Разблокировать",
                            ft.Icons.LOCK_OPEN,
                            unlock,
                        ),
                    ],
                ),
            )
        )

    # --------------------------------------------------------
    # NAVIGATION
    # --------------------------------------------------------

    def go(self, screen):

        self.close_dialog()

        self.screen = screen

        self.render()

    def header(self):

        return ft.Container(
            padding=14,
            content=ft.Row(
                controls=[
                    ft.Container(
                        expand=True,
                        on_click=lambda e: self.more_menu(),
                        content=ft.Column(
                            spacing=3,
                            controls=[
                                self.text(
                                    APP_NAME,
                                    20,
                                    True,
                                    color=self.c["gold"],
                                ),
                                self.text(
                                    EDITION,
                                    10,
                                    True,
                                    color=self.c["muted"],
                                ),
                            ],
                        ),
                    ),
                    ft.IconButton(
                        icon=ft.Icons.NOTIFICATIONS_OUTLINED,
                        icon_color=self.c["text"],
                        on_click=lambda e: self.go(
                            "reminders"
                        ),
                    ),
                    ft.Container(
                        on_click=lambda e: self.go(
                            "settings"
                        ),
                        content=ft.Image(
                            src="avatar.png",
                            width=42,
                            height=42,
                            fit=ft.ImageFit.CONTAIN,
                        ),
                    ),
                ],
            ),
        )

    def more_menu(self):

        options = [
            (
                "Посещаемость",
                ft.Icons.ACCESS_TIME,
                "attendance",
            ),
            (
                "Мои заметки",
                ft.Icons.EDIT_NOTE,
                "notes",
            ),
            (
                "Напоминания",
                ft.Icons.NOTIFICATIONS_OUTLINED,
                "reminders",
            ),
            (
                "Настройки",
                ft.Icons.SETTINGS_OUTLINED,
                "settings",
            ),
        ]

        controls = []

        for label, icon, screen in options:

            controls.append(
                self.action(
                    label,
                    icon,
                    lambda e, s=screen: self.go(s),
                )
            )

        controls.append(
            self.official_button(
                "Открыть дневник МЭШ",
                self.portal.diary,
            )
        )

        self.sheet(
            "Сервисы Aurum",
            controls,
        )

    def navigation(self):

        items = [
            (
                "Уроки",
                ft.Icons.CALENDAR_MONTH_OUTLINED,
                "lessons",
            ),
            (
                "ДЗ",
                ft.Icons.TASK_ALT,
                "homework",
            ),
            (
                "ЦДЗ",
                ft.Icons.QUIZ_OUTLINED,
                "cdz",
            ),
            (
                "Оценки",
                ft.Icons.STAR_OUTLINE,
                "grades",
            ),
            (
                "Ещё",
                ft.Icons.GRID_VIEW,
                "more",
            ),
        ]

        main_screens = {
            "lessons",
            "homework",
            "cdz",
            "grades",
        }

        buttons = []

        for label, icon, screen in items:

            selected = (
                screen == self.screen
                or (
                    screen == "more"
                    and self.screen not in main_screens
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
                    padding=9,
                    border_radius=15,
                    bgcolor=(
                        self.c["highlight"]
                        if selected
                        else None
                    ),
                    on_click=lambda e, s=screen: (
                        self.more_menu()
                        if s == "more"
                        else self.go(s)
                    ),
                    content=ft.Column(
                        spacing=4,
                        horizontal_alignment=(
                            ft.CrossAxisAlignment.CENTER
                        ),
                        controls=[
                            ft.Icon(
                                icon,
                                color=color,
                                size=23,
                            ),
                            self.text(
                                label,
                                10,
                                True,
                                color=color,
                                max_lines=1,
                            ),
                        ],
                    ),
                )
            )

        return ft.Container(
            padding=6,
            bgcolor=self.c["surface"],
            content=ft.Row(
                spacing=3,
                controls=buttons,
            ),
        )

    # --------------------------------------------------------
    # LESSONS
    # --------------------------------------------------------

    def lessons_screen(self):

        day = self.day

        monday = day - timedelta(
            days=day.weekday()
        )

        weekdays = [
            "Пн", "Вт", "Ср", "Чт",
            "Пт", "Сб", "Вс",
        ]

        def select(value):

            self.day = value

            self.render()

        def add(e):

            subject = self.field("Предмет")

            start = self.field(
                "Начало урока",
                "08:30",
            )

            end = self.field(
                "Окончание урока",
                "09:15",
            )

            room = self.field("Кабинет")

            def save():

                self.db.add_lesson(
                    day.isoformat(),
                    subject.value or "",
                    start.value or "",
                    end.value or "",
                    room.value or "",
                )

            self.form(
                "Добавить урок",
                [
                    self.muted(
                        day.strftime("%d.%m.%Y")
                    ),
                    subject,
                    start,
                    end,
                    room,
                ],
                save,
            )

        days = []

        for i in range(7):

            current = monday + timedelta(days=i)

            active = current == day

            color = (
                self.c["gold_text"]
                if active
                else self.c["red"]
                if i == 6
                else self.c["text"]
            )

            days.append(
                ft.Container(
                    expand=True,
                    padding=5,
                    border_radius=14,
                    bgcolor=(
                        self.c["gold"]
                        if active
                        else None
                    ),
                    on_click=lambda e, d=current: select(d),
                    content=ft.Column(
                        spacing=6,
                        horizontal_alignment=(
                            ft.CrossAxisAlignment.CENTER
                        ),
                        controls=[
                            self.text(
                                weekdays[i],
                                11,
                                color=color,
                            ),
                            self.text(
                                current.day,
                                15,
                                True,
                                color=color,
                            ),
                        ],
                    ),
                )
            )

        controls = [
            self.title("Расписание"),
            self.card(
                ft.Row(
                    alignment=(
                        ft.MainAxisAlignment.SPACE_BETWEEN
                    ),
                    controls=[
                        ft.IconButton(
                            icon=ft.Icons.CHEVRON_LEFT,
                            icon_color=self.c["gold"],
                            on_click=lambda e: select(
                                day - timedelta(days=7)
                            ),
                        ),
                        self.text(
                            day.strftime("%d.%m.%Y"),
                            17,
                            True,
                        ),
                        ft.IconButton(
                            icon=ft.Icons.CHEVRON_RIGHT,
                            icon_color=self.c["gold"],
                            on_click=lambda e: select(
                                day + timedelta(days=7)
                            ),
                        ),
                    ],
                ),
                ft.Row(
                    controls=days,
                    spacing=2,
                ),
                ft.TextButton(
                    "Сегодня",
                    on_click=lambda e: select(
                        date.today()
                    ),
                ),
            ),
            self.official_button(
                "Открыть дневник МЭШ",
                self.portal.schedule,
            ),
            self.muted(
                "Ниже находятся уроки, добавленные вами."
            ),
            self.text(
                "Мои уроки",
                19,
                True,
            ),
        ]

        lessons = self.db.lessons(
            day.isoformat()
        )

        if not lessons:

            controls.append(
                self.empty(
                    ft.Icons.CALENDAR_MONTH_OUTLINED,
                    "Локальное расписание пусто",
                    "Добавьте урок или откройте "
                    "официальный дневник.",
                )
            )

        for number, lesson in enumerate(
            lessons,
            start=1,
        ):

            controls.append(
                self.card(
                    ft.Row(
                        controls=[
                            ft.Container(
                                width=5,
                                height=65,
                                bgcolor=self.c["gold"],
                                border_radius=5,
                            ),
                            ft.Column(
                                expand=True,
                                spacing=5,
                                controls=[
                                    self.muted(
                                        f"{number} урок · "
                                        f"{lesson['start_time']} — "
                                        f"{lesson['end_time']}"
                                    ),
                                    self.text(
                                        lesson["subject"],
                                        18,
                                        True,
                                    ),
                                    self.muted(
                                        "Кабинет: "
                                        + (
                                            lesson["room"]
                                            or "не указан"
                                        )
                                    ),
                                ],
                            ),
                            self.delete_button(
                                "lessons",
                                lesson["id"],
                            ),
                        ],
                    ),
                )
            )

        controls.append(
            self.button(
                "Добавить урок",
                ft.Icons.ADD,
                add,
                False,
            )
        )

        return controls

    # --------------------------------------------------------
    # HOMEWORK
    # --------------------------------------------------------

    def homework_screen(self):

        def add(e):

            subject = self.field("Предмет")

            body = self.field(
                "Описание задания",
                multiline=True,
            )

            deadline = self.field(
                "Срок — ГГГГ-ММ-ДД",
                (
                    date.today()
                    + timedelta(days=1)
                ).isoformat(),
            )

            def save():

                self.db.add_homework(
                    subject.value or "",
                    body.value or "",
                    deadline.value or "",
                )

            self.form(
                "Добавить ДЗ",
                [subject, body, deadline],
                save,
            )

        def toggle(item_id):

            self.db.toggle_homework(item_id)

            self.render()

        def details(item):

            self.sheet(
                item["subject"],
                [
                    self.muted(
                        "Срок: " + item["deadline"]
                    ),
                    self.card(
                        self.text(
                            "Описание",
                            17,
                            True,
                        ),
                        self.text(
                            item["description"],
                            selectable=True,
                        ),
                    ),
                    self.official_button(
                        "Открыть в МЭШ",
                        self.portal.homework,
                    ),
                    self.button(
                        "Перейти к ЦДЗ",
                        ft.Icons.QUIZ_OUTLINED,
                        lambda e: self.go("cdz"),
                        False,
                    ),
                    self.button(
                        "Удалить задание",
                        ft.Icons.DELETE_OUTLINE,
                        lambda e: self.delete(
                            "homework",
                            item["id"],
                        ),
                        False,
                    ),
                ],
            )

        items = self.db.homework()

        completed = sum(
            int(item["completed"])
            for item in items
        )

        controls = [
            self.title("Домашние задания"),
            self.official_button(
                "Открыть ДЗ в МЭШ",
                self.portal.homework,
            ),
            self.card(
                self.text(
                    f"Выполнено {completed} из {len(items)}",
                    18,
                    True,
                ),
                ft.ProgressBar(
                    value=(
                        completed / len(items)
                        if items
                        else 0
                    ),
                    color=self.c["gold"],
                    bgcolor=self.c["secondary"],
                ),
                self.muted(
                    "Галочки сохраняются только в Aurum."
                ),
            ),
            self.button(
                "Добавить задание",
                ft.Icons.ADD,
                add,
                False,
            ),
        ]

        if not items:

            controls.append(
                self.empty(
                    ft.Icons.TASK_ALT,
                    "Заданий пока нет",
                    "Создайте собственный список ДЗ.",
                )
            )

        for item in items:

            done = bool(item["completed"])

            controls.append(
                self.card(
                    ft.Row(
                        controls=[
                            ft.Checkbox(
                                value=done,
                                active_color=self.c["gold"],
                                check_color=self.c["gold_text"],
                                on_change=lambda e, i=item["id"]: (
                                    toggle(i)
                                ),
                            ),
                            ft.Container(
                                expand=True,
                                on_click=lambda e, x=item: (
                                    details(x)
                                ),
                                content=ft.Column(
                                    spacing=5,
                                    controls=[
                                        self.text(
                                            item["subject"],
                                            17,
                                            True,
                                            color=(
                                                self.c["green"]
                                                if done
                                                else self.c["text"]
                                            ),
                                        ),
                                        self.muted(
                                            item["deadline"]
                                        ),
                                        self.text(
                                            item["description"],
                                            max_lines=3,
                                            overflow=(
                                                ft.TextOverflow.ELLIPSIS
                                            ),
                                        ),
                                    ],
                                ),
                            ),
                            ft.IconButton(
                                icon=ft.Icons.CHEVRON_RIGHT,
                                icon_color=self.c["gold"],
                                on_click=lambda e, x=item: (
                                    details(x)
                                ),
                            ),
                        ],
                    ),
                )
            )

        return controls

    # --------------------------------------------------------
    # DIGITAL HOMEWORK AND AI
    # --------------------------------------------------------

    def cdz_screen(self):

        link = self.field(
            "Официальная ссылка uchebnik.mos.ru"
        )

        task = self.field(
            "Вставьте текст задания",
            multiline=True,
            max_length=12000,
        )

        key = self.field(
            "Ваш ключ OpenAI API",
            password=True,
            max_length=512,
        )

        consent = ft.Checkbox(
            label="Отправить введённый текст в OpenAI",
            value=False,
            active_color=self.c["gold"],
        )

        answer = self.text(
            "",
            selectable=True,
        )

        loading = ft.ProgressRing(
            visible=False,
            color=self.c["gold"],
            width=25,
            height=25,
        )

        def open_link(e):

            try:

                url = validate_cdz_url(
                    link.value or ""
                )

            except ValueError as error:

                self.notify(str(error))

                return

            link.value = ""

            link.update()

            self.open_site(
                lambda: self.portal.open_cdz(url)
            )

        async def ask(e):

            if self.ai_busy:

                self.notify(
                    "Дождитесь предыдущего ответа."
                )

                return

            if not consent.value:

                self.notify(
                    "Подтвердите отправку текста."
                )

                return

            value = task.value or ""

            api_key = key.value or ""

            key.value = ""

            self.ai_busy = True

            loading.visible = True

            answer.value = "Разбираю задание…"

            self.page.update()

            try:

                result = await asyncio.to_thread(
                    explain_task,
                    value,
                    api_key,
                )

            except AiError as error:

                result = str(error)

            except Exception:

                result = (
                    "Не удалось выполнить запрос."
                )

            finally:

                self.ai_busy = False

                api_key = ""

            if self.screen == "cdz" and self.unlocked:

                answer.value = result

                loading.visible = False

                self.page.update()

        return [
            self.title("Цифровые задания"),
            self.card(
                ft.Icon(
                    ft.Icons.QUIZ_OUTLINED,
                    color=self.c["gold"],
                    size=45,
                ),
                self.text(
                    "Официальные ЦДЗ",
                    19,
                    True,
                ),
                self.muted(
                    "Откройте официальный дневник "
                    "и выберите нужное задание."
                ),
                self.official_button(
                    "Открыть задания в МЭШ",
                    self.portal.homework,
                ),
                self.button(
                    "Открыть портал ЦДЗ",
                    ft.Icons.LANGUAGE,
                    lambda e: self.open_site(
                        self.portal.cdz
                    ),
                    False,
                ),
            ),
            self.card(
                self.text(
                    "Открыть по ссылке",
                    17,
                    True,
                ),
                link,
                self.button(
                    "Открыть ЦДЗ",
                    ft.Icons.ARROW_FORWARD,
                    open_link,
                ),
                self.muted(
                    "Ссылка не записывается "
                    "в локальную базу приложения."
                ),
            ),
            self.card(
                self.text(
                    "Aurum AI",
                    20,
                    True,
                    color=self.c["gold"],
                ),
                self.muted(
                    "Вставляйте только учебный текст. "
                    "Не указывайте ФИО, ссылки, "
                    "пароли и персональные данные."
                ),
                task,
                key,
                consent,
                self.button(
                    "Разобрать задание",
                    ft.Icons.AUTO_AWESOME_OUTLINED,
                    ask,
                ),
                loading,
                answer,
                self.muted(
                    "Используется официальный OpenAI API. "
                    "Ключ не сохраняется. "
                    "Запросы могут быть платными."
                ),
            ),
        ]

    # --------------------------------------------------------
    # GRADES
    # --------------------------------------------------------

    def grades_screen(self):

        marks = self.field(
            "Оценки через пробел"
        )

        result = self.text(
            "Средний балл: —",
            22,
            True,
            color=self.c["gold"],
        )

        def calculate(e):

            try:

                values = [
                    int(x)
                    for x in (
                        marks.value or ""
                    ).replace(",", " ").split()
                ]

                if not values or any(
                    value < 1 or value > 5
                    for value in values
                ):

                    raise ValueError

                average = sum(values) / len(values)

                result.value = (
                    f"Средний балл: {average:.2f}"
                )

                result.update()

            except ValueError:

                self.notify(
                    "Введите оценки от 1 до 5."
                )

        return [
            self.title("Оценки"),
            self.official_button(
                "Открыть оценки в МЭШ",
                self.portal.grades,
            ),
            self.card(
                self.text(
                    "Калькулятор оценок",
                    18,
                    True,
                ),
                self.muted(
                    "Обычный средний балл "
                    "без учёта веса оценок."
                ),
                marks,
                result,
                self.button(
                    "Рассчитать",
                    ft.Icons.CALCULATE_OUTLINED,
                    calculate,
                ),
            ),
            self.muted(
                "Расчёт не изменяет оценки "
                "в официальном дневнике."
            ),
        ]

    # --------------------------------------------------------
    # ATTENDANCE
    # --------------------------------------------------------

    def attendance_screen(self):

        return [
            self.title("Посещаемость"),
            self.empty(
                ft.Icons.ACCESS_TIME,
                "Входы и выходы",
                "История посещений доступна "
                "в официальном дневнике МЭШ.",
            ),
            self.official_button(
                "Открыть посещаемость в МЭШ",
                self.portal.attendance,
            ),
        ]

    # --------------------------------------------------------
    # NOTES
    # --------------------------------------------------------

    def notes_screen(self):

        def add(e):

            title = self.field("Название")

            body = self.field(
                "Текст заметки",
                multiline=True,
            )

            def save():

                self.db.add_note(
                    title.value or "",
                    body.value or "",
                )

            self.form(
                "Новая заметка",
                [title, body],
                save,
            )

        controls = [
            self.title("Мои заметки"),
            self.button(
                "Добавить заметку",
                ft.Icons.ADD,
                add,
            ),
        ]

        notes = self.db.notes()

        if not notes:

            controls.append(
                self.empty(
                    ft.Icons.EDIT_NOTE,
                    "Заметок пока нет",
                    "Сохраняйте учебные записи "
                    "на своём устройстве.",
                )
            )

        for note in notes:

            controls.append(
                self.card(
                    ft.Row(
                        controls=[
                            self.text(
                                note["title"],
                                17,
                                True,
                                expand=True,
                            ),
                            self.delete_button(
                                "notes",
                                note["id"],
                            ),
                        ],
                    ),
                    self.muted(
                        note["created"]
                    ),
                    self.text(
                        note["content"],
                        selectable=True,
                    ),
                )
            )

        return controls

    # --------------------------------------------------------
    # REMINDERS
    # --------------------------------------------------------

    def reminders_screen(self):

        def add(e):

            title = self.field(
                "Название контрольной или события"
            )

            event = self.field(
                "Дата — ГГГГ-ММ-ДД ЧЧ:ММ",
                (
                    date.today()
                    + timedelta(days=7)
                ).isoformat() + " 09:00",
            )

            days = self.field(
                "За сколько дней напомнить",
                "2",
            )

            def save():

                self.db.add_reminder(
                    title.value or "",
                    event.value or "",
                    days.value or "",
                )

            self.form(
                "Новое напоминание",
                [title, event, days],
                save,
            )

        controls = [
            self.title("Напоминания"),
            self.card(
                self.muted(
                    "Укажите дату контрольной "
                    "и за сколько дней напомнить."
                ),
                self.muted(
                    "Уведомления показываются внутри "
                    "запущенного приложения."
                ),
            ),
            self.button(
                "Добавить напоминание",
                ft.Icons.ADD,
                add,
            ),
        ]

        reminders = self.db.reminders()

        if not reminders:

            controls.append(
                self.empty(
                    ft.Icons.NOTIFICATIONS_OUTLINED,
                    "Напоминаний пока нет",
                    "Добавьте первое событие.",
                )
            )

        for item in reminders:

            controls.append(
                self.card(
                    ft.Row(
                        controls=[
                            self.text(
                                item["title"],
                                17,
                                True,
                                expand=True,
                            ),
                            self.delete_button(
                                "reminders",
                                item["id"],
                            ),
                        ],
                    ),
                    self.muted(
                        "Событие: " + item["event_time"]
                    ),
                    self.muted(
                        "Напоминание: " + item["fire_time"]
                    ),
                    self.text(
                        (
                            "Показано"
                            if item["fired"]
                            else "Запланировано"
                        ),
                        color=self.c["gold"],
                    ),
                )
            )

        return controls

    # --------------------------------------------------------
    # SETTINGS
    # --------------------------------------------------------

    def settings_screen(self):

        name = self.field(
            "Имя в приложении",
            self.db.get_setting("name"),
        )

        school_class = self.field(
            "Класс",
            self.db.get_setting("class"),
        )

        def save_profile(e):

            self.db.set_setting(
                "name",
                (name.value or "").strip(),
            )

            self.db.set_setting(
                "class",
                (school_class.value or "").strip(),
            )

            self.notify(
                "Локальный профиль сохранён."
            )

        def change_theme(e):

            self.dark = bool(
                e.control.value
            )

            self.db.set_setting(
                "theme",
                "dark" if self.dark else "light",
            )

            self.apply_theme()

            self.render()

        def change_pin(e):

            pin = self.field(
                "PIN-код",
                password=True,
                max_length=12,
            )

            if pin_enabled():

                def remove():

                    remove_pin(
                        pin.value or ""
                    )

                self.form(
                    "Отключить PIN",
                    [
                        self.muted(
                            "Введите текущий PIN-код."
                        ),
                        pin,
                    ],
                    remove,
                )

            else:

                repeat = self.field(
                    "Повторите PIN",
                    password=True,
                    max_length=12,
                )

                def save():

                    if pin.value != repeat.value:
                        raise ValueError(
                            "PIN-коды не совпадают."
                        )

                    create_pin(
                        pin.value or ""
                    )

                self.form(
                    "Установить PIN",
                    [
                        self.muted(
                            "Введите от 6 до 12 цифр. "
                            "Запомните свой PIN."
                        ),
                        pin,
                        repeat,
                    ],
                    save,
                )

        def clear(e):

            def confirm(event):

                self.db.clear_local_data()

                self.close_dialog()

                self.render()

                self.notify(
                    "Локальные записи удалены."
                )

            self.sheet(
                "Очистить записи?",
                [
                    self.muted(
                        "Удалятся уроки, ДЗ, заметки "
                        "и напоминания. "
                        "Настройки и PIN останутся."
                    ),
                    self.button(
                        "Удалить записи",
                        ft.Icons.DELETE_OUTLINE,
                        confirm,
                    ),
                ],
            )

        controls = [
            self.title("Настройки"),
            self.card(
                self.image(
                    "cover.jpg",
                    165,
                ),
                self.text(
                    APP_NAME,
                    20,
                    True,
                    color=self.c["gold"],
                ),
                self.muted(
                    EDITION + " · " + VERSION
                ),
                self.muted(SLOGAN),
            ),
            self.card(
                self.text(
                    "Локальный профиль",
                    18,
                    True,
                ),
                name,
                school_class,
                self.button(
                    "Сохранить профиль",
                    ft.Icons.SAVE_OUTLINED,
                    save_profile,
                ),
            ),
            self.card(
                self.text(
                    "Оформление",
                    18,
                    True,
                ),
                ft.Switch(
                    label="Black Gold — тёмная тема",
                    value=self.dark,
                    active_color=self.c["gold"],
                    on_change=change_theme,
                ),
            ),
            self.card(
                self.text(
                    "Безопасность",
                    18,
                    True,
                ),
                self.action(
                    (
                        "Отключить PIN"
                        if pin_enabled()
                        else "Установить PIN"
                    ),
                    ft.Icons.LOCK_OUTLINE,
                    change_pin,
                ),
                self.muted(
                    "PIN ограничивает вход в Aurum. "
                    "Он не является паролем МЭШ "
                    "и не шифрует базу данных."
                ),
            ),
        ]

        if pin_enabled():

            controls.append(
                self.button(
                    "Заблокировать приложение",
                    ft.Icons.LOCK_OUTLINE,
                    lambda e: self.lock_screen(),
                    False,
                )
            )

        controls.extend([
            self.card(
                self.text(
                    "Официальный дневник",
                    18,
                    True,
                ),
                self.official_button(
                    "Открыть в МЭШ",
                    self.portal.diary,
                ),
                self.muted(
                    "Вход и выход из МЭШ выполняются "
                    "на официальном сайте."
                ),
            ),
            self.card(
                self.action(
                    "Очистить локальные записи",
                    ft.Icons.DELETE_OUTLINE,
                    clear,
                ),
            ),
            self.muted(
                "MESH AURUM — независимый "
                "образовательный помощник. "
                "Не является официальным приложением "
                "оператора МЭШ."
            ),
        ])

        return controls

    # --------------------------------------------------------
    # MAIN RENDER
    # --------------------------------------------------------

    def render(self):

        if not self.unlocked:
            return

        screens = {
            "lessons": self.lessons_screen,
            "homework": self.homework_screen,
            "cdz": self.cdz_screen,
            "grades": self.grades_screen,
            "attendance": self.attendance_screen,
            "notes": self.notes_screen,
            "reminders": self.reminders_screen,
            "settings": self.settings_screen,
        }

        try:

            builder = screens.get(
                self.screen,
                self.lessons_screen,
            )

            controls = builder()

        except sqlite3.Error:

            controls = [
                self.empty(
                    ft.Icons.ERROR_OUTLINE,
                    "Ошибка локального хранилища",
                    "Не удалось прочитать записи.",
                )
            ]

        self.page.controls.clear()

        self.page.add(
            ft.SafeArea(
                expand=True,
                content=ft.Column(
                    expand=True,
                    spacing=0,
                    controls=[
                        self.header(),
                        ft.ListView(
                            expand=True,
                            padding=15,
                            spacing=14,
                            controls=controls,
                        ),
                        self.navigation(),
                    ],
                ),
            )
        )


def main(page: ft.Page):

    Aurum(page)
