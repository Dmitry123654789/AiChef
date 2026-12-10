"""Собственный MCP-сервер AiChef (требование ТЗ: минимум один инструмент)."""
from typing import Annotated, Any

from mcp.server.fastmcp import FastMCP
from pydantic import Field

from cook.shopping import Ingredient, TOOL_NAME, build_shopping_list
from cook.recipe_shopping import shop_recipe
from cook.shopping import load_recipe


mcp = FastMCP("aishef")


@mcp.tool(name=TOOL_NAME)
async def shopping_list(
    servings: Annotated[int, Field(strict=True, gt=0)],
    dish: Annotated[str, Field(min_length=1, max_length=160)] | None = None,
    ingredients: Annotated[list[Ingredient], Field(min_length=1, max_length=30)] | None = None,
    recipe_id: str | None = None,
    recipe_query: Annotated[str, Field(min_length=1, max_length=400)] | None = None,
) -> dict[str, Any]:
    """Подбор для любого блюда: dish, servings и ingredients с количеством на одну порцию.
    query — название товара в именительном падеже, unit — г, мл или уп (упаковки).
    Для блюда из базы передай только recipe_query и servings; при пересчёте — recipe_id и servings.
    Для покупки продуктов передай servings=1 и ingredients (обязательно).
    Например: {"servings":1,"ingredients":[{"query":"морковь","amount":500,"unit":"г"}]}.
    """
    if recipe_query:
        # Поиск в базе определяет состав, даже если модель продублировала название блюда.
        return await shop_recipe(servings, query=recipe_query, recipe_id=None)
    if recipe_id and recipe_id != load_recipe()["id"]:
        return await shop_recipe(servings, query=None, recipe_id=recipe_id)
    return await build_shopping_list(recipe_id, servings, dish, ingredients)


def main() -> None:
    """Запускает MCP-сервер с инструментами AiChef (stdio)."""
    mcp.run(transport="stdio")


if __name__ == "__main__":
    main()
