"""Загрузка рецептов нового вида (*.md: front-matter + шаги).

Каркас готов к Markdown-рецептам, но разбор ещё не написан: parse_recipe
возвращает None, поэтому load_recipes пока возвращает пустой список.
"""
from functools import lru_cache

from cook.config import RECIPES_DIR


def parse_recipe(text: str, path=None) -> dict | None:
    """Разбирает Markdown-рецепт (front-matter + шаги) в словарь Recipe.

    TODO(ИИ): реализовать разбор front-matter и шагов (формат —
    cook/schemas.py, пример — data/recipes/karbonara.md). Пока ничего
    не разбираем и возвращаем None: тестовых данных не подставляем.
    """
    return None


@lru_cache(maxsize=1)
def load_recipes() -> list[dict]:
    """Читает рецепты (*.md) из RECIPES_DIR.

    TODO(ИИ): пока parse_recipe возвращает None, рецепты не загружаются и
    список пуст. После реализации разбора вернутся настоящие рецепты.
    """
    recipes = []
    for path in sorted(RECIPES_DIR.glob('*.md')):
        recipe = parse_recipe(path.read_text(encoding='utf-8'), path)
        if recipe and recipe.get('id'):
            recipes.append(recipe)
    return recipes


def get_recipe(recipe_id: str) -> dict | None:
    return next((r for r in load_recipes() if r.get('id') == recipe_id), None)
