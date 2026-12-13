"""Клиент официального MCP-сервера ВкусВилла (https://mcp.vkusvill.ru/mcp).

Единственный клиент для сайта и терминального чата. Используются тулы
vkusvill_products_search (q, mode, limit, fields) и
vkusvill_cart_link_create (products: [{id, q}], до 100 позиций).
Не больше 60 запросов в минуту: клиент сам выдерживает паузы.
Точные схемы: python scripts/check_vkusvill.py

Ошибки сети, протокола и тулов приводятся к VkusvillError с текстом для пользователя.
"""
import asyncio
import logging
import math
import threading
import time
from collections import deque
from contextlib import asynccontextmanager
from html import unescape
from datetime import timedelta
from urllib.parse import urlsplit

import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from mcp.shared._httpx_utils import MCP_DEFAULT_SSE_READ_TIMEOUT, MCP_DEFAULT_TIMEOUT

from cook.config import (VKUSVILL_ENABLED, VKUSVILL_MAX_ITEMS, VKUSVILL_MCP_URL,
                         VKUSVILL_RATE_LIMIT, VKUSVILL_RATE_WINDOW, VKUSVILL_READ_TIMEOUT,
                         VKUSVILL_RETRY_DELAYS, VKUSVILL_TIMEOUT)

logger = logging.getLogger('cook.vkusvill')
LOG_CHARS = 2000


class VkusvillError(RuntimeError):
    """Ошибка ВкусВилла с текстом для пользователя."""


_sent = deque()
_sent_lock = threading.Lock()


async def _wait_turn() -> None:
    """Ждёт, пока запросов за последнее окно не станет меньше лимита (общий счёт на процесс)."""
    while True:
        with _sent_lock:
            now = time.monotonic()
            while _sent and now - _sent[0] >= VKUSVILL_RATE_WINDOW:
                _sent.popleft()
            if len(_sent) < VKUSVILL_RATE_LIMIT:
                _sent.append(now)
                return
            delay = VKUSVILL_RATE_WINDOW - (now - _sent[0])
        logger.info('ВкусВилл: выбран лимит запросов, пауза %.0f с', delay)
        await asyncio.sleep(delay)


class _PatientClient(httpx.AsyncClient):
    """HTTP-клиент, который не превышает лимит запросов и повторяет отклонённые с 429."""

    async def send(self, request, **kwargs):
        """Отправляет запрос с учётом лимита и повторами."""
        for delay in VKUSVILL_RETRY_DELAYS:
            await _wait_turn()
            response = await super().send(request, **kwargs)
            if response.status_code != 429:
                return response
            after = response.headers.get('retry-after', '')
            await response.aclose()
            delay = min(int(after), VKUSVILL_RATE_WINDOW) if after.isdigit() else delay
            logger.info('ВкусВилл: лимит запросов, повтор через %s с', delay)
            await asyncio.sleep(delay)
        await _wait_turn()
        return await super().send(request, **kwargs)


def describe_error(exc: BaseException) -> str:
    """Причина сбоя одной строкой, без справочных ссылок httpx."""
    if isinstance(exc, httpx.HTTPStatusError):
        return f'HTTP {exc.response.status_code}'
    return f'{type(exc).__name__}: {" ".join(str(exc).split())[:LOG_CHARS]}'


@asynccontextmanager
async def store_session(timeout: float = VKUSVILL_TIMEOUT):
    """Открытая MCP-сессия ВкусВилла."""
    if not VKUSVILL_ENABLED:
        raise VkusvillError("Интеграция с ВкусВиллом отключена (VKUSVILL_ENABLED=0)")
    try:
        async with asyncio.timeout(timeout + VKUSVILL_RATE_WINDOW):
            timeouts = httpx.Timeout(MCP_DEFAULT_TIMEOUT, read=MCP_DEFAULT_SSE_READ_TIMEOUT)
            async with _PatientClient(timeout=timeouts) as http:
                async with streamable_http_client(VKUSVILL_MCP_URL, http_client=http) as (read, write, _):
                    async with ClientSession(
                            read, write,
                            read_timeout_seconds=timedelta(seconds=VKUSVILL_READ_TIMEOUT)) as session:
                        await session.initialize()
                        yield session
    except VkusvillError:
        raise
    except Exception as exc:
        # MCP и anyio оборачивают ошибку из тела блока во вложенные группы
        cause = exc
        while isinstance(cause, BaseExceptionGroup):
            cause = cause.exceptions[0]
        if isinstance(cause, VkusvillError):
            raise VkusvillError(str(cause)) from exc
        logger.warning("VkusVill MCP error: %s", describe_error(cause))
        raise VkusvillError("Не удалось получить ответ от ВкусВилла. Попробуй ещё раз.") from exc


def search_arguments(query: str, limit: int = 6) -> dict:
    """Аргументы тула vkusvill_products_search."""
    return {"q": query, "mode": "custom", "limit": limit,
            "fields": ["id", "name", "unit", "weight", "price"]}


def parse_products(data: dict) -> list[dict]:
    """Товары из поля data ответа vkusvill_products_search.

    Формат ответа: structuredContent = {"ok": true, "data": {"meta": {...}, "items": [...]}}.
    Товар: id (int), name (str с HTML-сущностями), unit (str, например «шт»),
    weight {"value": число, "unit": «кг»} — есть не у всех товаров, price {"current": число, "currency": "RUB", ...}.
    KeyError или TypeError означают, что формат изменился.
    """
    return [{
        "id": item["id"],
        "name": " ".join(unescape(item["name"]).split()),
        "price": item["price"]["current"],
        "unit": item["unit"],
        "weight": item.get("weight"),
    } for item in data["items"]]


async def call_store(session, tool: str, arguments: dict) -> dict:
    """Вызывает тул и возвращает structuredContent["data"]."""
    result = await session.call_tool(tool, arguments)
    payload = result.structuredContent
    if result.isError or not payload or payload.get("ok") is not True or not isinstance(payload.get("data"), dict):
        logger.warning("VkusVill %s %s: отказ: %s", tool, arguments, str(payload or result)[:LOG_CHARS])
        raise VkusvillError("ВкусВилл не смог выполнить запрос.")
    return payload["data"]


async def _cart_link(session, products: list[dict]) -> str:
    """Ссылка на корзину для одной партии товаров."""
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


def _quantity(item: dict) -> float:
    """Количество для ссылки: штучные товары округляются вверх, весовые — до сотых."""
    amount = item.get('buy') or 1
    amount = math.ceil(round(amount, 2)) if item.get('buy_unit') == 'шт' else round(amount, 2)
    return min(max(amount, 0.01), 40)


def create_cart_link(items: list[dict]) -> dict:
    """items: CartItem -> {url, found, not_found} (сайт).

    В ссылку попадают только позиции с xml_id: этот товар выбрал закупщик с учётом аллергенов.
    Остальные уходят в not_found, поиска по названию нет.
    Если позиций больше VKUSVILL_MAX_ITEMS, добавляет urls — все ссылки по порядку.
    """
    quantities, not_found = {}, []
    for item in items:
        if not item.get("xml_id"):
            not_found.append(item["name"])
            continue
        product_id = int(item["xml_id"])
        quantities[product_id] = min(round(quantities.get(product_id, 0) + _quantity(item), 2), 40)
    if not quantities:
        raise VkusvillError("Ни один товар не найден во ВкусВилле")
    products = [{"id": product_id, "q": q} for product_id, q in quantities.items()]

    async def run():
        """Все ссылки в одной сессии."""
        async with store_session() as session:
            return [await _cart_link(session, products[i:i + VKUSVILL_MAX_ITEMS])
                    for i in range(0, len(products), VKUSVILL_MAX_ITEMS)]

    urls = asyncio.run(run())
    return {"url": urls[0], "found": len(products), "not_found": not_found,
            **({"urls": urls} if len(urls) > 1 else {})}


def raw_search(query: str) -> dict:
    """Ответ поиска товаров без разбора (для сверки формата)."""
    async def run():
        """Сырой ответ поиска."""
        async with store_session() as session:
            result = await session.call_tool("vkusvill_products_search", search_arguments(query, 3))
            return result.model_dump(mode="json")
    return asyncio.run(run())


def list_tools() -> list[dict]:
    """Инструменты сервера и их схемы."""
    async def run():
        """Схемы инструментов."""
        async with store_session() as session:
            listed = await session.list_tools()
            return [{"name": t.name, "schema": t.inputSchema} for t in listed.tools]
    return asyncio.run(run())
