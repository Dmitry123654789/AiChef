"""Собственный MCP-сервер AiChef"""
from typing import Annotated, Any

from mcp.server.fastmcp import FastMCP
from pydantic import Field

from cook.shopping import TOOL_NAME, build_shopping_list

# TODO(B-10, P1): реализовать сервер на пакете mcp (FastMCP) с минимум одним
#   инструментом, который есть смысл вызывать агенту, например
#   check_allergens(ingredients, banned) поверх cook.domain.check_allergens
#   или search_recipes(query) поверх cook.rag.search. Агент должен реально
#   вызывать его через MCP-клиент в конвейере, а не напрямую функцией;
#   описать запуск в README и проверить скриптом по образцу
#   scripts/check_vkusvill.py.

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
