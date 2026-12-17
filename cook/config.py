"""Настройки ИИ-части. ALLERGENS — единый источник кодов; неизвестный код в рецепте считается ошибкой разбора."""
import os
from pathlib import Path

from dotenv import dotenv_values

ROOT = Path(__file__).resolve().parent.parent

_DOTENV = dotenv_values(ROOT / '.env')


class ConfigurationError(RuntimeError):
    """Не хватает обязательных настроек (например, ключей Yandex в .env)."""


def _env(name: str, default: str | None = None) -> str | None:
    """Значение из окружения, затем из .env в корне репозитория."""
    return os.getenv(name) or _DOTENV.get(name) or default


# Рецепты: один *.md на рецепт (формат — data/recipes/karbonara.md, разбор — cook/recipes.py)
RECIPES_DIR = Path(ROOT / 'data' / 'recipes')
# Советы (формат — data/advices/desserts_baking.md)
ADVICES_DIR = Path(ROOT / 'data' / 'advices')

VKUSVILL_MCP_URL = _env('VKUSVILL_MCP_URL', 'https://mcp.vkusvill.ru/mcp')
VKUSVILL_ENABLED = _env(
    'VKUSVILL_ENABLED', '1').lower() in ('1', 'true', 'yes')
VKUSVILL_TIMEOUT = float(_env('VKUSVILL_TIMEOUT', '30'))
VKUSVILL_MAX_ITEMS = 100

MAX_DAYS = 7
MAX_PEOPLE = 12
MEALS = ('завтрак', 'обед', 'перекус', 'ужин')
DEFAULT_MEALS = ('завтрак', 'обед', 'ужин')

YANDEX_API_KEY = _env('YANDEX_API_KEY')
YANDEX_FOLDER_ID = _env('YANDEX_FOLDER_ID')
YANDEX_BASE_URL = 'https://ai.api.cloud.yandex.net/v1'
YANDEX_MODEL = _env('YANDEX_MODEL') or (
    f'gpt://{YANDEX_FOLDER_ID}/qwen3.6-35b-a3b/latest' if YANDEX_FOLDER_ID else None)
LLM_TIMEOUT = 120.0
LLM_MAX_TOKENS = 8192
LLM_REASONING_EFFORT = 'low'
LLM_STRONG_REASONING_EFFORT = 'medium'
# простые задачи без рассуждений: на них уходила большая часть времени хода
LLM_NO_REASONING_AGENTS = ('buyer', 'buyer_queries', 'reply')
LLM_PRICE_INPUT = 0.2
LLM_PRICE_CACHED = 0.05
LLM_PRICE_OUTPUT = 0.3
LLM_TURN_TOKEN_LIMIT = 150_000

PIPELINE_MAX_RETRIES = 2
BUYER_BATCH = 5
BUYER_CONCURRENCY = 4
PLAN_CANDIDATES = 10
HISTORY_LIMIT = 10

DOC_EMBEDDING_MODEL = f"emb://{YANDEX_FOLDER_ID or ''}/text-embeddings-v2-doc/latest"
QUERY_EMBEDDING_MODEL = f"emb://{YANDEX_FOLDER_ID or ''}/text-embeddings-v2-query/latest"
EMBEDDING_DIM = 256

VKUSVILL_CONCURRENCY = 4
VKUSVILL_RATE_LIMIT = 55
VKUSVILL_RATE_WINDOW = 60
VKUSVILL_READ_TIMEOUT = 90
VKUSVILL_RETRY_DELAYS = (5, 15, 40)
PICKS_PATH = ROOT / "data" / "index" / "picks.json"


INDEX_DIR = ROOT / "data" / "index"
RECIPES_INDEX_PATH = INDEX_DIR / "recipes.json"
ADVICES_INDEX_PATH  = INDEX_DIR / "advices.json"


ALLERGENS: dict[str, str] = {
    'gluten': 'глютен', 'milk': 'молоко', 'eggs': 'яйца',
    'soy': 'соя', 'fish': 'рыба', 'seafood': 'морепродукты',
    'nuts': 'орехи', 'peanuts': 'арахис', 'sesame': 'кунжут',
    'mustard': 'горчица', 'celery': 'сельдерей', 'sulphites': 'сульфиты',
}


def allergen_label(code: str) -> str:
    """Название аллергена для пользователя; неизвестный код возвращается как есть."""
    return ALLERGENS.get(code, code)
