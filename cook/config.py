import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

RECIPES_PATH = Path(os.getenv('AICHEF_RECIPES', ROOT / 'data' / 'recipes' / 'recipes.json'))

VKUSVILL_MCP_URL = os.getenv('VKUSVILL_MCP_URL', 'https://mcp.vkusvill.ru/mcp')
VKUSVILL_ENABLED = os.getenv('VKUSVILL_ENABLED', '1').lower() in ('1', 'true', 'yes')
VKUSVILL_TIMEOUT = float(os.getenv('VKUSVILL_TIMEOUT', '30'))
VKUSVILL_MAX_ITEMS = 20  # ограничение сервера: до 20 позиций в одной ссылке

MAX_DAYS = 7
MAX_PEOPLE = 12

# код аллергена -> (название, основы слов для распознавания)
ALLERGENS = {
    'gluten': ('глютен', ('глютен', 'пшениц')),
    'milk': ('молоко', ('молок', 'лактоз', 'молочн')),
    'eggs': ('яйца', ('яйц', 'яиц')),
    'fish': ('рыба', ('рыб', 'морепродукт')),
    'nuts': ('орехи', ('орех', 'арахис')),
    'soy': ('соя', ('соя', 'сою', 'соев')),
}


def allergen_label(code):
    return ALLERGENS.get(code, (code,))[0]
