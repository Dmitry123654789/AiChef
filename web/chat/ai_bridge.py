"""Единственное место сайта, которое импортирует ИИ-часть (пакет chef)."""
from cook import api as chef_api
from cook import vkusvill
from cook.config import ALLERGENS
from cook.parsing import parse_allergen_words

VkusvillError = vkusvill.VkusvillError


def ask(chat, text, dishes):
    state = {'people': chat.people, 'banned': chat.banned, 'dishes': dishes}
    return chef_api.run_turn(text, state)


def propose_edit(dish, instruction, banned, exclude):
    return chef_api.propose_edit(dish, instruction, banned, exclude)


def rebuild_cart(dishes):
    return chef_api.rebuild_cart(dishes)


def create_cart_link(cart):
    return vkusvill.create_cart_link(cart['items'])


def allergen_codes(text):
    """Коды аллергенов из текста памяти, например «глютен, молоко»."""
    return sorted(parse_allergen_words(text) & set(ALLERGENS))


def merge_allergies(old, new):
    from cook.config import allergen_label
    codes = set(allergen_codes(old or '')) | set(allergen_codes(new))
    return ', '.join(allergen_label(c) for c in sorted(codes))
