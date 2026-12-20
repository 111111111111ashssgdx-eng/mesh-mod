import http.client
import json
import ssl

from aurum.config import (
    AI_HOST,
    AI_PATH,
    AI_MODEL,
)


class AiError(Exception):
    pass


def explain_task(text, api_key):

    text = (text or "").strip()
    api_key = (api_key or "").strip()

    if not text:
        raise AiError(
            "Введите текст задания."
        )

    if not api_key:
        raise AiError(
            "Введите собственный ключ OpenAI API."
        )

    if len(text) > 12000:
        raise AiError(
            "Текст слишком длинный."
        )

    if (
        len(api_key) > 512
        or not api_key.isascii()
        or not api_key.isprintable()
        or any(ch.isspace() for ch in api_key)
    ):
        raise AiError(
            "Проверьте формат ключа."
        )

    lowered = text.lower()

    forbidden = (
        "https://",
        "http://",
        "cookie:",
        "auth-token",
        "authorization:",
        "registration=",
    )

    if any(item in lowered for item in forbidden):
        raise AiError(
            "Удалите ссылки и служебные данные. "
            "Оставьте только учебный текст."
        )

    payload = {
        "model": AI_MODEL,
        "messages": [
            {
                "role": "system",
                "content": (
                    "Ты учебный помощник. "
                    "Объясняй на русском языке. "
                    "Разбирай задачи пошагово. "
                    "Помогай понять материал. "
                    "Приводи формулы и похожие примеры."
                ),
            },
            {
                "role": "user",
                "content": text,
            },
        ],
        "temperature": 0.3,
    }

    body = json.dumps(
        payload,
        ensure_ascii=False,
    ).encode("utf-8")

    connection = http.client.HTTPSConnection(
        AI_HOST,
        timeout=60,
        context=ssl.create_default_context(),
    )

    try:

        connection.request(
            "POST",
            AI_PATH,
            body=body,
            headers={
                "Content-Type": "application/json",
                "Authorization": "Bearer " + api_key,
            },
        )

        response = connection.getresponse()

        if response.status == 401:
            raise AiError(
                "Проверьте ключ OpenAI API."
            )

        if response.status == 429:
            raise AiError(
                "Недоступна квота API "
                "или превышен лимит."
            )

        if response.status != 200:
            raise AiError(
                "Сервис ИИ недоступен. "
                f"Код: {response.status}."
            )

        raw = response.read(2000001)

        if len(raw) > 2000000:
            raise AiError(
                "Ответ слишком большой."
            )

        data = json.loads(
            raw.decode("utf-8")
        )

        answer = (
            data["choices"][0]
            ["message"]["content"]
        )

        if not isinstance(answer, str):
            raise AiError(
                "Неподдерживаемый формат ответа."
            )

        return answer.strip()

    except AiError:
        raise

    except (
        OSError,
        ValueError,
        KeyError,
        IndexError,
        TypeError,
        http.client.HTTPException,
    ):
        raise AiError(
            "Ошибка подключения к сервису ИИ."
        ) from None

    finally:
        connection.close()
