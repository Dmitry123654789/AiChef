import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# Рецепты: один *.md на рецепт (формат — data/recipes/karbonara.md, разбор — cook/recipes.py)
RECIPES_DIR = Path(os.getenv(
    'AICHEF_RECIPES_DIR', ROOT / 'data' / 'recipes'))

VKUSVILL_MCP_URL = os.getenv('VKUSVILL_MCP_URL', 'https://mcp.vkusvill.ru/mcp')
VKUSVILL_ENABLED = os.getenv(
    'VKUSVILL_ENABLED', '1').lower() in ('1', 'true', 'yes')
VKUSVILL_TIMEOUT = float(os.getenv('VKUSVILL_TIMEOUT', '30'))
VKUSVILL_MAX_ITEMS = 20  # ограничение сервера: до 20 позиций в одной ссылке

# Ограничения профиля значения применяет агент «Профиль»
MAX_DAYS = 7
MAX_PEOPLE = 12

# TODO(B-1, P0): добавить настройки LLM из .env: YANDEX_API_KEY, YANDEX_FOLDER_ID
#   (переменные уже есть в .env.example), названия дешёвой и дорогой моделей,
#   таймаут запроса, лимит токенов на один ход и лимит шагов конвейера
#   (см. cook/llm.py и cook/pipeline.py).

# TODO(A-2, P0): заполнить справочник аллергенов «код → название для пользователя»,
#   например {'gluten': 'глютен', 'milk': 'молоко', 'eggs': 'яйца'}. Это единственный
#   источник кодов для: рецептов (поле allergens), агента «Профиль» (выдаёт только
#   эти коды), проверки в cook/domain.py и подписей на сайте. Список согласовать
#   с рецептами в data/recipes, неизвестный код в рецепте считать ошибкой разбора.
ALLERGENS: dict[str, str] = {}


def allergen_label(code: str) -> str:
    """Название аллергена для пользователя; неизвестный код возвращается как есть."""
    return ALLERGENS.get(code, code)
