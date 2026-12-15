"""Детерминированная логика без ИИ и сети: аллергены, замены, порции, корзина.

Результат проверок воспроизводим.
Цены в блюдо ставит закупщик (agents/buyer.py) после запроса к MCP ВкусВилла.
"""
import math
import re

from cook.config import ALLERGENS, DEFAULT_MEALS, allergen_label

PIECE_UNITS = ('шт.', 'шт', 'зубч.', 'веточки', 'головки', 'стручок')
SPOONS = {'ч.л.': 5, 'ст.л.': 15}


def check_allergens(ingredients: list[dict], banned) -> dict:
    """Статус блюда: blocked — есть запрещённый аллерген, needs_check — состав неизвестен."""
    banned = set(banned)
    contains, unknown = [], []
    for ing in ingredients:
        allergens = ing.get('allergens')
        if allergens is None:
            unknown.append(ing['name'])
        elif banned & set(allergens):
            contains.append(ing['name'])
    status = 'blocked' if contains else 'needs_check' if unknown else 'safe'
    return {'status': status, 'contains': contains, 'unknown': unknown}


def _substitute(ingredient: dict, banned: set) -> dict:
    """Заменяет ингредиент, если в нём запрещённый аллерген и есть безопасная замена."""
    allergens = ingredient.get('allergens')
    if allergens is None or not banned & set(allergens):
        return ingredient
    for sub in ingredient.get('substitutes', []):
        sub_allergens = sub.get('allergens')
        if sub_allergens is not None and not banned & set(sub_allergens):
            new = {**ingredient, **sub}
            new.pop('substitutes', None)
            new['replaced_from'] = ingredient['name']
            return new
    return ingredient

def day_meals(profile: dict) -> list[list[str]]:
    """Приёмы пищи по дням.

    Если meals_by_day задан и его длина совпадает с days — возвращается он,
    иначе meals (список по умолчанию) на все дни.
    """
    days = profile.get('days') or 0
    by_day = profile.get('meals_by_day') or []
    if days and len(by_day) == days:
        return by_day
    meals = list(profile.get('meals') or DEFAULT_MEALS)
    return [meals] * days


def build_dish(recipe: dict, people: int, banned=()) -> dict:
    """Блюдо из рецепта: порции пересчитаны, замены и проверка аллергенов выполнены.

    Поля day и meal ставит планировщик, цены и xml_id — закупщик.
    """
    banned = set(banned)
    k = people / recipe['servings']
    ingredients = []
    for raw in recipe['ingredients']:
        ing = _substitute(raw, banned)
        ingredients.append({
            'name': ing['name'],
            'qty': (math.ceil(round(ing['qty'] * k, 2)) if ing['unit'] in PIECE_UNITS
                    else round(ing['qty'] * k, 1)),
            'unit': ing['unit'],
            'price': None,
            'xml_id': None,
            'kcal': round(ing['kcal'] * k),
            'allergens': ing.get('allergens'),
            'replaced_from': ing.get('replaced_from'),
            'buy': None,
            'buy_unit': None,
            'unit_price': None,
        })
    kcal_total = sum(i['kcal'] for i in ingredients)
    return {
        'recipe_id': recipe['id'],
        'title': recipe['title'],
        'source_url': recipe.get('source_url'),
        'source_note': recipe.get('source_note'),
        'servings': people,
        'cost': None,
        'calories_per_serving': round(kcal_total / people),
        'minutes': recipe['minutes'],
        'allergen_check': check_allergens(ingredients, banned),
        'ingredients': ingredients,
        'steps': recipe.get('steps', []),
        'day': None,
        'meal': None,
    }


def name_key(name: str) -> str:
    """«Масло растительное» и «растительное масло» — один продукт."""
    return ' '.join(sorted(re.findall(r'\w+', name.casefold().replace('ё', 'е'))))


def build_cart(dishes: list[dict], removed=(), by_product: bool = True) -> dict:
    """Сводная корзина по всем блюдам на холсте.

    removed: названия продуктов, которые пользователь убрал из корзины.
    Убранный продукт, которого больше нет ни в одном блюде, из списка выпадает.
    Цена None означает, что закупщик ещё не нашёл товар; в итог такие позиции не входят.
    by_product=False — без объединения по товару и единицам (так считает закупщик).
    """
    merged: dict[tuple, dict] = {}
    for dish in dishes:
        for ing in dish['ingredients']:
            if by_product:
                key = ing.get('xml_id') or name_key(ing['name'])
            else:
                key = (name_key(ing['name']), ing['unit'])
            item = merged.setdefault(key, {
                'name': ing['name'], 'unit': ing['unit'], 'qty': 0, 'price': None,
                'xml_id': ing.get('xml_id'), 'allergens': ing['allergens'],
                'buy': None, 'buy_unit': ing.get('buy_unit'),
                'unit_price': ing.get('unit_price'), 'names': set(), 'amounts': {},
            })
            item['names'].add(name_key(ing['name']))
            amounts = item['amounts']
            amounts[ing['unit']] = round(amounts.get(ing['unit'], 0) + ing['qty'], 1)
            item['qty'] = amounts.get(item['unit'], 0)
            if ing['allergens'] is None:
                item['allergens'] = None
            if ing.get('price') is not None:
                item['price'] = (item['price'] or 0) + ing['price']
            if ing.get('buy') is not None:
                item['buy'] = round((item['buy'] or 0) + ing['buy'], 4)
    for item in merged.values():
        # упаковки целые: цена в корзине равна цене того, что уйдёт в магазин
        if item['unit_price'] and item['buy']:
            if item['buy_unit'] == 'шт':
                item['buy'] = max(math.ceil(round(item['buy'], 2)), 1)
            item['price'] = round(item['unit_price'] * item['buy'])
        item['amount'] = ' + '.join(f'{qty:g} {unit}' if qty else unit for unit, qty in item.pop('amounts').items())
    all_items = sorted(merged.values(), key=lambda i: i['name'])
    removed = {name_key(name): name for name in removed}
    items, gone = [], set()
    for item in all_items:
        hit = item.pop('names') & removed.keys()
        if hit:
            gone.update(removed[key] for key in hit)
        else:
            items.append(item)
    prices = [i['price'] for i in items if i['price'] is not None]
    return {
        'items': items,
        'total': sum(prices) if prices else None,
        'unknown': [i['name'] for i in items if i['allergens'] is None],
        'removed': sorted(gone),
        'link': None,
    }


def blocked_message(check: dict, banned) -> str:
    """Объяснение, почему блюдо нельзя сделать без запрещённого аллергена."""
    labels = ', '.join(allergen_label(c) for c in sorted(banned))
    names = ', '.join(check['contains'])
    return (f'Не получилось исключить аллерген ({labels}): в составе есть {names}, '
            'безопасной замены нет.')


# Значения записей памяти, при которых продукт исключается из меню
_RESTRICTIONS = ('аллерг', 'непереносим', 'не употреблять')


def memory_key(text: str) -> str:
    """Вид названия записи для сравнения: без регистра, «ё» и лишних пробелов."""
    return ' '.join(text.casefold().replace('ё', 'е').split())


def _memory_allergen(key: str, value: str) -> str | None:
    """Код аллергена, если запись памяти запрещает его."""
    if not any(word in memory_key(value) for word in _RESTRICTIONS):
        return None
    return next((code for code, label in ALLERGENS.items()
                 if memory_key(label) == memory_key(key)), None)


def memory_codes(memory: dict) -> set:
    """Коды аллергенов, запрещённых записями памяти."""
    return {code for k, v in memory.items() if (code := _memory_allergen(k, v))}


def memory_people(memory: dict) -> int | None:
    """Число едоков из памяти или None."""
    value = next((v.strip() for k, v in memory.items()
                  if memory_key(k) == 'количество человек'), '')
    return int(value) if value.isdecimal() else None


def memory_preferences(memory: dict) -> list:
    """Пожелания из памяти для нового чата (аллергены и числа учитываются отдельно)."""
    return [f'{k}: {v}' for k, v in memory.items()
            if not memory_key(k).startswith('количество') and not _memory_allergen(k, v)]
