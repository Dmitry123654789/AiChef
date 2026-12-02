"""Единственное место сайта, которое импортирует ИИ-часть (пакет cook)."""
from cook import api as cook_api
from cook import vkusvill
from cook.config import ALLERGENS, allergen_label
from cook.parsing import parse_allergen_words

VkusvillError = vkusvill.VkusvillError


def ask(chat, text, dishes):
    state = {'people': chat.people, 'banned': chat.banned, 'dishes': dishes}
    return cook_api.run_turn(text, state)


def propose_edit(dish, instruction, banned, exclude):
    return cook_api.propose_edit(dish, instruction, banned, exclude)


def rebuild_cart(dishes, removed=()):
    return cook_api.rebuild_cart(dishes, removed)


def create_cart_link(cart):
    return vkusvill.create_cart_link(cart['items'])


def allergen_codes(text):
    """Коды аллергенов из текста памяти, например «глютен, молоко»."""
    return sorted(parse_allergen_words(text) & set(ALLERGENS))


def merge_allergies(old, new):
    codes = set(allergen_codes(old or '')) | set(allergen_codes(new))
    return ', '.join(allergen_label(c) for c in sorted(codes))
