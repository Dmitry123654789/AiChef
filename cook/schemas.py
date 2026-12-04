"""Договор между сайтом и ИИ-частью. Меняется только вместе с web/chat/ai_bridge.py."""
from typing import TypedDict


class RecipeSubstitute(TypedDict):
    """Безопасная замена ингредиента"""
    name: str
    kcal: int
    allergens: list | None


class RecipeIngredient(TypedDict):
    """Ингредиент рецепта"""
    name: str
    qty: float
    unit: str
    kcal: int
    allergens: list | None
    substitutes: list       # список RecipeSubstitute, может отсутствовать


class Recipe(TypedDict):
    """Рецепт из Markdown-файла: front-matter + шаги."""
    id: str
    title: str
    source_url: str | None
    cuisine: str | None
    servings: int
    minutes: int
    allergens: list         # аллергены блюда целиком
    tags: list
    ingredients: list       # список RecipeIngredient
    steps: list


class Ingredient(TypedDict):
    name: str
    qty: float
    unit: str
    price: int | None     # TODO(ИИ): цена из MCP ВкусВилла;
    kcal: int             # ккал на указанное количество
    allergens: list | None  # None = состав неизвестен, нужно проверить
    replaced_from: str | None


class AllergenCheck(TypedDict):
    status: str           # safe | needs_check | blocked
    contains: list        # ингредиенты с запрещёнными аллергенами
    unknown: list         # ингредиенты с неизвестным составом


class Dish(TypedDict):
    recipe_id: str
    title: str
    source_url: str | None
    servings: int
    cost: int
    calories_per_serving: int
    minutes: int
    allergen_check: AllergenCheck
    ingredients: list
    steps: list


class TurnResult(TypedDict):
    reply: str
    dishes: list          # новые блюда для холста
    people: int
    banned: list
    edit_all: str | None  # инструкция для всех блюд
    memory_suggestion: dict | None  # запись в память после согласия
