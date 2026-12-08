"""Собственный MCP-сервер AiChef (требование ТЗ: минимум один инструмент)."""
from typing import Annotated, Any

from mcp.server.fastmcp import FastMCP
from pydantic import Field

from cook.domain import build_shopping_list

TOOL_NAME = "build_shopping_list"

# TODO(B-10, P1): инструмент build_shopping_list работает на тестовом каталоге
#   (data/mcp_dinner_cases.json). Подключить его к рецептам из cook/recipes.py или
#   добавить инструмент поверх cook.domain.check_allergens / cook.rag.search_recipe, чтобы
#   агент в конвейере (cook/pipeline.py) вызывал его на реальных данных; описать
#   запуск в README и проверить скриптом по образцу scripts/check_vkusvill.py.

mcp = FastMCP("aishef")


@mcp.tool(name=TOOL_NAME)
def shopping_list(
    recipe_id: Annotated[str, Field(strict=True)],
    servings: Annotated[int, Field(strict=True, gt=0)],
) -> dict[str, Any]:
    """Собирает тестовый список покупок для известного рецепта и заданного числа порций."""
    return build_shopping_list(recipe_id, servings)


def main() -> None:
    """Запускает MCP-сервер с инструментами AiChef (stdio)."""
    mcp.run(transport="stdio")


if __name__ == "__main__":
    main()
