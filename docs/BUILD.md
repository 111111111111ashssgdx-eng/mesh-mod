# Сборка Android

Параметры: Python 3.12, Flet 0.28.3, Flutter 3.32.8, Java 17, Android SDK 35.
Сочетание версий требует практической проверки.

## Загрузка в GitHub

В корне репозитория должны лежать: main.py, pyproject.toml,
requirements.txt, aurum/, assets/, docs/, tests/, .github/.
Не создавайте вложенную папку Mesh-Aurum/Mesh-Aurum.

## Локально

    python -m venv .venv
    .venv\Scripts\activate        (Windows)
    source .venv/bin/activate      (Linux/macOS)
    python -m pip install --upgrade pip
    python -m pip install "flet[all]==0.28.3"
    python -m pip install -r requirements.txt
    python -m unittest discover -s tests -v
    python main.py

## Через GitHub

Actions -> MESH AURUM - Build APK -> Run workflow -> main.
Артефакт: Mesh-Aurum-3.0.0-APK (apk + sha256).

Actions обновлены до Node 24: checkout@v5, setup-python@v6,
setup-java@v5, upload-artifact@v5.

## Перед выпуском проверить

Установку APK, первый запуск, документы, тему, профиль, PIN,
блокировку, удаление данных, импорт корректного/некорректного файла,
сохранение кэша при ошибке, вход через мини-браузер и вручную,
автологин, офлайн-режим, открытие ЦДЗ, маленькие экраны,
системный возврат, постоянную подпись релизной сборки.
