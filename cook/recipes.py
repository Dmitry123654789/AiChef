"""Загрузка рецептов нового вида (*.md: front-matter + шаги).

Каркас готов к Markdown-рецептам, но разбор ещё не написан: parse_recipe —
заглушка, поэтому load_recipes пока возвращает пустой список.
"""
from functools import lru_cache

from cook.config import RECIPES_DIR


def parse_recipe(text: str, path=None) -> dict:
    """Разбирает Markdown-рецепт (front-matter + шаги) в словарь Recipe.

    TODO(ИИ): реализовать разбор front-matter и шагов Сейчас заглушка: возвращает пустой рецепт,
    ничего не разбирая.
    """
    return {
        'id': '',
        'title': '',
        'source_url': None,
        'cuisine': None,
        'servings': 1,
        'minutes': 0,
        'allergens': [],
        'tags': [],
        'ingredients': [],
        'steps': [],
    }


@lru_cache(maxsize=1)
def load_recipes() -> list[dict]:
    """Читает рецепты (*.md) из RECIPES_DIR.

    TODO(ИИ): пока parse_recipe — заглушка без id, рецепты отбрасываются и
    список пуст. После реализации разбора вернутся настоящие рецепты.
    """
    recipes = []
    for path in sorted(RECIPES_DIR.glob('*.md')):
        recipe = parse_recipe(path.read_text(encoding='utf-8'), path)
        if recipe.get('id'):
            recipes.append(recipe)
    return recipes


def get_recipe(recipe_id: str) -> dict | None:
    return next((r for r in load_recipes() if r.get('id') == recipe_id), None)
