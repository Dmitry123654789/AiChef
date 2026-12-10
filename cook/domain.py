"""Детерминированная логика без ИИ и сети: аллергены, замены, порции, корзина.

Результат проверок воспроизводим.
Цены в блюдо ставит закупщик (agents/buyer.py) после запроса к MCP ВкусВилла.
"""
import json

from cook.config import DINNER_FIXTURE_PATH, allergen_label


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
            'qty': round(ing['qty'] * k, 1),
            'unit': ing['unit'],
            'price': None,
            'xml_id': None,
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
        'cost': None,
        'calories_per_serving': round(kcal_total / people),
        'minutes': recipe['minutes'],
        'allergen_check': check_allergens(ingredients, banned),
        'ingredients': ingredients,
        'steps': recipe.get('steps', []),
        'day': None,
        'meal': None,
    }


def build_cart(dishes: list[dict], removed=()) -> dict:
    """Сводная корзина по всем блюдам на холсте.

    removed: названия продуктов, которые пользователь убрал из корзины.
    Убранный продукт, которого больше нет ни в одном блюде, из списка выпадает.
    Цена None означает, что закупщик ещё не нашёл товар; в итог такие позиции не входят.
    """
    merged: dict[tuple, dict] = {}
    for dish in dishes:
        for ing in dish['ingredients']:
            key = (ing['name'], ing['unit'])
            item = merged.setdefault(key, {
                'name': ing['name'], 'unit': ing['unit'], 'qty': 0, 'price': None,
                'xml_id': ing.get('xml_id'), 'allergens': ing['allergens'],
            })
            item['qty'] = round(item['qty'] + ing['qty'], 1)
            if ing.get('price') is not None:
                item['price'] = (item['price'] or 0) + ing['price']
    all_items = sorted(merged.values(), key=lambda i: i['name'])
    removed = set(removed)
    items = [i for i in all_items if i['name'] not in removed]
    prices = [i['price'] for i in items if i['price'] is not None]
    return {
        'items': items,
        'total': sum(prices) if prices else None,
        'unknown': [i['name'] for i in items if i['allergens'] is None],
        'removed': sorted({i['name'] for i in all_items} & removed),
        'link': None,
    }


def blocked_message(check: dict, banned) -> str:
    """Объяснение, почему блюдо нельзя сделать без запрещённого аллергена."""
    labels = ', '.join(allergen_label(c) for c in sorted(banned))
    names = ', '.join(check['contains'])
    return (f'Не получилось исключить аллерген ({labels}): в составе есть {names}, '
            'безопасной замены нет.')


def load_dinner_fixture() -> dict:
    """Тестовый каталог ужина для собственного MCP-сервера (data/mcp_dinner_cases.json)."""
    return json.loads(DINNER_FIXTURE_PATH.read_text(encoding="utf-8"))


def build_shopping_list(recipe_id: str, servings: int) -> dict:
    """Список покупок по тестовому рецепту, пересчитанный на нужное число порций."""
    if type(servings) is not int or servings < 1:
        raise ValueError("Число порций должно быть положительным целым числом.")

    fixture = load_dinner_fixture()
    recipe = fixture["recipe"]
    if recipe_id != recipe["id"]:
        raise ValueError("Такого рецепта нет в тестовом каталоге.")

    products = {product["product_id"]: product["name"] for product in fixture["catalog"]}
    shopping_list = []
    for ingredient in recipe["ingredients"]:
        product_id = ingredient["product_id"]
        total = ingredient["quantity"] * servings
        whole_grams, remainder = divmod(total, recipe["servings"])
        quantity = total / recipe["servings"] if remainder else whole_grams
        shopping_list.append({
            "product_id": product_id,
            "name": products[product_id],
            "quantity": quantity,
            "unit": ingredient["unit"],
        })

    return {"dish": recipe["dish"], "servings": servings, "shopping_list": shopping_list}
