import datetime
import json
import os
import threading
import flet as ft
import httpx

SUB_MAP = str.maketrans("0123456789", "₀₁₂₃₄₅₆₇₈₉")

def to_sub(val) -> str:
    return str(val).translate(SUB_MAP)

class GeminiDirectClient:
    def __init__(self, api_key: str, proxy_url: str = ""):
        self.api_key = api_key.strip()
        self.proxy_url = proxy_url.strip()

    def ask(self, prompt: str, cancel_event: threading.Event | None = None) -> str:
        models = ["gemini-2.5-flash", "gemini-2.0-flash"]
        headers = {
            "Content-Type": "application/json",
            "x-goog-api-key": self.api_key,
        }
        payload = {
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {"temperature": 0.2},
        }
        proxy_arg = self.proxy_url if self.proxy_url else None
        last_err = "Неизвестная ошибка"

        with httpx.Client(proxy=proxy_arg, timeout=25.0, follow_redirects=True) as http:
            for model in models:
                url = f"https://googleapis.com{model}:generateContent"
                for attempt in range(2):
                    if cancel_event and cancel_event.is_set():
                        return "⏹ Запрос отменён."
                    try:
                        r = http.post(url, headers=headers, json=payload)
                        if r.status_code == 200:
                            data = r.json()
                            candidates = data.get("candidates", [])
                            if candidates:
                                parts = candidates[0].get("content", {}).get("parts", [])
                                if parts:
                                    return parts[0].get("text", "Пустой ответ от ИИ.")
                            return "Ответ не получен."
                        elif r.status_code in (429, 503):
                            last_err = f"Сервер {model} перегружен ({r.status_code})."
                            if cancel_event and cancel_event.wait(1.5):
                                return "⏹ Запрос отменён."
                            continue
                        else:
                            last_err = f"Код {r.status_code}: {r.text[:250]}"
                            break
                    except Exception as ex:
                        last_err = str(ex)
                        if cancel_event and cancel_event.wait(1.0):
                            return "⏹ Запрос отменён."
        raise ValueError(last_err)


class MeshClient:
    def __init__(self, token: str):
        self.token = token.strip().replace("Bearer ", "")
        self.headers = {
            "Authorization": f"Bearer {self.token}",
            "Auth-Token": self.token,
            "X-Mes-Subsystem": "familyweb",
            "Accept": "application/json",
        }
        self.student_id = None
        self.profile_id = None
        self.class_unit_id = None
        self.student_name = "Ученик"
        self.class_name = ""

    def _safe_json(self, resp: httpx.Response):
        try:
            return resp.json()
        except Exception:
            return {}

    def login_and_load_profile(self):
        with httpx.Client(headers=self.headers, follow_redirects=True, timeout=15.0) as http:
            r = http.get("https://mos.ru")
            if r.status_code != 200:
                raise ValueError(f"Ошибка входа в МЭШ (код {r.status_code}). Обновите токен.")
            data = self._safe_json(r)
            profile = data.get("profile") or {}
            self.profile_id = profile.get("id")
            children = data.get("children") or []
            if children and isinstance(children[0], dict):
                child = children[0]
                self.student_id = child.get("id")
                self.class_unit_id = child.get("class_unit_id")
                self.class_name = child.get("class_name", "")
                self.student_name = f"{child.get('first_name', '')} {child.get('last_name', '')}".strip()
            else:
                self.student_id = self.profile_id
                self.class_unit_id = profile.get("class_unit_id")
                self.student_name = f"{profile.get('first_name', '')} {profile.get('last_name', '')}".strip()

    def get_schedule_for_date(self, target_date: datetime.date):
        date_str = target_date.isoformat()
        url = f"https://mos.ru{self.student_id}&date={date_str}"
        with httpx.Client(headers=self.headers, follow_redirects=True, timeout=15.0) as http:
            r = http.get(url)
            if r.status_code != 200:
                return []
            data = self._safe_json(r)
            activities = data.get("activities") or []
            lessons = []
            for act in activities:
                if not isinstance(act, dict):
                    continue
                if act.get("type") == "LESSON" or "lesson" in act:
                    lesson_info = act.get("lesson") if isinstance(act.get("lesson"), dict) else act
                    if not self.class_unit_id and isinstance(lesson_info, dict):
                        self.class_unit_id = lesson_info.get("class_unit_id")
                    lessons.append({
                        "begin_time": act.get("begin_time", ""),
                        "end_time": act.get("end_time", ""),
                        "subject_name": lesson_info.get("subject_name") or act.get("title") or "Урок",
                        "room_number": lesson_info.get("room_number") or act.get("room_number") or "",
                        "marks": lesson_info.get("marks") or [],
                        "homework": lesson_info.get("homework") or "",
                        "topic": lesson_info.get("topic") or "",
                        "control_forms": lesson_info.get("control_forms") or [],
                        "replaced": bool(lesson_info.get("replaced") or act.get("replaced")),
                        "cancelled": bool(
                            lesson_info.get("cancelled")
                            or act.get("cancelled")
                            or "отмен" in str(lesson_info.get("subject_name", "")).lower()
                        ),
                    })
            return lessons

    def get_homeworks(self):
        today = datetime.date.today()
        from_date = (today - datetime.timedelta(days=21)).isoformat()
        to_date = (today + datetime.timedelta(days=14)).isoformat()
        url = f"https://mos.ru{self.student_id}&from={from_date}&to={to_date}"
        with httpx.Client(headers=self.headers, follow_redirects=True, timeout=15.0) as http:
            r = http.get(url)
            if r.status_code != 200:
                return []
            data = self._safe_json(r)
            payload = data.get("payload")
            return [item for item in payload if isinstance(item, dict)] if isinstance(payload, list) else []

    def get_subject_marks(self):
        url = f"https://mos.ru{self.student_id}"
        with httpx.Client(headers=self.headers, follow_redirects=True, timeout=15.0) as http:
            r = http.get(url)
            if r.status_code != 200:
                return []
            data = self._safe_json(r)
            payload = data.get("payload")
            return [item for item in payload if isinstance(item, dict)] if isinstance(payload, list) else []


def is_control_work(lesson: dict) -> bool:
    if lesson.get("control_forms"):
        return True
    text = f"{lesson.get('subject_name', '')} {lesson.get('topic', '')} {lesson.get('homework', '')}".lower()
    keywords = ["контрольн", "проверочн", "самостоятельн", "диктант", "зачёт", "зачет", "тестирован", "впр", "мцко"]
    return any(kw in text for kw in keywords)


def format_trend_ru(trend_raw: str) -> str:
    t = str(trend_raw or "").upper()
    if t == "UP":
        return "↑ растёт"
    if t == "DOWN":
        return "↓ снижается"
    return "• стабильно"


def build_grade_chip(val, weight=1) -> ft.Container:
    try:
        num = int(val)
    except Exception:
        num = 0

    if num == 2:
        bg, border_col, txt_col = ft.Colors.RED_900, ft.Colors.RED_400, ft.Colors.RED_100
    elif num == 3:
        bg, border_col, txt_col = ft.Colors.AMBER_900, ft.Colors.AMBER_400, ft.Colors.AMBER_100
    elif num in (4, 5):
        bg, border_col, txt_col = ft.Colors.GREEN_900, ft.Colors.GREEN_400, ft.Colors.GREEN_100
    else:
        bg, border_col, txt_col = ft.Colors.SURFACE_CONTAINER_HIGHEST, ft.Colors.OUTLINE, ft.Colors.ON_SURFACE

    w_int = int(weight) if str(weight).isdigit() else 1
    label_text = f"{val}{to_sub(w_int)}" if w_int > 1 else f"{val}"

    return ft.Container(
        padding=ft.Padding.symmetric(horizontal=8, vertical=3),
        border_radius=8,
        bgcolor=bg,
        border=ft.Border.all(1, border_col),
        content=ft.Text(label_text, size=13, weight=ft.FontWeight.BOLD, color=txt_col),
    )


def main(page: ft.Page):
    page.title = "МЭШ Expressive"
    page.theme_mode = ft.ThemeMode.DARK
    page.theme = ft.Theme(color_scheme_seed=ft.Colors.INDIGO, use_material3=True)
    page.padding = 0

    # Загружаем сохранённые в браузере телефона ключи
    saved_token = page.client_storage.get("mesh_token") or ""
    saved_gemini = page.client_storage.get("gemini_key") or ""
    saved_proxy = page.client_storage.get("proxy_url") or ""

    today = datetime.date.today()
    monday = today - datetime.timedelta(days=today.weekday())

    state = {
        "mesh": None,
        "gemini": None,
        "selected_date": today,
        "week_start": monday,
        "week_schedule": {},
        "control_dates": set(),
        "homeworks": [],
        "hw_filter": "active",
        "subject_marks": [],
        "ai_cancel_event": None,
    }

    def show_snack(text: str, is_error: bool = False):
        page.snack_bar = ft.SnackBar(
            content=ft.Text(text),
            bgcolor=ft.Colors.ERROR_CONTAINER if is_error else ft.Colors.PRIMARY_CONTAINER,
            duration=2500,
        )
        page.snack_bar.open = True
        page.update()

    def do_copy(text: str, msg: str = "Скопировано!"):
        page.set_clipboard(text)
        show_snack(msg)

    ai_status_label = ft.Text("ИИ готов к работе", size=12, color=ft.Colors.OUTLINE)
    ai_output_md = ft.Markdown(value="", selectable=True)
    ai_cancel_btn = ft.OutlinedButton(content=ft.Text("Сбросить", size=12), visible=False)
    ai_card = ft.Container(
        visible=False,
        padding=12,
        border_radius=14,
        bgcolor=ft.Colors.SURFACE_CONTAINER_HIGH,
        content=ft.Column(
            spacing=6,
            controls=[
                ft.Row(
                    alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                    controls=[ai_status_label, ai_cancel_btn],
                ),
                ai_output_md,
            ],
        ),
    )

    def cancel_ai_request(e=None):
        if state["ai_cancel_event"]:
            state["ai_cancel_event"].set()
        ai_cancel_btn.visible = False
        ai_status_label.value = "⏹ Запрос сброшен"
        page.update()

    ai_cancel_btn.on_click = cancel_ai_request

    def ask_ai_async(prompt: str, title: str):
        if not state["gemini"]:
            show_snack("Вставьте ключ Gemini во вкладке «Вход»!", is_error=True)
            return
        if state["ai_cancel_event"]:
            state["ai_cancel_event"].set()
        cancel_ev = threading.Event()
        state["ai_cancel_event"] = cancel_ev
        ai_card.visible = True
        ai_cancel_btn.visible = True
        ai_status_label.value = f"⏳ {title}..."
        ai_output_md.value = ""
        page.update()

        def worker():
            try:
                res = state["gemini"].ask(prompt, cancel_event=cancel_ev)
                if not cancel_ev.is_set():
                    ai_status_label.value = f"✅ {title}"
                    ai_output_md.value = res
            except Exception as ex:
                if not cancel_ev.is_set():
                    ai_status_label.value = "❌ Ошибка ИИ"
                    ai_output_md.value = f"`{ex}`"
            finally:
                if not cancel_ev.is_set():
                    ai_cancel_btn.visible = False
                    page.update()

        threading.Thread(target=worker, daemon=True).start()

    student_name_txt = ft.Text("Гость", size=14, weight=ft.FontWeight.BOLD)
    student_sub_txt = ft.Text("МЭШ Дневник", size=11, color=ft.Colors.OUTLINE)

    header_bar = ft.Container(
        padding=ft.Padding.symmetric(horizontal=16, vertical=10),
        bgcolor=ft.Colors.SURFACE_CONTAINER,
        content=ft.Row(
            alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
            controls=[
                ft.Column(spacing=1, controls=[student_name_txt, student_sub_txt]),
                ft.IconButton(icon=ft.Icons.REFRESH, on_click=lambda e: on_login_click(None)),
            ],
        ),
    )

    week_strip_row = ft.Row(alignment=ft.MainAxisAlignment.SPACE_BETWEEN, spacing=4)
    month_label = ft.Text("", size=14, weight=ft.FontWeight.BOLD)
    lessons_col = ft.Column(spacing=8)
    MONTHS_RU = ["", "Январь", "Февраль", "Март", "Апрель", "Май", "Июнь", "Июль", "Август", "Сентябрь", "Октябрь", "Ноябрь", "Декабрь"]
    DAYS_SHORT = ["Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс"]

    def load_week_data():
        if not state["mesh"]:
            return
        ws = state["week_start"]
        state["week_schedule"].clear()
        state["control_dates"].clear()
        for i in range(7):
            d = ws + datetime.timedelta(days=i)
            d_iso = d.isoformat()
            lessons = state["mesh"].get_schedule_for_date(d)
            state["week_schedule"][d_iso] = lessons
            for les in lessons:
                if is_control_work(les):
                    state["control_dates"].add(d_iso)

    def render_week_strip():
        ws = state["week_start"]
        sel = state["selected_date"]
        month_label.value = f"{MONTHS_RU[sel.month]} {sel.year}"
        week_strip_row.controls.clear()
        for i in range(7):
            d = ws + datetime.timedelta(days=i)
            is_sel = d == sel
            has_ctrl = d.isoformat() in state["control_dates"]
            bg = ft.Colors.RED_800 if (has_ctrl and is_sel) else (ft.Colors.PRIMARY if is_sel else ft.Colors.SURFACE_CONTAINER)
            week_strip_row.controls.append(
                ft.Container(
                    expand=True,
                    padding=ft.Padding.symmetric(vertical=8),
                    border_radius=12,
                    bgcolor=bg,
                    ink=True,
                    on_click=lambda e, target=d: select_day(target),
                    content=ft.Column(
                        horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                        spacing=2,
                        controls=[
                            ft.Text(DAYS_SHORT[i], size=11),
                            ft.Text(str(d.day), size=14, weight=ft.FontWeight.BOLD),
                        ],
                    ),
                )
            )

    def render_day_lessons():
        lessons_col.controls.clear()
        if not state["mesh"]:
            lessons_col.controls.append(ft.Text("Войдите во вкладке «Вход» внизу.", color=ft.Colors.OUTLINE))
            return
        lessons = state["week_schedule"].get(state["selected_date"].isoformat(), [])
        if not lessons:
            lessons_col.controls.append(ft.Text("Уроков нет.", color=ft.Colors.OUTLINE))
            return
        for idx, les in enumerate(lessons, start=1):
            subj = les["subject_name"]
            hw = les["homework"]
            marks_chips = [build_grade_chip(m.get("value", ""), m.get("weight", 1)) if isinstance(m, dict) else build_grade_chip(m, 1) for m in les["marks"]]
            card_controls = [
                ft.Row(
                    alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                    controls=[
                        ft.Text(f"{idx}. {subj}", size=14, weight=ft.FontWeight.BOLD, expand=True),
                        ft.Row(spacing=4, controls=marks_chips),
                    ],
                ),
                ft.Text(f"{les['begin_time']}–{les['end_time']}  каб. {les['room_number']}", size=11, color=ft.Colors.OUTLINE),
            ]
            if hw:
                prompt_text = f"Предмет: {subj}\nЗадание: {hw}\nДай чёткий ответ и краткое пояснение."
                card_controls.append(
                    ft.Column(
                        spacing=4,
                        controls=[
                            ft.Text(f"ДЗ: {hw}", size=12),
                            ft.Row(
                                spacing=6,
                                controls=[
                                    ft.FilledTonalButton(content=ft.Text("Решить с ИИ", size=11), on_click=lambda e, p=prompt_text, s=subj: ask_ai_async(p, s)),
                                    ft.OutlinedButton(content=ft.Text("Копировать", size=11), on_click=lambda e, p=prompt_text: do_copy(p)),
                                ],
                            ),
                        ],
                    )
                )
            lessons_col.controls.append(ft.Container(padding=12, border_radius=14, bgcolor=ft.Colors.SURFACE_CONTAINER, content=ft.Column(spacing=6, controls=card_controls)))

    def select_day(target_date: datetime.date):
        state["selected_date"] = target_date
        render_week_strip()
        render_day_lessons()
        page.update()

    def shift_week(delta_days: int):
        state["week_start"] += datetime.timedelta(days=delta_days)
        state["selected_date"] += datetime.timedelta(days=delta_days)
        load_week_data()
        render_week_strip()
        render_day_lessons()
        page.update()

    lessons_view = ft.Column(
        scroll=ft.ScrollMode.AUTO,
        expand=True,
        spacing=10,
        controls=[
            ft.Row(
                alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                controls=[
                    ft.Row(controls=[ft.IconButton(icon=ft.Icons.CHEVRON_LEFT, on_click=lambda e: shift_week(-7)), month_label, ft.IconButton(icon=ft.Icons.CHEVRON_RIGHT, on_click=lambda e: shift_week(7))]),
                ],
            ),
            week_strip_row,
            lessons_col,
        ],
    )

    # Вкладка ДЗ
    hw_cards_col = ft.Column(spacing=8)
    def render_homeworks():
        hw_cards_col.controls.clear()
        for hw in state["homeworks"]:
            subj = hw.get("subject_name", "Предмет")
            desc = hw.get("description", "")
            prompt_text = f"Предмет: {subj}\nЗадание: {desc}\nДай ответ и пояснение."
            hw_cards_col.controls.append(
                ft.Container(
                    padding=12,
                    border_radius=14,
                    bgcolor=ft.Colors.SURFACE_CONTAINER,
                    content=ft.Column(
                        spacing=6,
                        controls=[
                            ft.Text(f"{subj} ({str(hw.get('date', ''))[:10]})", weight=ft.FontWeight.BOLD),
                            ft.Text(desc, size=12),
                            ft.FilledTonalButton(content=ft.Text("Решить с ИИ", size=11), on_click=lambda e, p=prompt_text, s=subj: ask_ai_async(p, s)),
                        ],
                    ),
                )
            )

    hw_view = ft.Column(scroll=ft.ScrollMode.AUTO, expand=True, spacing=10, controls=[hw_cards_col])

    # Вкладка Оценки
    grades_col = ft.Column(spacing=8)
    def render_grades():
        grades_col.controls.clear()
        for item in state["subject_marks"]:
            subj = item.get("subject_name", "Предмет")
            periods = item.get("periods") or []
            p_blocks = []
            for p in periods:
                if not isinstance(p, dict):
                    continue
                marks = p.get("marks") or []
                chips = [build_grade_chip(m.get("value", ""), m.get("weight", 1)) for m in marks if isinstance(m, dict)]
                p_blocks.append(ft.Column(spacing=4, controls=[ft.Text(f"{p.get('title', '')}: {p.get('avg_five') or p.get('value', '')}", size=12), ft.Row(wrap=True, spacing=4, controls=chips)]))
            if p_blocks:
                grades_col.controls.append(ft.Container(padding=12, border_radius=14, bgcolor=ft.Colors.SURFACE_CONTAINER, content=ft.Column(spacing=6, controls=[ft.Text(subj, weight=ft.FontWeight.BOLD), *p_blocks])))

    grades_view = ft.Column(scroll=ft.ScrollMode.AUTO, expand=True, spacing=10, controls=[grades_col])

    # Вкладка Вход
    token_field = ft.TextField(label="Токен МЭШ (aupd_token)", value=saved_token, password=True, can_reveal_password=True)
    gemini_field = ft.TextField(label="API-ключ Gemini", value=saved_gemini, password=True, can_reveal_password=True)
    proxy_field = ft.TextField(label="Прокси (опционально)", value=saved_proxy)
    auth_status = ft.Text("Статус: не авторизован", size=12)

    def on_login_click(e=None):
        tok = token_field.value.strip()
        gem = gemini_field.value.strip()
        prx = proxy_field.value.strip()
        if not tok:
            show_snack("Вставьте токен МЭШ!", is_error=True)
            return

        # Сохраняем в браузере телефона
        page.client_storage.set("mesh_token", tok)
        page.client_storage.set("gemini_key", gem)
        page.client_storage.set("proxy_url", prx)

        if gem:
            state["gemini"] = GeminiDirectClient(gem, prx)

        auth_status.value = "⏳ Загружаем..."
        page.update()
        try:
            mesh = MeshClient(tok)
            mesh.login_and_load_profile()
            state["mesh"] = mesh
            student_name_txt.value = mesh.student_name
            student_sub_txt.value = f"МЭШ {mesh.class_name}".strip()
            load_week_data()
            state["homeworks"] = mesh.get_homeworks()
            state["subject_marks"] = mesh.get_subject_marks()
            render_week_strip()
            render_day_lessons()
            render_homeworks()
            render_grades()
            auth_status.value = f"✅ Вход выполнен: {mesh.student_name}"
        except Exception as ex:
            auth_status.value = f"❌ Ошибка: {ex}"
        page.update()

    auth_view = ft.Column(
        scroll=ft.ScrollMode.AUTO,
        expand=True,
        spacing=10,
        controls=[
            auth_status,
            token_field,
            gemini_field,
            proxy_field,
            ft.FilledButton(content=ft.Text("Сохранить и войти"), on_click=on_login_click),
        ],
    )

    tab_container = ft.Container(content=lessons_view, expand=True)

    def on_nav(e):
        idx = e.control.selected_index
        tab_container.content = [lessons_view, hw_view, grades_view, auth_view][idx]
        page.update()

    page.navigation_bar = ft.NavigationBar(
        selected_index=0,
        on_change=on_nav,
        destinations=[
            ft.NavigationBarDestination(icon=ft.Icons.CALENDAR_TODAY, label="Уроки"),
            ft.NavigationBarDestination(icon=ft.Icons.ASSIGNMENT, label="ДЗ"),
            ft.NavigationBarDestination(icon=ft.Icons.GRADE, label="Оценки"),
            ft.NavigationBarDestination(icon=ft.Icons.PERSON, label="Вход"),
        ],
    )

    render_week_strip()
    render_day_lessons()

    page.add(
        ft.Column(
            expand=True,
            controls=[
                header_bar,
                ft.Container(expand=True, padding=12, content=ft.Column(expand=True, controls=[ai_card, tab_container])),
            ],
        )
    )

    if token_field.value:
        on_login_click(None)


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 8080))
    ft.app(target=main, view=ft.AppView.WEB_BROWSER, host="0.0.0.0", port=port)
