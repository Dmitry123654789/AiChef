from typing import Annotated, Any

from mcp.server.fastmcp import FastMCP
from pydantic import Field

from cook.shopping import TOOL_NAME, build_shopping_list


mcp = FastMCP("aishef")


@mcp.tool(name=TOOL_NAME)
def shopping_list(
    recipe_id: Annotated[str, Field(strict=True)],
    servings: Annotated[int, Field(strict=True, gt=0)],
) -> dict[str, Any]:
    """Собирает тестовый список покупок для известного рецепта и заданного числа порций."""
    return build_shopping_list(recipe_id, servings)


if __name__ == "__main__":
    mcp.run(transport="stdio")
