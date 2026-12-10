import asyncio
from contextlib import asynccontextmanager
from datetime import timedelta
from urllib.parse import urlsplit

from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client


ENDPOINT = "https://mcp.vkusvill.ru/mcp"


class StoreError(RuntimeError):
    pass


@asynccontextmanager
async def store_session():
    try:
        async with asyncio.timeout(35):
            async with streamable_http_client(ENDPOINT) as (read, write, _):
                async with ClientSession(read, write, read_timeout_seconds=timedelta(seconds=10)) as session:
                    await session.initialize()
                    yield session
    except StoreError:
        raise
    except Exception as exc:
        # MCP/anyio can wrap an error from the body in nested task groups.
        cause = exc
        while isinstance(cause, BaseExceptionGroup):
            cause = cause.exceptions[0]
        if isinstance(cause, StoreError):
            raise StoreError(str(cause)) from exc
        raise StoreError("Не удалось получить ответ от ВкусВилла. Попробуй ещё раз.") from exc


async def call_store(session, tool: str, arguments: dict) -> dict:
    result = await session.call_tool(tool, arguments)
    payload = result.structuredContent
    if result.isError or not isinstance(payload, dict) or payload.get("ok") is not True:
        raise StoreError("ВкусВилл не смог выполнить запрос.")
    data = payload.get("data")
    if not isinstance(data, dict):
        raise StoreError("ВкусВилл вернул данные в неизвестном формате.")
    return data


async def create_cart_link(products: list[dict]) -> str:
    async with store_session() as session:
        data = await call_store(session, "vkusvill_cart_link_create", {"products": products})
    link = data.get("link") or data.get("url") or data.get("cart_link")
    if isinstance(link, str):
        parts = urlsplit(link)
        if parts.scheme == "https" and parts.hostname in {"vkusvill.ru", "www.vkusvill.ru"}:
            return link
    raise StoreError("ВкусВилл не вернул ожидаемую ссылку на корзину.")
