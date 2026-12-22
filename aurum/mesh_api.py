import asyncio
import base64
import json
import re
import time
from datetime import date, timedelta

import httpx

from aurum.config import MESH_API, ENTRANCES_URL, HTTP_TIMEOUT
from aurum.repository import (
    AuthorizationRequired, NetworkUnavailable, InvalidResponse,
)

CLOCK = re.compile(r"(?:[01]\d|2[0-3]):[0-5]\d")
DAY = re.compile(r"\d{4}-\d{2}-\d{2}")
UUID = re.compile(
    r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-"
    r"[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$"
)
URL_RE = re.compile(r"https?://[^\s<>\"']+")
CONTROL_WORDS = (
    "контрольн", "проверочн", "самостоятельн", "диктант",
    "зачёт", "зачет", "тестирован", "впр", "мцко",
)


def clock(value):
    text = str(value or "")[:5]
    return text if CLOCK.fullmatch(text) else ""


def strip_links(text):
    links = []

    def take(match):
        url = match.group(0).rstrip(").,;")
        if url.startswith("https://") and len(url) <= 2048 and len(links) < 10:
            links.append(url)
        return " "

    clean = URL_RE.sub(take, str(text or ""))
    clean = re.sub(r"[ \t]+", " ", clean).strip()
    return clean, links


def is_control(*texts, forms=()):
    if forms:
        return True
    text = " ".join(str(t or "") for t in texts).lower()
    return any(word in text for word in CONTROL_WORDS)


def adapt_lessons(data):
    lessons = []
    for act in data.get("activities") or []:
        if not isinstance(act, dict):
            continue
        info = act.get("lesson") if isinstance(act.get("lesson"), dict) else {}
        if act.get("type") not in (None, "LESSON") and not info:
            continue
        subject = str(info.get("subject_name") or act.get("title") or "").strip()
        start, end = clock(act.get("begin_time")), clock(act.get("end_time"))
        if not subject or not start or not end or end <= start:
            continue
        teacher = info.get("teacher")
        if isinstance(teacher, dict):
            teacher = " ".join(
                part for part in (
                    teacher.get("last_name"),
                    teacher.get("first_name"),
                    teacher.get("middle_name"),
                ) if part
            )
        else:
            teacher = info.get("teacher_name") or ""
        topic = str(info.get("topic") or act.get("info") or "")
        homework, _ = strip_links(info.get("homework") or "")
        lessons.append({
            "subject": subject[:150],
            "start": start,
            "end": end,
            "room": str(info.get("room_number") or act.get("room_number") or "")[:80],
            "teacher": str(teacher)[:150],
            "topic": topic[:1000],
            "homework": homework[:3000],
            "control": is_control(
                subject, topic, homework,
                forms=info.get("control_forms") or [],
            ),
            "cancelled": bool(
                info.get("is_cancelled") or act.get("cancelled")
                or "отмен" in subject.lower()
            ),
            "replaced": bool(info.get("replaced")),
        })
    return sorted(lessons, key=lambda item: item["start"])


def adapt_homeworks(payload):
    result, seen = [], set()
    for item in payload:
        if not isinstance(item, dict):
            continue
        description, links = strip_links(
            item.get("description") or item.get("homework") or ""
        )
        materials = []
        for material in (item.get("materials") or [])[:20]:
            if isinstance(material, dict) and UUID.match(str(material.get("uuid", ""))):
                materials.append({
                    "title": str(
                        material.get("title")
                        or material.get("type_name")
                        or "Материал"
                    )[:300],
                    "url": f"https://uchebnik.mos.ru/app_player/{material['uuid']}",
                })
        if description.lower() in ("не задано", "не задано.") and not materials and not links:
            continue
        if not description and not materials and not links:
            continue
        deadline = str(item.get("date") or "")[:10]
        if not DAY.fullmatch(deadline):
            continue
        task_id = str(
            item.get("homework_entry_id")
            or item.get("homework_id")
            or f"{deadline}-{item.get('subject_name', '')}"
        )
        if task_id in seen:
            continue
        seen.add(task_id)
        result.append({
            "id": task_id[:100],
            "subject": str(item.get("subject_name") or "Предмет")[:150],
            "deadline": deadline,
            "description": (description or "Задание по ссылке")[:12000],
            "materials": materials,
            "links": links,
        })
    return result


def adapt_grades(payload):
    result = []
    for subject in payload:
        if not isinstance(subject, dict):
            continue
        name = str(subject.get("subject_name") or "Предмет")[:150]
        for period in subject.get("periods") or []:
            if not isinstance(period, dict):
                continue
            title = str(period.get("title") or "")[:100]
            for mark in period.get("marks") or []:
                if not isinstance(mark, dict) or mark.get("is_point"):
                    continue
                if mark.get("original_grade_system_type") not in (None, "five"):
                    continue
                try:
                    value = int(str(mark.get("value")).strip())
                except (TypeError, ValueError):
                    continue
                if not 1 <= value <= 5:
                    continue
                try:
                    weight = int(mark.get("weight", 1))
                except (TypeError, ValueError):
                    weight = 1
                if not 1 <= weight <= 100:
                    weight = 1
                day = str(mark.get("date") or "")[:10]
                if not DAY.fullmatch(day):
                    continue
                result.append({
                    "subject": name,
                    "date": day,
                    "value": value,
                    "weight": weight,
                    "period": title,
                    "work": str(mark.get("control_form_name") or "")[:300],
                })
    return result


def adapt_attendance(payload):
    result = []
    for day in payload:
        if not isinstance(day, dict):
            continue
        date_str = str(day.get("date") or "")[:10]
        if not DAY.fullmatch(date_str):
            continue
        visits = [v for v in day.get("visits") or [] if isinstance(v, dict)]
        result.append({
            "date": date_str,
            "entry": clock(visits[0].get("in")) if visits else "",
            "exit": clock(visits[-1].get("out")) if visits else "",
        })
    return result


def token_expired(token):
    try:
        payload = token.split(".")[1]
        payload += "=" * (-len(payload) % 4)
        claims = json.loads(base64.urlsafe_b64decode(payload))
        exp = claims.get("exp")
        if exp is None:
            return False
        return float(exp) < time.time() + 30
    except Exception:
        return False


class MeshApiClient:
    # Неофициальный клиент семейного API МЭШ. Только собственный аккаунт.
    # Использование неофициального интерфейса может нарушать соглашение МЭШ.
    # Токен не покидает устройство.

    def __init__(self, token):
        self.token = token.strip().removeprefix("Bearer ").strip()
        self.headers = {
            "Authorization": f"Bearer {self.token}",
            "Auth-Token": self.token,
            "X-Mes-Subsystem": "familyweb",
            "Accept": "application/json",
        }
        self.info = {}
        self._http = None

    async def _get(self, url, params=None, headers=None):
        try:
            response = await self._http.get(url, params=params, headers=headers)
        except httpx.HTTPError as error:
            raise NetworkUnavailable(
                "Нет связи с МЭШ. Работаю из локальной копии."
            ) from error
        if response.status_code in (401, 403) or 300 <= response.status_code < 400:
            raise AuthorizationRequired("МЭШ отклонил токен. Войдите заново.")
        if response.status_code >= 400:
            raise InvalidResponse(f"МЭШ вернул ошибку {response.status_code}.")
        try:
            data = response.json()
        except ValueError as error:
            raise InvalidResponse("МЭШ вернул не JSON.") from error
        if not isinstance(data, (dict, list)):
            raise InvalidResponse("Неподдерживаемый ответ МЭШ.")
        return data

    async def fetch_sections(self, profile):
        if token_expired(self.token):
            raise AuthorizationRequired("Срок токена истёк. Войдите заново.")
        sections = {}
        today = date.today()
        async with httpx.AsyncClient(
            timeout=HTTP_TIMEOUT,
            headers=self.headers,
            follow_redirects=False,
        ) as http:
            self._http = http
            try:
                data = await self._get(f"{MESH_API}/profile")
                root = data.get("profile") or {}
                children = data.get("children") or []
                student = (
                    children[0]
                    if children and isinstance(children[0], dict) else root
                )
                student_id = student.get("id")
                if not student_id:
                    raise InvalidResponse("В ответе МЭШ нет ID ученика.")
                if root.get("id"):
                    self._http.headers["Profile-Id"] = str(root["id"])
                self.info = {
                    "name": " ".join(
                        part for part in (
                            student.get("first_name"), student.get("last_name"),
                        ) if part
                    ) or "Ученик",
                    "class": str(student.get("class_name") or ""),
                    "person_id": student.get("contingent_guid") or "",
                }

                semaphore = asyncio.Semaphore(5)

                async def one_day(day):
                    async with semaphore:
                        try:
                            payload = await self._get(
                                f"{MESH_API}/schedule",
                                {"student_id": student_id, "date": day.isoformat()},
                            )
                            return adapt_lessons(payload)
                        except (NetworkUnavailable, InvalidResponse):
                            return None

                days = [today + timedelta(days=i) for i in range(-7, 14)]
                results = await asyncio.gather(
                    *(one_day(d) for d in days), return_exceptions=True,
                )
                if any(isinstance(r, AuthorizationRequired) for r in results):
                    raise AuthorizationRequired("МЭШ отклонил токен. Войдите заново.")
                schedule = {
                    d.isoformat(): lessons
                    for d, lessons in zip(days, results)
                    if isinstance(lessons, list)
                }
                if schedule:
                    sections["schedule"] = schedule

                params = {
                    "student_id": student_id,
                    "from": (today - timedelta(days=21)).isoformat(),
                    "to": (today + timedelta(days=14)).isoformat(),
                }
                for path in ("/homeworks", "/homeworks/short"):
                    try:
                        payload = await self._get(f"{MESH_API}{path}", params)
                        items = (
                            payload.get("payload")
                            if isinstance(payload, dict) else payload
                        )
                        if isinstance(items, list):
                            sections["homework"] = adapt_homeworks(items)
                            break
                    except AuthorizationRequired:
                        raise
                    except (NetworkUnavailable, InvalidResponse):
                        continue

                for path in ("/subject_marks", "/subject_marks/short"):
                    try:
                        payload = await self._get(
                            f"{MESH_API}{path}", {"student_id": student_id},
                        )
                        items = (
                            payload.get("payload")
                            if isinstance(payload, dict) else payload
                        )
                        if isinstance(items, list):
                            sections["grades"] = adapt_grades(items)
                            break
                    except AuthorizationRequired:
                        raise
                    except (NetworkUnavailable, InvalidResponse):
                        continue

                if self.info.get("person_id"):
                    try:
                        payload = await self._get(
                            ENTRANCES_URL,
                            {
                                "personId": self.info["person_id"],
                                "from": (today - timedelta(days=30)).isoformat(),
                                "to": today.isoformat(),
                            },
                            headers={
                                "X-Mes-Subsystem": "familymp",
                                "client-type": "diary-mobile",
                            },
                        )
                        items = (
                            payload.get("payload")
                            if isinstance(payload, dict) else payload
                        )
                        if isinstance(items, list):
                            sections["attendance"] = adapt_attendance(items)
                    except (AuthorizationRequired, NetworkUnavailable, InvalidResponse):
                        pass
            except (KeyError, TypeError, AttributeError) as error:
                raise InvalidResponse("МЭШ изменил формат ответа.") from error
            finally:
                self._http = None
        if not sections:
            raise NetworkUnavailable("МЭШ не вернул данные. Работаю из локальной копии.")
        return sections
