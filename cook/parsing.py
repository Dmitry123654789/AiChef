"""Разбор запроса пользователя правилами.

TODO(ИИ): заменить правиловой разбор на разбор запроса ИИ-агентом (интервьюер):
понимание «ужин на двоих», аллергий, бюджета и предпочтений.
"""
import re

from cook.config import ALLERGENS, MAX_DAYS, MAX_PEOPLE

_PEOPLE_WORDS = {
    'одного': 1, 'одну': 1, 'двоих': 2, 'вдвоем': 2, 'вдвоём': 2,
    'троих': 3, 'втроем': 3, 'втроём': 3, 'четверых': 4, 'пятерых': 5, 'шестерых': 6,
}
_DAYS_WORDS = {'два дня': 2, 'три дня': 3, 'четыре дня': 4, 'пять дней': 5, 'шесть дней': 6}
_BAN_TRIGGERS = ('без', 'аллерг', 'не ем', 'нельзя', 'исключ')


def parse_people(text: str) -> int | None:
    t = text.lower()
    m = re.search(r'на\s+(\d+)(?!\s*(?:дн|день|нед))', t)
    if m:
        return max(1, min(MAX_PEOPLE, int(m.group(1))))
    for word, n in _PEOPLE_WORDS.items():
        if re.search(rf'(?<!\w){word}(?!\w)', t):
            return n
    return None


def parse_days(text: str) -> int | None:
    t = text.lower()
    m = re.search(r'на\s+(\d+)\s*(?:дн|день)', t)
    if m:
        return max(1, min(MAX_DAYS, int(m.group(1))))
    if 'недел' in t:
        return 7
    for phrase, n in _DAYS_WORDS.items():
        if phrase in t:
            return n
    return None


def parse_allergen_words(text: str) -> set[str]:
    """Коды аллергенов, названных в тексте (без проверки триггеров)."""
    # TODO(ИИ): основы слов приходят из справочника ALLERGENS, который сейчас
    # пуст (см. cook/config.py). Пока возвращаем пустое множество.
    t = text.lower()
    return {code for code, (_, stems) in ALLERGENS.items() if any(s in t for s in stems)}


def parse_banned(text: str) -> set[str]:
    t = text.lower()
    if not any(trigger in t for trigger in _BAN_TRIGGERS):
        return set()
    return parse_allergen_words(t)
