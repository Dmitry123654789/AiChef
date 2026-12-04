"""Мост между Django-сайтом и ИИ-частью (пакет cook).

Сейчас cook отвечает правиловой заглушкой на тестовых данных. Точки, где
заглушка уступит место разбору запроса и ответу ИИ, помечены TODO(ИИ).
"""
from cook import api as cook_api
from cook import vkusvill
from cook.config import ALLERGENS, allergen_label
from cook.parsing import parse_allergen_words

VkusvillError = vkusvill.VkusvillError


def ask(chat, text, dishes):
    """Отдаёт реплику пользователя в cook и возвращает результат хода.

    Возвращает TurnResult (cook/schemas.py): reply, dishes, people, banned,
    edit_all, memory_suggestion. Вызывающая сторона этот формат не меняет.
    """
    state = {'people': chat.people, 'banned': chat.banned, 'dishes': dishes}
    # TODO(ИИ): run_turn сейчас — правиловая заглушка (cook/api.py).
    # Сюда должен прийти ответ ИИ: интервьюер собирает требования,
    # планировщик предлагает меню, критик проверяет аллергены и бюджет.
    return cook_api.run_turn(text, state)


def propose_edit(dish, instruction, banned, exclude):
    """Предлагает изменение блюда (применяется после подтверждения)."""
    # TODO(ИИ): свободную инструкцию («на троих», «замени») разбирает
    # ИИ-агент, а не правила в cook/api.py.propose_edit.
    return cook_api.propose_edit(dish, instruction, banned, exclude)


def rebuild_cart(dishes, removed=()):
    """Пересчитывает корзину по блюдам, не возвращая убранное."""
    return cook_api.rebuild_cart(dishes, removed)


def create_cart_link(cart):
    """Создаёт ссылку на корзину во ВкусВилле."""
    # TODO(ИИ): сборка корзины во ВкусВилле — задача закупщика на стороне
    # ИИ-части. Когда появится cook/api.py.create_cart_link, мост должен
    # звать только единый вход cook/api.py.
    return vkusvill.create_cart_link(cart['items'])


def allergen_codes(text):
    """Коды аллергенов из текста памяти, например «глютен, молоко»."""
    # TODO(ИИ): разбор текста памяти на коды аллергенов — правиловой
    # (cook/parsing.py).
    return sorted(parse_allergen_words(text) & set(ALLERGENS))


def merge_allergies(old, new):
    """Объединяет старые и новые аллергии в одну строку."""
    codes = set(allergen_codes(old or '')) | set(allergen_codes(new))
    return ', '.join(allergen_label(c) for c in sorted(codes))
