"""Договор между агентами, сайтом и ИИ-частью: форматы данных (JSON).
"""
from typing import TypedDict


# ---------- рецепты (data/recipes/*.md, раздел A) ----------

class RecipeSubstitute(TypedDict):
    """Безопасная замена ингредиента."""
    name: str
    kcal: int
    allergens: list | None


class RecipeIngredient(TypedDict):
    """Ингредиент рецепта на servings порций."""
    name: str
    qty: float
    unit: str
    kcal: int
    allergens: list | None  # None = состав неизвестен, нужно проверить
    substitutes: list       # список RecipeSubstitute, может отсутствовать


class Recipe(TypedDict):
    """Рецепт из Markdown-файла: front-matter + шаги."""
    id: str
    title: str
    source_url: str | None
    source_note: str | None  # источник без ссылки (книга, документ и т.п.)
    cuisine: str | None
    servings: int
    minutes: int
    allergens: list          # аллергены блюда целиком
    tags: list
    ingredients: list        # список RecipeIngredient
    steps: list


class RecipeHit(TypedDict):
    """Результат поиска по рецептам (cook/rag.py)."""
    recipe_id: str
    title: str
    source_url: str | None
    section: str             # раздел документа, откуда взят фрагмент
    score: float
