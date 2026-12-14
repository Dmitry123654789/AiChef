"""Собственный MCP-сервер AiChef (stdio): python -m cook.mcp_server."""
from __future__ import annotations

from mcp.server.fastmcp import FastMCP

from cook.tools import execute_search_advice

mcp = FastMCP("aichef")


@mcp.tool()
def search_advice(query: str) -> dict:
    """Ищет советы по готовке: почему не получилось блюдо и как это исправить.

    Args:
        query: Вопрос пользователя, например 'почему опадает бисквит'.
    """
    return execute_search_advice({"query": query})


def main() -> None:
    """Запускает сервер через stdin/stdout."""
    mcp.run(transport="stdio")


if __name__ == "__main__":
    main()
