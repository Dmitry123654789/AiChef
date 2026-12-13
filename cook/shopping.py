"""Подбор товаров и пересчёт количества в единицы магазина."""
import json
import re
from decimal import Decimal, ROUND_CEILING
from html import unescape
from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from cook.vkusvill import VkusvillError, call_store, store_session


TOOL_NAME = "build_shopping_list"


class ProductNotFound(VkusvillError):
    """Подходящего товара нет."""


RECIPE_PATH = Path(__file__).parent.parent / "data" / "recipes" / "chicken_rice_broccoli.json"


def load_recipe() -> dict:
    """Сохранённый рецепт курицы с рисом."""
    return json.loads(RECIPE_PATH.read_text(encoding="utf-8"))


class Ingredient(BaseModel):
    """Продукт и количество на одну порцию."""
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    query: Annotated[str, Field(min_length=1, max_length=100)]
    amount: Annotated[float, Field(gt=0, le=100000, strict=True, allow_inf_nan=False)]
    unit: Literal["г", "мл", "уп"]


def purchase_quantity(item: dict, amount: Decimal, unit: str = "г", exact: bool = False) -> Decimal | None:
    """Сколько купить в единицах магазина; exact=True — без округления до целых упаковок."""
    def whole(value: Decimal) -> Decimal:
        """Округляет до целых упаковок, если нужно."""
        return value if exact else value.to_integral_value(rounding=ROUND_CEILING)

    if unit == "уп":
        return whole(amount) if item.get("unit") == "шт" else None
    bulk = "кг" if unit == "г" else "л"
    if item.get("unit") == bulk:
        return (amount / 1000).quantize(Decimal("0.01"), rounding=ROUND_CEILING)
    if unit == "мл" and item.get("unit") == "шт":
        volume = re.search(r"\b(\d+(?:[.,]\d+)?)\s*(мл|л)\b", unescape(item["name"]).lower())
        if volume:
            size = Decimal(volume[1].replace(",", ".")) * (1000 if volume[2] == "л" else 1)
            if size > 0:
                return whole(amount / size)
    weight = item.get("weight")
    if item.get("unit") != "шт" or not isinstance(weight, dict):
        return None
    scale = {bulk: 1000, unit: 1}.get(weight.get("unit"))
    value = weight.get("value")
    if scale is None or type(value) not in (int, float):
        return None
    pack = Decimal(str(value)) * scale
    if pack.is_finite() and pack > 0:
        return whole(amount / pack)
    return None


async def build_shopping_list(recipe_id: str | None, servings: int, dish: str | None = None,
                              ingredients: list[Ingredient] | None = None) -> dict:
    """Ищет товары для блюда на servings порций."""
    if type(servings) is not int or servings < 1:
        raise ValueError("Число порций должно быть положительным целым числом.")

    if recipe_id is not None:
        recipe = load_recipe()
        if recipe_id != recipe["id"] or dish is not None or ingredients is not None:
            raise ValueError("Передай известный ID или название и ингредиенты блюда.")
        dish = recipe["dish"]
        rows = [(i["query"], Decimal(i["grams"]) / recipe["servings"], "г", i["catalog_name"])
                for i in recipe["ingredients"]]
    else:
        if not ingredients:
            raise ValueError("Для списка покупок нужны продукты с количествами.")
        dish = (dish or "").strip() or "Покупки"
        rows = [(i.query, Decimal(str(i.amount)), i.unit, None) for i in ingredients]

    shopping_list = []
    async with store_session() as session:
        for query, amount, unit, catalog_name in rows:
            product = await find_ingredient(session, query, amount * servings, unit, catalog_name)
            if any(row["product_id"] == product["product_id"] for row in shopping_list):
                raise VkusvillError("Два ингредиента совпали с одним товаром. Объедини количества.")
            shopping_list.append(product)
    return {"dish": dish, "servings": servings, "shopping_list": shopping_list}


async def find_ingredient(session, query: str, amount: Decimal, unit: str, catalog_name: str | None,
                          *, recipe_ingredient: bool = False) -> dict:
    """Первый подходящий товар с известной фасовкой."""
    data = await call_store(session, "vkusvill_products_search", {
        "q": query, "mode": "custom", "limit": 10,
        "fields": ["id", "name", "unit", "weight", "category"],
    })
    items = data.get("items")
    if not isinstance(items, list):
        raise VkusvillError("ВкусВилл вернул неизвестный формат каталога.")
    for item in items:
        if not isinstance(item, dict) or type(item.get("id")) is not int or item["id"] <= 0:
            continue
        if not isinstance(item.get("name"), str):
            continue
        categories = {c.get("slug") for c in item.get("category") or [] if isinstance(c, dict)}
        if recipe_ingredient and "gotovaya-eda" in categories:
            continue
        name = " ".join(unescape(item["name"]).split())
        base_name = re.sub(r"[, ]+\d+(?:[.,]\d+)?\s*(?:кг|г)$", "", name)
        if catalog_name and base_name.casefold() != catalog_name.casefold():
            continue
        if not catalog_name:
            words = re.findall(r"\w+", base_name.casefold().replace("ё", "е"))
            requested = re.findall(r"\w+", query.casefold().replace("ё", "е"))
            if "makarony" in categories and words[:1] == ["макароны"] and "макароны" not in requested:
                words = words[1:]
            # Например, «Капуста брокколи» и «Крупа гречневая».
            if words and words[0] in {"капуста", "крупа"} and words[0] not in requested:
                words = words[1:]
            if not requested or sorted(words[:len(requested)]) != sorted(requested):
                continue
        quantity = purchase_quantity(item, amount, unit)
        if quantity is None:
            continue
        if quantity > 40:
            raise VkusvillError("Количество товара превышает предел ВкусВилла. Уменьши число порций.")
        return {
            "product_id": item["id"], "name": name, "quantity": float(amount),
            "unit": "g" if unit == "г" else unit, "purchase_quantity": float(quantity), "purchase_unit": item["unit"],
        }
    raise ProductNotFound(f"Не найден подходящий товар с известной фасовкой: {query}. Уточни название или единицу покупки.")
