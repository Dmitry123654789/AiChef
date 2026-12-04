"""Чистая логика: пересчёт порций, замены, проверка аллергенов, корзина."""
from cook.config import allergen_label


def check_allergens(ingredients: list[dict], banned) -> dict:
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


def product_info(name: str) -> dict | None:
    """Цена и данные товара во ВкусВилле для ингредиента.

    TODO(ИИ): обращаться к MCP ВкусВилла (https://mcp.vkusvill.ru/, инструмент
    vkusvill_products_search): найти товар по названию и вернуть его данные —
    цену и всё остальное (xml_id, единицу, вес и т.п.). Тестовых данных не
    подставляем: пока товар не найден — None.
    """
    return None


def build_dish(recipe: dict, people: int, banned=()) -> dict:
    banned = set(banned)
    k = people / recipe['servings']
    ingredients = []
    for raw in recipe['ingredients']:
        ing = _substitute(raw, banned)
        # Цену даёт MCP ВкусВилла, а не рецепт (см. product_info).
        product = product_info(ing['name']) or {}
        price = product.get('price')
        ingredients.append({
            'name': ing['name'],
            'qty': round(ing['qty'] * k, 1),
            'unit': ing['unit'],
            'price': round(price * k) if price is not None else None,
            'kcal': round(ing['kcal'] * k),
            'allergens': ing.get('allergens'),
            'replaced_from': ing.get('replaced_from'),
        })
    kcal_total = sum(i['kcal'] for i in ingredients)
    return {
        'recipe_id': recipe['id'],
        'title': recipe['title'],
        'source_url': recipe.get('source_url'),
        'source_note': recipe.get('source_note'),
        'servings': people,
        'cost': sum(i['price'] for i in ingredients if i['price'] is not None),
        'calories_per_serving': round(kcal_total / people),
        'minutes': recipe['minutes'],
        'allergen_check': check_allergens(ingredients, banned),
        'ingredients': ingredients,
        'steps': recipe.get('steps', []),
    }


def build_cart(dishes: list[dict], removed=()) -> dict:
    """Сводная корзина по всем блюдам на холсте.

    removed: названия продуктов, которые пользователь убрал из корзины.
    Убранный продукт, которого больше нет ни в одном блюде, из списка выпадает.
    """
    merged: dict[tuple, dict] = {}
    for dish in dishes:
        for ing in dish['ingredients']:
            key = (ing['name'], ing['unit'])
            item = merged.setdefault(key, {
                'name': ing['name'], 'unit': ing['unit'], 'qty': 0, 'price': 0,
                'allergens': ing['allergens'],
            })
            item['qty'] = round(item['qty'] + ing['qty'], 1)
            item['price'] += ing['price']
    all_items = sorted(merged.values(), key=lambda i: i['name'])
    removed = set(removed)
    items = [i for i in all_items if i['name'] not in removed]
    return {
        'items': items,
        'total': sum(i['price'] for i in items),
        'unknown': [i['name'] for i in items if i['allergens'] is None],
        'removed': sorted({i['name'] for i in all_items} & removed),
        'link': None,
    }


def blocked_message(check: dict, banned) -> str:
    labels = ', '.join(allergen_label(c) for c in sorted(banned))
    names = ', '.join(check['contains'])
    return (f'Не получилось исключить аллерген ({labels}): в составе есть {names}, '
            'безопасной замены нет.')
