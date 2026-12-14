"""Единственный вход в ИИ-часть: сайт (web/chat/ai_bridge.py) вызывает только эти функции.

Форматы данных — cook/schemas.py. Cook работает без Django.
"""
from cook import llm, logs, pipeline, vkusvill
from cook.config import ALLERGENS
from cook.domain import build_cart
from cook.schemas import Cart, ChatState, TurnResult

VkusvillError = vkusvill.VkusvillError
Cancelled = llm.Cancelled
log_context = logs.tagged


def run_turn(text: str, state: ChatState, on_stage=None) -> TurnResult:
    """Обрабатывает реплику пользователя конвейером агентов (cook/pipeline.py)."""
    return pipeline.run(text, state, on_stage)


def propose_edit(dishes: list[dict], selected: list[int], instruction: str, profile: dict,
                 on_stage=None) -> dict:
    """Предлагает изменения выделенных блюд по свободной инструкции.

    dishes — все блюда холста, selected — номера выделенных в этом списке.
    Возвращает {'changes': [CanvasChange], 'message': str}; message — что не удалось.
    Холст меняется только после подтверждения на сайте; здесь он не меняется.
    """
    return pipeline.propose(instruction, profile, dishes, selected, on_stage)


def rebuild_cart(dishes: list[dict], removed=()) -> Cart:
    """Пересчитывает корзину по блюдам, не возвращая убранные пользователем продукты."""
    return build_cart(dishes, removed)


def create_cart_link(cart: Cart) -> dict:
    """Создаёт корзину во ВкусВилле: {'url', 'found', 'not_found'}; ошибки — VkusvillError."""
    return vkusvill.create_cart_link(cart['items'])


def allergen_labels() -> dict:
    """Справочник аллергенов «код → название» для подписей на сайте."""
    return dict(ALLERGENS)
