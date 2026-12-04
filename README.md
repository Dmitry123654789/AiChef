# AiChef

Веб-приложение с ИИ-агентами: по числу человек, дням, бюджету и аллергиям собирает меню на холсте
и корзину во ВкусВилле (через официальный MCP-сервер `https://mcp.vkusvill.ru/mcp`).

## Запуск

```
python -m venv venv
venv\Scripts\activate            # Mac/Linux: source venv/bin/activate
pip install -r requirements/dev.txt
cd web
python manage.py makemigrations chat memory
python manage.py migrate
python manage.py runserver
```
Открыть http://127.0.0.1:8000/. Файл `.env` необязателен (пример: `template.env`).

Тесты ИИ-части (без Django): `python -m unittest discover -s tests`

Проверка схем тулов ВкусВилла: `python scripts/check_vkusvill.py`

## Структура

- `chef/` ИИ-часть, без импортов Django. Единственный вход: `chef/api.py`
  (`run_turn`, `propose_edit`, `rebuild_cart`), формат данных: `chef/schemas.py`.
  `chef/vkusvill.py` клиент MCP ВкусВилла.
- `web/` Django-сайт. С `chef` связан только файл `web/chat/ai_bridge.py`.
  - `chat/` чаты, холст, подтверждения; `memory/` память пользователя.
- `static/` ВСЯ статика проекта (css, js, `img/logo.svg` 256x256).
- `data/recipes/*.md` рецепты нового вида (front-matter + шаги). Разбор пока не
  реализован (`parse_recipe` — заглушка), см. `TODO(ИИ)` в `cook/recipes.py`.
  Пример: `data/recipes/karbonara.md`.

## База данных (SQLite, `web/db.sqlite3`)

`Chat` (название, число человек, запрещённые аллергены), `Message`, `CanvasItem`
(блюдо или корзина, координаты, данные), `PendingAction` (действие, ждущее подтверждения),
`MemoryItem` (память между чатами).

## Холст

- Блоки перетаскиваются за заголовок; если блок выбран галочкой, двигается вся выбранная группа.
- «Подробнее» открывает рядом панель: продукты, количества, цена и аллергены каждого, шаги, источник.
- Удаление и изменение выбранных блюд, запись в память и сборка корзины во ВкусВилле
  выполняются только после подтверждения в окне (проверяется на сервере: `PendingAction`).
- Неизвестный состав (`allergens: null`) всегда подсвечивается «нужно проверить».
