# Mesh Mod v2

Чистая архитектура (не 1:1 МЭШ Expressive). Flet: ПК + телефон (APK).

## Что внутри

- **Вход один раз** — сессия в `mesh_session.json`, экран mos.ru больше не показывается
- **Без баннера обновлений** сверху
- **Без прокси-блока** для ИИ
- **ИИ** — любой OpenAI-compatible (`base_url` + `api_key` + `model`), удобно для шлюзов в РФ
- **ЦДЗ** — bootstrap сессии uchebnik + ссылка + свой блок задания/ИИ (native-плеер — следующий этап)
- Офлайн-кэш расписания / ДЗ / оценок / посещаемости

## Структура

```
mesh_mod/
  main.py
  app/
    config.py
    app.py                 # UI shell
    data/
      local/               # session, cache
      remote/              # mesh_client, cdz_client, ai_client
  assets/                  # icon для APK
  pyproject.toml
  requirements.txt
```

## Запуск (ПК)

```bash
pip install -r requirements.txt
python main.py
```

## Сборка APK

```bash
# нужен flet build + Android SDK / GitHub Actions
flet build apk
```

Иконка: положи `assets/icon.png` (или `.jpg`).

## GitHub

1. Создай **пустой** репозиторий (очисти старый).
2. Залей содержимое этой папки.
3. Не коммить: `mesh_session.json`, `mesh_token.txt`, `ai_config.json`, `mesh_cache/`, `*.hash`.

## Вход

1. Открой school.mos.ru → МОС.ру.
2. Скопируй Auth-Token.
3. Вставь в приложение → «Сохранить и войти».
4. Дальше открывается сразу дневник (пока не нажмёшь «Выйти»).

## ИИ

Настройки → Base URL + Key + Model.  
Примеры: публичный OpenAI-compatible gateway, локальный LiteLLM, корпоративный proxy без отдельного поля «прокси» в UI.

## ЦДЗ

Вкладка **ЦДЗ** → ссылка → Bootstrap (cookie/token) → открыть / спросить ИИ.  
Полный разбор всех типов заданий и отправка ответов на сервер — по мере доработки `cdz_client`.
