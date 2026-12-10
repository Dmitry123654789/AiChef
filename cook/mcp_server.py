from typing import Annotated, Any

from mcp.server.fastmcp import FastMCP
from pydantic import Field

from cook.shopping import Ingredient, TOOL_NAME, build_shopping_list


mcp = FastMCP("aishef")


@mcp.tool(name=TOOL_NAME)
async def shopping_list(
    servings: Annotated[int, Field(strict=True, gt=0)],
    dish: Annotated[str, Field(min_length=1, max_length=160)] | None = None,
    ingredients: Annotated[list[Ingredient], Field(min_length=1, max_length=30)] | None = None,
    recipe_id: str | None = None,
) -> dict[str, Any]:
    """Подбор для любого блюда: dish, servings и ingredients с количеством на одну порцию.
    query — название товара в именительном падеже, unit — г, мл или уп (упаковки).
    Для прямого списка покупок servings=1. Для сохранённого рецепта достаточно recipe_id и servings.
    """
    return await build_shopping_list(recipe_id, servings, dish, ingredients)


if __name__ == "__main__":
    mcp.run(transport="stdio")
