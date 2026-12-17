"""Mesh Mod v2.2 — Android-оптимизированная версия (fix flet 0.25+ API)."""
from __future__ import annotations

import inspect
import threading
from datetime import date, timedelta
import flet as ft

from meshmod.config import APP_NAME, APP_VERSION, MESH_LOGIN_URL
from meshmod.data.local.cache import cache_load, cache_save, hw_is_done, hw_toggle
from meshmod.data.local.session import (
    SessionData, app_lock_check, app_lock_clear, app_lock_exists,
    app_lock_set, clear_session, load_session, save_session,
)
from meshmod.data.remote.ai_client import AiClient, AiConfig, load_ai_config, save_ai_config
from meshmod.data.remote.cdz_client import CdzClient
from meshmod.data.remote.mesh_client import MeshClient
from meshmod.services.notifications import (
    NotificationHub, add_reminder, notif_pref_get, seed_demo_reminders_if_empty,
)
import time as _time

SURF = ft.Colors.with_opacity(0.08, ft.Colors.ON_SURFACE)
OUTLINE = ft.Colors.OUTLINE


def _bg_thread(fn, *args, **kwargs):
    t = threading.Thread(target=fn, args=args, kwargs=kwargs, daemon=True)
    t.start()
    return t


def main(page: ft.Page):
    page.title = f"{APP_NAME} {APP_VERSION}"
    page.theme_mode = ft.ThemeMode.DARK
    page.padding = 0
    page.spacing = 0

    session = load_session()
    mesh: MeshClient | None = None
    state = {
        "session": session,
        "week": {},
        "homeworks": [],
        "marks": [],
        "visits": [],
        "selected_day": date.today(),
        "hw_filter": "now",
        "tab": 0,
    }

    snack = ft.SnackBar(content=ft.Text(""))
    page.overlay.append(snack)
    notif_hub = NotificationHub(page)

    def safe_update():
        try:
            page.update()
        except Exception:
            pass

    def show_snack(msg: str, error: bool = False):
        try:
            snack.content = ft.Text(str(msg))
            snack.bgcolor = ft.Colors.ERROR if error else ft.Colors.with_opacity(0.9, ft.Colors.SURFACE)
            snack.open = True
            safe_update()
        except Exception:
            pass

    notif_hub.on_snack = show_snack

    def launch(url: str):
        """Открыть внешний URL. Учитывает async-природу page.launch_url в Flet 0.25+."""
        try:
            res = page.launch_url(url)
            if inspect.iscoroutine(res):
                page.run_task(lambda: res)
        except Exception as ex:
            show_snack(f"Не удалось открыть: {ex}", True)

    def copy_text(text: str):
        """Скопировать в буфер. Учитывает async-природу page.set_clipboard в Flet 0.25+."""
        try:
            res = page.set_clipboard(text)
            if inspect.iscoroutine(res):
                page.run_task(lambda: res)
            return True
        except Exception:
            return False

    # ===== AUTH =====
    token_field = ft.TextField(
        label="Auth-Token (school.mos.ru)", multiline=True,
        min_lines=2, max_lines=4, expand=True, dense=True,
    )

    def _login_worker(tok: str):
        nonlocal mesh, session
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
            enter_app()
            show_snack("✓ Вход выполнен")
        except Exception as ex:
            show_snack(f"✗ {ex}", True)

    def do_login(_=None):
        tok = (token_field.value or "").strip()
        if tok.lower().startswith("bearer "):
            tok = tok[7:].strip()
        if not tok:
            show_snack("Вставь токен", True); return
        show_snack("… Вход")
        _bg_thread(_login_worker, tok)

    auth_view = ft.Column(
        expand=True, horizontal_alignment=ft.CrossAxisAlignment.CENTER,
        alignment=ft.MainAxisAlignment.CENTER, spacing=12,
        controls=[
            ft.Text(APP_NAME, size=22, weight=ft.FontWeight.BOLD),
            ft.Text(f"v{APP_VERSION}", size=11, color=OUTLINE),
            ft.Container(
                width=340, padding=14, border_radius=14, bgcolor=SURF,
                content=ft.Column(spacing=8, controls=[
                    ft.Text("1. Открой school.mos.ru", size=12),
                    ft.FilledButton("🌐 Открыть", on_click=lambda e: launch(MESH_LOGIN_URL)),
                    ft.Text("2. Вставь Auth-Token", size=12),
                    token_field,
                    ft.FilledButton("→ Войти", on_click=do_login),
                ]),
            ),
        ],
    )

    # ===== PIN =====
    pin_field = ft.TextField(label="PIN", password=True, can_reveal_password=True, width=240, dense=True)

    def try_unlock_pin(_=None):
        if app_lock_exists() and not app_lock_check(pin_field.value or ""):
            show_snack("Неверный PIN", True); return
        enter_app()

    pin_view = ft.Column(
        expand=True, horizontal_alignment=ft.CrossAxisAlignment.CENTER,
        alignment=ft.MainAxisAlignment.CENTER, spacing=12,
        controls=[
            ft.Text("🔒 PIN", size=20, weight=ft.FontWeight.BOLD),
            pin_field,
            ft.FilledButton("Войти", on_click=try_unlock_pin),
        ],
    )

    # ===== HEADER =====
    profile_title = ft.Text(APP_NAME, size=14, weight=ft.FontWeight.BOLD)
    profile_sub = ft.Text("", size=10, color=OUTLINE)

    def logout(_=None):
        nonlocal mesh, session
        clear_session()
        session = SessionData()
        state["session"] = session
        if mesh:
            try: mesh.close()
            except Exception: pass
            mesh = None
        notif_hub.stop_polling()
        header.visible = False
        body.content = auth_view
        safe_update()
        show_snack("🚪 Выход")

    def open_settings(_=None):
        body.content = settings_view
        safe_update()

    menu = ft.PopupMenuButton(
        icon=ft.Icons.MORE_VERT,
        items=[
            ft.PopupMenuItem(content=ft.Text("⚙ Настройки"), on_click=open_settings),
            ft.PopupMenuItem(content=ft.Text("🚪 Выйти"), on_click=logout),
        ],
    )

    # ВАЖНО: числовой padding вместо ft.padding.symmetric (fix AttributeError)
    header = ft.Container(
        padding=10,
        bgcolor=SURF,
        content=ft.Row(
            alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
            controls=[
                ft.Column(spacing=0, controls=[profile_title, profile_sub]),
                menu,
            ],
        ),
    )

    # ===== SCHEDULE =====
    day_label = ft.Text("", size=13, weight=ft.FontWeight.W_600)
    lessons_list = ft.Column(scroll=ft.ScrollMode.AUTO, expand=True, spacing=6)

    def shift_day(delta: int):
        state["selected_day"] = state["selected_day"] + timedelta(days=delta)
        render_day()

    def go_today(_=None):
        state["selected_day"] = date.today()
        render_day()

    def render_day():
        d = state["selected_day"]
        day_label.value = d.strftime("%d.%m · %a")
        lessons_list.controls.clear()
        items = state["week"].get(d.isoformat()) or cache_load(f"sched_{d.isoformat()}") or []
        if not items:
            lessons_list.controls.append(ft.Text("— Нет уроков —", color=OUTLINE))
        else:
            for it in items:
                if not isinstance(it, dict):
                    continue
                subj = it.get("subject_name") or it.get("subject") or "?"
                begin = it.get("begin_time") or it.get("start_time") or ""
                end = it.get("end_time") or it.get("end") or ""
                room = it.get("room_number") or it.get("room") or ""
                lessons_list.controls.append(ft.Container(
                    padding=10, border_radius=10, bgcolor=SURF,
                    content=ft.Column(spacing=2, controls=[
                        ft.Text(str(subj), weight=ft.FontWeight.W_600, size=13),
                        ft.Text(f"{begin}–{end}  ·  {room}", size=11, color=OUTLINE),
                    ]),
                ))
        safe_update()

    def _refresh_sched_worker(sid: str, d: date):
        try:
            data = mesh.get_schedule(sid, d)
            state["week"][d.isoformat()] = data
            cache_save(f"sched_{d.isoformat()}", data)
            render_day()
            show_snack("↻ Обновлено")
        except Exception as ex:
            show_snack(f"✗ {ex}", True)
            render_day()

    def refresh_schedule(_=None):
        if not mesh:
            show_snack("Нет сессии", True); return
        sid = state["session"].student_id or state["session"].profile_id
        if not sid:
            show_snack("Нет ID", True); return
        show_snack("… Загрузка")
        _bg_thread(_refresh_sched_worker, sid, state["selected_day"])

    schedule_view = ft.Column(expand=True, spacing=6, controls=[
        ft.Row(spacing=2, controls=[
            ft.IconButton(icon=ft.Icons.CHEVRON_LEFT, tooltip="Назад", on_click=lambda e: shift_day(-1)),
            day_label,
            ft.IconButton(icon=ft.Icons.CHEVRON_RIGHT, tooltip="Вперёд", on_click=lambda e: shift_day(1)),
            ft.IconButton(icon=ft.Icons.TODAY, tooltip="Сегодня", on_click=go_today),
            ft.IconButton(icon=ft.Icons.REFRESH, tooltip="Обновить", on_click=refresh_schedule),
        ]),
        lessons_list,
    ])

    # ===== HOMEWORK =====
    hw_list = ft.Column(scroll=ft.ScrollMode.AUTO, expand=True, spacing=6)

    def _hw_id(it: dict) -> str:
        for k in ("id", "homework_entry_id", "homework_id", "uuid"):
            if it.get(k) is not None:
                return str(it.get(k))
        subj = it.get("subject_name") or it.get("subject") or ""
        desc = it.get("description") or it.get("homework") or it.get("text") or ""
        due = it.get("date") or it.get("due_date") or ""
        return f"{subj}|{due}|{hash(desc)}"

    def _hw_due(it: dict):
        due = it.get("date") or it.get("due_date") or ""
        if not due:
            return None
        try:
            return date.fromisoformat(str(due)[:10])
        except Exception:
            return None

    def _hw_is_current(it: dict) -> bool:
        d = _hw_due(it)
        return d is None or d >= date.today()

    def render_hw():
        hw_list.controls.clear()
        items = state.get("homeworks") or cache_load("homeworks") or []
        flt = state["hw_filter"]
        shown = 0
        for it in items[:200]:
            if not isinstance(it, dict):
                continue
            if flt == "now" and not _hw_is_current(it):
                continue
            if flt == "past" and _hw_is_current(it):
                continue
            shown += 1
            hid = _hw_id(it)
            done = hw_is_done(hid)
            subj = it.get("subject_name") or it.get("subject") or "?"
            desc = it.get("description") or it.get("homework") or it.get("text") or ""
            due = it.get("date") or it.get("due_date") or ""

            def make_toggle(hw_key):
                def _on(e):
                    now = hw_toggle(hw_key)
                    show_snack("✓ Готово" if now else "○ Снято")
                    render_hw()
                return _on

            hw_list.controls.append(ft.Container(
                padding=10, border_radius=10, bgcolor=SURF,
                content=ft.Row(vertical_alignment=ft.CrossAxisAlignment.START, controls=[
                    ft.Checkbox(value=done, on_change=make_toggle(hid)),
                    ft.Column(expand=True, spacing=2, controls=[
                        ft.Text(str(subj), weight=ft.FontWeight.W_600, size=13,
                                color=OUTLINE if done else None),
                        ft.Text(str(desc)[:300], size=11,
                                color=OUTLINE if done else None),
                        ft.Text(f"📅 {due}", size=10, color=OUTLINE) if due else ft.Container(height=0),
                    ]),
                ]),
            ))
        if shown == 0:
            hw_list.controls.append(ft.Text(
                f"— {'Прошлых' if flt == 'past' else 'Актуальных'} нет —", color=OUTLINE))
        safe_update()

    def _refresh_hw_worker(sid: str):
        try:
            data = mesh.get_homeworks(
                sid, date.today() - timedelta(days=30), date.today() + timedelta(days=30))
            state["homeworks"] = data
            cache_save("homeworks", data)
            render_hw()
            show_snack("↻ Обновлено")
        except Exception as ex:
            show_snack(f"✗ {ex}", True)
            render_hw()

    def refresh_hw(_=None):
        if not mesh:
            show_snack("Нет сессии", True); return
        sid = state["session"].student_id or state["session"].profile_id
        if not sid:
            show_snack("Нет ID", True); return
        show_snack("… Загрузка")
        _bg_thread(_refresh_hw_worker, sid)

    def set_hw_filter(f: str):
        state["hw_filter"] = f
        render_hw()

    hw_view = ft.Column(expand=True, spacing=6, controls=[
        ft.Row(alignment=ft.MainAxisAlignment.SPACE_BETWEEN, controls=[
            ft.Row(spacing=2, controls=[
                ft.TextButton("Сейчас", on_click=lambda e: set_hw_filter("now")),
                ft.TextButton("Прошлые", on_click=lambda e: set_hw_filter("past")),
            ]),
            ft.IconButton(icon=ft.Icons.REFRESH, tooltip="Обновить", on_click=refresh_hw),
        ]),
        hw_list,
    ])

    # ===== CDZ =====
    cdz_url = ft.TextField(label="🔗 Ссылка ЦДЗ", expand=True, dense=True)
    cdz_cookie = ft.TextField(label="Cookie (опц.)", multiline=True, min_lines=2, max_lines=3, dense=True)
    cdz_out = ft.Text("", size=11, selectable=True)
    cdz_prompt = ft.TextField(label="Задание", multiline=True, min_lines=3, max_lines=6, dense=True)
    cdz_answer = ft.TextField(label="Ответ", multiline=True, min_lines=3, max_lines=10,
                              read_only=True, dense=True)

    def _cdz_boot_worker(url: str, cookie_raw: str):
        cookies = {}
        if cookie_raw:
            for part in cookie_raw.split(";"):
                if "=" in part:
                    k, v = part.split("=", 1)
                    cookies[k.strip()] = v.strip()
        client = CdzClient(mesh_token=state["session"].auth_token, mesh_cookies=cookies)
        try:
            s = client.bootstrap()
            meta = client.fetch_challenge_meta(url)
            cdz_out.value = f"{'✓' if s.ok else '✗'} {s.message} · {meta.get('kind')}/{meta.get('challenge_id')}"
            show_snack("✓ Готово" if s.ok else s.message, not s.ok)
        except Exception as ex:
            cdz_out.value = str(ex)
            show_snack(f"✗ {ex}", True)
        finally:
            client.close()
        safe_update()

    def cdz_bootstrap(_=None):
        show_snack("… Bootstrap")
        _bg_thread(_cdz_boot_worker, (cdz_url.value or "").strip(), (cdz_cookie.value or "").strip())

    def cdz_open(_=None):
        url = (cdz_url.value or "").strip()
        if url:
            launch(url)
        else:
            show_snack("Вставь ссылку", True)

    def _cdz_ai_worker(text: str):
        try:
            ans = AiClient().complete(text, system_prompt="Дай краткий правильный ответ на русском.")
            cdz_answer.value = ans
            safe_update()
            show_snack("✓ Готово")
        except Exception as ex:
            show_snack(f"✗ {ex}", True)

    def cdz_ask_ai(_=None):
        text = (cdz_prompt.value or "").strip()
        if not text:
            show_snack("Вставь условие", True); return
        show_snack("… Думаю")
        _bg_thread(_cdz_ai_worker, text)

    def cdz_copy(_=None):
        if not cdz_answer.value:
            return
        if copy_text(cdz_answer.value):
            show_snack("✓ Скопировано")
        else:
            show_snack("✗ Не удалось", True)

    cdz_view = ft.Column(expand=True, scroll=ft.ScrollMode.AUTO, spacing=8, controls=[
        cdz_url, cdz_cookie,
        ft.Row(wrap=True, spacing=6, controls=[
            ft.FilledButton("🔑 Bootstrap", on_click=cdz_bootstrap),
            ft.OutlinedButton("↗ Открыть", on_click=cdz_open),
        ]),
        cdz_out,
        ft.Divider(height=8),
        cdz_prompt,
        ft.Row(spacing=6, controls=[
            ft.FilledTonalButton("🤖 ИИ", on_click=cdz_ask_ai),
            ft.TextButton("📋 Копировать", on_click=cdz_copy),
        ]),
        cdz_answer,
    ])

    # ===== GRADES =====
    grades_list = ft.Column(scroll=ft.ScrollMode.AUTO, expand=True, spacing=4)

    def render_grades():
        grades_list.controls.clear()
        items = state.get("marks") or cache_load("marks") or []
        if not items:
            grades_list.controls.append(ft.Text("— Нет оценок —", color=OUTLINE))
        else:
            for it in items[:200]:
                if not isinstance(it, dict):
                    continue
                subj = it.get("subject_name") or it.get("subject") or ""
                val = it.get("value") or it.get("mark") or ""
                dt = it.get("date") or ""
                grades_list.controls.append(ft.Container(
                    padding=8, border_radius=8, bgcolor=SURF,
                    content=ft.Row(alignment=ft.MainAxisAlignment.SPACE_BETWEEN, controls=[
                        ft.Text(str(subj), expand=True, size=12),
                        ft.Text(str(val), weight=ft.FontWeight.BOLD, size=14),
                        ft.Text(str(dt), size=10, color=OUTLINE),
                    ]),
                ))
        safe_update()

    def _refresh_grades_worker(sid: str):
        try:
            data = mesh.get_marks(sid)
            state["marks"] = data
            cache_save("marks", data)
            render_grades()
            show_snack("↻ Обновлено")
        except Exception as ex:
            show_snack(f"✗ {ex}", True)
            render_grades()

    def refresh_grades(_=None):
        if not mesh:
            show_snack("Нет сессии", True); return
        sid = state["session"].student_id or state["session"].profile_id
        if not sid:
            show_snack("Нет ID", True); return
        show_snack("… Загрузка")
        _bg_thread(_refresh_grades_worker, sid)

    grades_view = ft.Column(expand=True, spacing=6, controls=[
        ft.Row(alignment=ft.MainAxisAlignment.SPACE_BETWEEN, controls=[
            ft.Text("⭐ Оценки", size=14, weight=ft.FontWeight.BOLD),
            ft.IconButton(icon=ft.Icons.REFRESH, tooltip="Обновить", on_click=refresh_grades),
        ]),
        grades_list,
    ])

    # ===== ATTENDANCE =====
    attend_list = ft.Column(scroll=ft.ScrollMode.AUTO, expand=True, spacing=4)

    def render_attendance():
        attend_list.controls.clear()
        items = state.get("visits") or cache_load("visits") or []
        if not items:
            attend_list.controls.append(ft.Text("— Нет данных —", color=OUTLINE))
        else:
            for it in items[:60]:
                attend_list.controls.append(ft.Container(
                    padding=8, border_radius=8, bgcolor=SURF,
                    content=ft.Text(str(it)[:200], size=11),
                ))
        safe_update()

    def _refresh_attend_worker():
        try:
            data = mesh.get_visits()
            state["visits"] = data
            cache_save("visits", data)
            render_attendance()
            show_snack("↻ Обновлено")
        except Exception as ex:
            show_snack(f"✗ {ex}", True)
            render_attendance()

    def refresh_attendance(_=None):
        if not mesh:
            show_snack("Нет сессии", True); return
        show_snack("… Загрузка")
        _bg_thread(_refresh_attend_worker)

    attendance_view = ft.Column(expand=True, spacing=6, controls=[
        ft.Row(alignment=ft.MainAxisAlignment.SPACE_BETWEEN, controls=[
            ft.Text("📋 Входы", size=14, weight=ft.FontWeight.BOLD),
            ft.IconButton(icon=ft.Icons.REFRESH, tooltip="Обновить", on_click=refresh_attendance),
        ]),
        attend_list,
    ])

    # ===== SETTINGS =====
    ai_cfg = load_ai_config()
    ai_base = ft.TextField(label="AI Base URL", value=ai_cfg.base_url, dense=True)
    ai_key = ft.TextField(label="API Key", value=ai_cfg.api_key,
                          password=True, can_reveal_password=True, dense=True)
    ai_model = ft.TextField(label="Model", value=ai_cfg.model, dense=True)
    pin_set = ft.TextField(label="PIN (пусто = без)", password=True,
                           can_reveal_password=True, dense=True)

    def save_settings(_=None):
        save_ai_config(AiConfig(
            base_url=ai_base.value or "",
            api_key=ai_key.value or "",
            model=ai_model.value or "",
        ))
        p = (pin_set.value or "").strip()
        if p:
            app_lock_set(p)
        show_snack("✓ Сохранено")

    def clear_pin(_=None):
        app_lock_clear()
        show_snack("✓ PIN сброшен")

    def test_notif(_=None):
        seed_demo_reminders_if_empty()
        if not notif_pref_get().get("asked"):
            notif_hub.request_permission_dialog()
        add_reminder("Mesh Mod", "Тест", _time.time() + 15, "custom")
        show_snack("Тест через 15с")
        notif_hub.poll_once()

    settings_view = ft.Column(expand=True, scroll=ft.ScrollMode.AUTO, spacing=8, controls=[
        ft.Row(alignment=ft.MainAxisAlignment.SPACE_BETWEEN, controls=[
            ft.Text("⚙ Настройки", size=14, weight=ft.FontWeight.BOLD),
            ft.TextButton("← Назад", on_click=lambda e: show_tab(state["tab"])),
        ]),
        ft.FilledTonalButton("🔔 Уведомления", on_click=test_notif),
        ft.Divider(height=8),
        ai_base, ai_key, ai_model,
        ft.Divider(height=8),
        pin_set,
        ft.Row(spacing=6, controls=[
            ft.FilledButton("💾 Сохранить", on_click=save_settings),
            ft.TextButton("Сбросить PIN", on_click=clear_pin),
        ]),
    ])

    # ===== SHELL =====
    body = ft.Container(expand=True, padding=10, content=auth_view)

    def show_tab(idx: int):
        mapping = {
            0: schedule_view, 1: hw_view, 2: cdz_view,
            3: grades_view, 4: attendance_view,
        }
        body.content = mapping.get(idx, schedule_view)
        state["tab"] = idx
        try:
            if page.navigation_bar:
                page.navigation_bar.selected_index = idx
        except Exception:
            pass
        safe_update()

    def on_nav(e):
        show_tab(e.control.selected_index)

    page.navigation_bar = ft.NavigationBar(
        visible=False,
        selected_index=0,
        on_change=on_nav,
        destinations=[
            ft.NavigationBarDestination(icon=ft.Icons.CALENDAR_TODAY_OUTLINED,
                                        selected_icon=ft.Icons.CALENDAR_TODAY, label="Уроки"),
            ft.NavigationBarDestination(icon=ft.Icons.ASSIGNMENT_OUTLINED,
                                        selected_icon=ft.Icons.ASSIGNMENT, label="ДЗ"),
            ft.NavigationBarDestination(icon=ft.Icons.QUIZ_OUTLINED,
                                        selected_icon=ft.Icons.QUIZ, label="ЦДЗ"),
            ft.NavigationBarDestination(icon=ft.Icons.GRADE_OUTLINED,
                                        selected_icon=ft.Icons.GRADE, label="Оценки"),
            ft.NavigationBarDestination(icon=ft.Icons.HOW_TO_REG_OUTLINED,
                                        selected_icon=ft.Icons.HOW_TO_REG, label="Входы"),
        ],
    )

    def enter_app():
        nonlocal mesh
        s: SessionData = state["session"]
        profile_title.value = s.display_name or APP_NAME
        profile_sub.value = " · ".join(x for x in [s.class_name, s.school_name] if x) or f"v{APP_VERSION}"
        if not mesh and s.auth_token:
            mesh = MeshClient(s.auth_token, s.profile_id)
        header.visible = True
        try:
            page.navigation_bar.visible = True
        except Exception:
            pass
        try:
            notif_hub.request_permission_dialog()
            notif_hub.poll_once()
            notif_hub.start_polling(25)
        except Exception:
            pass
        render_day(); render_hw(); render_grades(); render_attendance()
        show_tab(0)

    root = ft.SafeArea(
        content=ft.Column(expand=True, spacing=0, controls=[header, body]),
        expand=True,
    )
    header.visible = False
    page.add(root)

    if app_lock_exists():
        body.content = pin_view
        safe_update()
        return
    if session.is_valid():
        state["session"] = session
        enter_app()
    else:
        body.content = auth_view
        safe_update()
