"""Собственный MCP-сервер AiChef (требование ТЗ: минимум один инструмент)."""


def main() -> None:
    """Запускает MCP-сервер с инструментами AiChef."""
    # TODO(B-10, P1): реализовать сервер на пакете mcp (FastMCP) с минимум одним
    #   инструментом, который есть смысл вызывать агенту, например
    #   check_allergens(ingredients, banned) поверх cook.domain.check_allergens
    #   или search_recipes(query) поверх cook.rag.search. Агент должен реально
    #   вызывать его через MCP-клиент в конвейере, а не напрямую функцией;
    #   описать запуск в README и проверить скриптом по образцу
    #   scripts/check_vkusvill.py.
    raise NotImplementedError


if __name__ == '__main__':
    main()
