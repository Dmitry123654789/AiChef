import json

from cook.shopping import load_dinner_fixture


class DialogueError(RuntimeError):
    pass


def format_shopping_list(cart: dict) -> str:
    lines = [cart["dish"], f"Количество порций — {cart['servings']}", "Список покупок:"]
    for product in cart["shopping_list"]:
        unit = "г" if product["unit"] == "g" else product["unit"]
        lines.append(f"- {product['name']} — {product['quantity']} {unit}")
    return "\n".join(lines)


class DinnerDialogue:
    def __init__(self, client, model: str, session, tool):
        self.client = client
        self.model = model
        self.session = session
        self.tool_name = tool.name
        self.tool = {
            "type": "function",
            "function": {
                "name": tool.name,
                "description": tool.description,
                "parameters": tool.inputSchema,
            },
        }
        recipe = load_dinner_fixture()["recipe"]
        self.history = [{
            "role": "system",
            "content": (
                "Ты кулинарный ассистент AISHEF. Отвечай по-русски. "
                f"Для пробного ужина доступен рецепт {recipe['dish']} с ID {recipe['id']}. "
                "Если рецепт подходит под запрос и число порций известно, вызови инструмент. "
                "При неизвестном числе порций спроси, на сколько человек готовить. "
                "Когда пользователь пишет только «на троих» или другое число порций, "
                "сохрани блюдо из предыдущего успешного вызова и вызови инструмент с новым числом. "
                "Если блюдо ещё не выбрано, на такую реплику спроси, для какого блюда собрать список. "
                "При неподходящих предпочтениях или указанной аллергии сообщи, если тестовый рецепт "
                "не подходит или его безопасность нельзя подтвердить. Тестовый каталог не знает цен. "
                "После успешного вызова дай короткую вводную фразу без чисел и списка продуктов. "
                "Приложение само напечатает блюдо, число порций и количества из результата инструмента."
            ),
        }]

    async def _complete(self, messages: list[dict]):
        response = await self.client.chat.completions.create(
            model=self.model,
            messages=messages,
            tools=[self.tool],
            max_tokens=4096,
        )
        if not response.choices:
            raise DialogueError("Модель вернула пустой ответ.")
        return response.choices[0]

    async def _get_cart(self, call) -> dict:
        try:
            arguments = json.loads(call.function.arguments)
        except (json.JSONDecodeError, TypeError) as exc:
            raise DialogueError("Модель вернула нечитаемые аргументы инструмента.") from exc

        if (
            call.function.name != self.tool_name
            or not isinstance(arguments, dict)
            or arguments.keys() != {"recipe_id", "servings"}
        ):
            raise DialogueError("Модель выбрала неизвестный инструмент или неверные аргументы.")

        result = await self.session.call_tool(self.tool_name, arguments=arguments)
        if result.isError:
            raise DialogueError("MCP не собрал корзину. Уточни блюдо и число порций.")
        if not result.structuredContent:
            raise DialogueError("MCP вернул пустой результат.")
        return result.structuredContent

    async def reply(self, user_text: str) -> str:
        messages = [*self.history, {"role": "user", "content": user_text}]
        choice = await self._complete(messages)
        cart = None
        if choice.finish_reason == "tool_calls":
            calls = choice.message.tool_calls or []
            if len(calls) != 1 or calls[0].type != "function":
                raise DialogueError("Для одного ужина ожидается один вызов инструмента.")
            call = calls[0]
            cart = await self._get_cart(call)
            messages.append(choice.message.model_dump(exclude_none=True))
            messages.append({
                "role": "tool",
                "tool_call_id": call.id,
                "content": json.dumps(cart, ensure_ascii=False),
            })
            choice = await self._complete(messages)

        if choice.finish_reason != "stop" or not choice.message.content:
            raise DialogueError("Модель не завершила ответ за отведённые шаги.")

        answer = choice.message.content.strip()
        if not answer:
            raise DialogueError("Модель вернула пустой ответ.")
        if cart:
            answer = f"{answer}\n{format_shopping_list(cart)}"
        self.history = [*messages, {"role": "assistant", "content": answer}]
        return answer
