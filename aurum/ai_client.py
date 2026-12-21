import http.client
import json
import re
import ssl

from aurum.config import AI_HOST, AI_PATH, AI_MODEL


class AiError(Exception):
    pass


def explain_task(text, api_key):
    text = text.strip()
    api_key = api_key.strip()

    if not text or len(text) > 12000:
        raise AiError("Введите учебный текст до 12000 символов.")

    if not re.fullmatch(r"[!-~]{10,512}", api_key):
        raise AiError("Проверьте собственный ключ OpenAI.")

    if re.search(
        r"(?i)(https?://|www\.|authorization\s*:|"
        r"cookie\s*:|bearer\s+|auth-token|"
        r"eyJ[\w-]+\.[\w-]+\.|sk-[\w-]{15,})",
        text,
    ):
        raise AiError(
            "Удалите ссылки и конфиденциальные сведения."
        )

    payload = {
        "model": AI_MODEL,
        "messages": [
            {
                "role": "system",
                "content": (
                    "Ты учебный помощник MESH AURUM. "
                    "Отвечай на русском языке. "
                    "Объясняй тему последовательно, "
                    "показывай ход рассуждений в виде "
                    "понятного учебного разбора, "
                    "помогай ученику самостоятельно "
                    "проверить решение."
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
        timeout=45,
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

        raw = response.read(2_000_001)

        if len(raw) > 2_000_000:
            raise AiError("Слишком большой ответ сервиса.")

        if response.status == 401:
            raise AiError("OpenAI не принял ключ.")

        if response.status == 429:
            raise AiError("Превышен лимит запросов.")

        if response.status != 200:
            raise AiError(
                f"Сервис вернул ошибку {response.status}."
            )

        data = json.loads(raw.decode("utf-8"))

        result = data["choices"][0]["message"]["content"]

        if not isinstance(result, str) or not result.strip():
            raise AiError("Сервис не вернул текст.")

        return result.strip()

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
            "Не удалось получить ответ. Проверьте соединение."
        )

    finally:
        connection.close()
