"""Загрузка рецептов из Markdown-файлов (*.md: front-matter + шаги).

Структура данных — schemas.Recipe.
"""
from functools import lru_cache

from cook.config import RECIPES_DIR


def parse_recipe(text: str, path=None) -> dict | None:
    """Разбирает Markdown-рецепт в schemas.Recipe; None, если файл некорректен."""
    # TODO(A-1, P0): реализовать разбор.
    #   - front-matter между строками `---`: id, title, source_url, cuisine,
    #     servings, minutes, allergens, tags и вложенный список ingredients
    #     (name, qty, unit, kcal, allergens, substitutes); подойдёт PyYAML
    #     (добавить в requirements.txt);
    #   - шаги: нумерованные пункты раздела `## Рецепт` -> Recipe['steps'];
    #   - у ингредиента без поля allergens значение None («состав неизвестен»),
    #     а не [] — по нему блюдо получает статус needs_check;
    #   - обязательные поля и коды аллергенов проверять по cook.config.ALLERGENS;
    #   - при ошибке записать в лог имя файла и причину и вернуть None.
    raise NotImplementedError


@lru_cache(maxsize=1)
def load_recipes() -> list[dict]:
    """Читает все рецепты (*.md) из RECIPES_DIR; некорректные файлы пропускает."""
    recipes = []
    for path in sorted(RECIPES_DIR.glob('*.md')):
        recipe = parse_recipe(path.read_text(encoding='utf-8'), path)
        if recipe and recipe.get('id'):
            recipes.append(recipe)
    return recipes


def get_recipe(recipe_id: str) -> dict | None:
    """Рецепт по id или None."""
    return next((r for r in load_recipes() if r.get('id') == recipe_id), None)
