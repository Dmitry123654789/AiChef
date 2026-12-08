import asyncio
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock

from openai.types.chat import ChatCompletion
import pytest

from cook.agents.buyer import connect_shopping_tool
from cook.domain import load_dinner_fixture
from cook.llm import DialogueError
from cook.pipeline import DinnerDialogue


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


@pytest.mark.parametrize("case", load_dinner_fixture()["cases"], ids=lambda case: case["id"])
def test_dinner_dialogue(case):
    async def check():
        responses = []
        for turn in case["turns"]:
            if turn["expected_tool_call"]:
                responses.append(completion(call=turn["expected_tool_call"]))
                responses.append(completion(content="Готово."))
            else:
                responses.append(completion(content=turn["example_reply"]))

        async with connect_shopping_tool() as (session, tool):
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
                assert json.loads(result_message["content"]) == cart
                assert cart["dish"] in answer
                assert f"Количество порций — {cart['servings']}" in answer
                for item in cart["shopping_list"]:
                    assert f"{item['name']} — {item['quantity']} г" in answer

    asyncio.run(check())


@pytest.mark.parametrize("servings", [0, "3", True])
def test_mcp_rejects_invalid_servings(servings):
    async def check():
        async with connect_shopping_tool() as (session, tool):
            recipe_id = load_dinner_fixture()["recipe"]["id"]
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
