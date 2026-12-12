## Первый ужин через терминал

Чат использует Yandex AI Studio через OpenAI SDK. Модель читает историю диалога
и выбирает инструмент `build_shopping_list`. Локальный MCP-сервер пересчитывает
тестовую корзину, а терминал выводит количества из ответа инструмента.

Укажи `YANDEX_API_KEY` и `YANDEX_FOLDER_ID` в локальном `.env`, если они ещё не
заданы. По умолчанию используется `qwen3.6-35b-a3b/latest`. Полный URI другой
модели с поддержкой вызова инструментов можно указать в `YANDEX_MODEL`.

Из PowerShell установи зависимости и запусти чат:

```powershell
Set-Location 'C:\Users\tchel\Desktop\Codex\shef\aishef'
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m cook.pipeline
```

В одном сеансе отправь две реплики:

1. «Предложи ужин на двоих. Хочется курицу с рисом и овощами. Аллергий нет, бюджет без ограничений».
   Должна появиться курица с рисом и брокколи на 2 порции с количествами 300, 160 и 200 г.
2. «На троих». Должно остаться то же блюдо с количествами 450, 240 и 300 г на 3 порции.

Для выхода введи `/exit`. Если начать новый сеанс с реплики «На троих», ожидается
вопрос о блюде. Все примеры и ответы инструмента хранятся в `data/mcp_dinner_cases.json`.

## Проверка с подставной моделью

Эта проверка запускает локальный MCP-сервер и сверяет корзину с тестовыми данными.
Ответы модели подставляются из сценария, ключ Yandex для проверки не требуется.

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m pytest
```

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
- Формат `index.json`: `version`, `model_doc`, `dim`, `built_at`, `chunks[]`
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
1. Если в ингредиентах рецепта есть совпадения со значениями `ALLERGENS` (из cook.config), то эти аллергены будут записаны в поля `allergens`; иначе поле `allergens: []`. 
2. `minutes` & `servings`. Скрипт ищет упоминания на странице рецепта. Если находит, подставляет их. Если нет (у некоторых рецептов нет ни указания порций, ни указания времени приготовления), подставляет значения по умолчанию: `minutes` = 30, `servings` = 2.
3. Поля `cuisine`, `tags`, `kcal` **НЕ** заполняются скриптом, их надо вводить вручную. `unit`, `qty` могут заполниться неверно, так как формат не фиксирован на сайте.

Если вы получили: *ERROR:scripts.parse_recipe: <url> поля 'instructions'/'instructions_list' пустые — не удалось спарсить инструкции*, то проверьте ссылку (существует ли по ней рецепт) или используйте другую ссылку.
