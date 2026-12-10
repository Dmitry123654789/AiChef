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
from cook.cli import main, run_chat
from cook.dialogue import DinnerDialogue, format_shopping_list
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


if __name__ == "__main__":
    raise SystemExit(main())
