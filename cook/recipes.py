"""Загрузка рецептов из data/recipes/recipes.json.

TODO(ИИ):  Заменить реальными рецептами
и индексом RAG (ответы со ссылкой на источник и раздел).
"""
import json
from functools import lru_cache

from cook.config import RECIPES_PATH


@lru_cache(maxsize=1)
def load_recipes() -> list[dict]:
    return json.loads(RECIPES_PATH.read_text(encoding='utf-8'))


def get_recipe(recipe_id: str) -> dict | None:
    return next((r for r in load_recipes() if r['id'] == recipe_id), None)
