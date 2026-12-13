# МЭШ Expressive

Неофициальный клиент дневника [МЭШ](https://school.mos.ru) на Flet + Python.

![icon](assets/icon.jpg)

## Запуск

```bash
pip install -r requirements.txt
python main.py
```

или `python mesh_desktop_pro.py` / `start.bat`

## Файлы на GitHub (обязательно)

```
main.py                 ← точка входа (Flet / APK)
mesh_desktop_pro.py     ← весь код мода
pyproject.toml
requirements.txt
update.json             ← объявления и force-обновление
assets/
  icon.jpg              ← иконка APK
  app_icon.jpg          ← аватар в приложении
README.md
.gitignore
```

## APK

```bash
flet build apk
```

Нужны `assets/icon.jpg` и `main.py`.

## Обязательное обновление

В `update.json`: `"force": true` или `min_version` выше версии приложения → окно нельзя закрыть.

## Вход

school.mos.ru → Auth-Token → в моде Настройки.
