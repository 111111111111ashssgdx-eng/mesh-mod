"""Главное приложение Mesh Mod v2 — чистая архитектура, вход один раз."""

from __future__ import annotations

import webbrowser
from datetime import date, timedelta

import flet as ft

from meshmod.config import APP_NAME, APP_VERSION, MESH_LOGIN_URL
from meshmod.data.local.cache import cache_load, cache_save, hw_is_done, hw_toggle
from meshmod.data.local.session import (
    SessionData,
    app_lock_check,
    app_lock_clear,
    app_lock_exists,
    app_lock_set,
    clear_session,
    load_session,
    save_session,
)
from meshmod.data.remote.ai_client import AiClient, AiConfig, load_ai_config, save_ai_config
from meshmod.data.remote.cdz_client import CdzClient, parse_cdz_url
from meshmod.data.remote.mesh_client import MeshClient
from meshmod.services.notifications import (
    NotificationHub,
    add_reminder,
    notif_pref_get,
    schedule_homework,
    seed_demo_reminders_if_empty,
)
import time as _time


def main(page: ft.Page):
    page.title = f"{APP_NAME} · {APP_VERSION}"
    page.theme_mode = ft.ThemeMode.DARK
    page.padding = 0
    page.spacing = 0

    session = load_session()
    mesh: MeshClient | None = None
    state: dict = {
        "session": session,
        "unlocked": False,  # PIN / сессия
        "week": {},
        "homeworks": [],
        "marks": [],
        "visits": [],
        "selected_day": date.today(),
    }

    snack = ft.SnackBar(content=ft.Text(""))
    page.overlay.append(snack)

    notif_hub = NotificationHub(page, on_snack=lambda m, e=False: None)

    def show_snack(msg: str, error: bool = False):
        snack.content = ft.Text(msg)
        snack.bgcolor = ft.Colors.ERROR if error else ft.Colors.SURFACE_CONTAINER_HIGH
        snack.open = True
        page.update()

    notif_hub.on_snack = show_snack

    # ---------- PIN (опционально) ----------
    pin_field = ft.TextField(label="PIN приложения", password=True, can_reveal_password=True, width=280)

    def try_unlock_pin(_=None):
        if app_lock_exists() and not app_lock_check(pin_field.value or ""):
            show_snack("Неверный PIN", True)
            return
        enter_app()

    # ---------- Auth (только если нет сохранённой сессии) ----------
    token_field = ft.TextField(
        label="Auth-Token / Bearer после входа на school.mos.ru",
        multiline=True,
        min_lines=2,
        max_lines=4,
        expand=True,
    )
    name_label = ft.Text("", size=13, color=ft.Colors.OUTLINE)

    def do_login(_=None):
        nonlocal mesh, session
        tok = (token_field.value or "").strip()
        if tok.lower().startswith("bearer "):
            tok = tok[7:].strip()
        if not tok:
            show_snack("Вставь токен", True)
            return
        try:
            client = MeshClient(tok)
            ids = client.resolve_ids()
            session = SessionData(
                auth_token=tok,
                profile_id=ids.get("profile_id") or "",
                student_id=ids.get("student_id") or "",
                person_id=ids.get("person_id") or "",
                display_name=ids.get("name") or "",
                class_name=ids.get("class") or "",
                school_name=ids.get("school") or "",
                registered=True,
            )
            save_session(session)
            mesh = client
            state["session"] = session
            name_label.value = session.display_name or "Профиль загружен"
            show_snack("Вход выполнен — сессия сохранена")
            enter_app()
        except Exception as ex:
            show_snack(f"Ошибка входа: {ex}", True)

    def open_mos(_=None):
        webbrowser.open(MESH_LOGIN_URL)

    auth_view = ft.Column(
        expand=True,
        horizontal_alignment=ft.CrossAxisAlignment.CENTER,
        alignment=ft.MainAxisAlignment.CENTER,
        spacing=12,
        controls=[
            ft.Text(APP_NAME, size=24, weight=ft.FontWeight.BOLD),
            ft.Text(f"v{APP_VERSION} · вход один раз, дальше офлайн-кэш", size=12, color=ft.Colors.OUTLINE),
            ft.Container(
                width=420,
                padding=16,
                border_radius=16,
                bgcolor=ft.Colors.SURFACE_CONTAINER_HIGH,
                content=ft.Column(
                    spacing=10,
                    controls=[
                        ft.Text("1. Открой school.mos.ru и войди через МОС.ру", size=13),
                        ft.FilledButton("Открыть school.mos.ru", icon=ft.Icons.OPEN_IN_BROWSER, on_click=open_mos),
                        ft.Text("2. Скопируй Auth-Token (DevTools / расширение) и вставь сюда", size=13),
                        token_field,
                        name_label,
                        ft.FilledButton("Сохранить и войти", icon=ft.Icons.LOGIN, on_click=do_login),
                        ft.Text(
                            "После успешного входа этот экран больше не показывается, пока не выйдешь из профиля.",
                            size=11,
                            color=ft.Colors.OUTLINE,
                        ),
                    ],
                ),
            ),
        ],
    )

    # ---------- Header / profile menu ----------
    profile_title = ft.Text("Mesh Mod", size=16, weight=ft.FontWeight.BOLD)
    profile_sub = ft.Text("", size=11, color=ft.Colors.OUTLINE)

    def logout(_=None):
        nonlocal mesh, session
        clear_session()
        session = SessionData()
        state["session"] = session
        if mesh:
            mesh.close()
            mesh = None
        page.navigation_bar.visible = False
        body.content = auth_view
        page.update()
        show_snack("Вышел. Нужен повторный вход.")

    def open_settings(_=None):
        body.content = settings_view
        page.update()

    def open_profile_menu(_=None):
        menu.open = True
        page.update()

    menu = ft.PopupMenuButton(
        icon=ft.Icons.ACCOUNT_CIRCLE,
        items=[
            ft.PopupMenuItem(content=ft.Text("Настройки"), on_click=open_settings),
            ft.PopupMenuItem(content=ft.Text("Выйти из МЭШ"), on_click=logout),
        ],
    )

    header = ft.Container(
        padding=12,
        bgcolor=ft.Colors.SURFACE_CONTAINER,
        content=ft.Row(
            alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
            controls=[
                ft.Column(spacing=0, controls=[profile_title, profile_sub]),
                menu,
            ],
        ),
    )

    # ---------- Schedule ----------
    day_label = ft.Text("", size=14, weight=ft.FontWeight.W_600)
    lessons_list = ft.Column(scroll=ft.ScrollMode.AUTO, expand=True, spacing=8)

    def shift_day(delta: int):
        state["selected_day"] = state["selected_day"] + timedelta(days=delta)
        render_day()

    def render_day():
        d = state["selected_day"]
        day_label.value = d.strftime("%d.%m.%Y %A")
        lessons_list.controls.clear()
        items = state["week"].get(d.isoformat()) or cache_load(f"sched_{d.isoformat()}") or []
        if not items:
            lessons_list.controls.append(ft.Text("Нет уроков / нет данных", color=ft.Colors.OUTLINE))
        else:
            for it in items:
                if not isinstance(it, dict):
                    continue
                subj = it.get("subject_name") or it.get("subject") or it.get("name") or "Урок"
                begin = it.get("begin_time") or it.get("start_time") or it.get("start") or ""
                end = it.get("end_time") or it.get("end") or ""
                room = it.get("room_number") or it.get("room") or ""
                lessons_list.controls.append(
                    ft.Container(
                        padding=12,
                        border_radius=14,
                        bgcolor=ft.Colors.SURFACE_CONTAINER_HIGH,
                        content=ft.Column(
                            spacing=2,
                            controls=[
                                ft.Text(str(subj), weight=ft.FontWeight.W_600),
                                ft.Text(f"{begin} – {end}  ·  каб. {room}", size=12, color=ft.Colors.OUTLINE),
                            ],
                        ),
                    )
                )
        page.update()

    def refresh_schedule(_=None):
        nonlocal mesh
        if not mesh:
            show_snack("Нет сессии — войди заново", True)
            return
        s = state["session"]
        try:
            ids = mesh.resolve_ids()
            if ids.get("student_id"):
                s.student_id = ids["student_id"]
            if ids.get("profile_id"):
                s.profile_id = ids["profile_id"]
            if ids.get("name"):
                s.display_name = ids["name"]
            if ids.get("class"):
                s.class_name = ids["class"]
            if ids.get("school"):
                s.school_name = ids["school"]
            save_session(s)
            profile_title.value = s.display_name or APP_NAME
            profile_sub.value = " · ".join(x for x in [s.class_name, s.school_name] if x) or f"v{APP_VERSION}"
        except Exception as ex:
            show_snack(f"Профиль: {ex}", True)
        sid = s.student_id or s.profile_id
        if not sid:
            err = getattr(mesh, "last_error", "") or "нет student_id/profile_id — токен не тот или просрочен"
            show_snack(err, True)
            render_day()
            page.update()
            return
        d = state["selected_day"]
        try:
            data = mesh.get_schedule(sid, d)
            state["week"][d.isoformat()] = data
            cache_save(f"sched_{d.isoformat()}", data)
            render_day()
            if data:
                show_snack(f"Уроков: {len(data)}")
            else:
                err = getattr(mesh, "last_error", "") or "пусто (каникулы / другой id / токен)"
                show_snack(f"Нет уроков: {err}", True)
            page.update()
        except Exception as ex:
            show_snack(f"Ошибка расписания: {ex}", True)
            render_day()
            page.update()

    schedule_view = ft.Column(
        expand=True,
        spacing=8,
        controls=[
            ft.Row(
                controls=[
                    ft.IconButton(icon=ft.Icons.CHEVRON_LEFT, on_click=lambda e: shift_day(-1)),
                    day_label,
                    ft.IconButton(icon=ft.Icons.CHEVRON_RIGHT, on_click=lambda e: shift_day(1)),
                    ft.IconButton(icon=ft.Icons.TODAY, on_click=lambda e: (state.update(selected_day=date.today()), render_day())),
                    ft.IconButton(icon=ft.Icons.REFRESH, on_click=refresh_schedule),
                ]
            ),
            lessons_list,
        ],
    )

    # ---------- Homework ----------
    hw_list = ft.Column(scroll=ft.ScrollMode.AUTO, expand=True, spacing=8)

    def _hw_id(it: dict) -> str:
        for k in ("id", "homework_entry_id", "homework_id", "uuid"):
            if it.get(k) is not None:
                return str(it.get(k))
        subj = it.get("subject_name") or it.get("subject") or ""
        desc = (it.get("description") or it.get("homework") or it.get("text") or "")[:80]
        due = it.get("date") or it.get("due_date") or ""
        return f"{subj}|{due}|{desc}"

    def render_hw():
        hw_list.controls.clear()
        items = state.get("homeworks") or cache_load("homeworks") or []
        if not items:
            hw_list.controls.append(ft.Text("Нет ДЗ в кэше", color=ft.Colors.OUTLINE))
        else:
            # фильтр: актуальное / выполненное
            show_done = state.get("hw_show_done", True)
            for it in items[:100]:
                if not isinstance(it, dict):
                    continue
                hid = _hw_id(it)
                done = hw_is_done(hid)
                if done and not show_done:
                    continue
                subj = it.get("subject_name") or it.get("subject") or "Предмет"
                desc = it.get("description") or it.get("homework") or it.get("text") or ""
                due = it.get("date") or it.get("due_date") or ""

                def make_toggle(hw_key: str):
                    def _on_change(e):
                        now_done = hw_toggle(hw_key)
                        show_snack("Выполнено ✓" if now_done else "Снято с выполненных")
                        render_hw()
                    return _on_change

                cb = ft.Checkbox(
                    value=done,
                    label="" if not done else "✓",
                    on_change=make_toggle(hid),
                )
                title = ft.Text(
                    str(subj),
                    weight=ft.FontWeight.W_600,
                    style=ft.TextStyle(
                        decoration=ft.TextDecoration.LINE_THROUGH if done else None,
                    ),
                    color=ft.Colors.OUTLINE if done else None,
                )
                hw_list.controls.append(
                    ft.Container(
                        padding=12,
                        border_radius=14,
                        bgcolor=ft.Colors.SURFACE_CONTAINER_HIGH,
                        border=ft.border.all(1, ft.Colors.GREEN) if done else None,
                        content=ft.Row(
                            vertical_alignment=ft.CrossAxisAlignment.START,
                            controls=[
                                cb,
                                ft.Column(
                                    expand=True,
                                    spacing=4,
                                    controls=[
                                        title,
                                        ft.Text(str(desc)[:400], size=12),
                                        ft.Text(str(due), size=11, color=ft.Colors.OUTLINE),
                                        ft.Text("✓ Выполнено", size=11, color=ft.Colors.GREEN)
                                        if done
                                        else ft.Container(height=0),
                                    ],
                                ),
                            ],
                        ),
                    )
                )
        page.update()

    def refresh_hw(_=None):
        if not mesh:
            show_snack("Нет сессии", True)
            return
        sid = state["session"].student_id or state["session"].profile_id
        try:
            data = mesh.get_homeworks(sid, date.today() - timedelta(days=7), date.today() + timedelta(days=14))
            state["homeworks"] = data
            cache_save("homeworks", data)
            render_hw()
            show_snack("ДЗ обновлено")
        except Exception as ex:
            show_snack(str(ex), True)
            render_hw()

    hw_view = ft.Column(
        expand=True,
        controls=[
            ft.Row(
                alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                controls=[
                    ft.Text("Задания", size=16, weight=ft.FontWeight.BOLD),
                    ft.Row(controls=[
                        ft.TextButton("Все", on_click=lambda e: (state.__setitem__('hw_show_done', True), render_hw())),
                        ft.TextButton("Актуальные", on_click=lambda e: (state.__setitem__('hw_show_done', False), render_hw())),
                        ft.IconButton(icon=ft.Icons.REFRESH, on_click=refresh_hw),
                    ]),
                ],
            ),
            hw_list,
        ],
    )

    # ---------- CDZ / Test ----------
    cdz_url = ft.TextField(label="Ссылка ЦДЗ (uchebnik.mos.ru/...)", expand=True)
    cdz_cookie = ft.TextField(label="Cookie uchebnik (опционально)", multiline=True, min_lines=2, max_lines=3)
    cdz_out = ft.Text("", size=12, selectable=True)
    cdz_prompt = ft.TextField(label="Текст задания для ИИ", multiline=True, min_lines=4, max_lines=8, expand=True)
    cdz_answer = ft.TextField(label="Ответ ИИ", multiline=True, min_lines=4, max_lines=10, expand=True, read_only=True)

    def cdz_bootstrap_click(_=None):
        cookies = {}
        raw = (cdz_cookie.value or "").strip()
        if raw:
            for part in raw.split(";"):
                if "=" in part:
                    k, v = part.split("=", 1)
                    cookies[k.strip()] = v.strip()
        client = CdzClient(mesh_token=state["session"].auth_token, mesh_cookies=cookies)
        try:
            s = client.bootstrap()
            meta = client.fetch_challenge_meta(cdz_url.value or "")
            cdz_out.value = (
                f"session_ok={s.ok} · {s.message}\n"
                f"kind={meta.get('kind')} id={meta.get('challenge_id')}\n"
                f"cookies: {', '.join(meta.get('cookie_keys') or [])}\n"
                f"token: {'yes' if meta.get('has_token') else 'no'}"
            )
            if s.ok and cdz_url.value:
                show_snack("Сессия ЦДЗ готова — можно открыть ссылку")
            else:
                show_snack(s.message or "Нужны cookie после входа", True)
        except Exception as ex:
            cdz_out.value = str(ex)
            show_snack(str(ex), True)
        finally:
            client.close()
        page.update()

    def cdz_open(_=None):
        url = (cdz_url.value or "").strip()
        if not url:
            show_snack("Вставь ссылку ЦДЗ", True)
            return
        webbrowser.open(url)

    def cdz_ask_ai(_=None):
        text = (cdz_prompt.value or "").strip()
        if not text:
            show_snack("Вставь условие задания", True)
            return
        try:
            ai = AiClient()
            ans = ai.complete(
                text,
                system_prompt=(
                    "Ты помощник по школьным ЦДЗ. Дай краткий правильный ответ и короткое объяснение на русском."
                ),
            )
            cdz_answer.value = ans
            page.update()
            show_snack("Ответ ИИ готов")
        except Exception as ex:
            show_snack(str(ex), True)

    def cdz_copy_answer(_=None):
        if cdz_answer.value:
            page.set_clipboard(cdz_answer.value)
            show_snack("Скопировано")

    cdz_view = ft.Column(
        expand=True,
        scroll=ft.ScrollMode.AUTO,
        spacing=10,
        controls=[
            ft.Text("ЦДЗ / Тест", size=16, weight=ft.FontWeight.BOLD),
            ft.Text(
                "Сессия uchebnik + своё окно: ссылка, bootstrap, открыть, ИИ. "
                "Полный native-плеер — следующий этап.",
                size=11,
                color=ft.Colors.OUTLINE,
            ),
            cdz_url,
            cdz_cookie,
            ft.Row(
                wrap=True,
                controls=[
                    ft.FilledButton("Bootstrap сессии", icon=ft.Icons.VPN_KEY, on_click=cdz_bootstrap_click),
                    ft.OutlinedButton("Открыть ЦДЗ", icon=ft.Icons.OPEN_IN_NEW, on_click=cdz_open),
                ],
            ),
            cdz_out,
            ft.Divider(),
            cdz_prompt,
            ft.Row(
                controls=[
                    ft.FilledTonalButton("Спросить ИИ", icon=ft.Icons.SMART_TOY, on_click=cdz_ask_ai),
                    ft.TextButton("Копировать ответ", on_click=cdz_copy_answer),
                ]
            ),
            cdz_answer,
        ],
    )

    # ---------- Grades ----------
    grades_list = ft.Column(scroll=ft.ScrollMode.AUTO, expand=True, spacing=6)

    def render_grades():
        grades_list.controls.clear()
        items = state.get("marks") or cache_load("marks") or []
        if not items:
            grades_list.controls.append(ft.Text("Нет оценок в кэше", color=ft.Colors.OUTLINE))
        else:
            for it in items[:100]:
                if not isinstance(it, dict):
                    continue
                subj = it.get("subject_name") or it.get("subject") or ""
                val = it.get("value") or it.get("mark") or it.get("name") or ""
                dt = it.get("date") or ""
                grades_list.controls.append(
                    ft.Container(
                        padding=10,
                        border_radius=12,
                        bgcolor=ft.Colors.SURFACE_CONTAINER_HIGH,
                        content=ft.Row(
                            alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                            controls=[
                                ft.Text(str(subj), expand=True),
                                ft.Text(str(val), weight=ft.FontWeight.BOLD),
                                ft.Text(str(dt), size=11, color=ft.Colors.OUTLINE),
                            ],
                        ),
                    )
                )
        page.update()

    def refresh_grades(_=None):
        if not mesh:
            show_snack("Нет сессии", True)
            return
        sid = state["session"].student_id or state["session"].profile_id
        try:
            data = mesh.get_marks(sid)
            state["marks"] = data
            cache_save("marks", data)
            render_grades()
            show_snack("Оценки обновлены")
        except Exception as ex:
            show_snack(str(ex), True)
            render_grades()

    grades_view = ft.Column(
        expand=True,
        controls=[
            ft.Row(controls=[ft.Text("Оценки", size=16, weight=ft.FontWeight.BOLD), ft.IconButton(icon=ft.Icons.REFRESH, on_click=refresh_grades)]),
            grades_list,
        ],
    )

    # ---------- Attendance ----------
    attend_list = ft.Column(scroll=ft.ScrollMode.AUTO, expand=True, spacing=6)

    def render_attendance():
        attend_list.controls.clear()
        items = state.get("visits") or cache_load("visits") or []
        if not items:
            attend_list.controls.append(ft.Text("Нет данных посещаемости", color=ft.Colors.OUTLINE))
        else:
            for it in items[:60]:
                attend_list.controls.append(
                    ft.Container(
                        padding=10,
                        border_radius=12,
                        bgcolor=ft.Colors.SURFACE_CONTAINER_HIGH,
                        content=ft.Text(str(it)[:200], size=12),
                    )
                )
        page.update()

    def refresh_attendance(_=None):
        if not mesh:
            show_snack("Нет сессии", True)
            return
        try:
            data = mesh.get_visits()
            state["visits"] = data
            cache_save("visits", data)
            render_attendance()
            show_snack("Посещаемость обновлена")
        except Exception as ex:
            show_snack(str(ex), True)
            render_attendance()

    attendance_view = ft.Column(
        expand=True,
        controls=[
            ft.Row(
                controls=[
                    ft.Text("Посещаемость", size=16, weight=ft.FontWeight.BOLD),
                    ft.IconButton(icon=ft.Icons.REFRESH, on_click=refresh_attendance),
                ]
            ),
            attend_list,
        ],
    )

    # ---------- Settings (PIN + AI, без прокси, без баннера обновлений) ----------
    ai_cfg = load_ai_config()
    ai_base = ft.TextField(label="AI Base URL (OpenAI-совместимый)", value=ai_cfg.base_url)
    ai_key = ft.TextField(label="API Key", value=ai_cfg.api_key, password=True, can_reveal_password=True)
    ai_model = ft.TextField(label="Model", value=ai_cfg.model)
    pin_set = ft.TextField(label="Новый PIN (пусто = без PIN)", password=True, can_reveal_password=True)

    def save_settings(_=None):
        cfg = AiConfig(base_url=ai_base.value or "", api_key=ai_key.value or "", model=ai_model.value or "")
        save_ai_config(cfg)
        p = (pin_set.value or "").strip()
        if p:
            app_lock_set(p)
            show_snack("PIN и ИИ сохранены")
        else:
            show_snack("ИИ сохранён")
        page.update()

    def clear_pin(_=None):
        app_lock_clear()
        show_snack("PIN сброшен")

    def test_notifications(_=None):
        seed_demo_reminders_if_empty()
        if not notif_pref_get().get("asked"):
            notif_hub.request_permission_dialog()
        add_reminder(
            "Mesh Mod",
            "Тестовое уведомление — если видишь это, пуши доходят",
            _time.time() + 15,
            "custom",
        )
        show_snack("Тест через ~15 сек. Оставь приложение открытым.")
        notif_hub.poll_once()

    settings_view = ft.Column(
        expand=True,
        scroll=ft.ScrollMode.AUTO,
        spacing=10,
        controls=[
            ft.Text("Настройки", size=16, weight=ft.FontWeight.BOLD),
            ft.FilledTonalButton(
                "Включить / проверить уведомления",
                icon=ft.Icons.NOTIFICATIONS_ACTIVE,
                on_click=test_notifications,
            ),
            ft.Text(
                "На Android 13+ система спросит разрешение на уведомления — нажми «Разрешить».",
                size=11,
                color=ft.Colors.OUTLINE,
            ),
            ft.Text("ИИ без прокси — любой OpenAI-compatible endpoint (в т.ч. шлюзы в РФ)", size=11, color=ft.Colors.OUTLINE),
            ai_base,
            ai_key,
            ai_model,
            ft.Divider(),
            pin_set,
            ft.Row(
                controls=[
                    ft.FilledButton("Сохранить", on_click=save_settings),
                    ft.TextButton("Сбросить PIN", on_click=clear_pin),
                    ft.TextButton("Назад", on_click=lambda e: show_tab(0)),
                ]
            ),
        ],
    )

    # ---------- Shell ----------
    body = ft.Container(expand=True, padding=12, content=auth_view)

    def show_tab(idx: int):
        mapping = {
            0: schedule_view,
            1: hw_view,
            2: cdz_view,
            3: grades_view,
            4: attendance_view,
        }
        body.content = mapping.get(idx, schedule_view)
        if page.navigation_bar:
            page.navigation_bar.selected_index = idx
        page.update()

    def on_nav(e):
        show_tab(e.control.selected_index)

    page.navigation_bar = ft.NavigationBar(
        visible=False,
        selected_index=0,
        on_change=on_nav,
        destinations=[
            ft.NavigationBarDestination(icon=ft.Icons.CALENDAR_TODAY_OUTLINED, selected_icon=ft.Icons.CALENDAR_TODAY, label="Уроки"),
            ft.NavigationBarDestination(icon=ft.Icons.ASSIGNMENT_OUTLINED, selected_icon=ft.Icons.ASSIGNMENT, label="ДЗ"),
            ft.NavigationBarDestination(icon=ft.Icons.QUIZ_OUTLINED, selected_icon=ft.Icons.QUIZ, label="ЦДЗ"),
            ft.NavigationBarDestination(icon=ft.Icons.GRADE_OUTLINED, selected_icon=ft.Icons.GRADE, label="Оценки"),
            ft.NavigationBarDestination(icon=ft.Icons.HOW_TO_REG_OUTLINED, selected_icon=ft.Icons.HOW_TO_REG, label="Входы"),
        ],
    )

    def enter_app():
        nonlocal mesh
        s: SessionData = state["session"]
        profile_title.value = s.display_name or APP_NAME
        profile_sub.value = " · ".join(x for x in [s.class_name, s.school_name] if x) or f"v{APP_VERSION}"
        if not mesh and s.auth_token:
            mesh = MeshClient(s.auth_token, s.profile_id)
        page.navigation_bar.visible = True
        header.visible = True
        try:
            notif_hub.request_permission_dialog()
            notif_hub.poll_once()
            notif_hub.start_polling(25)
        except Exception:
            pass
        show_tab(0)
        page.update()
        # Сразу тянем живые данные (не только кэш)
        try:
            refresh_schedule()
        except Exception:
            pass
        try:
            refresh_hw()
        except Exception:
            pass

    # Root layout
    root = ft.Column(expand=True, spacing=0, controls=[header, body])
    header.visible = False
    page.add(root)

    # Startup: PIN → saved session → auth once
    if app_lock_exists():
        body.content = ft.Column(
            expand=True,
            horizontal_alignment=ft.CrossAxisAlignment.CENTER,
            alignment=ft.MainAxisAlignment.CENTER,
            controls=[
                ft.Text("PIN", size=20, weight=ft.FontWeight.BOLD),
                pin_field,
                ft.FilledButton("Войти", on_click=try_unlock_pin),
            ],
        )
        page.update()
        return

    if session.is_valid():
        state["session"] = session
        enter_app()
    else:
        body.content = auth_view
        page.update()
