import datetime
import json
import os
import re
import subprocess
import threading
import webbrowser
import flet as ft
import httpx

APP_VERSION = "1.3.0"
# Экстренные объявления (как в TT-модах). Правь update.json в GitHub — всплывёт у всех.
UPDATE_JSON_URL = "https://raw.githubusercontent.com/1111111111ashssgdx-eng/mesh-mod/main/update.json"
TOKEN_FILE = "mesh_token.txt"
GEMINI_KEY_FILE = "gemini_key.txt"
PROXY_FILE = "proxy.txt"
AVATAR_FILE = "avatar_path.txt"
APP_LOCK_FILE = "app_lock.hash"
SEEN_ANNOUNCE_FILE = "seen_announce.txt"
TEST_COOKIE_FILE = "test_cookies.txt"
TEST_NOTES_FILE = "test_notes.txt"
HW_DONE_FILE = os.path.join("mesh_cache", "hw_done.json")


def parse_hhmm(s: str) -> int | None:
  """'08:30' или '8:30' → минуты от полуночи."""
  if not s:
    return None
  m = re.search(r"(\d{1,2}):(\d{2})", str(s))
  if not m:
    return None
  return int(m.group(1)) * 60 + int(m.group(2))


def load_hw_done() -> set:
  data, _ = cache_load(HW_DONE_FILE) if "cache_load" in dir() else (None, None)
  try:
    if isinstance(data, list):
      return set(str(x) for x in data)
  except Exception:
    pass
  # fallback direct
  try:
    if os.path.exists(HW_DONE_FILE):
      with open(HW_DONE_FILE, "r", encoding="utf-8") as f:
        obj = json.load(f)
      raw = obj.get("data", obj) if isinstance(obj, dict) else obj
      if isinstance(raw, list):
        return set(str(x) for x in raw)
  except Exception:
    pass
  return set()


def save_hw_done(done: set):
  ensure_cache_dir()
  cache_save(HW_DONE_FILE, sorted(done))


def hw_key(date_iso: str, subject: str, text: str) -> str:
  return f"{date_iso}|{subject}|{(text or '')[:80]}"
MESH_HOMEWORKS_URL = "https://school.mos.ru/diary/homeworks"
MESH_LOGIN_URL = "https://school.mos.ru/"
MESH_AUTH_CALLBACK = "https://school.mos.ru/auth/callback"
CACHE_DIR = "mesh_cache"
CACHE_SCHEDULE = os.path.join(CACHE_DIR, "schedule.json")
CACHE_HOMEWORKS = os.path.join(CACHE_DIR, "homeworks.json")
CACHE_MARKS = os.path.join(CACHE_DIR, "marks.json")
CACHE_PROFILE = os.path.join(CACHE_DIR, "profile.json")
CACHE_CONTROLS = os.path.join(CACHE_DIR, "controls.json")
CACHE_VISITS = os.path.join(CACHE_DIR, "visits.json")

SUB_MAP = str.maketrans("0123456789", "₀₁₂₃₄₅₆₇₈₉")


def to_sub(val) -> str:
  return str(val).translate(SUB_MAP)


def ensure_cache_dir():
  try:
    os.makedirs(CACHE_DIR, exist_ok=True)
  except Exception:
    pass


def load_saved(filename: str) -> str:
  if os.path.exists(filename):
    try:
      with open(filename, "r", encoding="utf-8") as f:
        return f.read().strip()
    except Exception:
      return ""
  return ""


def save_to_file(filename: str, value: str):
  try:
    with open(filename, "w", encoding="utf-8") as f:
      f.write(value.strip())
  except Exception:
    pass


def cache_save(path: str, data) -> None:
  ensure_cache_dir()
  try:
    with open(path, "w", encoding="utf-8") as f:
      json.dump({"saved_at": datetime.datetime.now().isoformat(timespec="seconds"), "data": data}, f, ensure_ascii=False, indent=0)
  except Exception:
    pass


def cache_load(path: str):
  if not os.path.exists(path):
    return None, None
  try:
    with open(path, "r", encoding="utf-8") as f:
      obj = json.load(f)
    if isinstance(obj, dict) and "data" in obj:
      return obj.get("data"), obj.get("saved_at")
    return obj, None
  except Exception:
    return None, None


def notify_windows(title: str, message: str) -> bool:
  """Локальное уведомление Windows (если доступно)."""
  try:
    ps = (
        "[Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime] > $null; "
        "$template = [Windows.UI.Notifications.ToastNotificationManager]::GetTemplateContent("
        "[Windows.UI.Notifications.ToastTemplateType]::ToastText02); "
        "$text = $template.GetElementsByTagName('text'); "
        f"$text.Item(0).AppendChild($template.CreateTextNode('{title.replace(chr(39), '')}')) | Out-Null; "
        f"$text.Item(1).AppendChild($template.CreateTextNode('{message.replace(chr(39), '')[:180]}')) | Out-Null; "
        "$toast = [Windows.UI.Notifications.ToastNotification]::new($template); "
        "[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier('МЭШ Expressive').Show($toast)"
    )
    subprocess.run(["powershell", "-NoProfile", "-Command", ps], check=False, capture_output=True, timeout=8)
    return True
  except Exception:
    return False


def google_search_url(query: str) -> str:
  from urllib.parse import quote
  return f"https://www.google.com/search?q={quote(query[:200])}"


def _hash_password(password: str) -> str:
  import hashlib
  return hashlib.sha256(("mesh_expressive|" + password).encode("utf-8")).hexdigest()


def app_lock_is_set() -> bool:
  return bool(load_saved(APP_LOCK_FILE))


def app_lock_check(password: str) -> bool:
  saved = load_saved(APP_LOCK_FILE)
  if not saved:
    return True
  return _hash_password(password) == saved


def app_lock_set(password: str) -> None:
  save_to_file(APP_LOCK_FILE, _hash_password(password))


def app_lock_clear() -> None:
  try:
    if os.path.exists(APP_LOCK_FILE):
      os.remove(APP_LOCK_FILE)
  except Exception:
    pass


def fetch_update_announcement(timeout: float = 6.0):
  """Тянет update.json с GitHub. None если сети нет / файл пуст."""
  try:
    r = httpx.get(UPDATE_JSON_URL, timeout=timeout, follow_redirects=True)
    if r.status_code != 200:
      return None
    data = r.json()
    if not isinstance(data, dict):
      return None
    return data
  except Exception:
    return None


def version_tuple(v: str):
  parts = []
  for p in re.findall(r"\d+", str(v) or "0"):
    parts.append(int(p))
  while len(parts) < 3:
    parts.append(0)
  return tuple(parts[:3])


def copy_to_windows_clipboard(text: str) -> bool:
  try:
    subprocess.run(["clip"], input=text.encode("utf-16le"), check=True)
    return True
  except Exception:
    return False


def open_in_browser(url: str) -> bool:
  try:
    webbrowser.open(url)
    return True
  except Exception:
    return False


def extract_urls(text: str) -> list:
  if not text:
    return []
  return re.findall(r"https?://[^\s<>\"']+", str(text))


def collect_hw_links(hw: dict) -> list:
  """Достаём все возможные ссылки из карточки ДЗ."""
  links = []
  seen = set()

  def add(u):
    u = (u or "").strip()
    if u and u not in seen and u.startswith("http"):
      seen.add(u)
      links.append(u)

  for key in ("url", "link", "material_url", "test_url", "action_url", "href"):
    add(hw.get(key))

  for key in ("materials", "attachments", "attached_tests", "attached_files", "files", "tests"):
    items = hw.get(key) or []
    if isinstance(items, dict):
      items = [items]
    if not isinstance(items, list):
      continue
    for it in items:
      if isinstance(it, str):
        add(it)
      elif isinstance(it, dict):
        for k in ("url", "link", "href", "path", "file_url", "material_url"):
          add(it.get(k))
        add(it.get("name") if str(it.get("name", "")).startswith("http") else "")

  for u in extract_urls(hw.get("description", "")):
    add(u)

  return links


def build_cdz_prompt(subj: str, desc: str, extra: str = "") -> str:
  return (
      f"Ты помощник по школьным заданиям МЭШ (Москва).\n"
      f"Предмет: {subj}\n"
      f"Задание:\n{desc}\n"
      f"{extra}\n\n"
      f"Сделай так:\n"
      f"1) Если это тест/ЦДЗ — дай ответы в формате:\n"
      f"   1) a\n   2) c\n   3) b\n"
      f"   (только буквы/короткие ответы, без воды).\n"
      f"2) Если обычное ДЗ — дай готовый ответ, который можно сдать.\n"
      f"3) В конце кратко (1–2 предложения) поясни почему так.\n"
      f"Не пиши лишнего вступления."
  )


def pick_image_file() -> str:
  """Выбор аватарки. tkinter недоступен на Android — там путь вводят вручную / FilePicker."""
  try:
    import tkinter as tk
    from tkinter import filedialog
    root = tk.Tk()
    root.withdraw()
    try:
      root.attributes("-topmost", True)
    except Exception:
      pass
    path = filedialog.askopenfilename(
        title="Выберите аватарку",
        filetypes=[("Изображения", "*.png;*.jpg;*.jpeg;*.webp;*.bmp")],
    )
    root.destroy()
    return path or ""
  except Exception:
    return ""


class GeminiDirectClient:
  def __init__(self, api_key: str, proxy_url: str = ""):
    self.api_key = api_key.strip()
    self.proxy_url = proxy_url.strip()

  def ask(self, prompt: str, cancel_event: threading.Event | None = None) -> str:
    models = ["gemini-2.0-flash", "gemini-2.0-flash-lite", "gemini-1.5-flash", "gemini-1.5-pro"]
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
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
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


def find_working_proxy() -> str:
  sources = [
      "https://raw.githubusercontent.com/proxifly/free-proxy-list/main/proxies/protocols/http/data.txt",
      "https://api.proxyscrape.com/v2/?request=displayproxies&protocol=http&timeout=3000&country=US,DE,NL,GB&ssl=all&anonymity=all",
  ]
  candidates = []
  with httpx.Client(timeout=8.0, follow_redirects=True) as http:
    for src in sources:
      try:
        r = http.get(src)
        if r.status_code == 200:
          for line in r.text.splitlines():
            line = line.strip()
            if line and ":" in line:
              if not line.startswith("http"):
                line = f"http://{line}"
              if line not in candidates:
                candidates.append(line)
      except Exception:
        pass

  for proxy in candidates[:25]:
    try:
      with httpx.Client(proxy=proxy, timeout=3.5) as test_http:
        resp = test_http.get("https://generativelanguage.googleapis.com")
        if resp.status_code in (200, 404, 400, 403):
          return proxy
    except Exception:
      continue
  return ""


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
    self.contract_id = None
    self.student_name = "Ученик"
    self.class_name = ""

  def _safe_json(self, resp: httpx.Response):
    try:
      return resp.json()
    except Exception:
      return {}

  def login_and_load_profile(self):
    with httpx.Client(headers=self.headers, follow_redirects=True, timeout=15.0) as http:
      r = http.get("https://school.mos.ru/api/family/web/v1/profile")
      if r.status_code != 200:
        raise ValueError(f"Ошибка входа в МЭШ (код {r.status_code}). Обновите токен.")
      data = self._safe_json(r)
      if not isinstance(data, dict):
        raise ValueError("Некорректный ответ профиля МЭШ.")

      profile = data.get("profile") or {}
      self.profile_id = profile.get("id")
      children = data.get("children") or []
      if children and isinstance(children[0], dict):
        child = children[0]
        self.student_id = child.get("id")
        self.class_unit_id = child.get("class_unit_id")
        self.class_name = child.get("class_name", "")
        self.student_name = f"{child.get('first_name', '')} {child.get('last_name', '')}".strip()
        self.contract_id = (
            child.get("contract_id")
            or child.get("ispp_account")
            or child.get("contingent_id")
            or profile.get("contract_id")
            or profile.get("ispp_account")
        )
      else:
        self.student_id = self.profile_id
        self.class_unit_id = profile.get("class_unit_id")
        self.student_name = f"{profile.get('first_name', '')} {profile.get('last_name', '')}".strip()
        self.contract_id = profile.get("contract_id") or profile.get("ispp_account")

  def get_schedule_for_date(self, target_date: datetime.date):
    date_str = target_date.isoformat()
    url = f"https://school.mos.ru/api/family/web/v1/schedule?student_id={self.student_id}&date={date_str}"
    with httpx.Client(headers=self.headers, follow_redirects=True, timeout=15.0) as http:
      r = http.get(url)
      if r.status_code != 200:
        return []
      data = self._safe_json(r)
      if not isinstance(data, dict):
        return []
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
              "teacher": lesson_info.get("teacher_name", ""),
              "marks": lesson_info.get("marks") or [],
              "homework": lesson_info.get("homework") or "",
              "topic": lesson_info.get("topic") or "",
              "control_forms": lesson_info.get("control_forms") or [],
              "replaced": bool(lesson_info.get("replaced") or act.get("replaced")),
              "cancelled": bool(
                  lesson_info.get("cancelled")
                  or act.get("cancelled")
                  or "отмен" in str(lesson_info.get("subject_name", "")).lower()
                  or "нет урока" in str(lesson_info.get("subject_name", "")).lower()
              ),
          })
      return lessons

  def get_homeworks(self):
    today = datetime.date.today()
    from_date = (today - datetime.timedelta(days=21)).isoformat()
    to_date = (today + datetime.timedelta(days=14)).isoformat()
    endpoints = [
        (
            f"https://school.mos.ru/api/family/web/v1/homeworks?student_id={self.student_id}&from={from_date}&to={to_date}",
            self.headers,
        ),
        (
            f"https://school.mos.ru/api/family/mobile/v1/homeworks?student_id={self.student_id}&from={from_date}&to={to_date}",
            {
                **self.headers,
                "X-Mes-Subsystem": "familymp",
                "client-type": "diary-mobile",
            },
        ),
    ]
    for url, hdrs in endpoints:
      try:
        with httpx.Client(headers=hdrs, follow_redirects=True, timeout=15.0) as http:
          r = http.get(url)
          if r.status_code != 200:
            continue
          data = self._safe_json(r)
          payload = []
          if isinstance(data, dict):
            payload = data.get("payload") or data.get("homeworks") or []
          elif isinstance(data, list):
            payload = data
          if isinstance(payload, list) and payload:
            return [item for item in payload if isinstance(item, dict)]
      except Exception:
        continue
    return []

  def get_subject_marks(self):
    url = f"https://school.mos.ru/api/family/web/v1/subject_marks?student_id={self.student_id}"
    with httpx.Client(headers=self.headers, follow_redirects=True, timeout=15.0) as http:
      r = http.get(url)
      if r.status_code != 200:
        return []
      data = self._safe_json(r)
      if isinstance(data, dict):
        payload = data.get("payload")
        if isinstance(payload, list):
          return [item for item in payload if isinstance(item, dict)]
      return []

  def get_visits(self, days_back: int = 21):
    """Посещаемость: вход/выход по дням (как в МЭШ → Школа → Посещаемость)."""
    to_d = datetime.date.today()
    from_d = to_d - datetime.timedelta(days=days_back)
    fr, to = from_d.isoformat(), to_d.isoformat()
    endpoints = []
    # mobile family
    endpoints.append(
        (
            f"https://school.mos.ru/api/family/mobile/v1/visits?student_id={self.student_id}&from={fr}&to={to}",
            {**self.headers, "X-Mes-Subsystem": "familymp"},
        )
    )
    endpoints.append(
        (
            f"https://school.mos.ru/api/family/web/v1/visits?student_id={self.student_id}&from={fr}&to={to}",
            self.headers,
        )
    )
    if self.contract_id:
      endpoints.append(
          (
              f"https://school.mos.ru/api/family/web/v1/visits?from={fr}&to={to}&contract_id={self.contract_id}",
              self.headers,
          )
      )
    endpoints.append(
        (
            f"https://school.mos.ru/api/family/mobile/v1/attendance/?student_id={self.student_id}",
            {**self.headers, "X-Mes-Subsystem": "familymp"},
        )
    )

    def normalize(data):
      days = []
      if isinstance(data, dict):
        payload = data.get("payload") or data.get("visits") or data.get("attendance") or data.get("data")
        if isinstance(payload, list):
          days = payload
        elif isinstance(payload, dict):
          days = payload.get("payload") or payload.get("visits") or []
      elif isinstance(data, list):
        days = data
      out = []
      for day in days:
        if not isinstance(day, dict):
          continue
        date_s = str(day.get("date") or day.get("day") or "")[:10]
        visits_raw = day.get("visits") or day.get("entries") or day.get("events") or []
        if not isinstance(visits_raw, list):
          visits_raw = []
        visits = []
        for v in visits_raw:
          if not isinstance(v, dict):
            continue
          inn = v.get("in") or v.get("enter") or v.get("in_time") or v.get("begin") or ""
          outt = v.get("out") or v.get("exit") or v.get("out_time") or v.get("end") or ""
          if isinstance(inn, dict):
            inn = inn.get("time") or inn.get("value") or ""
          if isinstance(outt, dict):
            outt = outt.get("time") or outt.get("value") or ""
          visits.append({"in": str(inn)[:5] if inn else "", "out": str(outt)[:5] if outt else ""})
        # иногда один вход на уровне дня
        if not visits and (day.get("in") or day.get("enter")):
          visits.append(
              {
                  "in": str(day.get("in") or day.get("enter") or "")[:5],
                  "out": str(day.get("out") or day.get("exit") or "")[:5],
              }
          )
        note = day.get("absence_reason") or day.get("comment") or day.get("type") or ""
        unexcused = bool(day.get("unexcused") or day.get("skip_without_notice"))
        if "пропуск" in str(note).lower() and "без" in str(note).lower():
          unexcused = True
        out.append(
            {
                "date": date_s,
                "visits": visits,
                "note": str(note or ""),
                "unexcused": unexcused,
            }
        )
      # сортировка новые сверху
      out.sort(key=lambda x: x.get("date") or "", reverse=True)
      return out

    with httpx.Client(follow_redirects=True, timeout=15.0) as http:
      for url, hdrs in endpoints:
        try:
          r = http.get(url, headers=hdrs)
          if r.status_code == 200:
            norm = normalize(self._safe_json(r))
            if norm:
              return norm
        except Exception:
          continue
    return []

  def get_classmates_birthdays(self):
    urls = [
        f"https://school.mos.ru/api/family/web/v1/class_members?student_id={self.student_id}",
        f"https://school.mos.ru/api/family/web/v1/students?student_id={self.student_id}",
    ]
    if self.class_unit_id:
      urls.insert(0, f"https://school.mos.ru/api/family/web/v1/class_units/{self.class_unit_id}/students")
      urls.insert(1, f"https://school.mos.ru/api/family/web/v1/class_members?class_unit_id={self.class_unit_id}&student_id={self.student_id}")

    members = []
    with httpx.Client(headers=self.headers, follow_redirects=True, timeout=12.0) as http:
      for u in urls:
        try:
          r = http.get(u)
          if r.status_code == 200:
            data = self._safe_json(r)
            if isinstance(data, list):
              members = data
            elif isinstance(data, dict):
              members = data.get("payload") or data.get("students") or data.get("members") or []
            if members:
              break
        except Exception:
          continue

    today = datetime.date.today()
    upcoming = []
    for m in members:
      if not isinstance(m, dict):
        continue
      bday_raw = m.get("birth_date") or m.get("birthday") or m.get("dob") or ""
      if not bday_raw or not isinstance(bday_raw, str):
        continue
      try:
        parts = bday_raw[:10].split("-")
        if len(parts) == 3:
          month, day = int(parts[1]), int(parts[2])
        else:
          d_parts = bday_raw[:10].split(".")
          day, month = int(d_parts[0]), int(d_parts[1])
        bday_this_year = datetime.date(today.year, month, day)
        if bday_this_year < today:
          bday_this_year = datetime.date(today.year + 1, month, day)
        diff = (bday_this_year - today).days
        if diff <= 30:
          fname = m.get("first_name", "")
          lname = m.get("last_name", "")
          full_name = f"{fname} {lname}".strip() or m.get("name", "Одноклассник")
          upcoming.append({
              "name": full_name,
              "date_str": f"{day:02d}.{month:02d}",
              "days_left": diff,
          })
      except Exception:
        continue

    upcoming.sort(key=lambda x: x["days_left"])
    return upcoming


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
    bg = ft.Colors.RED_900
    border_col = ft.Colors.RED_400
    txt_col = ft.Colors.RED_100
  elif num == 3:
    bg = ft.Colors.AMBER_900
    border_col = ft.Colors.AMBER_400
    txt_col = ft.Colors.AMBER_100
  elif num in (4, 5):
    bg = ft.Colors.GREEN_900
    border_col = ft.Colors.GREEN_400
    txt_col = ft.Colors.GREEN_100
  else:
    bg = ft.Colors.SURFACE_CONTAINER_HIGHEST
    border_col = ft.Colors.OUTLINE
    txt_col = ft.Colors.ON_SURFACE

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

  # Десктоп — окно-телефон; на Android/iOS Flet на весь экран
  is_mobile = False
  try:
    pf = str(getattr(page, "platform", "") or "").lower()
    is_mobile = pf in ("android", "ios")
  except Exception:
    pass
  if not is_mobile:
    try:
      page.window.width = 420
      page.window.height = 820
      page.window.min_width = 360
      page.window.min_height = 640
    except Exception:
      pass

  today = datetime.date.today()
  monday = today - datetime.timedelta(days=today.weekday())

  state = {
      "mesh": None,
      "gemini": None,
      "selected_date": today,
      "week_start": monday,
      "week_schedule": {},
      "control_dates": set(),
      "birthdays": [],
      "homeworks": [],
      "hw_filter": "active",
      "grades_mode": "current",  # current | finals | rating | sandbox
      "subject_marks": [],
      "visits": [],
      "avatar_path": load_saved(AVATAR_FILE),
      "ai_cancel_event": None,
      "ai_busy": False,
      "week_loading": False,
      "week_load_id": 0,
      "is_mobile": is_mobile,
      "unlocked": False,
  }

  def show_snack(text: str, is_error: bool = False):
    page.snack_bar = ft.SnackBar(
        content=ft.Text(text),
        bgcolor=ft.Colors.ERROR_CONTAINER if is_error else ft.Colors.PRIMARY_CONTAINER,
        duration=2500,
    )
    page.snack_bar.open = True
    page.update()

  def do_copy(text: str, msg: str = "Скопировано в буфер обмена!"):
    ok = copy_to_windows_clipboard(text)
    if not ok:
      try:
        page.set_clipboard(text)
      except Exception:
        pass
    show_snack(msg)

  # --- ВИДЖЕТ ОТВЕТА ИИ С КНОПКОЙ СБРОСА ---
  ai_status_label = ft.Text("ИИ готов к работе", size=12, color=ft.Colors.OUTLINE)
  ai_output_md = ft.Markdown(value="", selectable=True)
  ai_cancel_btn = ft.OutlinedButton(
      content=ft.Text("Сбросить", size=12),
      icon=ft.Icons.STOP_CIRCLE_OUTLINED,
      visible=False,
  )
  ai_card = ft.Container(
      visible=False,
      padding=12,
      border_radius=14,
      bgcolor=ft.Colors.SURFACE_CONTAINER_HIGH,
      border=ft.Border.all(1, ft.Colors.OUTLINE_VARIANT),
      content=ft.Column(
          spacing=6,
          controls=[
              ft.Row(
                  alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                  controls=[
                      ft.Row(
                          spacing=6,
                          controls=[
                              ft.Icon(ft.Icons.AUTO_AWESOME, size=16, color=ft.Colors.PRIMARY),
                              ai_status_label,
                          ],
                      ),
                      ai_cancel_btn,
                  ],
              ),
              ai_output_md,
          ],
      ),
  )

  def cancel_ai_request(e=None):
    if state["ai_cancel_event"]:
      state["ai_cancel_event"].set()
    state["ai_busy"] = False
    ai_cancel_btn.visible = False
    ai_status_label.value = "⏹ Запрос сброшен"
    page.update()

  ai_cancel_btn.on_click = cancel_ai_request

  def ask_ai_async(prompt: str, title: str):
    if not state["gemini"]:
      show_snack("Сначала вставьте ключ Gemini во вкладке «Вход»!", is_error=True)
      return

    if state["ai_cancel_event"]:
      state["ai_cancel_event"].set()

    cancel_ev = threading.Event()
    state["ai_cancel_event"] = cancel_ev
    state["ai_busy"] = True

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
          state["ai_busy"] = False
          ai_cancel_btn.visible = False
          page.update()

    threading.Thread(target=worker, daemon=True).start()

  # --- ШАПКА ПРИЛОЖЕНИЯ ---
  student_name_txt = ft.Text("Гость", size=14, weight=ft.FontWeight.BOLD)
  student_sub_txt = ft.Text("МЭШ Дневник", size=11, color=ft.Colors.OUTLINE)

  def build_avatar_widget():
    av_path = state["avatar_path"]
    # дефолтная иконка мода рядом со скриптом
    base = os.path.dirname(os.path.abspath(__file__)) if "__file__" in dir() else os.getcwd()
    default_icon = os.path.join(base, "assets", "app_icon.jpg")
    if not os.path.exists(default_icon):
      default_icon = os.path.join(os.getcwd(), "assets", "app_icon.jpg")
    src = av_path if av_path and os.path.exists(av_path) else (default_icon if os.path.exists(default_icon) else None)
    if src:
      return ft.Container(
          width=40,
          height=40,
          border_radius=20,
          clip_behavior=ft.ClipBehavior.ANTI_ALIAS,
          border=ft.Border.all(1.5, ft.Colors.PRIMARY),
          content=ft.Image(src=src, fit=ft.BoxFit.COVER, width=40, height=40),
      )
    return ft.CircleAvatar(
        radius=20,
        bgcolor=ft.Colors.PRIMARY_CONTAINER,
        content=ft.Icon(ft.Icons.PERSON, size=22),
    )

  avatar_holder = ft.Container(
      content=build_avatar_widget(),
      ink=True,
      tooltip="Профиль и настройки",
  )

  def on_change_avatar(e=None):
    chosen = pick_image_file()
    if chosen:
      state["avatar_path"] = chosen
      save_to_file(AVATAR_FILE, chosen)
      avatar_holder.content = build_avatar_widget()
      page.update()
      show_snack("Аватарка обновлена!")

  def toggle_theme(e=None):
    page.theme_mode = (
        ft.ThemeMode.LIGHT if page.theme_mode == ft.ThemeMode.DARK else ft.ThemeMode.DARK
    )
    page.update()
    show_snack("Светлая тема" if page.theme_mode == ft.ThemeMode.LIGHT else "Тёмная тема")

  def open_profile_menu(e=None):
    """Мини-меню по нажатию на себя: настройки, пароль, тема, выход."""
    def go_settings(_=None):
      menu.open = False
      tab_container.content = auth_view
      page.update()

    def do_logout(_=None):
      menu.open = False
      state["mesh"] = None
      state["unlocked"] = False
      try:
        page.navigation_bar.visible = False
        header_bar.visible = False
      except Exception:
        pass
      tab_container.content = auth_view
      page.update()
      show_snack("Выход из дневника (токен на диске сохранён)")

    def change_avatar_close(_=None):
      menu.open = False
      page.update()
      on_change_avatar()

    menu = ft.AlertDialog(
        title=ft.Text(student_name_txt.value or "Профиль"),
        content=ft.Column(
            tight=True,
            spacing=4,
            controls=[
                ft.Text(student_sub_txt.value or "", size=12, color=ft.Colors.OUTLINE),
                ft.Divider(),
                ft.ListTile(
                    leading=ft.Icon(ft.Icons.SETTINGS_OUTLINED),
                    title=ft.Text("Настройки и токен"),
                    on_click=go_settings,
                ),
                ft.ListTile(
                    leading=ft.Icon(ft.Icons.LOCK_OUTLINE),
                    title=ft.Text("Пароль приложения"),
                    subtitle=ft.Text("Установка / снятие во вкладке настроек", size=11),
                    on_click=go_settings,
                ),
                ft.ListTile(
                    leading=ft.Icon(ft.Icons.DARK_MODE_OUTLINED),
                    title=ft.Text("Тема: тёмная / светлая"),
                    on_click=lambda e: (setattr(menu, "open", False), page.update(), toggle_theme()),
                ),
                ft.ListTile(
                    leading=ft.Icon(ft.Icons.IMAGE_OUTLINED),
                    title=ft.Text("Сменить аватар"),
                    on_click=change_avatar_close,
                ),
                ft.ListTile(
                    leading=ft.Icon(ft.Icons.LOGOUT, color=ft.Colors.ERROR),
                    title=ft.Text("Выйти из дневника", color=ft.Colors.ERROR),
                    on_click=do_logout,
                ),
            ],
        ),
        actions=[ft.TextButton("Закрыть", on_click=lambda e: setattr(menu, "open", False) or page.update())],
    )
    page.overlay.append(menu)
    menu.open = True
    page.update()

  avatar_holder.on_click = open_profile_menu

  header_bar = ft.Container(
      padding=ft.Padding.symmetric(horizontal=16, vertical=10),
      bgcolor=ft.Colors.SURFACE_CONTAINER,
      content=ft.Row(
          alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
          controls=[
              ft.Row(
                  spacing=10,
                  controls=[
                      avatar_holder,
                      ft.Column(spacing=1, controls=[student_name_txt, student_sub_txt]),
                  ],
              ),
              ft.IconButton(
                  icon=ft.Icons.REFRESH,
                  tooltip="Обновить данные",
                  on_click=lambda e: on_login_click(None) if state.get("mesh") else show_snack("Сначала войди", True),
              ),
          ],
      ),
  )

  # --- ВКЛАДКА 1: УРОКИ (РАСПИСАНИЕ + ДР + КОНТРОЛЬНЫЕ) ---
  week_strip_row = ft.Row(alignment=ft.MainAxisAlignment.SPACE_BETWEEN, spacing=4)
  month_label = ft.Text("", size=14, weight=ft.FontWeight.BOLD)
  birthdays_widget = ft.Container(visible=True)
  control_banner = ft.Container(visible=False)
  first_lesson_banner = ft.Container(visible=False)
  lessons_col = ft.Column(spacing=8)

  MONTHS_RU = [
      "", "Январь", "Февраль", "Март", "Апрель", "Май", "Июнь",
      "Июль", "Август", "Сентябрь", "Октябрь", "Ноябрь", "Декабрь",
  ]
  DAYS_SHORT = ["Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс"]

  def render_birthdays():
    bdays = state["birthdays"]
    if not bdays:
      birthdays_widget.content = ft.Container(
          padding=10,
          border_radius=12,
          bgcolor=ft.Colors.SURFACE_CONTAINER_LOW,
          content=ft.Row(
              spacing=8,
              controls=[
                  ft.Icon(ft.Icons.CAKE_OUTLINED, size=18, color=ft.Colors.OUTLINE),
                  ft.Text(
                      "Дни рождения одноклассников: в ближайшие 30 дней именинников нет",
                      size=12,
                      color=ft.Colors.OUTLINE,
                  ),
              ],
          ),
      )
      return

    chips = []
    for b in bdays[:5]:
      when = "Сегодня!" if b["days_left"] == 0 else f"через {b['days_left']} дн. ({b['date_str']})"
      chips.append(
          ft.Container(
              padding=ft.Padding.symmetric(horizontal=8, vertical=4),
              border_radius=8,
              bgcolor=ft.Colors.PINK_900 if b["days_left"] == 0 else ft.Colors.SURFACE_CONTAINER_HIGHEST,
              content=ft.Text(f"🎂 {b['name']} — {when}", size=11, weight=ft.FontWeight.W_500),
          )
      )

    birthdays_widget.content = ft.Container(
        padding=10,
        border_radius=12,
        bgcolor=ft.Colors.SURFACE_CONTAINER,
        border=ft.Border.all(1, ft.Colors.PINK_400),
        content=ft.Column(
            spacing=6,
            controls=[
                ft.Text("🎂 Дни рождения одноклассников", size=12, weight=ft.FontWeight.BOLD, color=ft.Colors.PINK_200),
                ft.Row(wrap=True, spacing=6, run_spacing=4, controls=chips),
            ],
        ),
    )

  def _refresh_control_banner(ws: datetime.date):
    upcoming_controls = []
    for i in range(7):
      d = ws + datetime.timedelta(days=i)
      d_iso = d.isoformat()
      if d_iso not in state["control_dates"]:
        continue
      lessons = state["week_schedule"].get(d_iso) or []
      for les in lessons:
        if is_control_work(les):
          upcoming_controls.append(f"{DAYS_SHORT[i]} {d.day:02d}.{d.month:02d}: {les['subject_name']}")
    if upcoming_controls:
      control_banner.visible = True
      control_banner.content = ft.Container(
          padding=10,
          border_radius=12,
          bgcolor=ft.Colors.RED_900,
          border=ft.Border.all(1, ft.Colors.RED_400),
          content=ft.Row(
              spacing=8,
              controls=[
                  ft.Icon(ft.Icons.WARNING_AMBER_ROUNDED, color=ft.Colors.RED_200, size=20),
                  ft.Column(
                      spacing=2,
                      expand=True,
                      controls=[
                          ft.Text("Контрольные на этой неделе:", size=12, weight=ft.FontWeight.BOLD, color=ft.Colors.RED_100),
                          ft.Text(" • ".join(upcoming_controls[:4]), size=11, color=ft.Colors.RED_100),
                      ],
                  ),
              ],
          ),
      )
    else:
      control_banner.visible = False

  def load_week_data(force: bool = False, background: bool = True):
    """Кэш по дням + фоновая подгрузка — без лагов при листании."""
    if not state["mesh"]:
      return

    ws = state["week_start"]
    mesh = state["mesh"]
    days = [ws + datetime.timedelta(days=i) for i in range(7)]
    missing = [d for d in days if force or d.isoformat() not in state["week_schedule"]]

    # Баннер контрольных из того, что уже в кэше
    state["control_dates"] = {
        d.isoformat()
        for d in days
        if any(is_control_work(les) for les in (state["week_schedule"].get(d.isoformat()) or []))
    }
    _refresh_control_banner(ws)

    if not missing:
      return

    state["week_load_id"] += 1
    load_id = state["week_load_id"]
    state["week_loading"] = True

    def worker():
      for d in missing:
        if load_id != state["week_load_id"]:
          return  # устаревший запрос — выходим
        d_iso = d.isoformat()
        try:
          lessons = mesh.get_schedule_for_date(d)
        except Exception:
          lessons = []
        state["week_schedule"][d_iso] = lessons
        if any(is_control_work(les) for les in lessons):
          state["control_dates"].add(d_iso)

      if load_id != state["week_load_id"]:
        return
      state["week_loading"] = False
      try:
        cache_save(CACHE_SCHEDULE, state.get("week_schedule") or {})
      except Exception:
        pass

      def apply():
        if load_id != state["week_load_id"]:
          return
        _refresh_control_banner(state["week_start"])
        if state["week_start"] == ws:
          render_week_strip()
          render_day_lessons()
        page.update()

      try:
        apply()
      except Exception:
        pass

    if background:
      threading.Thread(target=worker, daemon=True).start()
    else:
      worker()

  def render_week_strip():
    ws = state["week_start"]
    sel = state["selected_date"]
    month_label.value = f"{MONTHS_RU[sel.month]} {sel.year}"
    week_strip_row.controls.clear()

    for i in range(7):
      d = ws + datetime.timedelta(days=i)
      d_iso = d.isoformat()
      is_sel = d == sel
      has_ctrl = d_iso in state["control_dates"]

      if has_ctrl:
        bg = ft.Colors.RED_800 if is_sel else ft.Colors.RED_900
        brd = ft.Border.all(2, ft.Colors.RED_300 if is_sel else ft.Colors.RED_500)
        t_col = ft.Colors.WHITE
      elif is_sel:
        bg = ft.Colors.PRIMARY
        brd = None
        t_col = ft.Colors.ON_PRIMARY
      else:
        bg = ft.Colors.SURFACE_CONTAINER
        brd = None
        t_col = ft.Colors.ON_SURFACE

      week_strip_row.controls.append(
          ft.Container(
              expand=True,
              padding=ft.Padding.symmetric(vertical=8),
              border_radius=12,
              bgcolor=bg,
              border=brd,
              ink=True,
              on_click=lambda e, target=d: select_day(target),
              content=ft.Column(
                  horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                  spacing=2,
                  controls=[
                      ft.Text(DAYS_SHORT[i], size=11, color=t_col),
                      ft.Text(str(d.day), size=14, weight=ft.FontWeight.BOLD, color=t_col),
                      ft.Container(
                          width=5,
                          height=5,
                          border_radius=3,
                          bgcolor=ft.Colors.RED_200 if has_ctrl else ft.Colors.TRANSPARENT,
                      ),
                  ],
              ),
          )
      )

  def render_day_lessons():
    lessons_col.controls.clear()
    first_lesson_banner.visible = False

    if not state["mesh"]:
      lessons_col.controls.append(
          ft.Container(
              padding=20,
              border_radius=14,
              bgcolor=ft.Colors.SURFACE_CONTAINER,
              content=ft.Text("Войдите в аккаунт МЭШ во вкладке «Вход» внизу.", size=13, color=ft.Colors.OUTLINE),
          )
      )
      return

    d_iso = state["selected_date"].isoformat()
    lessons = state["week_schedule"].get(d_iso)
    if lessons is None:
      # Не блокируем UI сетью — покажем заглушку, фон подгрузит
      lessons_col.controls.append(
          ft.Container(
              padding=20,
              border_radius=14,
              bgcolor=ft.Colors.SURFACE_CONTAINER,
              content=ft.Text("Загрузка расписания…", size=13, color=ft.Colors.OUTLINE),
          )
      )
      return

    if not lessons:
      lessons_col.controls.append(
          ft.Container(
              padding=20,
              border_radius=14,
              bgcolor=ft.Colors.SURFACE_CONTAINER,
              content=ft.Text("На этот день уроков нет.", size=13, color=ft.Colors.OUTLINE),
          )
      )
      return

    if len(lessons) >= 2 and lessons[0].get("cancelled") and not lessons[1].get("cancelled"):
      second_time = lessons[1].get("begin_time", "ко 2-му уроку")
      first_lesson_banner.visible = True
      first_lesson_banner.content = ft.Container(
          padding=10,
          border_radius=12,
          bgcolor=ft.Colors.GREEN_900,
          border=ft.Border.all(1, ft.Colors.GREEN_400),
          content=ft.Row(
              spacing=8,
              controls=[
                  ft.Icon(ft.Icons.ALARM_ON, color=ft.Colors.GREEN_200, size=20),
                  ft.Text(
                      f"1-й урок отменён — приходи ко 2-му ({second_time})",
                      size=12,
                      weight=ft.FontWeight.BOLD,
                      color=ft.Colors.GREEN_100,
                  ),
              ],
          ),
      )

    # Шапка дня — отдельный «сбор»
    sel = state["selected_date"]
    day_title = f"{DAYS_SHORT[sel.weekday()]}, {sel.day:02d}.{sel.month:02d}.{sel.year}"
    lessons_col.controls.append(
        ft.Container(
            padding=ft.Padding.symmetric(horizontal=14, vertical=10),
            border_radius=14,
            gradient=ft.LinearGradient(
                begin=ft.Alignment(-1, 0),
                end=ft.Alignment(1, 0),
                colors=[ft.Colors.INDIGO_700, ft.Colors.PURPLE_800],
            ),
            content=ft.Row(
                alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                controls=[
                    ft.Column(
                        spacing=2,
                        controls=[
                            ft.Text(day_title, size=16, weight=ft.FontWeight.BOLD, color=ft.Colors.WHITE),
                            ft.Text(f"Уроков: {len(lessons)}", size=11, color=ft.Colors.with_opacity(0.72, ft.Colors.WHITE)),
                        ],
                    ),
                    ft.Icon(ft.Icons.TODAY, color=ft.Colors.with_opacity(0.72, ft.Colors.WHITE)),
                ],
            ),
        )
    )

    now_min = datetime.datetime.now().hour * 60 + datetime.datetime.now().minute
    is_today = sel == datetime.date.today()
    done_set = load_hw_done()
    shown = 0
    prev_end = None

    for idx, les in enumerate(lessons, start=1):
      subj = les["subject_name"]
      b_min = parse_hhmm(les.get("begin_time"))
      e_min = parse_hhmm(les.get("end_time"))
      time_str = f"{les.get('begin_time') or ''}–{les.get('end_time') or ''}".strip("–")
      room = f"каб. {les['room_number']}" if les.get("room_number") else ""
      hw = les.get("homework") or ""
      is_ctrl = is_control_work(les)
      is_canc = les.get("cancelled")

      # Прошедший урок (только для сегодня) — скрываем
      if is_today and e_min is not None and e_min < now_min and not is_canc:
        prev_end = e_min
        continue

      # Перемена между уроками
      if prev_end is not None and b_min is not None and b_min > prev_end:
        br_from = f"{prev_end // 60:02d}:{prev_end % 60:02d}"
        br_to = f"{b_min // 60:02d}:{b_min % 60:02d}"
        br_len = b_min - prev_end
        lessons_col.controls.append(
            ft.Container(
                padding=ft.Padding.symmetric(horizontal=12, vertical=6),
                border_radius=10,
                bgcolor=ft.Colors.SURFACE_CONTAINER_HIGHEST,
                content=ft.Row(
                    spacing=8,
                    controls=[
                        ft.Icon(ft.Icons.COFFEE, size=16, color=ft.Colors.OUTLINE),
                        ft.Text(
                            f"Перемена {br_len} мин  ·  {br_from} – {br_to}",
                            size=12,
                            color=ft.Colors.OUTLINE,
                            weight=ft.FontWeight.W_500,
                        ),
                    ],
                ),
            )
        )

      marks_chips = []
      for m in les.get("marks") or []:
        if isinstance(m, dict):
          marks_chips.append(build_grade_chip(m.get("value", ""), m.get("weight", 1)))
        else:
          marks_chips.append(build_grade_chip(m, 1))

      badges = []
      if is_canc:
        badges.append(
            ft.Container(
                padding=ft.Padding.symmetric(horizontal=6, vertical=2),
                border_radius=6,
                bgcolor=ft.Colors.GREY_800,
                content=ft.Text("Отменён", size=10, color=ft.Colors.GREY_300),
            )
        )
      elif les.get("replaced"):
        badges.append(
            ft.Container(
                padding=ft.Padding.symmetric(horizontal=6, vertical=2),
                border_radius=6,
                bgcolor=ft.Colors.AMBER_900,
                content=ft.Text("Замена", size=10, color=ft.Colors.AMBER_200),
            )
        )
      if is_ctrl:
        badges.append(
            ft.Container(
                padding=ft.Padding.symmetric(horizontal=6, vertical=2),
                border_radius=6,
                bgcolor=ft.Colors.RED_900,
                content=ft.Text("🔥 Контрольная", size=10, color=ft.Colors.RED_100),
            )
        )
      # текущий урок
      if is_today and b_min is not None and e_min is not None and b_min <= now_min <= e_min:
        badges.append(
            ft.Container(
                padding=ft.Padding.symmetric(horizontal=6, vertical=2),
                border_radius=6,
                bgcolor=ft.Colors.GREEN_800,
                content=ft.Text("сейчас", size=10, color=ft.Colors.GREEN_100),
            )
        )

      card_controls = [
          ft.Row(
              alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
              controls=[
                  ft.Row(
                      spacing=6,
                      expand=True,
                      controls=[
                          ft.Text(f"{idx}.", size=13, color=ft.Colors.OUTLINE, weight=ft.FontWeight.BOLD),
                          ft.Text(
                              subj,
                              size=14,
                              weight=ft.FontWeight.BOLD,
                              max_lines=1,
                              overflow=ft.TextOverflow.ELLIPSIS,
                              expand=True,
                          ),
                      ],
                  ),
                  ft.Row(spacing=4, controls=marks_chips),
              ],
          ),
          ft.Row(
              alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
              controls=[
                  ft.Text(f"{time_str}  {room}".strip(), size=11, color=ft.Colors.OUTLINE),
                  ft.Row(spacing=4, controls=badges),
              ],
          ),
      ]

      if hw:
        is_cdz_les = any(kw in hw.lower() for kw in ["цдз", "цифров", "тест", "материал"])
        prompt_text = build_cdz_prompt(subj, hw)
        key = hw_key(d_iso, subj, hw)
        is_done = key in done_set

        def make_toggle(k=key):
          def _toggle(e):
            ds = load_hw_done()
            if k in ds:
              ds.discard(k)
              show_snack("ДЗ снова не выполнено")
            else:
              ds.add(k)
              show_snack("ДЗ отмечено выполненным ✓")
            save_hw_done(ds)
            render_day_lessons()
            page.update()
          return _toggle

        btns = [
            ft.IconButton(
                icon=ft.Icons.CHECK_CIRCLE if is_done else ft.Icons.CHECK_CIRCLE_OUTLINE,
                icon_color=ft.Colors.GREEN_400 if is_done else ft.Colors.OUTLINE,
                tooltip="Выполнено / снять",
                on_click=make_toggle(),
            ),
            ft.FilledButton(
                content=ft.Text("Тест" if is_cdz_les else "ДЗ", size=11),
                icon=ft.Icons.QUIZ if is_cdz_les else ft.Icons.ARTICLE,
                on_click=lambda e, s=subj, h=hw, c=is_cdz_les: open_test_session(s, h, [], c),
            ),
            ft.FilledTonalButton(
                content=ft.Text("ИИ", size=11),
                icon=ft.Icons.AUTO_AWESOME,
                on_click=lambda e, p=prompt_text, s=subj: ask_ai_async(p, f"ДЗ: {s}"),
            ),
            ft.OutlinedButton(
                content=ft.Text("Копир.", size=11),
                icon=ft.Icons.COPY,
                on_click=lambda e, p=prompt_text: do_copy(p, "Скопировано!"),
            ),
        ]
        card_controls.append(
            ft.Container(
                padding=8,
                border_radius=10,
                bgcolor=ft.Colors.SURFACE_CONTAINER_LOW,
                border=ft.Border.all(1, ft.Colors.GREEN_700 if is_done else ft.Colors.OUTLINE_VARIANT),
                content=ft.Column(
                    spacing=6,
                    controls=[
                        ft.Text(
                            ("✓ " if is_done else "") + f"ДЗ: {hw}",
                            size=12,
                            color=ft.Colors.GREEN_200 if is_done else None,
                        ),
                        ft.Row(spacing=4, wrap=True, controls=btns),
                    ],
                ),
            )
        )

      lessons_col.controls.append(
          ft.Container(
              padding=12,
              border_radius=14,
              bgcolor=ft.Colors.SURFACE_CONTAINER,
              border=ft.Border.all(1, ft.Colors.RED_400 if is_ctrl else ft.Colors.OUTLINE_VARIANT),
              opacity=0.55 if is_canc else 1.0,
              content=ft.Column(spacing=6, controls=card_controls),
          )
      )
      shown += 1
      if e_min is not None:
        prev_end = e_min

    if shown == 0:
      lessons_col.controls.append(
          ft.Container(
              padding=16,
              border_radius=14,
              bgcolor=ft.Colors.SURFACE_CONTAINER,
              content=ft.Text(
                  "Все уроки на сегодня уже прошли 🎉" if is_today else "Нет уроков для отображения.",
                  size=13,
                  color=ft.Colors.OUTLINE,
              ),
          )
      )

  def select_day(target_date: datetime.date):
    # Мгновенно — только UI, без сети
    state["selected_date"] = target_date
    d_iso = target_date.isoformat()
    # если дня нет в кэше — подтянуть один день в фоне
    if state["mesh"] and d_iso not in state["week_schedule"]:
      mesh = state["mesh"]

      def one_day():
        try:
          lessons = mesh.get_schedule_for_date(target_date)
        except Exception:
          lessons = []
        state["week_schedule"][d_iso] = lessons
        if any(is_control_work(les) for les in lessons):
          state["control_dates"].add(d_iso)
        if state["selected_date"] == target_date:
          render_day_lessons()
          render_week_strip()
          page.update()

      threading.Thread(target=one_day, daemon=True).start()
    render_week_strip()
    render_day_lessons()
    page.update()

  def shift_week(delta_days: int):
    # Сразу двигаем UI, сеть — в фоне + кэш
    state["week_start"] += datetime.timedelta(days=delta_days)
    state["selected_date"] += datetime.timedelta(days=delta_days)
    render_week_strip()
    render_day_lessons()
    page.update()
    load_week_data(force=False, background=True)

  def go_today(e):
    t = datetime.date.today()
    state["selected_date"] = t
    state["week_start"] = t - datetime.timedelta(days=t.weekday())
    render_week_strip()
    render_day_lessons()
    page.update()
    load_week_data(force=False, background=True)

  lessons_view = ft.Column(
      scroll=ft.ScrollMode.AUTO,
      expand=True,
      spacing=10,
      controls=[
          ft.Row(
              alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
              controls=[
                  ft.Row(
                      spacing=4,
                      controls=[
                          ft.IconButton(icon=ft.Icons.CHEVRON_LEFT, on_click=lambda e: shift_week(-7)),
                          month_label,
                          ft.IconButton(icon=ft.Icons.CHEVRON_RIGHT, on_click=lambda e: shift_week(7)),
                      ],
                  ),
                  ft.TextButton(content=ft.Text("Сегодня", size=12), on_click=go_today),
              ],
          ),
          week_strip_row,
          birthdays_widget,
          control_banner,
          first_lesson_banner,
          lessons_col,
      ],
  )

  # --- ВКЛАДКА 2: ЗАДАНИЯ (ПЕРЕКЛЮЧАТЕЛЬ АКТУАЛЬНЫЕ / ПРОШЕДШИЕ) ---
  hw_cards_col = ft.Column(spacing=8)
  btn_hw_active = ft.FilledButton(content=ft.Text("Актуальные", size=12), expand=True)
  btn_hw_past = ft.OutlinedButton(content=ft.Text("Прошедшие", size=12), expand=True)

  def switch_hw_tab(mode: str):
    state["hw_filter"] = mode
    render_homeworks()
    page.update()

  btn_hw_active.on_click = lambda e: switch_hw_tab("active")
  btn_hw_past.on_click = lambda e: switch_hw_tab("past")

  def open_mesh_homeworks(e=None):
    ok = open_in_browser(MESH_HOMEWORKS_URL)
    show_snack("Открыл «Задания» МЭШ в браузере" if ok else "Не удалось открыть браузер", is_error=not ok)

  def open_hw_links(hw: dict):
    links = collect_hw_links(hw)
    if links:
      for u in links[:3]:
        open_in_browser(u)
      show_snack(f"Открыто ссылок: {min(3, len(links))}")
    else:
      open_mesh_homeworks()
      show_snack("Прямых ссылок нет — открыл раздел «Задания» в МЭШ")

  def open_test_session(subj: str, desc: str, links: list | None = None, is_cdz: bool = False):
    """Полноценное окно теста/ДЗ внутри мода — как свой МЭШ-тест."""
    links = links or []
    prompt = build_cdz_prompt(subj, desc, extra=f"Ссылки: {', '.join(links)}" if links else "")
    answer_field = ft.TextField(
        label="Твой ответ / черновик",
        multiline=True,
        min_lines=3,
        max_lines=8,
        dense=True,
    )
    q_field = ft.TextField(
        value=desc or "",
        label="Текст задания (можно править / дописать вопрос)",
        multiline=True,
        min_lines=4,
        max_lines=12,
        dense=True,
    )

    def back(_=None):
      try:
        page.navigation_bar.visible = True
      except Exception:
        pass
      tab_container.content = hw_view if is_cdz else lessons_view
      page.update()

    def do_google(_=None):
      q = (q_field.value or desc or subj).strip()
      open_in_browser(google_search_url(q))
      show_snack("Google")

    def do_ai(_=None):
      q = (q_field.value or desc or "").strip()
      if not q:
        show_snack("Нет текста задания", is_error=True)
        return
      p = (
          "Разбери школьный тест/ДЗ. Краткие ответы по пунктам, с пояснением. "
          "Если варианты — укажи номер/букву.\n\n"
          f"Предмет: {subj}\nЗадание:\n{q}"
      )
      ask_ai_async(p, f"Тест: {subj}")

    def copy_ai(_=None):
      val = getattr(ai_output_md, "value", "") or ""
      if val:
        do_copy(val, "Ответ скопирован")
        answer_field.value = (answer_field.value or "") + ("\n" if answer_field.value else "") + val
        page.update()
      else:
        show_snack("Сначала нажми «Робот»", is_error=True)

    def open_official(_=None):
      if links:
        open_in_browser(links[0])
      else:
        open_mesh_homeworks()
      show_snack("Официальный тест — для сдачи")

    # синхронизация с вкладкой Тест
    try:
      test_question_field.value = desc or ""
      if links:
        test_cookie_field.value = test_cookie_field.value  # keep
    except Exception:
      pass

    body = ft.Column(
        scroll=ft.ScrollMode.AUTO,
        expand=True,
        spacing=0,
        controls=[
            # верхняя панель как «окно теста»
            ft.Container(
                padding=ft.Padding.symmetric(horizontal=12, vertical=10),
                gradient=ft.LinearGradient(
                    begin=ft.Alignment(-1, -1),
                    end=ft.Alignment(1, 1),
                    colors=[ft.Colors.DEEP_PURPLE_900, ft.Colors.INDIGO_800],
                ),
                content=ft.Row(
                    alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                    controls=[
                        ft.Row(
                            spacing=6,
                            controls=[
                                ft.IconButton(
                                    icon=ft.Icons.ARROW_BACK,
                                    icon_color=ft.Colors.WHITE,
                                    on_click=back,
                                ),
                                ft.Column(
                                    spacing=0,
                                    controls=[
                                        ft.Text(
                                            "ТЕСТ" if is_cdz else "ЗАДАНИЕ",
                                            size=11,
                                            color=ft.Colors.with_opacity(0.72, ft.Colors.WHITE),
                                        ),
                                        ft.Text(
                                            subj,
                                            size=15,
                                            weight=ft.FontWeight.BOLD,
                                            color=ft.Colors.WHITE,
                                        ),
                                    ],
                                ),
                            ],
                        ),
                        ft.Row(
                            spacing=0,
                            controls=[
                                ft.IconButton(
                                    icon=ft.Icons.SEARCH,
                                    icon_color=ft.Colors.WHITE,
                                    tooltip="Google",
                                    on_click=do_google,
                                ),
                                ft.IconButton(
                                    icon=ft.Icons.SMART_TOY,
                                    icon_color=ft.Colors.WHITE,
                                    tooltip="Gemini",
                                    on_click=do_ai,
                                ),
                                ft.IconButton(
                                    icon=ft.Icons.CONTENT_COPY,
                                    icon_color=ft.Colors.WHITE,
                                    tooltip="Копировать ответ ИИ",
                                    on_click=copy_ai,
                                ),
                                ft.IconButton(
                                    icon=ft.Icons.OPEN_IN_NEW,
                                    icon_color=ft.Colors.with_opacity(0.72, ft.Colors.WHITE),
                                    tooltip="Сдать в МЭШ",
                                    on_click=open_official,
                                ),
                            ],
                        ),
                    ],
                ),
            ),
            ft.Container(
                padding=14,
                content=ft.Column(
                    spacing=12,
                    controls=[
                        ft.Container(
                            padding=14,
                            border_radius=16,
                            bgcolor=ft.Colors.SURFACE_CONTAINER,
                            border=ft.Border.all(1, ft.Colors.OUTLINE_VARIANT),
                            content=ft.Column(
                                spacing=8,
                                controls=[
                                    ft.Row(
                                        controls=[
                                            ft.Icon(ft.Icons.MENU_BOOK, size=18, color=ft.Colors.PRIMARY),
                                            ft.Text("Условие", size=13, weight=ft.FontWeight.BOLD),
                                        ],
                                    ),
                                    q_field,
                                ],
                            ),
                        ),
                        ft.Row(
                            spacing=8,
                            wrap=True,
                            controls=[
                                ft.FilledButton(
                                    content=ft.Text("Робот — решить", size=12),
                                    icon=ft.Icons.SMART_TOY,
                                    on_click=do_ai,
                                ),
                                ft.FilledTonalButton(
                                    content=ft.Text("Google", size=12),
                                    icon=ft.Icons.SEARCH,
                                    on_click=do_google,
                                ),
                                ft.OutlinedButton(
                                    content=ft.Text("В ответ из ИИ", size=12),
                                    icon=ft.Icons.MOVE_DOWN,
                                    on_click=copy_ai,
                                ),
                                ft.TextButton(
                                    content=ft.Text("Сдать официально", size=11),
                                    on_click=open_official,
                                ),
                            ],
                        ),
                        ft.Container(
                            padding=14,
                            border_radius=16,
                            bgcolor=ft.Colors.SURFACE_CONTAINER_HIGH,
                            content=ft.Column(
                                spacing=8,
                                controls=[
                                    ft.Text("Ответ / черновик", size=13, weight=ft.FontWeight.BOLD),
                                    answer_field,
                                    ft.OutlinedButton(
                                        content=ft.Text("Копировать черновик", size=11),
                                        icon=ft.Icons.COPY,
                                        on_click=lambda e: do_copy(answer_field.value or "", "Черновик скопирован"),
                                    ),
                                ],
                            ),
                        ),
                        ft.Text(
                            "Полный интерактивный плеер МЭШ встроить нельзя — он на uchebnik.mos.ru. "
                            "Здесь ты решаешь тест в своём окне: условие → поиск/ИИ → ответ → сдача в браузере.",
                            size=11,
                            color=ft.Colors.OUTLINE,
                        ),
                    ],
                ),
            ),
        ],
    )
    try:
      page.navigation_bar.visible = False
    except Exception:
      pass
    tab_container.content = body
    page.update()

  def open_task_workspace(subj: str, desc: str, links: list | None = None, is_cdz: bool = False):
    open_test_session(subj, desc, links, is_cdz)

  def render_homeworks():
    hw_cards_col.controls.clear()
    today = datetime.date.today()
    today_iso = today.isoformat()
    active_list = []
    past_list = []

    for hw in state["homeworks"]:
      d_str = str(hw.get("date") or hw.get("homework_date") or hw.get("date_prepared_for") or "")[:10]
      if d_str and d_str < today_iso:
        past_list.append(hw)
      else:
        active_list.append(hw)

    try:
      btn_hw_active.content = ft.Text(f"Актуальные ({len(active_list)})", size=12)
      btn_hw_past.content = ft.Text(f"Прошедшие ({len(past_list)})", size=12)
      if state["hw_filter"] == "active":
        btn_hw_active.style = ft.ButtonStyle(bgcolor=ft.Colors.PRIMARY, color=ft.Colors.ON_PRIMARY)
        btn_hw_past.style = ft.ButtonStyle(bgcolor=ft.Colors.TRANSPARENT)
        target_list = active_list
      else:
        btn_hw_past.style = ft.ButtonStyle(bgcolor=ft.Colors.PRIMARY, color=ft.Colors.ON_PRIMARY)
        btn_hw_active.style = ft.ButtonStyle(bgcolor=ft.Colors.TRANSPARENT)
        target_list = list(reversed(past_list))
    except Exception:
      target_list = active_list if state.get("hw_filter") == "active" else list(reversed(past_list))

    if not target_list:
      hw_cards_col.controls.append(
          ft.Container(
              padding=20,
              border_radius=14,
              bgcolor=ft.Colors.SURFACE_CONTAINER,
              content=ft.Text("В этом разделе заданий нет.", size=13, color=ft.Colors.OUTLINE),
          )
      )
      return

    # Группировка по дням: Пн, Вт, Ср... (как в МЭШ)
    by_day = {}
    for hw in target_list:
      d_str = str(hw.get("date") or hw.get("homework_date") or hw.get("date_prepared_for") or "")[:10]
      by_day.setdefault(d_str or "без даты", []).append(hw)

    def day_sort_key(k):
      try:
        return datetime.date.fromisoformat(k[:10])
      except Exception:
        return datetime.date(1970, 1, 1)

    for d_str in sorted(by_day.keys(), key=day_sort_key):
      try:
        d = datetime.date.fromisoformat(d_str[:10])
        wd = DAYS_SHORT[d.weekday()] if d.weekday() < len(DAYS_SHORT) else ""
        if d == today:
          when = "сегодня"
        elif d == today + datetime.timedelta(days=1):
          when = "завтра"
        elif d < today:
          when = "прошедшее"
        else:
          when = ""
        head = f"{wd}, {d.day:02d}.{d.month:02d}" + (f" · {when}" if when else "")
      except Exception:
        head = d_str

      hw_cards_col.controls.append(
          ft.Text(head, size=13, weight=ft.FontWeight.BOLD, color=ft.Colors.PRIMARY)
      )

      for hw in by_day[d_str]:
        subj = hw.get("subject_name") or hw.get("subject") or "Предмет"
        if isinstance(subj, dict):
          subj = subj.get("name", "Предмет")
        desc = hw.get("description") or hw.get("homework") or "Без описания"
        links = collect_hw_links(hw)

        is_cdz = (
            any(kw in (desc or "").lower() for kw in ["цдз", "цифров", "материал к дз", "тест", "прохожд", "попытк"])
            or bool(hw.get("materials") or hw.get("attachments") or hw.get("attached_tests") or hw.get("is_digital"))
            or bool(links)
        )

        prompt_text = build_cdz_prompt(subj, desc, extra=f"Ссылки: {', '.join(links)}" if links else "")

        badges = []
        if is_cdz:
          badges.append(
              ft.Container(
                  padding=ft.Padding.symmetric(horizontal=6, vertical=2),
                  border_radius=6,
                  bgcolor=ft.Colors.PURPLE_900,
                  content=ft.Text("ЦДЗ", size=10, color=ft.Colors.PURPLE_100),
              )
          )

        def make_open_ws(s=subj, d=desc, ln=links, c=is_cdz):
          return lambda e: open_task_workspace(s, d, ln, c)

        buttons = [
            ft.FilledButton(
                content=ft.Text("Открыть тест", size=11) if is_cdz else ft.Text("Открыть", size=11),
                icon=ft.Icons.QUIZ if is_cdz else ft.Icons.ARTICLE,
                on_click=make_open_ws(),
            ),
            ft.FilledTonalButton(
                content=ft.Text("ИИ", size=11),
                icon=ft.Icons.AUTO_AWESOME,
                on_click=lambda e, p=prompt_text, s=subj: ask_ai_async(p, f"ДЗ: {s}"),
            ),
            ft.OutlinedButton(
                content=ft.Text("Гугл", size=11),
                icon=ft.Icons.SEARCH,
                on_click=lambda e, s=subj, d=desc: open_in_browser(google_search_url(f"{s} {d}")),
            ),
            ft.OutlinedButton(
                content=ft.Text("Копир.", size=11),
                icon=ft.Icons.COPY,
                on_click=lambda e, p=prompt_text: do_copy(p, "Скопировано!"),
            ),
        ]

        hw_cards_col.controls.append(
            ft.Container(
                padding=12,
                border_radius=14,
                bgcolor=ft.Colors.SURFACE_CONTAINER,
                border=ft.Border.all(1, ft.Colors.PURPLE_400 if is_cdz else ft.Colors.OUTLINE_VARIANT),
                content=ft.Column(
                    spacing=6,
                    controls=[
                        ft.Row(
                            alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                            controls=[
                                ft.Text(subj, size=14, weight=ft.FontWeight.BOLD, expand=True),
                                ft.Row(spacing=4, controls=badges),
                            ],
                        ),
                        ft.Text(desc, size=12, max_lines=3, overflow=ft.TextOverflow.ELLIPSIS),
                        ft.Row(spacing=6, wrap=True, controls=buttons),
                    ],
                ),
            )
        )

  hw_view = ft.Column(
      scroll=ft.ScrollMode.AUTO,
      expand=True,
      spacing=10,
      controls=[
          ft.Row(spacing=8, controls=[btn_hw_active, btn_hw_past]),
          ft.Container(
              padding=10,
              border_radius=12,
              bgcolor=ft.Colors.SURFACE_CONTAINER_LOW,
              content=ft.Row(
                  alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                  controls=[
                      ft.Text(
                          "ЦДЗ: открой тест в браузере → получи ответы здесь → вставь",
                          size=11,
                          color=ft.Colors.OUTLINE,
                          expand=True,
                      ),
                      ft.TextButton(
                          content=ft.Text("МЭШ → Задания", size=11),
                          icon=ft.Icons.OPEN_IN_NEW,
                          on_click=open_mesh_homeworks,
                      ),
                  ],
              ),
          ),
          hw_cards_col,
      ],
  )

  # --- ВКЛАДКА 3: ОЦЕНКИ + КАЛЬКУЛЯТОР + МАТРИЦА ИСХОДОВ ---
  grades_col = ft.Column(spacing=8)
  gpa_label = ft.Text("Средний балл: —", size=16, weight=ft.FontWeight.BOLD)

  # Состояние калькулятора
  calc_state = {
      "selected_subj": None,
      "current_marks": [],       # list of (value, weight)
      "sandbox_marks": [],      # временные оценки для песочницы
      "target": 5,
  }

  calc_result_text = ft.Text("", size=13, selectable=True)
  calc_avg_text = ft.Text("Текущий ср. балл: —", size=14, weight=ft.FontWeight.BOLD)
  calc_subj_dd = ft.Dropdown(
      label="Предмет",
      dense=True,
      options=[],
  )
  target_dd = ft.Dropdown(
      label="Цель",
      dense=True,
      value="5",
      options=[
          ft.dropdown.Option("5", "5 (отлично)"),
          ft.dropdown.Option("4", "4 (хорошо)"),
          ft.dropdown.Option("3", "3 (удовл.)"),
      ],
  )
  sandbox_chips_row = ft.Row(wrap=True, spacing=6, run_spacing=6)
  add_mark_dd = ft.Dropdown(
      label="Добавить в песочницу",
      dense=True,
      width=140,
      options=[
          ft.dropdown.Option("5", "5"),
          ft.dropdown.Option("4", "4"),
          ft.dropdown.Option("3", "3"),
          ft.dropdown.Option("2", "2"),
      ],
      value="5",
  )
  add_weight_dd = ft.Dropdown(
      label="Вес",
      dense=True,
      width=90,
      options=[
          ft.dropdown.Option("1", "×1"),
          ft.dropdown.Option("2", "×2"),
          ft.dropdown.Option("3", "×3"),
      ],
      value="1",
  )

  def weighted_average(marks_list):
      """marks_list: list of (value, weight)"""
      total_w = 0.0
      total_sum = 0.0
      for v, w in marks_list:
          try:
              total_sum += float(v) * float(w)
              total_w += float(w)
          except Exception:
              continue
      if total_w <= 0:
          return None
      return total_sum / total_w

  def calc_needed(current_marks, target: float, new_grade: int = 5, new_weight: float = 1.0):
      """Сколько ещё оценок new_grade нужно, чтобы средний стал >= target."""
      avg = weighted_average(current_marks)
      if avg is None:
          return None, "Нет оценок"
      if avg >= target:
          return 0, f"Уже достигнут! Сейчас {avg:.2f}"

      # Решаем: (sum + n*new_grade*w) / (total_w + n*w) >= target
      # sum + n*g*w >= target * (tw + n*w)
      # sum + n*g*w >= target*tw + target*n*w
      # n*(g*w - target*w) >= target*tw - sum
      # n >= (target*tw - sum) / (w*(g - target))
      total_sum = sum(float(v) * float(w) for v, w in current_marks)
      total_w = sum(float(w) for v, w in current_marks)
      denom = new_weight * (new_grade - target)
      if denom <= 0:
          return None, "Такой оценкой цель недостижима"
      needed = (target * total_w - total_sum) / denom
      n = max(0, int(needed + 0.999))  # ceiling
      return n, f"Нужно ещё ≈ {n} оценок «{new_grade}» (вес ×{int(new_weight)})"

  def rebuild_sandbox_chips():
      sandbox_chips_row.controls.clear()
      for i, (v, w) in enumerate(calc_state["sandbox_marks"]):
          chip = build_grade_chip(v, w)
          # Добавляем возможность удалить
          def make_remove(idx):
              def _rm(e):
                  if 0 <= idx < len(calc_state["sandbox_marks"]):
                      calc_state["sandbox_marks"].pop(idx)
                      update_calculator()
              return _rm
          sandbox_chips_row.controls.append(
              ft.GestureDetector(
                  content=chip,
                  on_tap=make_remove(i),
              )
          )
      if not calc_state["sandbox_marks"]:
          sandbox_chips_row.controls.append(
              ft.Text("Пока пусто — добавьте оценки ниже", size=11, color=ft.Colors.OUTLINE)
          )

  def update_calculator(e=None):
      subj = calc_state.get("selected_subj")
      all_marks = list(calc_state["current_marks"]) + list(calc_state["sandbox_marks"])
      avg = weighted_average(all_marks)
      if avg is not None:
          calc_avg_text.value = f"Текущий ср. балл: {avg:.2f}"
          if calc_state["sandbox_marks"]:
              calc_avg_text.value += f"  (с песочницей)"
      else:
          calc_avg_text.value = "Текущий ср. балл: —"

      try:
          target = float(target_dd.value or 5)
      except Exception:
          target = 5.0

      # Пороги примерно как в большинстве школ
      thresholds = {5: 4.50, 4: 3.50, 3: 2.50}
      real_target = thresholds.get(int(target), target)

      lines = []
      if avg is not None:
          lines.append(f"Средний: {avg:.3f}  →  цель «{int(target)}» (порог ≥ {real_target})")
          n5, msg5 = calc_needed(all_marks, real_target, 5, 1)
          n4, msg4 = calc_needed(all_marks, real_target, 4, 1)
          n5w2, msg5w2 = calc_needed(all_marks, real_target, 5, 2)
          lines.append(f"• {msg5}")
          lines.append(f"• {msg4}")
          lines.append(f"• {msg5w2}")
      else:
          lines.append("Выберите предмет с оценками")

      calc_result_text.value = "\n".join(lines)
      rebuild_sandbox_chips()
      page.update()

  def on_subj_change(e):
      name = calc_subj_dd.value
      calc_state["selected_subj"] = name
      calc_state["sandbox_marks"] = []
      calc_state["current_marks"] = []

      for item in state["subject_marks"]:
          if item.get("subject_name") == name:
              periods = item.get("periods") or []
              # Берём последний период с оценками
              for p in reversed(periods):
                  if not isinstance(p, dict):
                      continue
                  marks = p.get("marks") or []
                  if marks:
                      for m in marks:
                          if isinstance(m, dict):
                              try:
                                  v = int(m.get("value", 0))
                                  w = float(m.get("weight", 1) or 1)
                                  calc_state["current_marks"].append((v, w))
                              except Exception:
                                  pass
                      break
              break
      update_calculator()

  # Совместимость Flet: новые версии — on_select, старые — on_change
  def _bind_dropdown(dd, handler):
    if hasattr(dd, "on_select"):
      dd.on_select = handler
    else:
      try:
        dd.on_change = handler
      except Exception:
        pass

  _bind_dropdown(calc_subj_dd, on_subj_change)
  _bind_dropdown(target_dd, update_calculator)

  def on_add_sandbox(e):
      try:
          v = int(add_mark_dd.value or 5)
          w = float(add_weight_dd.value or 1)
          calc_state["sandbox_marks"].append((v, w))
          update_calculator()
      except Exception:
          pass

  def on_clear_sandbox(e):
      calc_state["sandbox_marks"] = []
      update_calculator()

  def build_marks_summary_text() -> str:
      lines = ["Мои оценки по триместрам:"]
      for item in state["subject_marks"]:
          subj = item.get("subject_name", "Предмет")
          periods = item.get("periods") or []
          if not periods:
              continue
          p_parts = []
          for p in periods:
              if not isinstance(p, dict):
                  continue
              p_title = p.get("title", "Период")
              avg_val = p.get("avg_five") or p.get("value") or ""
              trend_ru = format_trend_ru(p.get("dynamic", ""))
              marks = p.get("marks") or []
              m_str = " ".join(
                  [f"{m.get('value')}{to_sub(m.get('weight', 1))}" for m in marks if isinstance(m, dict)]
              )
              p_parts.append(f"{p_title}: {avg_val} ({trend_ru}) [{m_str}]")
          if p_parts:
              lines.append(f"- {subj}: " + " | ".join(p_parts))
      return "\n".join(lines)

  def render_grades():
      grades_col.controls.clear()
      if not state["subject_marks"]:
          grades_col.controls.append(
              ft.Container(
                  padding=20,
                  border_radius=14,
                  bgcolor=ft.Colors.SURFACE_CONTAINER,
                  content=ft.Text("Оценки появятся после входа (профиль сверху → Настройки и токен).", size=13, color=ft.Colors.OUTLINE),
              )
          )
          calc_subj_dd.options = []
          return

      # Обновляем список предметов в калькуляторе
      subj_names = []
      avgs = []
      for item in state["subject_marks"]:
          subj = item.get("subject_name", "Предмет")
          periods = item.get("periods") or []
          valid_periods = [p for p in periods if isinstance(p, dict) and (p.get("marks") or p.get("value"))]
          if not valid_periods:
              continue
          subj_names.append(subj)

          period_blocks = []
          for p in valid_periods:
              p_title = p.get("title", "Триместр")
              raw_avg = p.get("avg_five") or p.get("value") or ""
              try:
                  avgs.append(float(str(raw_avg).replace(",", ".")))
              except Exception:
                  pass
              trend_ru = format_trend_ru(p.get("dynamic", ""))
              marks = p.get("marks") or []
              chips = [
                  build_grade_chip(m.get("value", ""), m.get("weight", 1))
                  for m in marks
                  if isinstance(m, dict)
              ]

              period_blocks.append(
                  ft.Column(
                      spacing=4,
                      controls=[
                          ft.Row(
                              alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                              controls=[
                                  ft.Text(p_title, size=11, color=ft.Colors.OUTLINE),
                                  ft.Text(f"Ср. балл: {raw_avg} ({trend_ru})", size=11, weight=ft.FontWeight.BOLD),
                              ],
                          ),
                          ft.Row(wrap=True, spacing=5, run_spacing=5, controls=chips),
                      ],
                  )
              )

          grades_col.controls.append(
              ft.Container(
                  padding=12,
                  border_radius=14,
                  bgcolor=ft.Colors.SURFACE_CONTAINER,
                  content=ft.Column(
                      spacing=8,
                      controls=[
                          ft.Text(subj, size=14, weight=ft.FontWeight.BOLD),
                          *period_blocks,
                      ],
                  ),
              )
          )

      calc_subj_dd.options = [ft.dropdown.Option(n) for n in subj_names]
      if subj_names and not calc_state["selected_subj"]:
          calc_subj_dd.value = subj_names[0]
          on_subj_change(None)

      if avgs:
          avg_all = round(sum(avgs) / len(avgs), 2)
          gpa_label.value = f"Общий ср. балл: {avg_all}"
          try:
            rating_place_txt.value = str(avg_all)
            rating_detail.value = (
                f"Локальный средний по предметам: {avg_all}. "
                "Место в классе (как «19» в МЭШ) появится после подключения API рейтинга; "
                "сейчас сверяй с school.mos.ru → Оценки → Рейтинг."
            )
          except Exception:
            pass

  def request_study_plan(e):
      summary = build_marks_summary_text()
      prompt = (
          f"{summary}\n\n"
          "Составь краткий и конкретный план по учёбе на ближайшие 2 недели: "
          "какие предметы исправить в первую очередь и сколько четвёрок/пятёрок нужно."
      )
      ask_ai_async(prompt, "Учебный план")

  calc_card = ft.Container(
      padding=12,
      border_radius=14,
      bgcolor=ft.Colors.SURFACE_CONTAINER,
      border=ft.Border.all(1, ft.Colors.PRIMARY),
      content=ft.Column(
          spacing=8,
          controls=[
              ft.Row(
                  spacing=6,
                  controls=[
                      ft.Icon(ft.Icons.CALCULATE, size=18, color=ft.Colors.PRIMARY),
                      ft.Text("Калькулятор и матрица исходов", size=14, weight=ft.FontWeight.BOLD),
                  ],
              ),
              calc_subj_dd,
              ft.Row(spacing=8, controls=[target_dd, calc_avg_text]),
              calc_result_text,
              ft.Divider(height=1),
              ft.Text("Песочница (нажми на оценку, чтобы убрать)", size=12, color=ft.Colors.OUTLINE),
              sandbox_chips_row,
              ft.Row(
                  spacing=6,
                  controls=[
                      add_mark_dd,
                      add_weight_dd,
                      ft.FilledTonalButton(
                          content=ft.Text("Добавить", size=11),
                          icon=ft.Icons.ADD,
                          on_click=on_add_sandbox,
                      ),
                      ft.OutlinedButton(
                          content=ft.Text("Очистить", size=11),
                          on_click=on_clear_sandbox,
                      ),
                  ],
              ),
          ],
      ),
  )

  def set_grades_mode(mode: str):
    state["grades_mode"] = mode
    # показать/скрыть блоки
    try:
      grades_col.visible = mode in ("current", "finals")
      calc_card.visible = mode == "sandbox"
      rating_panel.visible = mode == "rating"
      for b, m in (
          (btn_g_current, "current"),
          (btn_g_finals, "finals"),
          (btn_g_rating, "rating"),
          (btn_g_sandbox, "sandbox"),
      ):
        b.style = ft.ButtonStyle(
            bgcolor=ft.Colors.PRIMARY if state["grades_mode"] == m else ft.Colors.TRANSPARENT,
            color=ft.Colors.ON_PRIMARY if state["grades_mode"] == m else None,
        )
    except Exception:
      pass
    render_grades()
    page.update()

  btn_g_current = ft.TextButton(content=ft.Text("Текущие", size=12), on_click=lambda e: set_grades_mode("current"))
  btn_g_finals = ft.TextButton(content=ft.Text("Итоговые", size=12), on_click=lambda e: set_grades_mode("finals"))
  btn_g_rating = ft.TextButton(content=ft.Text("Рейтинг", size=12), on_click=lambda e: set_grades_mode("rating"))
  btn_g_sandbox = ft.TextButton(content=ft.Text("Песочница", size=12), on_click=lambda e: set_grades_mode("sandbox"))

  rating_place_txt = ft.Text("—", size=28, weight=ft.FontWeight.BOLD)
  rating_detail = ft.Text(
      "Как в МЭШ: место в классе. Полный список одноклассников API пока не отдаёт — "
      "сверяй с разделом «Оценки → Рейтинг» на school.mos.ru.",
      size=12,
      color=ft.Colors.OUTLINE,
  )
  rating_panel = ft.Container(
      visible=False,
      padding=14,
      border_radius=14,
      bgcolor=ft.Colors.SURFACE_CONTAINER,
      content=ft.Column(
          spacing=8,
          controls=[
              ft.Text("Рейтинг в классе", size=15, weight=ft.FontWeight.BOLD),
              ft.Container(
                  padding=16,
                  border_radius=80,
                  bgcolor=ft.Colors.PRIMARY_CONTAINER,
                  content=rating_place_txt,
              ),
              rating_detail,
          ],
      ),
  )

  grades_view = ft.Column(
      scroll=ft.ScrollMode.AUTO,
      expand=True,
      spacing=10,
      controls=[
          ft.Container(
              padding=10,
              border_radius=14,
              bgcolor=ft.Colors.SURFACE_CONTAINER,
              content=ft.Column(
                  spacing=8,
                  controls=[
                      gpa_label,
                      ft.Row(
                          spacing=4,
                          wrap=True,
                          controls=[btn_g_current, btn_g_finals, btn_g_rating, btn_g_sandbox],
                      ),
                      ft.Row(
                          spacing=8,
                          controls=[
                              ft.FilledTonalButton(
                                  content=ft.Text("План от ИИ", size=12),
                                  icon=ft.Icons.PSYCHOLOGY,
                                  on_click=request_study_plan,
                              ),
                              ft.OutlinedButton(
                                  content=ft.Text("Сводка", size=12),
                                  icon=ft.Icons.COPY,
                                  on_click=lambda e: do_copy(build_marks_summary_text(), "Сводка оценок скопирована!"),
                              ),
                          ],
                      ),
                  ],
              ),
          ),
          rating_panel,
          calc_card,
          grades_col,
      ],
  )
  calc_card.visible = False
  try:
    btn_g_current.style = ft.ButtonStyle(bgcolor=ft.Colors.PRIMARY, color=ft.Colors.ON_PRIMARY)
  except Exception:
    pass

  # --- ВКЛАДКА 4: ВХОД И НАСТРОЙКИ ---
  token_field = ft.TextField(
      label="Токен МЭШ (aupd_token)",
      value=load_saved(TOKEN_FILE),
      password=True,
      can_reveal_password=True,
      dense=True,
  )
  gemini_field = ft.TextField(
      label="API-ключ Gemini",
      value=load_saved(GEMINI_KEY_FILE),
      password=True,
      can_reveal_password=True,
      dense=True,
  )
  proxy_field = ft.TextField(
      label="Прокси для Gemini (http://ip:port)",
      value=load_saved(PROXY_FILE),
      dense=True,
  )
  auth_status = ft.Text("Статус: не авторизован", size=12, color=ft.Colors.OUTLINE)

  def on_find_proxy(e):
    auth_status.value = "⏳ Ищем живой прокси США/Европы..."
    page.update()

    def worker():
      found = find_working_proxy()
      if found:
        proxy_field.value = found
        save_to_file(PROXY_FILE, found)
        if gemini_field.value.strip():
          state["gemini"] = GeminiDirectClient(gemini_field.value.strip(), found)
        auth_status.value = f"✅ Найден прокси: {found}"
      else:
        auth_status.value = "⚠️ Прокси не ответили, используйте кнопку «Копировать»."
      page.update()

    threading.Thread(target=worker, daemon=True).start()

  def on_clear_proxy(e):
    proxy_field.value = ""
    save_to_file(PROXY_FILE, "")
    if gemini_field.value.strip():
      state["gemini"] = GeminiDirectClient(gemini_field.value.strip(), "")
    auth_status.value = "Прокси очищен."
    page.update()

  def unlock_app(offline: bool = False):
    """После успешного входа / офлайн-кэша — открыть дневник."""
    state["unlocked"] = True
    try:
      page.navigation_bar.visible = True
      header_bar.visible = True
    except Exception:
      pass
    tab_container.content = lessons_view
    try:
      page.navigation_bar.selected_index = 0
    except Exception:
      pass
    if offline:
      student_sub_txt.value = (student_sub_txt.value or "МЭШ") + " · офлайн"
    page.update()
    check_control_reminders()

  def apply_offline_cache() -> bool:
    sched, s_at = cache_load(CACHE_SCHEDULE)
    hws, h_at = cache_load(CACHE_HOMEWORKS)
    marks, m_at = cache_load(CACHE_MARKS)
    visits, _ = cache_load(CACHE_VISITS)
    prof, _ = cache_load(CACHE_PROFILE)
    if not sched and not hws:
      return False
    if isinstance(sched, dict):
      state["week_schedule"] = sched
      state["control_dates"] = {
          d for d, lessons in sched.items()
          if isinstance(lessons, list) and any(is_control_work(x) for x in lessons if isinstance(x, dict))
      }
    if isinstance(hws, list):
      state["homeworks"] = hws
    if isinstance(marks, list):
      state["subject_marks"] = marks
    if isinstance(visits, list):
      state["visits"] = visits
    if isinstance(prof, dict):
      student_name_txt.value = prof.get("name") or student_name_txt.value
      student_sub_txt.value = prof.get("sub") or "МЭШ · офлайн-кэш"
    when = s_at or h_at or m_at or "?"
    auth_status.value = f"📦 Офлайн-режим (кэш от {when})"
    render_week_strip()
    render_birthdays()
    render_day_lessons()
    render_homeworks()
    render_grades()
    try:
      render_attendance()
    except Exception:
      pass
    return True

  def persist_all_cache():
    cache_save(CACHE_SCHEDULE, state.get("week_schedule") or {})
    cache_save(CACHE_HOMEWORKS, state.get("homeworks") or [])
    cache_save(CACHE_MARKS, state.get("subject_marks") or [])
    cache_save(CACHE_VISITS, state.get("visits") or [])
    cache_save(CACHE_PROFILE, {
        "name": student_name_txt.value,
        "sub": student_sub_txt.value,
    })
    # контрольные для пушей
    controls = []
    for d_iso, lessons in (state.get("week_schedule") or {}).items():
      if not isinstance(lessons, list):
        continue
      for les in lessons:
        if isinstance(les, dict) and is_control_work(les):
          controls.append({
              "date": d_iso,
              "subject": les.get("subject_name", ""),
              "topic": les.get("topic") or les.get("homework") or "",
          })
    cache_save(CACHE_CONTROLS, controls)

  def check_control_reminders():
    """Напоминания за 7 / 3 / 1 день до контрольной."""
    today = datetime.date.today()
    found = []
    # из кэша недели + сохранённых controls
    sources = []
    for d_iso, lessons in (state.get("week_schedule") or {}).items():
      if isinstance(lessons, list):
        for les in lessons:
          if isinstance(les, dict) and is_control_work(les):
            sources.append((d_iso, les.get("subject_name", ""), les.get("topic") or les.get("homework") or ""))
    cdata, _ = cache_load(CACHE_CONTROLS)
    if isinstance(cdata, list):
      for c in cdata:
        if isinstance(c, dict) and c.get("date"):
          sources.append((c["date"], c.get("subject", ""), c.get("topic", "")))

    seen = set()
    for d_iso, subj, topic in sources:
      key = (d_iso, subj)
      if key in seen:
        continue
      seen.add(key)
      try:
        d = datetime.date.fromisoformat(str(d_iso)[:10])
      except Exception:
        continue
      days_left = (d - today).days
      if 0 <= days_left <= 7:
        label = "сегодня" if days_left == 0 else ("завтра" if days_left == 1 else f"через {days_left} дн.")
        line = f"🔥 {subj} — {label} ({d.strftime('%d.%m')})"
        if topic:
          line += f" · {str(topic)[:60]}"
        found.append((days_left, line, subj, topic, d))

    found.sort(key=lambda x: x[0])
    if not found:
      return

    # баннер в шапке уроков
    try:
      control_banner.visible = True
      control_banner.content = ft.Container(
          padding=12,
          border_radius=12,
          bgcolor=ft.Colors.RED_900,
          border=ft.Border.all(1, ft.Colors.RED_400),
          content=ft.Column(
              spacing=4,
              controls=[
                  ft.Text("Контрольные (напоминание)", size=13, weight=ft.FontWeight.BOLD, color=ft.Colors.RED_100),
                  *[ft.Text(x[1], size=12, color=ft.Colors.RED_100) for x in found[:5]],
              ],
          ),
      )
    except Exception:
      pass

    # Windows toast за 7, 3, 1 день
    for days_left, line, subj, topic, d in found:
      if days_left in (0, 1, 3, 7):
        notify_windows(
            f"Контрольная: {subj}",
            f"{'Сегодня' if days_left == 0 else ('Завтра' if days_left == 1 else f'Через {days_left} дн.')} · {topic or 'тема не указана'}",
        )
        break  # одно системное за запуск

  def on_login_click(e=None):
    tok = token_field.value.strip()
    gem = gemini_field.value.strip()
    prx = proxy_field.value.strip()

    if not tok:
      show_snack("Сначала токен после входа на mos.ru!", is_error=True)
      return

    save_to_file(TOKEN_FILE, tok)
    save_to_file(GEMINI_KEY_FILE, gem)
    save_to_file(PROXY_FILE, prx)

    if gem:
      state["gemini"] = GeminiDirectClient(gem, prx)

    auth_status.value = "⏳ Загружаем дневник..."
    page.update()

    try:
      mesh = MeshClient(tok)
      mesh.login_and_load_profile()
      state["mesh"] = mesh
      student_name_txt.value = mesh.student_name
      student_sub_txt.value = f"МЭШ Дневник {mesh.class_name}".strip()

      load_week_data(force=True, background=False)
      try:
        state["birthdays"] = mesh.get_classmates_birthdays()
      except Exception:
        state["birthdays"] = []
      try:
        state["homeworks"] = mesh.get_homeworks()
      except Exception:
        state["homeworks"] = state.get("homeworks") or []
      try:
        state["subject_marks"] = mesh.get_subject_marks()
      except Exception:
        state["subject_marks"] = state.get("subject_marks") or []
      try:
        state["visits"] = mesh.get_visits(21)
      except Exception:
        state["visits"] = state.get("visits") or []

      persist_all_cache()

      render_week_strip()
      render_birthdays()
      render_day_lessons()
      render_homeworks()
      render_grades()
      render_attendance()

      auth_status.value = f"✅ Вход: {mesh.student_name}"
      show_snack("Дневник обновлён · кэш сохранён")
      unlock_app(offline=False)
    except Exception as ex:
      # МЭШ лёг — поднимаем офлайн
      if apply_offline_cache():
        auth_status.value = f"⚠️ МЭШ недоступен ({ex}). Открыт офлайн-кэш."
        show_snack("МЭШ недоступен — работаем из кэша", is_error=True)
        unlock_app(offline=True)
      else:
        auth_status.value = f"❌ Ошибка: {ex}"
        show_snack(f"Ошибка: {ex}. Кэша ещё нет — зайди, когда МЭШ жив.", is_error=True)
    page.update()

  def open_mesh_login(e=None):
    open_in_browser(MESH_LOGIN_URL)
    show_snack("school.mos.ru открыт — войди через mos.ru. После входа вернись и вставь токен.")

  def open_mesh_callback_help(e=None):
    open_in_browser(MESH_AUTH_CALLBACK)
    show_snack("Страница callback МЭШ. Обычно попадаешь сюда уже после логина mos.ru.")

  def paste_token_from_clipboard(e=None):
    try:
      clip = page.get_clipboard()
      if clip:
        cleaned = str(clip).strip()
        if cleaned.lower().startswith("bearer "):
          cleaned = cleaned[7:].strip()
        # вытащить токен из случайно скопированного cookie/header
        m = re.search(r"(?:Auth-Token|aupd_token|authorization)[=:\s]+([A-Za-z0-9._\-]{20,})", cleaned, re.I)
        if m:
          cleaned = m.group(1)
        token_field.value = cleaned
        page.update()
        show_snack("Токен вставлен из буфера")
      else:
        show_snack("Буфер пуст", is_error=True)
    except Exception as ex:
      show_snack(f"Не удалось прочитать буфер: {ex}", is_error=True)

  lock_pass_field = ft.TextField(label="Пароль приложения", password=True, can_reveal_password=True, dense=True)
  lock_pass2_field = ft.TextField(label="Повтор пароля", password=True, can_reveal_password=True, dense=True)
  lock_status = ft.Text(
      "Пароль на вход в мод: " + ("установлен" if app_lock_is_set() else "не задан"),
      size=11,
      color=ft.Colors.OUTLINE,
  )

  def save_app_password(e=None):
    p1 = (lock_pass_field.value or "").strip()
    p2 = (lock_pass2_field.value or "").strip()
    if len(p1) < 4:
      show_snack("Минимум 4 символа", is_error=True)
      return
    if p1 != p2:
      show_snack("Пароли не совпадают", is_error=True)
      return
    app_lock_set(p1)
    lock_pass_field.value = ""
    lock_pass2_field.value = ""
    lock_status.value = "Пароль на вход в мод: установлен"
    show_snack("Пароль приложения сохранён")
    page.update()

  def remove_app_password(e=None):
    app_lock_clear()
    lock_status.value = "Пароль на вход в мод: не задан"
    show_snack("Пароль приложения снят")
    page.update()

  token_help = ft.Container(
      padding=12,
      border_radius=12,
      bgcolor=ft.Colors.SURFACE_CONTAINER_LOW,
      content=ft.Column(
          spacing=6,
          controls=[
              ft.Text("Подключение дневника МЭШ (mos.ru)", size=13, weight=ft.FontWeight.BOLD),
              ft.Text(
                  "Регистрация ученика — только на mos.ru / school.mos.ru. "
                  "Мод не создаёт отдельный аккаунт и не просит пароль портала.\n\n"
                  "Схема входа:\n"
                  "1) «Открыть school.mos.ru» → вход через mos.ru (как в браузере).\n"
                  "2) После успеха часто редирект на /auth/callback — дневник уже в сессии.\n"
                  "3) F12 → Network → запрос к school.mos.ru/api/… → Auth-Token.\n"
                  "4) Вставь токен сюда → «Сохранить и обновить».\n\n"
                  "Автоматически «вытянуть куки» из Chrome/Edge без твоего действия браузеры не отдают "
                  "(защита). Токен = безопасный способ дать моду доступ к API.\n\n"
                  "Структура МЭШ (mobile web): Расписание · Задания · Оценки · Учёба · Школа. "
                  "ЦДЗ открываются на uchebnik.mos.ru (app_player / exam/challenge).",
                  size=11,
                  color=ft.Colors.OUTLINE,
              ),
              ft.Row(
                  spacing=8,
                  wrap=True,
                  controls=[
                      ft.FilledButton(
                          content=ft.Text("Войти на school.mos.ru", size=11),
                          icon=ft.Icons.LOGIN,
                          on_click=open_mesh_login,
                      ),
                      ft.OutlinedButton(
                          content=ft.Text("auth/callback", size=11),
                          icon=ft.Icons.LINK,
                          on_click=open_mesh_callback_help,
                      ),
                      ft.OutlinedButton(
                          content=ft.Text("Вставить токен", size=11),
                          icon=ft.Icons.CONTENT_PASTE,
                          on_click=paste_token_from_clipboard,
                      ),
                  ],
              ),
          ],
      ),
  )

  app_lock_panel = ft.Container(
      padding=12,
      border_radius=12,
      bgcolor=ft.Colors.SURFACE_CONTAINER,
      content=ft.Column(
          spacing=8,
          controls=[
              ft.Text("Пароль на вход в приложение", size=13, weight=ft.FontWeight.BOLD),
              ft.Text(
                  "Это пароль только на запуск мода (не пароль mos.ru). "
                  "Если задан — без него дневник не откроется.",
                  size=11,
                  color=ft.Colors.OUTLINE,
              ),
              lock_pass_field,
              lock_pass2_field,
              lock_status,
              ft.Row(
                  spacing=8,
                  controls=[
                      ft.FilledTonalButton(content=ft.Text("Установить", size=11), on_click=save_app_password),
                      ft.TextButton(content=ft.Text("Снять пароль", size=11), on_click=remove_app_password),
                  ],
              ),
          ],
      ),
  )

  auth_view = ft.Column(
      scroll=ft.ScrollMode.AUTO,
      expand=True,
      spacing=10,
      controls=[
          token_help,
          app_lock_panel,
          ft.Container(
              padding=14,
              border_radius=14,
              bgcolor=ft.Colors.SURFACE_CONTAINER,
              content=ft.Column(
                  spacing=10,
                  controls=[
                      ft.Text("Настройки аккаунта и ИИ", size=15, weight=ft.FontWeight.BOLD),
                      auth_status,
                      token_field,
                      gemini_field,
                      proxy_field,
                      ft.Row(
                          spacing=8,
                          controls=[
                              ft.OutlinedButton(
                                  content=ft.Text("Найти прокси", size=11),
                                  icon=ft.Icons.SEARCH,
                                  on_click=on_find_proxy,
                              ),
                              ft.OutlinedButton(
                                  content=ft.Text("Без прокси", size=11),
                                  on_click=on_clear_proxy,
                              ),
                              ft.OutlinedButton(
                                  content=ft.Text("Аватарка", size=11),
                                  icon=ft.Icons.IMAGE,
                                  on_click=on_change_avatar,
                              ),
                          ],
                      ),
                      ft.FilledButton(
                          content=ft.Text("Сохранить и обновить дневник"),
                          icon=ft.Icons.LOGIN,
                          on_click=on_login_click,
                      ),
                  ],
              ),
          ),
      ],
  )

  # --- ВКЛАДКА: ТЕСТ (куки ЦДЗ + поиск + Gemini) ---
  test_cookie_field = ft.TextField(
      label="Куки / сессия теста (Cookie header)",
      value=load_saved(TEST_COOKIE_FILE),
      multiline=True,
      min_lines=2,
      max_lines=4,
      dense=True,
  )
  test_question_field = ft.TextField(
      label="Текст вопроса или всего задания",
      multiline=True,
      min_lines=4,
      max_lines=10,
      dense=True,
  )
  test_search_field = ft.TextField(
      label="Быстрый поиск",
      dense=True,
      expand=True,
      prefix_icon=ft.Icons.SEARCH,
  )
  test_status = ft.Text("", size=12, color=ft.Colors.OUTLINE)

  def save_test_cookies(e=None):
    save_to_file(TEST_COOKIE_FILE, test_cookie_field.value or "")
    show_snack("Куки теста сохранены локально")

  def paste_test_cookies(e=None):
    try:
      clip = page.get_clipboard()
      if clip:
        test_cookie_field.value = str(clip).strip()
        page.update()
        show_snack("Вставлено из буфера")
      else:
        show_snack("Буфер пуст", is_error=True)
    except Exception as ex:
      show_snack(str(ex), is_error=True)

  def test_google_search(e=None):
    q = (test_search_field.value or test_question_field.value or "").strip()
    if not q:
      show_snack("Введи вопрос или текст в поиск", is_error=True)
      return
    open_in_browser(google_search_url(q))
    show_snack("Открыл Google")

  def test_gemini_solve(e=None):
    q = (test_question_field.value or "").strip()
    if not q:
      show_snack("Вставь текст вопроса / задания", is_error=True)
      return
    if not state.get("gemini"):
      show_snack("Сначала укажи ключ Gemini в настройках (профиль → настройки)", is_error=True)
      return
    prompt = (
        "Ты помогаешь ученику разобрать школьный тест/ЦДЗ. "
        "Дай краткие правильные ответы с пояснением по пунктам. "
        "Если это варианты — укажи букву/номер.\n\n"
        f"Задание:\n{q}"
    )
    ask_ai_async(prompt, "Тест / ЦДЗ")

  def test_copy_answers(e=None):
    # копируем то, что сейчас в блоке ИИ
    try:
      val = ai_output_md.value or ""
      if val:
        do_copy(val, "Ответ ИИ скопирован")
      else:
        show_snack("Сначала нажми «Робот — найти ответ»", is_error=True)
    except Exception:
      show_snack("Нечего копировать", is_error=True)

  def open_uchebnik(e=None):
    open_in_browser("https://uchebnik.mos.ru/")
    show_snack("Открыл uchebnik.mos.ru — зайди в тест, как обычно")

  test_view = ft.Column(
      scroll=ft.ScrollMode.AUTO,
      expand=True,
      spacing=10,
      controls=[
          ft.Row(
              spacing=6,
              controls=[
                  ft.Icon(ft.Icons.QUIZ_OUTLINED, color=ft.Colors.PRIMARY),
                  ft.Text("Тест / ЦДЗ", size=16, weight=ft.FontWeight.BOLD, expand=True),
                  ft.IconButton(icon=ft.Icons.SEARCH, tooltip="Гуглить", on_click=test_google_search),
                  ft.IconButton(icon=ft.Icons.SMART_TOY_OUTLINED, tooltip="Gemini — найти ответ", on_click=test_gemini_solve),
                  ft.IconButton(icon=ft.Icons.CONTENT_COPY, tooltip="Копировать ответ ИИ", on_click=test_copy_answers),
              ],
          ),
          ft.Container(
              padding=12,
              border_radius=12,
              bgcolor=ft.Colors.SURFACE_CONTAINER_LOW,
              content=ft.Column(
                  spacing=6,
                  controls=[
                      ft.Text("Как взять куки теста", size=13, weight=ft.FontWeight.BOLD),
                      ft.Text(
                          "1) Открой тест в браузере (кнопка ниже или из ДЗ в МЭШ → Перейти).\n"
                          "2) Дождись загрузки страницы uchebnik.mos.ru (app_player или exam/challenge).\n"
                          "3) F12 → Application (Приложение) → Cookies → uchebnik.mos.ru\n"
                          "   либо F12 → Network → любой запрос → Request Headers → строка Cookie.\n"
                          "4) Скопируй всю строку Cookie и вставь сюда (или «Из буфера»).\n"
                          "5) Текст вопроса скопируй с экрана теста в поле ниже → лупа (Google) или робот (Gemini).\n\n"
                          "Куки нужны, если позже добавим прямую подгрузку; сейчас главное — "
                          "вставить вопрос и получить ответ у нас, без обязательного ухода из мода.",
                          size=11,
                          color=ft.Colors.OUTLINE,
                      ),
                      ft.Row(
                          spacing=8,
                          wrap=True,
                          controls=[
                              ft.FilledTonalButton(
                                  content=ft.Text("Открыть uchebnik.mos.ru", size=11),
                                  icon=ft.Icons.OPEN_IN_BROWSER,
                                  on_click=open_uchebnik,
                              ),
                              ft.OutlinedButton(
                                  content=ft.Text("Из буфера", size=11),
                                  icon=ft.Icons.CONTENT_PASTE,
                                  on_click=paste_test_cookies,
                              ),
                              ft.OutlinedButton(
                                  content=ft.Text("Сохранить куки", size=11),
                                  icon=ft.Icons.SAVE,
                                  on_click=save_test_cookies,
                              ),
                          ],
                      ),
                  ],
              ),
          ),
          test_cookie_field,
          ft.Row(spacing=8, controls=[test_search_field, ft.IconButton(icon=ft.Icons.SEARCH, on_click=test_google_search)]),
          test_question_field,
          ft.Row(
              spacing=8,
              wrap=True,
              controls=[
                  ft.FilledButton(
                      content=ft.Text("Робот — найти ответ", size=12),
                      icon=ft.Icons.SMART_TOY,
                      on_click=test_gemini_solve,
                  ),
                  ft.FilledTonalButton(
                      content=ft.Text("Гуглить вопрос", size=12),
                      icon=ft.Icons.SEARCH,
                      on_click=test_google_search,
                  ),
                  ft.OutlinedButton(
                      content=ft.Text("Копировать ответ", size=12),
                      icon=ft.Icons.COPY,
                      on_click=test_copy_answers,
                  ),
              ],
          ),
          test_status,
          ft.Text(
              "Ответ Gemini появится в карточке ИИ сверху. Скопируй и вставь в тест в браузере.",
              size=11,
              color=ft.Colors.OUTLINE,
          ),
      ],
  )

  # --- ПОСЕЩАЕМОСТЬ (Школа → Посещаемость) ---
  attend_list = ft.Column(spacing=8)
  attend_summary = ft.Text("", size=13, weight=ft.FontWeight.BOLD)
  attend_status = ft.Text("", size=11, color=ft.Colors.OUTLINE)

  def render_attendance():
    attend_list.controls.clear()
    visits = state.get("visits") or []
    today_iso = datetime.date.today().isoformat()
    days_with_in = 0
    unexcused = 0
    late_hint = 0
    for day in visits:
      if not isinstance(day, dict):
        continue
      if day.get("unexcused"):
        unexcused += 1
      vs = day.get("visits") or []
      if any(v.get("in") for v in vs if isinstance(v, dict)):
        days_with_in += 1
        for v in vs:
          inn = parse_hhmm(v.get("in") or "")
          if inn is not None and inn > 8 * 60 + 40:
            late_hint += 1
            break

    attend_summary.value = (
        f"За ~3 недели: дней с входом {days_with_in}"
        + (f" · пропусков без уведомления {unexcused}" if unexcused else "")
        + (f" · поздних входов ~{late_hint}" if late_hint else "")
    )

    if not visits:
      attend_list.controls.append(
          ft.Container(
              padding=16,
              border_radius=14,
              bgcolor=ft.Colors.SURFACE_CONTAINER,
              content=ft.Text(
                  "Нет данных посещаемости. Обнови дневник (токен) — подтянем входы/выходы с турникетов.",
                  size=13,
                  color=ft.Colors.OUTLINE,
              ),
          )
      )
      return

    # Сегодня сверху отдельно
    today_day = next((d for d in visits if str(d.get("date", ""))[:10] == today_iso), None)
    other = [d for d in visits if str(d.get("date", ""))[:10] != today_iso]

    def day_card(day: dict, highlight: bool = False):
      d_str = str(day.get("date") or "")[:10]
      try:
        d = datetime.date.fromisoformat(d_str)
        title = f"{DAYS_SHORT[d.weekday()]}, {d.day:02d}.{d.month:02d}.{d.year}"
        if d_str == today_iso:
          title = f"Сегодня · {title}"
      except Exception:
        title = d_str or "День"

      rows = []
      vs = day.get("visits") or []
      if not vs:
        rows.append(
            ft.Row(
                alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                controls=[
                    ft.Column(
                        spacing=2,
                        controls=[
                            ft.Text("—", size=16, weight=ft.FontWeight.BOLD, color=ft.Colors.ERROR),
                            ft.Text("Вход", size=11, color=ft.Colors.OUTLINE),
                        ],
                    ),
                    ft.Column(
                        spacing=2,
                        horizontal_alignment=ft.CrossAxisAlignment.END,
                        controls=[
                            ft.Text("—", size=16, weight=ft.FontWeight.BOLD, color=ft.Colors.ERROR),
                            ft.Text("Выход", size=11, color=ft.Colors.OUTLINE),
                        ],
                    ),
                ],
            )
        )
      else:
        for v in vs:
          inn = v.get("in") or "—"
          outt = v.get("out") or "—"
          # длительность, если оба есть
          dur = ""
          im, om = parse_hhmm(inn if inn != "—" else ""), parse_hhmm(outt if outt != "—" else "")
          if im is not None and om is not None and om >= im:
            mins = om - im
            dur = f"{mins // 60} ч. {mins % 60} мин." if mins >= 60 else f"{mins} мин."
          rows.append(
              ft.Row(
                  alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                  controls=[
                      ft.Column(
                          spacing=2,
                          controls=[
                              ft.Text(
                                  f"{inn} →" if inn != "—" else "—",
                                  size=15,
                                  weight=ft.FontWeight.BOLD,
                                  color=ft.Colors.GREEN_300 if inn != "—" else ft.Colors.ERROR,
                              ),
                              ft.Text("Вход в школу", size=11, color=ft.Colors.OUTLINE),
                          ],
                      ),
                      ft.Column(
                          spacing=2,
                          horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                          controls=[
                              ft.Container(
                                  padding=ft.Padding.symmetric(horizontal=8, vertical=2),
                                  border_radius=8,
                                  bgcolor=ft.Colors.SURFACE_CONTAINER_HIGHEST,
                                  content=ft.Text(dur or "·", size=11, color=ft.Colors.OUTLINE),
                              )
                              if dur
                              else ft.Text(""),
                          ],
                      ),
                      ft.Column(
                          spacing=2,
                          horizontal_alignment=ft.CrossAxisAlignment.END,
                          controls=[
                              ft.Text(
                                  f"← {outt}" if outt != "—" else "—",
                                  size=15,
                                  weight=ft.FontWeight.BOLD,
                                  color=ft.Colors.PRIMARY if outt != "—" else ft.Colors.ERROR,
                              ),
                              ft.Text("Выход из школы", size=11, color=ft.Colors.OUTLINE),
                          ],
                      ),
                  ],
              )
          )

      badges = []
      if day.get("unexcused"):
        badges.append(
            ft.Container(
                padding=ft.Padding.symmetric(horizontal=8, vertical=4),
                border_radius=8,
                bgcolor=ft.Colors.ERROR_CONTAINER,
                content=ft.Text("Пропуск без уведомления", size=11, color=ft.Colors.ON_ERROR_CONTAINER),
            )
        )
      note = (day.get("note") or "").strip()
      if note and not day.get("unexcused"):
        badges.append(ft.Text(note, size=11, color=ft.Colors.OUTLINE))

      return ft.Container(
          padding=14,
          border_radius=16,
          bgcolor=ft.Colors.PRIMARY_CONTAINER if highlight else ft.Colors.SURFACE_CONTAINER,
          border=ft.Border.all(1, ft.Colors.PRIMARY if highlight else ft.Colors.OUTLINE_VARIANT),
          content=ft.Column(
              spacing=10,
              controls=[
                  ft.Text(title, size=14, weight=ft.FontWeight.BOLD),
                  *rows,
                  *badges,
              ],
          ),
      )

    if today_day:
      attend_list.controls.append(day_card(today_day, highlight=True))
    for d in other[:18]:
      attend_list.controls.append(day_card(d))

  def refresh_attendance(e=None):
    mesh = state.get("mesh")
    if not mesh:
      show_snack("Сначала войди", is_error=True)
      return
    attend_status.value = "Обновляю…"
    page.update()
    try:
      state["visits"] = mesh.get_visits(28)
      cache_save(CACHE_VISITS, state["visits"])
      render_attendance()
      attend_status.value = f"Обновлено · {len(state['visits'])} дн."
      show_snack("Посещаемость обновлена")
    except Exception as ex:
      attend_status.value = str(ex)
      show_snack(f"Ошибка: {ex}", is_error=True)
    page.update()

  attendance_view = ft.Column(
      scroll=ft.ScrollMode.AUTO,
      expand=True,
      spacing=10,
      controls=[
          ft.Row(
              alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
              controls=[
                  ft.Row(
                      spacing=8,
                      controls=[
                          ft.Icon(ft.Icons.HOW_TO_REG_OUTLINED, color=ft.Colors.PRIMARY),
                          ft.Text("Посещаемость", size=16, weight=ft.FontWeight.BOLD),
                      ],
                  ),
                  ft.IconButton(icon=ft.Icons.REFRESH, tooltip="Обновить", on_click=refresh_attendance),
              ],
          ),
          ft.Container(
              padding=12,
              border_radius=14,
              bgcolor=ft.Colors.SURFACE_CONTAINER_HIGH,
              content=ft.Column(
                  spacing=4,
                  controls=[
                      attend_summary,
                      ft.Text(
                          "Вход/выход с турникетов · удобный список, сегодня сверху, длительность в школе",
                          size=11,
                          color=ft.Colors.OUTLINE,
                      ),
                      attend_status,
                  ],
              ),
          ),
          attend_list,
      ],
  )

  # --- ОСНОВНОЙ КОНТЕЙНЕР И НАВИГАЦИЯ ---
  # До входа — только экран подключения (регистрация/токен через mos.ru)
  tab_container = ft.Container(content=auth_view, expand=True)

  def on_nav(e):
    if not state.get("unlocked"):
      tab_container.content = auth_view
      page.update()
      show_snack("Сначала заверши вход через mos.ru", is_error=True)
      return
    idx = e.control.selected_index
    if idx == 0:
      tab_container.content = lessons_view
    elif idx == 1:
      tab_container.content = hw_view
    elif idx == 2:
      tab_container.content = test_view
    elif idx == 3:
      tab_container.content = grades_view
    else:
      render_attendance()
      tab_container.content = attendance_view
    page.update()

  page.navigation_bar = ft.NavigationBar(
      selected_index=0,
      visible=False,
      on_change=on_nav,
      destinations=[
          ft.NavigationBarDestination(icon=ft.Icons.CALENDAR_TODAY_OUTLINED, selected_icon=ft.Icons.CALENDAR_TODAY, label="Уроки"),
          ft.NavigationBarDestination(icon=ft.Icons.ASSIGNMENT_OUTLINED, selected_icon=ft.Icons.ASSIGNMENT, label="Задания"),
          ft.NavigationBarDestination(icon=ft.Icons.QUIZ_OUTLINED, selected_icon=ft.Icons.QUIZ, label="Тест"),
          ft.NavigationBarDestination(icon=ft.Icons.GRADE_OUTLINED, selected_icon=ft.Icons.GRADE, label="Оценки"),
          ft.NavigationBarDestination(icon=ft.Icons.HOW_TO_REG_OUTLINED, selected_icon=ft.Icons.HOW_TO_REG, label="Входы"),
      ],
  )

  header_bar.visible = False

  render_week_strip()
  render_birthdays()
  render_day_lessons()
  render_homeworks()
  render_grades()

  # Минималистичный экран до входа
  gate_title = ft.Text(f"МЭШ Expressive  ·  v{APP_VERSION}", size=20, weight=ft.FontWeight.BOLD)
  gate_sub = ft.Text(
      "Дневник · офлайн-кэш · ЦДЗ · напоминания о контрольных\nСначала пароль приложения (если задан), затем mos.ru",
      size=12,
      color=ft.Colors.OUTLINE,
      text_align=ft.TextAlign.CENTER,
  )

  page.add(
      ft.Column(
          expand=True,
          spacing=0,
          controls=[
              header_bar,
              ft.Container(
                  expand=True,
                  padding=ft.Padding.symmetric(horizontal=14, vertical=10),
                  content=ft.Column(
                      expand=True,
                      spacing=10,
                      controls=[
                          ft.Container(
                              padding=ft.Padding.only(top=8, bottom=4),
                              content=ft.Column(
                                  horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                                  spacing=4,
                                  controls=[gate_title, gate_sub],
                              ),
                          ),
                          ai_card,
                          tab_container,
                      ],
                  ),
              ),
          ],
      )
  )

  def show_emergency_update():
    """Объявление / обязательное обновление с GitHub update.json.
    force|emergency|версия ниже min_version → нельзя закрыть, блокируем UI.
    """

    def worker():
      data = fetch_update_announcement()
      if not data:
        return
      ann_id = str(data.get("id") or data.get("version") or "")
      seen = load_saved(SEEN_ANNOUNCE_FILE)
      force_flag = bool(data.get("force") or data.get("emergency"))
      min_v = str(data.get("min_version") or data.get("version") or "0")
      need_update = version_tuple(APP_VERSION) < version_tuple(min_v)
      # обязательная блокировка: force ИЛИ устаревшая версия
      blocked = force_flag or need_update
      if not blocked and ann_id and ann_id in seen:
        return
      title = data.get("title") or ("Требуется обновление" if need_update else "Объявление")
      msg = data.get("message") or data.get("text") or "Доступна новая версия мода."
      url = data.get("url") or data.get("download") or UPDATE_JSON_URL.replace("update.json", "")

      def open_url(_=None):
        if url:
          open_in_browser(url)

      def dismiss(_=None):
        # при блокировке закрыть нельзя
        if blocked:
          show_snack("Нужно обновить мод", is_error=True)
          return
        if ann_id:
          prev = load_saved(SEEN_ANNOUNCE_FILE)
          save_to_file(SEEN_ANNOUNCE_FILE, (prev + "\n" + ann_id).strip())
        dlg.open = False
        page.update()

      actions = [
          ft.FilledButton(
              content=ft.Text("Скачать обновление", size=12),
              icon=ft.Icons.DOWNLOAD,
              on_click=open_url,
          ),
      ]
      if not blocked:
        actions.append(ft.TextButton("Понятно", on_click=dismiss))
      else:
        # только ссылка — диалог modal, закрыть крестиком нельзя осмысленно
        try:
          page.navigation_bar.visible = False
          header_bar.visible = False
        except Exception:
          pass

      body_txt = (
          f"{msg}\n\n"
          f"Твоя версия: {APP_VERSION}\n"
          + (f"Минимальная: {min_v}\n" if need_update else "")
          + ("\n⚠️ Обновление обязательно — продолжить без него нельзя." if blocked else "")
      )
      dlg = ft.AlertDialog(
          modal=True,
          title=ft.Text(("🚨 " if blocked else "ℹ️ ") + title),
          content=ft.Text(body_txt),
          actions=actions,
          on_dismiss=lambda e: None if blocked else None,
      )
      page.overlay.append(dlg)
      dlg.open = True
      page.update()

    threading.Thread(target=worker, daemon=True).start()

  def start_app_flow():
    show_emergency_update()
    # Автовход по сохранённому токену; если МЭШ мёртв — офлайн-кэш
    if token_field.value:
      on_login_click(None)
    else:
      if apply_offline_cache():
        auth_status.value = "📦 Найден офлайн-кэш. Можно открыть без сети или ввести токен."
        offline_btn = ft.FilledTonalButton(
            content=ft.Text("Открыть офлайн-кэш"),
            icon=ft.Icons.CLOUD_OFF,
            on_click=lambda e: unlock_app(offline=True),
        )
        try:
          auth_view.controls.insert(0, ft.Container(padding=8, content=offline_btn))
        except Exception:
          pass
        page.update()

  # --- Пароль на вход в приложение ---
  if app_lock_is_set():
    pin_field = ft.TextField(label="Пароль приложения", password=True, can_reveal_password=True, autofocus=True)

    def try_unlock_pin(e=None):
      if app_lock_check(pin_field.value or ""):
        lock_dlg.open = False
        page.update()
        start_app_flow()
      else:
        show_snack("Неверный пароль", is_error=True)

    lock_dlg = ft.AlertDialog(
        modal=True,
        title=ft.Text("Вход в МЭШ Expressive"),
        content=ft.Column(
            tight=True,
            spacing=10,
            controls=[
                ft.Text("Введи пароль приложения (не пароль mos.ru).", size=12),
                pin_field,
            ],
        ),
        actions=[ft.FilledButton(content=ft.Text("Войти"), on_click=try_unlock_pin)],
    )
    page.overlay.append(lock_dlg)
    lock_dlg.open = True
    page.update()
  else:
    start_app_flow()


if __name__ == "__main__":
  ft.run(main)
