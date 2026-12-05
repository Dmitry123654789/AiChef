"""Мост между Django-сайтом и ИИ-частью: единственное место сайта, которое знает про cook.

Вызывает только cook.api; форматы данных — cook/schemas.py.
"""
from cook import api as cook_api
from memory.models import MemoryItem

VkusvillError = cook_api.VkusvillError


def ask(chat, text, dishes):
    """Отдаёт реплику пользователя в cook и возвращает TurnResult.

    В cook уходит состояние чата и память пользователя; запись в память
    cook только предлагает (memory_suggestion), сохраняет сайт после подтверждения.
    """
    state = {
        'people': chat.people,
        'banned': chat.banned,
        'dishes': dishes,
        'memory': {m.key: m.value for m in MemoryItem.objects.all()},
    }
    return cook_api.run_turn(text, state)


def propose_edit(dish, instruction, banned, exclude):
    """Предлагает изменение блюда (применяется после подтверждения)."""
    return cook_api.propose_edit(dish, instruction, banned, exclude)


def rebuild_cart(dishes, removed=()):
    """Пересчитывает корзину по блюдам, не возвращая убранное."""
    return cook_api.rebuild_cart(dishes, removed)


def create_cart_link(cart):
    """Создаёт ссылку на корзину во ВкусВилле."""
    return cook_api.create_cart_link(cart)


def allergen_labels():
    """Справочник аллергенов «код → название» для подписей в интерфейсе."""
    return cook_api.allergen_labels()
