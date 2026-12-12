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
    photo_url: str           # ссылка на фото блюда ("" если не найдена)
    ingredients: list        # список RecipeIngredient
    steps: list


class RecipeHit(TypedDict):
    """Результат поиска по рецептам (cook/rag.py)."""
    recipe_id: str
    title: str
    source_url: str | None
    section: str             # раздел документа, откуда взят фрагмент
    text: str                # рецепт
    score: float


# ---------- «Профиль человека» (агент Профиль → Планировщик, Проверка) ----------

class Profile(TypedDict):
    people: int | None
    days: int | None          # 1..MAX_DAYS
    meals: list               # приёмы пищи: «завтрак», «обед», «ужин»
    budget: int | None        # ₽ на всё меню
    banned: list              # коды аллергенов из cook.config.ALLERGENS
    preferences: list         # свободные пожелания: «без рыбы», «острое»


# ---------- блюдо, меню и корзина ----------

class AllergenCheck(TypedDict):
    status: str     # safe | needs_check | blocked
    contains: list  # ингредиенты с запрещёнными аллергенами
    unknown: list   # ингредиенты с неизвестным составом


class Ingredient(TypedDict):
    """Ингредиент блюда, пересчитанный на нужное число порций."""
    name: str
    qty: float
    unit: str
    price: int | None      # ₽; None, пока закупщик не нашёл товар
    xml_id: str | None     # id товара во ВкусВилле (ставит закупщик)
    kcal: int
    allergens: list | None  # None = состав неизвестен, нужно проверить
    replaced_from: str | None


class Dish(TypedDict):
    recipe_id: str
    title: str
    source_url: str | None
    source_note: str | None
    servings: int
    cost: int | None       # None, пока ни у одного ингредиента нет цены
    calories_per_serving: int
    minutes: int
    allergen_check: AllergenCheck
    ingredients: list      # список Ingredient
    steps: list
    day: int | None        # номер дня меню
    meal: str | None       # приём пищи


class Menu(TypedDict):
    """«Меню» (Планировщик → Закупщик → Проверка)."""
    dishes: list           # список Dish с заполненными day и meal
    rationale: str         # почему выбрано именно это меню (для ответа пользователю)


class CartItem(TypedDict):
    name: str
    unit: str
    qty: float
    price: int | None
    xml_id: str | None
    allergens: list | None


class Cart(TypedDict):
    items: list            # список CartItem
    total: int | None      # None, если нет ни одной цены
    unknown: list          # продукты с неизвестным составом
    removed: list          # продукты, убранные пользователем
    link: str | None       # ссылка на корзину во ВкусВилле


# ---------- вердикты агентов ----------

class JudgeVerdict(TypedDict):
    passed: bool
    reason: str            # что сказать пользователю, если passed=False


class CheckVerdict(TypedDict):
    status: str            # ok | menu_problem | cart_problem
    comment: str           # что не так: уходит Планировщику (menu_problem) или Закупщику (cart_problem)


# ---------- вход и выход ИИ-части ----------

class ChatState(TypedDict):
    """Состояние чата, которое сайт передаёт в cook.api.run_turn."""
    profile: dict
    dishes: list           # блюда, уже лежащие на холсте
    memory: dict           # память пользователя: {ключ: значение}


class TurnResult(TypedDict):
    reply: str
    dishes: list           # только новые блюда для холста
    profile: Profile
    edit_all: str | None   # инструкция для всех блюд на холсте (после смены профиля)
    memory_suggestion: dict | None  # {'key', 'value'}: запись в память, только после согласия
