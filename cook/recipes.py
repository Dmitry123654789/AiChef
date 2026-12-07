"""Загрузка рецептов из Markdown-файлов (*.md: front-matter + шаги).

Структура данных — schemas.Recipe.
"""
import logging
import re
from functools import lru_cache
from pathlib import Path

import yaml

from cook.config import ALLERGENS, RECIPES_DIR

logger = logging.getLogger('cook.recipes')

_FRONT_MATTER = re.compile(r"^---\s*\n(.*?)\n---\s*\n(.*)$", re.S)
_RECIPE_SECTION = re.compile(r"^##\s+Рецепт\s*$(.*?)(?=^##\s|\Z)", re.S | re.M)
_STEP = re.compile(r"^\d+\.\s+(.*)$", re.M)
_REQUIRED = ('id', 'title', 'servings', 'minutes', 'ingredients')


def _unknown_codes(allergens) -> list:
    """Коды, которых нет в cook.config.ALLERGENS; None (состав неизвестен) ошибкой не считается."""
    if allergens is None:
        return []
    if not isinstance(allergens, list):
        return [allergens]
    return [code for code in allergens if code not in ALLERGENS]


def parse_recipe(text: str, path=None) -> dict | None:
    """Разбирает Markdown-рецепт в schemas.Recipe; None, если файл некорректен."""
    name = Path(path).name if path else '<text>'

    match = _FRONT_MATTER.match(text)
    if not match:
        logger.warning('%s: нет YAML front-matter', name)
        return None
    try:
        meta = yaml.safe_load(match.group(1))
    except yaml.YAMLError as exc:
        logger.warning('%s: некорректный YAML: %s', name, exc)
        return None
    if not isinstance(meta, dict):
        logger.warning('%s: front-matter не является словарём', name)
        return None

    missing = [key for key in _REQUIRED if not meta.get(key)]
    if missing:
        logger.warning('%s: нет обязательных полей: %s', name, ', '.join(missing))
        return None

    meta.setdefault('allergens', [])
    meta.setdefault('tags', [])
    bad = _unknown_codes(meta['allergens'])
    for ing in meta['ingredients']:
        # нет поля allergens -> None: состав неизвестен, блюдо получит статус needs_check
        ing.setdefault('allergens', None)
        ing.setdefault('substitutes', [])
        bad += _unknown_codes(ing['allergens'])
        for sub in ing['substitutes']:
            sub.setdefault('allergens', None)
            bad += _unknown_codes(sub['allergens'])
    if bad:
        logger.warning('%s: неизвестные коды аллергенов: %s', name, ', '.join(map(str, bad)))
        return None

    body = match.group(2)
    section = _RECIPE_SECTION.search(body)
    steps = [s.strip() for s in _STEP.findall(section.group(1) if section else body)]
    return {**meta, 'steps': steps}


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
