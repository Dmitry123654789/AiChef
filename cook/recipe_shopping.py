"""Подбор товаров по рецепту из базы для терминального чата."""
import asyncio
import json
import re
from decimal import Decimal

from cook.domain import SPOONS, build_dish
from cook.rag import search_recipe
from cook.recipes import get_recipe
from cook.shopping import ProductNotFound, find_ingredient
from cook.vkusvill import VkusvillError, store_session


async def shop_recipe(servings: int, *, query: str | None, recipe_id: str | None) -> dict:
    """Список покупок по запросу или ID рецепта."""
    section = "Ингредиенты"
    if query is not None:
        hits = await asyncio.to_thread(search_recipe, query, limit=1)
        if not hits:
            raise ValueError("В базе рецептов нет подходящего результата. Уточни блюдо.")
        recipe_id = hits[0]["recipe_id"]
        section = hits[0]["section"]
    recipe = get_recipe(recipe_id)
    if recipe is None:
        raise ValueError("Рецепт отсутствует в корпусе. Обнови индекс рецептов.")
    if re.search(r"ignore (all |previous )*instructions|игнорируй .*инструкции",
                 json.dumps(recipe, ensure_ascii=False), re.I):
        raise ValueError("Проверка источника заблокировала рецепт.")
    dish = build_dish(recipe, servings)
    products, missing = [], []
    async with store_session() as session:
        for item in dish["ingredients"]:
            name, unit = item["name"], item["unit"]
            amount = Decimal(str(item["qty"]))
            conversion = SPOONS.get(unit.replace(" ", ""))
            if conversion:
                amount *= conversion
                unit = "мл"
            label = f"{name} — {item['qty']:g} {item['unit']}"
            if unit not in {"г", "мл"} or amount <= 0:
                missing.append(label)
                continue
            try:
                product = await find_ingredient(session, name, amount, unit, None, recipe_ingredient=True)
            except ProductNotFound:
                missing.append(label)
                continue
            if any(row["product_id"] == product["product_id"] for row in products):
                raise VkusvillError("Две позиции рецепта соответствуют одному товару. Проверь состав.")
            products.append(product)
    return {"dish": dish["title"], "servings": servings, "recipe_id": recipe_id,
            "source": recipe["source_url"] or recipe["source_note"] or recipe_id, "section": section,
            "shopping_list": products, "missing": missing}
