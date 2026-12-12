"""Загрузка рецептов из Markdown-файлов (*.md: front-matter + шаги).

Структура данных — schemas.Recipe.
"""
import logging
import re
from functools import lru_cache

import yaml

from cook.config import ALLERGENS, RECIPES_DIR

logger = logging.getLogger(__name__)

# Front-matter между строками `---` и тело документа.
_FRONT_MATTER_RE = re.compile(r'^---\s*\n(.*?)\n---\s*\n(.*)$', re.S)
# Раздел с шагами: `## Рецепт` до следующего `## ` или конца документа.
_SECTION_RE = re.compile(r'^##\s+Рецепт\s*$(.*?)(?=^##\s|\Z)', re.M | re.S)
# Нумерованные пункты (шаги).
_STEP_RE = re.compile(r'^\s*\d+\.\s+(.*)$', re.M)

# Обязательные поля рецепта.
_REQUIRED_FIELDS = ('id', 'title', 'servings', 'minutes', 'ingredients')
# Обязательные поля ингредиента.
_REQUIRED_INGREDIENT_FIELDS = ('name', 'qty', 'unit', 'kcal')


def _extract_steps(body: str) -> list[str]:
    """Нумерованные пункты раздела `## Рецепт` (или всего тела, если раздела нет)."""
    match = _SECTION_RE.search(body)
    section = match.group(1) if match else body
    return [step.strip() for step in _STEP_RE.findall(section) if step.strip()]


def _check_allergens_code(value, where: str) -> list | None:
    """Проверяет список кодов аллергенов; None оставляет как есть («неизвестно»)."""
    if value is None:
        return None
    if not isinstance(value, list):
        raise ValueError(f'{where}: allergens должен быть списком или null')
    unknown = [code for code in value if code not in ALLERGENS]
    if unknown:
        raise ValueError(f'{where}: неизвестные коды аллергенов {unknown}')
    return value


def _normalize_substitute(raw, where: str) -> dict:
    """Приводит замену ингредиента к schemas.RecipeSubstitute."""
    if not isinstance(raw, dict):
        raise ValueError(f'{where}: замена должна быть словарём')
    if not raw.get('name') or 'kcal' not in raw:
        raise ValueError(f'{where}: у замены обязательны name и kcal')
    return {
        'name': str(raw['name']),
        'kcal': raw['kcal'],
        'allergens': _check_allergens_code(raw.get('allergens'), where),
    }


def _normalize_ingredient(raw, where: str) -> dict:
    """Приводит ингредиент к schemas.RecipeIngredient."""
    if not isinstance(raw, dict):
        raise ValueError(f'{where}: ингредиент должен быть словарём')
    missing = [field for field in _REQUIRED_INGREDIENT_FIELDS if field not in raw]
    if missing:
        raise ValueError(f'{where}: у ингредиента нет полей {missing}')

    # Отсутствие ключа allergens => None («состав неизвестен», статус needs_check).
    allergens = _check_allergens_code(
        raw['allergens'] if 'allergens' in raw else None, where)

    substitutes = [
        _normalize_substitute(sub, where)
        for sub in (raw.get('substitutes') or [])
    ]

    return {
        'name': str(raw['name']),
        'qty': raw['qty'],
        'unit': str(raw['unit']),
        'kcal': raw['kcal'],
        'allergens': allergens,
        'substitutes': substitutes,
    }


def parse_recipe(text: str, path=None) -> dict | None:
    """Разбирает Markdown-рецепт в schemas.Recipe; None, если файл некорректен."""
    name = getattr(path, 'name', path) if path is not None else '<text>'
    try:
        match = _FRONT_MATTER_RE.match(text)
        if not match:
            raise ValueError('нет front-matter (--- ... ---)')

        meta = yaml.safe_load(match.group(1))
        if not isinstance(meta, dict):
            raise ValueError('front-matter не является словарём')

        missing = [field for field in _REQUIRED_FIELDS if not meta.get(field)]
        if missing:
            raise ValueError(f'нет обязательных полей {missing}')

        ingredients = [
            _normalize_ingredient(item, f'ingredient[{i}]')
            for i, item in enumerate(meta['ingredients'])
        ]
        if not ingredients:
            raise ValueError('список ingredients пуст')

        steps = _extract_steps(match.group(2))
        if not steps:
            raise ValueError('не найдено шагов в разделе "## Рецепт"')

        return {
            'id': str(meta['id']),
            'title': str(meta['title']),
            'source_url': meta.get('source_url'),
            'source_note': meta.get('source_note'),
            'cuisine': meta.get('cuisine'),
            'servings': meta['servings'],
            'minutes': meta['minutes'],
            'allergens': _check_allergens_code(meta.get('allergens') or [], 'recipe'),
            'tags': meta.get('tags') or [],
            'photo_url': meta.get('photo_url') or '',
            'ingredients': ingredients,
            'steps': steps,
        }
    except Exception as exc:  # noqa: BLE001 — некорректный файл не должен ломать загрузку
        logger.error('Не удалось разобрать рецепт %s: %s', name, exc)
        return None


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
