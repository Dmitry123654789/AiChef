"""Договор между сайтом и ИИ-частью. Меняется только вместе с web/chat/ai_bridge.py."""
from typing import TypedDict


class Ingredient(TypedDict):
    name: str
    qty: float
    unit: str
    price: int            # руб. на указанное количество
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
    edit_all: str | None  # инструкция для всех блюд на холсте (нужно подтверждение)
    memory_suggestion: dict | None  # {"key", "value"}: записать в память только после согласия
