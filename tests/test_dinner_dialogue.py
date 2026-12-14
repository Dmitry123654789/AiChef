import asyncio
import json
from contextlib import asynccontextmanager
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

from openai.types.chat import ChatCompletion
from mcp.shared.memory import create_connected_server_and_client_session
import pytest

from cook.cli import connect_shopping_tool
from cook.dialogue import DialogueError, DinnerDialogue
from cook.mcp_server import mcp
from cook.shopping import build_shopping_list, load_recipe
from cook.vkusvill import VkusvillError


CASES = json.loads((Path(__file__).parents[1] / "data/mcp_dinner_cases.json").read_text("utf-8"))["cases"]
CATALOG = {
    "филе грудки цыпленка": [{"id": 11, "name": "Филе грудки цыпленка-бройлера", "unit": "кг"}],
    "рис круглозерный шлифованный": [
        {"id": 22, "name": "Рис круглозерный шлифованный, 900&nbsp;г", "unit": "шт",
         "weight": {"unit": "кг", "value": 0.9}}],
    "брокколи замороженная": [
        {"id": 33, "name": "Капуста брокколи быстрозам. 400 г", "unit": "шт",
         "weight": {"unit": "г", "value": 400}}],
}


@pytest.fixture
def catalog(monkeypatch):
    items = dict(CATALOG)

    async def search(name, args):
        assert name == "vkusvill_products_search"
        data = {"items": items[args["q"]]}
        return SimpleNamespace(isError=False, structuredContent={"ok": True, "data": data})

    @asynccontextmanager
    async def store():
        yield SimpleNamespace(call_tool=search)

    monkeypatch.setattr("cook.shopping.store_session", store)
    return items


def completion(*, content=None, call=None, finish_reason="stop"):
    message = {"role": "assistant", "content": content}
    if call:
        message["tool_calls"] = [{
            "id": "test_shopping_call",
            "type": "function",
            "function": {"name": call["name"], "arguments": json.dumps(call["arguments"])},
        }]
        finish_reason = "tool_calls"
    return ChatCompletion.model_validate({
        "id": "test_reply",
        "object": "chat.completion",
        "created": 0,
        "model": "test_model",
        "choices": [{"index": 0, "finish_reason": finish_reason, "message": message}],
    })


def stub_client(*responses):
    create = AsyncMock(side_effect=responses)
    return SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))


@pytest.mark.parametrize("case", CASES, ids=lambda case: case["id"])
def test_dinner_dialogue(case, catalog):
    async def check():
        responses = []
        for turn in case["turns"]:
            if turn["expected_tool_call"]:
                responses.append(completion(call=turn["expected_tool_call"]))
            else:
                responses.append(completion(content=turn["example_reply"]))

        async with create_connected_server_and_client_session(mcp) as session:
            tool, = (await session.list_tools()).tools
            dialogue = DinnerDialogue(stub_client(*responses), "test_model", session, tool)
            for turn in case["turns"]:
                answer = await dialogue.reply(turn["user"])
                cart = turn["expected_tool_result"]
                if cart is None:
                    assert answer == turn["example_reply"]
                    assert [message["role"] for message in dialogue.history] == [
                        "system", "user", "assistant",
                    ]
                    continue

                call_message, result_message = dialogue.history[-3:-1]
                assert result_message["tool_call_id"] == call_message["tool_calls"][0]["id"]
                items = json.loads(result_message["content"])["shopping_list"]
                assert [item["product_id"] for item in items] == [11, 22, 33]
                assert cart["dish"] in answer
                assert f"Количество порций — {cart['servings']}" in answer
                for item, expected in zip(items, cart["shopping_list"], strict=True):
                    assert item["quantity"] == expected["quantity"]
                    assert f"{item['name']} — в рецепт {item['quantity']:g} г" in answer
                assert [item["purchase_quantity"] for item in items] == pytest.approx(
                    [0.15 * cart["servings"], 1, 1]
                )

    asyncio.run(check())


def test_multiple_packages_and_store_limit(catalog):
    recipe_id = load_recipe()["id"]
    cart = asyncio.run(build_shopping_list(recipe_id, 12))
    assert [item["purchase_quantity"] for item in cart["shopping_list"]] == [1.8, 2, 3]
    with pytest.raises(VkusvillError, match="превышает предел"):
        asyncio.run(build_shopping_list(recipe_id, 300))


def test_direct_purchase_after_cart(catalog, monkeypatch):
    catalog["морковь"] = [{"id": 71, "name": "Морковь", "unit": "кг"}]
    monkeypatch.setattr("cook.dialogue.create_cart_link", AsyncMock(return_value="https://vkusvill.ru/test"))
    direct = {"name": "build_shopping_list", "arguments": {
        "servings": 1, "ingredients": [{"query": "морковь", "amount": 500, "unit": "г"}]}}

    async def check():
        client = stub_client(completion(call=CASES[0]["turns"][0]["expected_tool_call"]), completion(call=direct))
        async with create_connected_server_and_client_session(mcp) as session:
            tool, = (await session.list_tools()).tools
            dialogue = DinnerDialogue(client, "test_model", session, tool)
            await dialogue.reply("Ужин на двоих")
            await dialogue.reply("/cart")
            answer = await dialogue.reply("Купи только 500 г моркови")
            assert "Морковь" in answer and "500 г" in answer
            assert dialogue.pending_products == [{"id": 71, "q": 0.5}]
            assert dialogue.cart_link is None
    asyncio.run(check())


def test_rag_recipe_through_mcp(monkeypatch, catalog):
    from cook import recipe_shopping, shopping

    monkeypatch.setattr(recipe_shopping, "store_session", shopping.store_session)
    monkeypatch.setattr(recipe_shopping, "search_recipe", lambda query, limit: [
        {"recipe_id": "r002", "section": "Рецепт"}
    ] if query == "карбонара" else [])
    from cook.recipes import get_recipe
    for item in get_recipe("r002")["ingredients"]:
        catalog[item["name"]] = []
    catalog["Спагетти"] = [
        {"id": 554, "name": "Спагетти с морепродуктами", "unit": "кг", "category": [{"slug": "gotovaya-eda"}]},
        {"id": 555, "name": "Макароны Спагетти", "unit": "кг", "category": [{"slug": "makarony"}]},
    ]

    async def check():
        async with create_connected_server_and_client_session(mcp) as session:
            tool, = (await session.list_tools()).tools
            result = await session.call_tool(tool.name, {"recipe_query": "карбонара",
                                                        "dish": "Карбонара", "servings": 2})
            cart = result.structuredContent
            assert cart["source"] == get_recipe("r002")["source_url"]
            assert cart["shopping_list"][0]["quantity"] == 160
            assert cart["shopping_list"][0]["product_id"] == 555
            assert cart["missing"]
            result = await session.call_tool(tool.name, {"recipe_id": cart["recipe_id"], "servings": 3})
            assert result.structuredContent["shopping_list"][0]["quantity"] == 240
            result = await session.call_tool(tool.name, {"recipe_query": "нет совпадений", "servings": 2})
            assert result.isError and "нет подходящего" in result.content[0].text
    asyncio.run(check())


def test_custom_dish_and_serving_change(catalog):
    catalog["сливочное масло"] = [
        {"id": 5, "name": "Печенье со сливочным маслом", "unit": "кг"},
        {"id": 6, "name": "Масло сливочное", "unit": "шт", "weight": {"unit": "г", "value": 180}},
    ]
    catalog["картофель"] = [{"id": 7, "name": "Картофель", "unit": "кг"}]
    ingredients = [{"query": "картофель", "unit": "г", "amount": 200},
                   {"query": "сливочное масло", "unit": "г", "amount": 10}]

    async def check():
        responses = [completion(call={"name": "build_shopping_list", "arguments": {
            "dish": "Пюре", "ingredients": ingredients, "servings": n}}) for n in (2, 3)]
        async with create_connected_server_and_client_session(mcp) as session:
            tool, = (await session.list_tools()).tools
            dialogue = DinnerDialogue(stub_client(*responses), "test_model", session, tool)
            for n, request in [(2, "Пюре на двоих"), (3, "На троих")]:
                answer = await dialogue.reply(request)
                assert f"Масло сливочное — в рецепт {10*n} г" in answer
                assert dialogue.pending_products == [{"id": 7, "q": n/5}, {"id": 6, "q": 1}]
    asyncio.run(check())


@pytest.mark.parametrize("servings", [0, "3", True])
def test_mcp_rejects_invalid_servings(servings):
    async def check():
        async with connect_shopping_tool() as (session, tool):
            recipe_id = load_recipe()["id"]
            result = await session.call_tool(tool.name, {"recipe_id": recipe_id, "servings": servings})
            assert result.isError

    asyncio.run(check())


def test_incomplete_reply_keeps_last_successful_history():
    async def check():
        client = stub_client(completion(content="Оборванный ответ", finish_reason="length"))
        async with connect_shopping_tool() as (session, tool):
            dialogue = DinnerDialogue(client, "test_model", session, tool)
            with pytest.raises(DialogueError, match="не завершила ответ"):
                await dialogue.reply("На троих")
            assert [message["role"] for message in dialogue.history] == ["system"]

    asyncio.run(check())


def test_cart_confirmation_and_retry(monkeypatch, catalog):
    create_link = AsyncMock(side_effect=[VkusvillError("Сбой связи"), "https://vkusvill.ru/mobile?test"])
    monkeypatch.setattr("cook.dialogue.create_cart_link", create_link)

    async def check():
        call = CASES[0]["turns"][0]["expected_tool_call"]
        client = stub_client(completion(call=call))
        async with create_connected_server_and_client_session(mcp) as session:
            tool, = (await session.list_tools()).tools
            dialogue = DinnerDialogue(client, "test_model", session, tool)
            assert "Сначала" in await dialogue.reply("/cart")
            await dialogue.reply("На двоих")
            create_link.assert_not_awaited()
            assert "Неизвестная команда" in await dialogue.reply("/car")
            with pytest.raises(VkusvillError, match="Сбой связи"):
                await dialogue.reply("/cart")
            answer = await dialogue.reply("/cart.")
            assert "https://" in answer
            create_link.assert_awaited_with([{"id": 11, "q": 0.3}, {"id": 22, "q": 1}, {"id": 33, "q": 1}])
            assert await dialogue.reply("/cart ") == answer
            assert create_link.await_count == 2
    asyncio.run(check())


@pytest.mark.parametrize("bad_results", [
    [], [{"id": 102, "name": "Пицца с брокколи", "unit": "кг"}],
    [{"id": 103, "name": "Капуста брокколи быстрозам.", "unit": "шт"}],
])
def test_failed_revision_invalidates_previous_cart(catalog, bad_results):
    async def check():
        turns = CASES[0]["turns"]
        client = stub_client(completion(call=turns[0]["expected_tool_call"]),
                             completion(call=turns[1]["expected_tool_call"]))
        async with create_connected_server_and_client_session(mcp) as session:
            tool, = (await session.list_tools()).tools
            dialogue = DinnerDialogue(client, "test_model", session, tool)
            await dialogue.reply(turns[0]["user"])
            catalog["брокколи замороженная"] = bad_results
            with pytest.raises(DialogueError, match="брокколи"):
                await dialogue.reply(turns[1]["user"])
            assert "Сначала" in await dialogue.reply("/cart")
    asyncio.run(check())


def test_site_cart_link_uses_shared_client(monkeypatch):
    from cook import vkusvill

    async def call_tool(name, args):
        # позиции без xml_id не ищутся по названию и в ссылку не попадают
        assert name == "vkusvill_cart_link_create" and args == {"products": [{"id": 7, "q": 1}]}
        data = {"link": "https://vkusvill.ru/?share_basket=1"}
        return SimpleNamespace(isError=False, structuredContent={"ok": True, "data": data})

    @asynccontextmanager
    async def store():
        yield SimpleNamespace(call_tool=call_tool)

    monkeypatch.setattr(vkusvill, "store_session", store)
    assert vkusvill.create_cart_link([{"name": "Картофель", "xml_id": "7"}, {"name": "Арахис", "xml_id": None}]) == {
        "url": "https://vkusvill.ru/?share_basket=1", "found": 1, "not_found": ["Арахис"]}
    with pytest.raises(VkusvillError):
        vkusvill.create_cart_link([{"name": "Арахис", "xml_id": None}])
