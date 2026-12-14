import asyncio
import os
import sys
from contextlib import asynccontextmanager
from datetime import timedelta

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp.shared.exceptions import McpError
from openai import APIConnectionError, APIError, APIStatusError

from cook.dialogue import DialogueError, DinnerDialogue
from cook.config import ConfigurationError, PROJECT_ROOT
from cook.llm import build_model_client
from cook.shopping import TOOL_NAME
from cook.vkusvill import StoreError


@asynccontextmanager
async def connect_shopping_tool():
    server = StdioServerParameters(
        command=sys.executable,
        args=["-m", "cook.mcp_server"],
        cwd=str(PROJECT_ROOT),
        env={key: os.environ[key] for key in ("YANDEX_API_KEY", "YANDEX_FOLDER_ID", "AICHEF_RECIPES_DIR")
             if key in os.environ},
    )
    async with stdio_client(server) as (read, write):
        async with ClientSession(read, write, read_timeout_seconds=timedelta(seconds=45)) as session:
            await session.initialize()
            tools = await session.list_tools()
            tool = next((item for item in tools.tools if item.name == TOOL_NAME), None)
            if tool is None:
                raise DialogueError("MCP-сервер не предоставил инструмент списка покупок.")
            yield session, tool


async def run_chat() -> None:
    client, model = build_model_client()
    async with client, connect_shopping_tool() as (session, tool):
        dialogue = DinnerDialogue(client, model, session, tool)
        print("AISHEF. Ужин с продуктами ВкусВилла. Для выхода введи /exit.")
        while True:
            try:
                user_text = input("Ты: ")
            except EOFError:
                return
            user_text = user_text.strip()
            if user_text == "/exit":
                return
            if not user_text:
                continue

            try:
                print(f"AISHEF: {await dialogue.reply(user_text)}")
            except APIConnectionError:
                print("AISHEF: не удалось связаться с Yandex AI Studio.", file=sys.stderr)
            except APIStatusError as exc:
                print(f"AISHEF: Yandex AI Studio вернул HTTP {exc.status_code}.", file=sys.stderr)
            except APIError:
                print("AISHEF: не удалось получить ответ от модели.", file=sys.stderr)
            except McpError:
                print("AISHEF: не удалось получить ответ от MCP-сервера.", file=sys.stderr)
            except (DialogueError, StoreError) as exc:
                print(f"AISHEF: {exc}", file=sys.stderr)


def main() -> int:
    try:
        asyncio.run(run_chat())
    except KeyboardInterrupt:
        return 0
    except ConfigurationError as exc:
        print(exc, file=sys.stderr)
        return 1
    except (OSError, McpError, DialogueError, ExceptionGroup):
        print("Не удалось запустить чат с локальным MCP-сервером.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
