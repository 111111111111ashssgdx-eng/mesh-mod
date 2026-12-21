# Структура MESH AURUM 3.0.0

    Mesh-Aurum/
    ├── .github/
    │   └── workflows/
    │       └── build_apk.yml
    ├── assets/
    │   ├── icon.png
    │   ├── avatar.png
    │   └── cover.jpg
    ├── aurum/
    │   ├── __init__.py
    │   ├── config.py
    │   ├── theme.py
    │   ├── legal.py
    │   ├── security.py
    │   ├── database.py
    │   ├── consent.py
    │   ├── portal.py
    │   ├── importer.py
    │   ├── repository.py
    │   ├── grade_calculator.py
    │   ├── ai_client.py
    │   ├── instructions.py
    │   └── interface.py
    ├── docs/
    │   ├── cover.png
    │   ├── PROJECT_STRUCTURE.md
    │   ├── DEVELOPMENT_STATUS.md
    │   ├── BUILD.md
    │   ├── IMPORT_FORMAT.md
    │   └── FUTURE_SERVER.md
    ├── tests/
    │   ├── __init__.py
    │   ├── test_database.py
    │   ├── test_security.py
    │   ├── test_calculator.py
    │   └── test_repository.py
    ├── .gitignore
    ├── main.py
    ├── pyproject.toml
    ├── requirements.txt
    ├── README.md
    └── SECURITY.md

## Назначение модулей

main.py
: Точка запуска приложения.

aurum/config.py
: Название, версия, параметры безопасности и пути хранения.

aurum/theme.py
: Цветовые палитры BLACK GOLD и светлой темы.

aurum/legal.py
: Документы первоначальной регистрации.

aurum/security.py
: Создание, проверка, смена и удаление PIN.

aurum/database.py
: Локальное хранилище SQLite.

aurum/consent.py
: Согласия, версии документов и отображение времени по Москве.

aurum/portal.py
: Открытие официальных образовательных сервисов.

aurum/importer.py
: Проверка структуры пользовательских учебных данных.

aurum/repository.py
: Разделение источника и локального хранилища.

aurum/grade_calculator.py
: Средневзвешенный балл и прогнозирование.

aurum/ai_client.py
: Добровольные запросы к внешнему учебному ИИ.

aurum/instructions.py
: Инструкции для Windows, Android, iOS, macOS.

aurum/interface.py
: Интерфейс приложения и навигация.

.github/workflows/build_apk.yml
: GitHub Actions для проверки и упаковки APK.
