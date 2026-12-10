"""Единственный вход в ИИ-часть: сайт (web/chat/ai_bridge.py) вызывает только эти функции.

Форматы данных — cook/schemas.py. Cook работает без Django.
"""
from cook import pipeline, vkusvill
from cook.config import ALLERGENS
from cook.domain import build_cart
from cook.schemas import Cart, ChatState, TurnResult

VkusvillError = vkusvill.VkusvillError


def run_turn(text: str, state: ChatState) -> TurnResult:
    """Обрабатывает реплику пользователя конвейером агентов (cook/pipeline.py)."""
    return pipeline.run(text, state)


def propose_edit(dish: dict, instruction: str, banned, exclude=()) -> dict:
    """Предлагает изменённый вариант одного блюда по свободной инструкции.

    Возвращает {'ok': True, 'after': Dish} или {'ok': False, 'message': str}.
    Блюдо меняется только после подтверждения на сайте; здесь оно не меняется.
    exclude — recipe_id блюд, которые уже есть на холсте (при замене не повторять).
    """
    # TODO(B-8, P1): реализовать через агентов. Инструкцию («на троих», «без глютена»,
    #   «замени») разбирает «Профиль» (B-4), при замене блюдо подбирает «Планировщик»
    #   (B-5), цены ставит «Закупщик» (B-6), аллергены проверяет «Проверка» (B-7).
    #   Day и meal прежнего блюда сохранить. Если аллерген исключить нельзя,
    #   вернуть {'ok': False, 'message': domain.blocked_message(...)}.
    raise NotImplementedError


def rebuild_cart(dishes: list[dict], removed=()) -> Cart:
    """Пересчитывает корзину по блюдам, не возвращая убранные пользователем продукты."""
    return build_cart(dishes, removed)


def create_cart_link(cart: Cart) -> dict:
    """Создаёт корзину во ВкусВилле: {'url', 'found', 'not_found'}; ошибки — VkusvillError."""
    # TODO(B-9, P1): передавать xml_id из корзины, а не искать товары заново.
    return vkusvill.create_cart_link(cart['items'])


def allergen_labels() -> dict:
    """Справочник аллергенов «код → название» для подписей на сайте."""
    return dict(ALLERGENS)
