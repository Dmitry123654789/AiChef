import os
from pathlib import Path

from dotenv import dotenv_values

ROOT = Path(__file__).resolve().parent.parent
PROJECT_ROOT = ROOT

_DOTENV = dotenv_values(ROOT / '.env')


class ConfigurationError(RuntimeError):
    """Не хватает обязательных настроек (например, ключей Yandex в .env)."""


def _env(name: str, default: str | None = None) -> str | None:
    """Значение из окружения, затем из .env в корне репозитория."""
    return os.getenv(name) or _DOTENV.get(name) or default


# Рецепты: один *.md на рецепт (формат — data/recipes/karbonara.md, разбор — cook/recipes.py)
RECIPES_DIR = Path(os.getenv(
    'AICHEF_RECIPES_DIR', ROOT / 'data' / 'recipes'))
# Советы (формат — data/advices/desserts_baking.md)
ADVICES_DIR = Path(os.getenv(
    'AICHEF_RECIPES_DIR', ROOT / 'data' / 'advices'))

# Тестовый каталог для собственного MCP-сервера (инструмент build_shopping_list)
DINNER_FIXTURE_PATH = ROOT / 'data' / 'mcp_dinner_cases.json'

VKUSVILL_MCP_URL = os.getenv('VKUSVILL_MCP_URL', 'https://mcp.vkusvill.ru/mcp')
VKUSVILL_ENABLED = os.getenv(
    'VKUSVILL_ENABLED', '1').lower() in ('1', 'true', 'yes')
VKUSVILL_TIMEOUT = float(os.getenv('VKUSVILL_TIMEOUT', '30'))
VKUSVILL_MAX_ITEMS = 20  # ограничение сервера: до 20 позиций в одной ссылке

# Ограничения профиля значения применяет агент «Профиль»
MAX_DAYS = 7
MAX_PEOPLE = 12

# LLM: Yandex AI Studio через OpenAI SDK (клиент — cook/llm.py)
YANDEX_API_KEY = _env('YANDEX_API_KEY')
YANDEX_FOLDER_ID = _env('YANDEX_FOLDER_ID')
YANDEX_BASE_URL = 'https://ai.api.cloud.yandex.net/v1'
# Полный URI модели можно задать в YANDEX_MODEL (нужна поддержка вызова инструментов)
YANDEX_MODEL = _env('YANDEX_MODEL') or (
    f'gpt://{YANDEX_FOLDER_ID}/qwen3.6-35b-a3b/latest' if YANDEX_FOLDER_ID else None)
LLM_TIMEOUT = 30.0
LLM_MAX_TOKENS = 4096

# TODO(B-1, P0): две модели вместо одной (дешёвая — Судья, Профиль, Проверка;
#   дорогая — Планировщик, Закупщик), лимит токенов на один ход и лимит шагов
#   конвейера (см. cook/llm.py и cook/pipeline.py).

# Эмбеддинги Yandex Cloud и индекс RAG (cook/rag.py)
DOC_EMBEDDING_MODEL = f"emb://{YANDEX_FOLDER_ID or ''}/text-embeddings-v2-doc/latest"
QUERY_EMBEDDING_MODEL = f"emb://{YANDEX_FOLDER_ID or ''}/text-embeddings-v2-query/latest"
EMBEDDING_DIM = 256

INDEX_DIR = ROOT / "data" / "index"
RECIPES_INDEX_PATH = INDEX_DIR / "recipes.json"
ADVICES_INDEX_PATH  = INDEX_DIR / "advices.json"

# Справочник аллергенов «код → название для пользователя». Единый источник кодов для:
# рецептов (поле allergens), агента «Профиль», проверки в cook/domain.py и подписей на сайте.
# Неизвестный код в рецепте считается ошибкой разбора (cook/recipes.py).
ALLERGENS: dict[str, str] = {
    'gluten': 'глютен', 'milk': 'молоко', 'eggs': 'яйца',
    'soy': 'соя', 'fish': 'рыба', 'seafood': 'морепродукты',
    'nuts': 'орехи', 'peanuts': 'арахис', 'sesame': 'кунжут',
    'mustard': 'горчица', 'celery': 'сельдерей', 'sulphites': 'сульфиты',
}


def allergen_label(code: str) -> str:
    """Название аллергена для пользователя; неизвестный код возвращается как есть."""
    return ALLERGENS.get(code, code)
