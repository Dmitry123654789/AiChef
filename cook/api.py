"""Единственный вход для сайта. Пока вместо LLM стоит правиловая заглушка.

TODO(ИИ): здесь должен формироваться настоящий ответ агентов (интервьюер,
планировщик, закупщик, критик, координатор). Сейчас — правила на демо-данных.

Контракт: см. schemas.py. Состояние хранит сайт, cook работает без состояния.
"""
import logging

from cook.config import MAX_DAYS, allergen_label
from cook.domain import blocked_message, build_cart, build_dish
from cook.parsing import parse_banned, parse_days, parse_people
from cook.recipes import get_recipe, load_recipes

logger = logging.getLogger('cook')

MEAL_WORDS = (('завтрак', 'Завтрак'), ('обед', 'Обед'), ('ужин', 'Ужин'))
DISH_WORDS = ('ужин', 'обед', 'завтрак', 'блюд', 'меню', 'приготов', 'предложи',
              'хочу', 'ещё', 'еще', 'рецепт')


def _pick_recipes(count, people, banned, exclude):
    dishes = []
    for recipe in load_recipes():
        if recipe['id'] in exclude:
            continue
        dish = build_dish(recipe, people, banned)
        if dish['allergen_check']['status'] == 'blocked':
            continue
        dishes.append(dish)
        if len(dishes) >= count:
            break
    return dishes


def _dish_line(dish):
    source = dish['source_url'] or dish.get('source_note') or 'источник не указан'
    line = f'«{dish["title"]}» ({dish["servings"]} порц., {dish["cost"]} ₽), источник: {source}.'
    unknown = dish['allergen_check']['unknown']
    if unknown:
        line += f' Состав неизвестен, нужно проверить: {", ".join(unknown)}.'
    return line


def run_turn(text: str, state: dict) -> dict:
    # TODO(ИИ): правиловая заглушка. Сюда должен прийти ответ ИИ-агента;
    # формат результата — TurnResult из schemas.py, сигнатура не меняется.
    t = text.lower()
    people = parse_people(t)
    days = parse_days(t)
    old_banned = set(state.get('banned', []))
    new_banned = parse_banned(t) - old_banned
    banned = old_banned | new_banned
    on_canvas = [d['recipe_id'] for d in state.get('dishes', [])]
    wants_dish = any(w in t for w in DISH_WORDS) or bool(days)
    current_people = people or state.get('people', 2)

    result = {'reply': '', 'dishes': [], 'people': current_people, 'banned': sorted(banned),
              'edit_all': None, 'memory_suggestion': None}
    parts = []

    if new_banned:
        parts.append('Исключаю: ' + ', '.join(allergen_label(c) for c in sorted(new_banned)) + '.')
        if 'аллерг' in t:
            result['memory_suggestion'] = {
                'key': 'allergies',
                'value': ', '.join(allergen_label(c) for c in sorted(new_banned)),
            }
            parts.append('Могу запомнить это для новых чатов, нужно ваше подтверждение.')

    if wants_dish:
        days_count = min(days or 1, MAX_DAYS)
        meals = [label for stem, label in MEAL_WORDS if stem in t] or [None]
        count = days_count * len(meals)
        dishes = _pick_recipes(count, current_people, banned, on_canvas)
        for i, dish in enumerate(dishes):
            dish['day'] = i // len(meals) + 1      # блюда одного дня связываются на холсте
            dish['meal'] = meals[i % len(meals)]
        result['dishes'] = dishes
        if dishes:
            parts.append('Добавил на холст: ' + ' '.join(_dish_line(d) for d in dishes))
            if len(dishes) < count:
                parts.append(f'Подходящих рецептов нашлось только {len(dishes)} из {count}.')
        else:
            parts.append('Подходящих рецептов в базе не нашлось, придумывать не буду.')
    elif (people or new_banned) and on_canvas:
        result['edit_all'] = text
        parts.append('Пересчитаю блюда на холсте, потребуется подтверждение.')
    elif people:
        parts.append(f'Запомнил: {people} чел. Что приготовить?')

    if not parts:
        parts.append('Попробуйте: «ужин на двоих», «меню на 3 дня без глютена», «на троих».')

    result['reply'] = ' '.join(parts)
    logger.info('run_turn dishes=%s banned=%s', len(result['dishes']), len(banned))
    return result


def _next_recipe(current_id, people, banned, exclude):
    recipes = load_recipes()
    ids = [r['id'] for r in recipes]
    start = ids.index(current_id) + 1 if current_id in ids else 0
    for i in range(len(recipes)):
        recipe = recipes[(start + i) % len(recipes)]
        if recipe['id'] == current_id or recipe['id'] in exclude:
            continue
        if build_dish(recipe, people, banned)['allergen_check']['status'] != 'blocked':
            return recipe
    return None


def propose_edit(dish: dict, instruction: str, banned, exclude=()) -> dict:
    """Предлагает новый вариант блюда. Применяет его сайт только после подтверждения."""
    # TODO(ИИ): свободную инструкцию («на троих», «замени») разбирает
    # ИИ-агент, а не правила ниже.
    t = instruction.lower()
    people = parse_people(t)
    extra_banned = parse_banned(t)
    swap = 'замен' in t
    if not (people or extra_banned or swap):
        return {'ok': False, 'message': 'Не понял, что изменить. Примеры: «на троих», '
                                        '«без глютена», «замени».'}
    all_banned = set(banned) | extra_banned
    target_people = people or dish['servings']
    recipe = get_recipe(dish['recipe_id'])
    if swap:
        recipe = _next_recipe(dish['recipe_id'], target_people, all_banned, set(exclude))
        if recipe is None:
            return {'ok': False, 'message': 'Другого подходящего блюда без этих аллергенов нет.'}
    after = build_dish(recipe, target_people, all_banned)
    for key in ('day', 'meal'):  # блюдо остаётся в своём дне
        if key in dish:
            after[key] = dish[key]
    if after['allergen_check']['status'] == 'blocked':
        return {'ok': False, 'message': f'«{dish["title"]}»: '
                + blocked_message(after['allergen_check'], all_banned)}
    return {'ok': True, 'after': after}


def rebuild_cart(dishes: list[dict], removed=()) -> dict:
    return build_cart(dishes, removed)
