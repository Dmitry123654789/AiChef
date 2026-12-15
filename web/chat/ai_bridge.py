"""Мост между Django-сайтом и ИИ-частью: единственное место сайта, которое знает про cook.

Вызывает только cook.api; форматы данных — cook/schemas.py.
"""
from cook import api as cook_api
from cook.config import HISTORY_LIMIT
from memory.models import MemoryItem

VkusvillError = cook_api.VkusvillError
Cancelled = cook_api.Cancelled
log_context = cook_api.log_context


def ask(chat, text, dishes, on_stage=None):
    """Отдаёт реплику пользователя в cook и возвращает TurnResult.

    В cook уходит состояние чата и память пользователя; запись в память
    cook только предлагает (memory_suggestions), сохраняет сайт после подтверждения.
    """
    state = {
        'profile': chat.profile,
        'dishes': dishes,
        'memory': {m.key: m.value for m in MemoryItem.objects.all()},
        'history': [{'role': m.role, 'text': m.text}
                    for m in chat.messages.order_by('-id')[:HISTORY_LIMIT]][::-1],
    }
    return cook_api.run_turn(text, state, on_stage)


def propose_edit(dishes, selected, instruction, profile, on_stage=None):
    """Предлагает изменения выделенных блюд (применяются после подтверждения)."""
    return cook_api.propose_edit(dishes, selected, instruction, profile, on_stage)


def rebuild_cart(dishes, removed=()):
    """Пересчитывает корзину по блюдам, не возвращая убранное."""
    return cook_api.rebuild_cart(dishes, removed)


def create_cart_link(cart):
    """Создаёт ссылку на корзину во ВкусВилле."""
    return cook_api.create_cart_link(cart)


def allergen_labels():
    """Справочник аллергенов «код → название» для подписей в интерфейсе."""
    return cook_api.allergen_labels()
