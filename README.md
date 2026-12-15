# AiChef

Веб-приложение «ИИ-повар»: меню на 1–7 дней, карточки блюд на холсте и корзина ВкусВилла.

## Запуск

В активированном окружении Python из корня проекта. Нужны `YANDEX_API_KEY` и `YANDEX_FOLDER_ID`
в окружении или в файле `.env` (образец — `.env.example`).

```
python -m pip install -r requirements/prod.txt
python -m cook.rag build-index
python -m cook.rag_advices build-index
cd web
python manage.py migrate
python manage.py runserver
```

Без индекса рецептов меню не собирается. После изменения рецептов соберите индекс заново и
перезапустите сервер.

## Память

Агент «Профиль» только отмечает, что в реплике может быть предпочтение; тогда конвейер вызывает
агента «Память» (`cook/agents/memory.py`). Он обновляет пожелания чата и предлагает изменения памяти
в виде «что — значение»: `Молоко — непереносимость`, `Количество человек — 3`. Перед предложением
сверяется с сохранёнными записями: повтор не предлагается, изменившееся значение обновляет запись,
отменённый факт предлагается удалить. Всё применяется только после подтверждения.

## Инструменты

`search_advice` (`cook/tools.py`) ищет советы из `data/advices`. Его вызывает ответ в чате на вопросы
о готовке, и он же доступен внешним клиентам через собственный MCP-сервер (stdio):

```
python -m cook.mcp_server
```

Запускать из корня проекта (или задать `PYTHONPATH`), нужны ключи Yandex и индекс советов.

## Проверка

Из корня проекта; ключ Yandex для тестов не требуется.

```
python -m pip install -r requirements/dev.txt
python -m pytest
cd web
python manage.py test
```

### Проверка промпт-инъекций

Судья проверяет только новое сообщение в чате или команду редактирования блюда.
Известные команды переопределения инструкций блокируются локально. Для остального
текста выполняется один вызов модели с лимитом 1024 выходных токена. При таймауте
или некорректном ответе обработка запроса останавливается.

Офлайн-проверка: `python -m pytest -q tests/test_injections.py tests/test_agents.py`.

## RAG

### Как работает RAG

RAG ищет подходящие рецепты и советы по запросу на естественном языке. Есть два
независимых индекса, общая логика — в `cook/rag_common.py`:
- Рецепты (`cook/rag.py`): `data/recipes/*.md` → чанки → эмбеддинги → `data/index/recipes.json`.
  Поиск: `cook.rag.search_recipe`.
- Советы (`cook/rag_advices.py`): `data/advices/*.md` → чанки → эмбеддинги → `data/index/advices.json`.
  Поиск: `cook.rag_advices.search_advice`.

Эмбеддинги считаются через Yandex Cloud разными моделями для документов и запросов:
`text-embeddings-v2-doc` и `text-embeddings-v2-query` (`DOC_EMBEDDING_MODEL` /
`QUERY_EMBEDDING_MODEL`), размерность `EMBEDDING_DIM = 256`. При запросе считается
косинусная близость и возвращаются лучшие попадания.

### Индексация
- Рецепты: 2 чанка на рецепт — `Ингредиенты` (метаданные + ингредиенты с аллергенами
  и заменами) и `Рецепт` (шаги). Аллергены делятся на `hard` (`allergens`, не убрать
  заменой) и `soft` (`removable_allergens`, убираются заменой).
- Советы: md-файл разбирается по front-matter (`title`, `source_note`,
  `related_recipe_ids`), затем по `##` (тема) и `###` (вопрос); на каждый `###` — чанк.
- Кэш эмбеддингов по sha256-хэшу текста чанка: неизменённые чанки не пересчитываются.
  Запись индекса атомарная (`tmp` + `os.replace`).
- Формат файла индекса: `version`, `model_doc`, `dim`, `built_at`, `chunks[]`
  (у советов ещё `kind: "advices"`). Смена модели или размерности вызывает полную
  переиндексацию.

### Поиск
- `search_recipe(query, banned=(), limit=5, min_score=0.30, relative_cutoff=0.70)`:
  фильтрует `hard`-аллергены из `banned`, `soft` оставляет и помечает; дедуп по
  `recipe_id`; для чанка `Ингредиенты` подклеивает шаги. Возвращает `RecipeHit`.
- `search_advice(query, limit=5, min_score=0.30, relative_cutoff=0.70)`: возвращает
  `AdviceHit` (тема, вопрос, текст).
- Порог = `max(min_score, top_score * relative_cutoff)`
  (`DEFAULT_MIN_SCORE = 0.30`, `RELATIVE_CUTOFF = 0.70`).

### Как запустить и проверить
Собрать индексы (нужен `.env` с `YANDEX_FOLDER_ID` и `YANDEX_API_KEY`):
```
python -m cook.rag build-index
python -m cook.rag_advices build-index
```
Переиндексировать всё, игнорируя кэш:
```
python -m cook.rag build-index --force
python -m cook.rag_advices build-index --force
```
Поиск по советам из CLI:
```
python -m cook.rag_advices search "почему опадает бисквит"
```
Индексы хранятся в `data/index/recipes.json` и `data/index/advices.json` (в `.gitignore`).

Посмотреть результаты поиска по рецептам:
```
python -m scripts.check_rag
```

## Схема

![схема?](AiChef.png)


## Парсинг рецептов (миниальный)

Используется [recipe_scrapers](https://github.com/hhursev/recipe-scrapers) для парсинга рецептов. Русские рецепты парсятся только с [russianfood.com](https://www.russianfood.com).

Формат ссылки: `https://www.russianfood.com/recipes/recipe.php?rid=<id>`

Чтобы запарсить рецепт:

```
python -m scripts.parse_recipes <url1> <url2> <url3> ... <urlN>
```
Или: 

Заполнить список `recipes_urls` и запустить:
```
python -m scripts.parse_recipes
```

Скрипт запарсит рецепт и сохранит его в `data/recipes/`. 
1. Если в ингредиентах рецепта есть совпадения со значениями `ALLERGENS` (из cook.config), то эти аллергены будут записаны в поля `allergens`; иначе у ингредиента остаётся `allergens: null` («состав неизвестен», при аллергии такое блюдо не предлагается) — проверьте и заполните вручную. 
2. `minutes` & `servings`. Скрипт ищет упоминания на странице рецепта. Если находит, подставляет их. Если нет (у некоторых рецептов нет ни указания порций, ни указания времени приготовления), подставляет значения по умолчанию: `minutes` = 30, `servings` = 2.
3. Поля `cuisine`, `tags`, `kcal` **НЕ** заполняются скриптом, их надо вводить вручную. `unit`, `qty` могут заполниться неверно, так как формат не фиксирован на сайте.

Если вы получили: *ERROR:scripts.parse_recipe: <url> поля 'instructions'/'instructions_list' пустые — не удалось спарсить инструкции*, то проверьте ссылку (существует ли по ней рецепт) или используйте другую ссылку.
