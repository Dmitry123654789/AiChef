"""Конвейер агентов (координатор). Схема работы:

    запрос пользователя
      -> Судья (agents/judge.py): проверка на инъекции
           не прошёл -> ответить пользователю, что так делать нельзя; конец хода
      -> Профиль (agents/profile.py): люди, дни, приёмы пищи, бюджет, аллергии,
           предпочтения -> JSON schemas.Profile
      -> Планировщик меню (agents/planner.py): план по дням с учётом профиля
           -> JSON schemas.Menu
      -> Закупщик (agents/buyer.py): ингредиенты, поиск в MCP ВкусВилла, замены
           -> Menu с ценами и xml_id; он же «продукт — цена», идущий сразу на сайт
      -> Проверка (agents/checker.py): аллергены и бюджет -> schemas.CheckVerdict
           ok            -> корзина, блюда на холст, ответ: какое меню и почему
           menu_problem  -> назад к Планировщику с комментарием
           cart_problem  -> назад к Закупщику с комментарием
"""
import asyncio
import json
import sys

from mcp.shared.exceptions import McpError

from cook.agents.buyer import connect_shopping_tool, get_shopping_list
from cook.config import ConfigurationError
from cook.domain import load_dinner_fixture
from cook.llm import DialogueError, LlmError, build_model_client, complete
from cook.schemas import ChatState, TurnResult


def run(text: str, state: ChatState) -> TurnResult:
    """Один ход диалога: прогоняет реплику через агентов и собирает TurnResult."""
    # TODO(B-2, P0): реализовать маршрутизацию по схеме выше.
    #   - возвращаться к Планировщику/Закупщику не более N раз (константа в
    #     cook/config.py); если проблема не решена, честно сказать об этом в ответе;
    #   - общий лимит шагов и токенов на ход, ошибка LlmError или VkusvillError
    #     превращается в понятный ответ пользователю, сайт не падает;
    #   - агенты обмениваются только структурами из schemas.py;
    #   - итоговый профиль класть в TurnResult.profile;
    #   - писать в лог каждый вызов агента и инструмента: имя, длительность,
    #     токены, результат; без секретов (требование ТЗ).
    raise NotImplementedError


# ---------- первый диалог: ужин = блюдо + порции + список покупок ----------
# Прототип связки модель -> собственный MCP (инструмент build_shopping_list) на
# тестовом каталоге. Пока run() не реализован, консольный чат (main) — единственный
# способ проверить эту связку; в конвейер её нужно встроить в рамках B-2.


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
        return await complete(self.client, self.model, messages, [self.tool])

    async def reply(self, user_text: str) -> str:
        messages = [*self.history, {"role": "user", "content": user_text}]
        choice = await self._complete(messages)
        cart = None
        if choice.finish_reason == "tool_calls":
            calls = choice.message.tool_calls or []
            if len(calls) != 1 or calls[0].type != "function":
                raise DialogueError("Для одного ужина ожидается один вызов инструмента.")
            call = calls[0]
            cart = await get_shopping_list(self.session, self.tool_name, call)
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


async def run_chat() -> None:
    client, model = build_model_client()
    async with client, connect_shopping_tool() as (session, tool):
        dialogue = DinnerDialogue(client, model, session, tool)
        print("AISHEF. Тестовый каталог ужинов. Для выхода введи /exit.")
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
            except LlmError as exc:
                print(f"AISHEF: {exc}", file=sys.stderr)
            except McpError:
                print("AISHEF: не удалось получить ответ от MCP-сервера.", file=sys.stderr)


def main() -> int:
    """Консольный чат: python -m cook.pipeline."""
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
