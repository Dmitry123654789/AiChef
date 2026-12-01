"""Клиент официального MCP-сервера ВкусВилла (https://mcp.vkusvill.ru/mcp).

Используются тулы: vkusvill_products_search (q, page, sort) и
vkusvill_cart_link_create (products: [{xml_id, q}], до 20 позиций).
Точные схемы смотрите командой: python scripts/check_vkusvill.py
"""
import asyncio
import json
import logging
import re

from cook.config import (VKUSVILL_ENABLED, VKUSVILL_MAX_ITEMS, VKUSVILL_MCP_URL,
                         VKUSVILL_TIMEOUT)

logger = logging.getLogger('chef.vkusvill')

_LINK_RE = re.compile(r'https://vkusvill\.ru/\?share_basket=\d+')


class VkusvillError(Exception):
    pass


async def _run(fn):
    try:
        from mcp import ClientSession
        from mcp.client.streamable_http import streamablehttp_client
    except ImportError as exc:
        raise VkusvillError('Не установлен пакет mcp (pip install mcp)') from exc

    async with streamablehttp_client(VKUSVILL_MCP_URL) as (read, write, _):
        async with ClientSession(read, write) as session:
            await session.initialize()
            return await fn(session)


def _call(fn):
    if not VKUSVILL_ENABLED:
        raise VkusvillError('Интеграция с ВкусВиллом отключена (VKUSVILL_ENABLED=0)')
    try:
        return asyncio.run(asyncio.wait_for(_run(fn), VKUSVILL_TIMEOUT))
    except VkusvillError:
        raise
    except asyncio.TimeoutError as exc:
        raise VkusvillError('ВкусВилл не ответил вовремя') from exc
    except Exception as exc:  # сеть, протокол и т.д.: показываем пользователю кратко
        logger.warning('VkusVill MCP error: %s', type(exc).__name__)
        raise VkusvillError(f'Ошибка связи с ВкусВиллом: {type(exc).__name__}') from exc


def _text(result) -> str:
    if getattr(result, 'isError', False):
        raise VkusvillError('ВкусВилл вернул ошибку инструмента')
    return ''.join(getattr(c, 'text', '') for c in result.content)


def list_tools() -> list[dict]:
    async def fn(session):
        listed = await session.list_tools()
        return [{'name': t.name, 'schema': t.inputSchema} for t in listed.tools]
    return _call(fn)


def search_product(query: str) -> dict | None:
    async def fn(session):
        res = await session.call_tool('vkusvill_products_search', {'q': query})
        data = json.loads(_text(res))
        products = data.get('products') or []
        return products[0] if products else None
    return _call(fn)


def create_cart_link(items: list[dict]) -> dict:
    """items: [{name, qty, unit}] -> {url, found, not_found}."""
    items = items[:VKUSVILL_MAX_ITEMS]

    async def fn(session):
        products, not_found = [], []
        for item in items:
            res = await session.call_tool('vkusvill_products_search', {'q': item['name']})
            found = (json.loads(_text(res)).get('products') or [])
            if not found:
                not_found.append(item['name'])
                continue
            first = found[0]
            products.append({'xml_id': first.get('xml_id') or first.get('id'), 'q': 1})
        if not products:
            raise VkusvillError('Ни один товар не найден во ВкусВилле')
        res = await session.call_tool('vkusvill_cart_link_create', {'products': products})
        match = _LINK_RE.search(_text(res))
        if not match:
            raise VkusvillError('ВкусВилл не вернул ссылку на корзину')
        return {'url': match.group(0), 'found': len(products), 'not_found': not_found}
    return _call(fn)
