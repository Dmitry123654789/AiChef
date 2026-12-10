"""Клиент официального MCP-сервера ВкусВилла (https://mcp.vkusvill.ru/mcp).

Единственный клиент для сайта и терминального чата. Используются тулы
vkusvill_products_search (q, mode, limit, fields) и
vkusvill_cart_link_create (products: [{id, q}], до 20 позиций).
Точные схемы: python scripts/check_vkusvill.py

Ошибки сети, протокола и тулов приводятся к VkusvillError с текстом для пользователя.

TODO(B-9, P1): параметры и формат ответов не проверены вживую — сверить
  со схемами из scripts/check_vkusvill.py. Дальше по порядку:
  1. Закупщику нужны несколько кандидатов с id, ценой, единицей, весом и
     признаком наличия (запасные варианты и замены, см. B-6).
  2. create_cart_link должен брать id (CartItem.xml_id, ставит закупщик) и
     количество из корзины и не искать товары заново (сейчас по 1 шт. первого
     найденного).
  3. Сценарий защиты «товар закончился»: передавать наличие закупщику.
"""
import asyncio
import logging
from contextlib import asynccontextmanager
from datetime import timedelta
from urllib.parse import urlsplit

from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

from cook.config import (VKUSVILL_ENABLED, VKUSVILL_MAX_ITEMS, VKUSVILL_MCP_URL,
                         VKUSVILL_TIMEOUT)

logger = logging.getLogger('cook.vkusvill')


class VkusvillError(RuntimeError):
    pass


@asynccontextmanager
async def store_session():
    if not VKUSVILL_ENABLED:
        raise VkusvillError("Интеграция с ВкусВиллом отключена (VKUSVILL_ENABLED=0)")
    try:
        async with asyncio.timeout(VKUSVILL_TIMEOUT):
            async with streamable_http_client(VKUSVILL_MCP_URL) as (read, write, _):
                async with ClientSession(read, write, read_timeout_seconds=timedelta(seconds=10)) as session:
                    await session.initialize()
                    yield session
    except VkusvillError:
        raise
    except Exception as exc:
        # MCP/anyio can wrap an error from the body in nested task groups.
        cause = exc
        while isinstance(cause, BaseExceptionGroup):
            cause = cause.exceptions[0]
        if isinstance(cause, VkusvillError):
            raise VkusvillError(str(cause)) from exc
        logger.warning("VkusVill MCP error: %s", type(cause).__name__)
        raise VkusvillError("Не удалось получить ответ от ВкусВилла. Попробуй ещё раз.") from exc


async def call_store(session, tool: str, arguments: dict) -> dict:
    result = await session.call_tool(tool, arguments)
    payload = result.structuredContent
    if result.isError or not isinstance(payload, dict) or payload.get("ok") is not True:
        raise VkusvillError("ВкусВилл не смог выполнить запрос.")
    data = payload.get("data")
    if not isinstance(data, dict):
        raise VkusvillError("ВкусВилл вернул данные в неизвестном формате.")
    return data


async def _cart_link(session, products: list[dict]) -> str:
    data = await call_store(session, "vkusvill_cart_link_create", {"products": products})
    link = data.get("link") or data.get("url") or data.get("cart_link")
    if isinstance(link, str):
        parts = urlsplit(link)
        if parts.scheme == "https" and parts.hostname in {"vkusvill.ru", "www.vkusvill.ru"}:
            return link
    raise VkusvillError("ВкусВилл не вернул ожидаемую ссылку на корзину.")


async def create_cart_link_async(products: list[dict]) -> str:
    """products: [{id, q}] -> ссылка (терминальный чат)."""
    async with store_session() as session:
        return await _cart_link(session, products)


def create_cart_link(items: list[dict]) -> dict:
    """items: [{name, ...}] -> {url, found, not_found} (сайт)."""
    async def run():
        products, not_found = [], []
        async with store_session() as session:
            for item in items[:VKUSVILL_MAX_ITEMS]:
                data = await call_store(session, "vkusvill_products_search", {
                    "q": item["name"], "mode": "custom", "limit": 10, "fields": ["id", "name"]})
                product_id = next((p["id"] for p in data.get("items") or []
                                   if isinstance(p, dict) and type(p.get("id")) is int), None)
                if product_id is None:
                    not_found.append(item["name"])
                else:
                    products.append({"id": product_id, "q": 1})
            if not products:
                raise VkusvillError("Ни один товар не найден во ВкусВилле")
            url = await _cart_link(session, products)
        return {"url": url, "found": len(products), "not_found": not_found}
    return asyncio.run(run())


def list_tools() -> list[dict]:
    async def run():
        async with store_session() as session:
            listed = await session.list_tools()
            return [{"name": t.name, "schema": t.inputSchema} for t in listed.tools]
    return asyncio.run(run())
