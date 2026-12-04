import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# Рецепты нового вида лежат отдельными файлами *.md (front-matter + шаги)
RECIPES_DIR = Path(os.getenv(
    'AICHEF_RECIPES_DIR', ROOT / 'data' / 'recipes'))

VKUSVILL_MCP_URL = os.getenv('VKUSVILL_MCP_URL', 'https://mcp.vkusvill.ru/mcp')
VKUSVILL_ENABLED = os.getenv(
    'VKUSVILL_ENABLED', '1').lower() in ('1', 'true', 'yes')
VKUSVILL_TIMEOUT = float(os.getenv('VKUSVILL_TIMEOUT', '30'))
VKUSVILL_MAX_ITEMS = 20  # ограничение сервера: до 20 позиций в одной ссылке

MAX_DAYS = 7
MAX_PEOPLE = 12

# TODO(ИИ): справочник аллергенов (код -> подпись, основы слов для
# распознавания) нельзя зашивать в код: брать из внешнего источника.
ALLERGENS: dict = {}


def allergen_label(code):
    # TODO(ИИ): подпись аллергена брать из справочника ALLERGENS.
    return ALLERGENS.get(code, (code,))[0]
