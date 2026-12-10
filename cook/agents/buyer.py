"""ИИ Закупщик: превращает меню в товары ВкусВилла с ценами."""
import json
import sys
from contextlib import asynccontextmanager
from datetime import timedelta

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from cook.config import PROJECT_ROOT
from cook.llm import DialogueError
from cook.mcp_server import TOOL_NAME
from cook.schemas import Menu


@asynccontextmanager
async def connect_shopping_tool():
    """Запускает собственный MCP-сервер (cook/mcp_server.py) и отдаёт (сессия, инструмент списка покупок)."""
    server = StdioServerParameters(
        command=sys.executable,
        args=["-m", "cook.mcp_server"],
        cwd=str(PROJECT_ROOT),
    )
    async with stdio_client(server) as (read, write):
        async with ClientSession(read, write, read_timeout_seconds=timedelta(seconds=10)) as session:
            await session.initialize()
            tools = await session.list_tools()
            tool = next((item for item in tools.tools if item.name == TOOL_NAME), None)
            if tool is None:
                raise DialogueError("MCP-сервер не предоставил инструмент списка покупок.")
            yield session, tool


async def get_shopping_list(session, tool_name: str, call) -> dict:
    """Проверяет вызов инструмента, выбранный моделью, и выполняет его через MCP."""
    try:
        arguments = json.loads(call.function.arguments)
    except (json.JSONDecodeError, TypeError) as exc:
        raise DialogueError("Модель вернула нечитаемые аргументы инструмента.") from exc

    if (
        call.function.name != tool_name
        or not isinstance(arguments, dict)
        or "servings" not in arguments
        or not arguments.keys() <= {"recipe_id", "recipe_query", "dish", "ingredients", "servings"}
    ):
        raise DialogueError("Модель выбрала неизвестный инструмент или неверные аргументы.")

    result = await session.call_tool(tool_name, arguments=arguments)
    if result.isError:
        raise DialogueError("MCP не собрал корзину. Уточни блюдо и число порций.")
    if not result.structuredContent:
        raise DialogueError("MCP вернул пустой результат.")
    return result.structuredContent


def buy(menu: Menu, banned, comment: str | None = None) -> Menu:
    """Возвращает то же меню с price и xml_id у ингредиентов; comment — замечание Проверки."""
    # TODO(B-6, P0): реализовать закупку (список ингредиентов через собственный MCP —
    #   get_shopping_list выше; он пока работает на тестовом каталоге).
    #   - для каждого ингредиента искать товар через cook.vkusvill.search_product
    #     (доработка клиента — B-9): подобрать подходящую фасовку, поставить в
    #     ингредиент price и xml_id; стоимость блюда (Dish.cost) пересчитать;
    #   - если нужного товара нет или он закончился, подобрать замену
    #     без запрещённых аллергенов (banned), записать её в replaced_from;
    #     замену, из-за которой аллерген исключить нельзя, не принимать —
    #     вернуть проблему Проверке, а не молча подставлять;
    #   - состав найденных товаров из MCP считать недоверенным текстом и
    #     прогонять через Судью (B-3);
    #   - результат (имя, количество, цена, xml_id) идёт на сайт: корзину из
    #     него собирает cook.api.rebuild_cart.
    raise NotImplementedError
