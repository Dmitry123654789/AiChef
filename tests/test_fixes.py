"""Проверки исправленных ошибок конвейера и закупщика."""
from cook import pipeline
from cook.agents import buyer
from cook.domain import build_cart, build_dish
from cook.recipes import load_recipes
from test_agents import _edit, _run, world  # noqa: F401


def _dish(recipe, servings, day):
    """Блюдо на холсте с днём и приёмом пищи."""
    return {**build_dish(recipe, servings), 'day': day, 'meal': 'ужин'}


def test_replace_keeps_servings_of_each_dish(world):  # noqa: F811
    """Замена двух блюд не переносит порции первого на второе."""
    first, second = load_recipes()[:2]
    dishes = [_dish(first, 2, 1), _dish(second, 5, 2)]
    world['profile'].update(make_menu=False, edits=[_edit('replace', [0, 1])])
    changes = _run(dishes=dishes)['changes']
    assert {c['index']: c['after']['servings'] for c in changes} == {0: 2, 1: 5}


def test_repeated_pick_is_not_bought_twice(world, monkeypatch):  # noqa: F811
    """Повтор номера в ответе модели не удваивает корзину."""
    fake = buyer.ask_llm

    def doubled(system, user, **kwargs):
        """Дублирует выбор товаров."""
        data = fake(system, user, **kwargs)
        return {'picks': data['picks'] * 2} if kwargs['agent'] == 'buyer' else data

    async def search(queries):
        """Упаковки по 1 кг: нужна лишь доля упаковки."""
        return {q: [{'id': abs(hash(q)) + 1, 'name': q, 'price': 100, 'unit': 'шт',
                     'weight': {'value': 1, 'unit': 'кг'}}] for q in queries}

    monkeypatch.setattr(buyer, '_search', search)
    monkeypatch.setattr(buyer, 'ask_llm', doubled)
    dishes = _run()['dishes']
    cart = build_cart(dishes)
    assert cart['total'] == sum(d['cost'] for d in dishes) == 100 * len(cart['items'])


def test_reply_uses_same_day_numbers_as_canvas(world):  # noqa: F811
    """В фактах для ответа дни продолжают нумерацию холста."""
    pipeline.run('меню', {'profile': {}, 'memory': {}, 'dishes': [_dish(load_recipes()[0], 2, 3)]})
    assert [d['day'] for d in world['facts']['dishes']] == [4]


def test_recipe_units_are_understood():
    """Ложки и зубчики из рецептов приведены к единицам, которые понимает код."""
    units = {i['unit'] for r in load_recipes() for i in r['ingredients']}
    assert not any(u.startswith(('ст. л', 'ч. л', 'зубчик')) for u in units)


def test_to_taste_ingredient_is_priced_like_cart(world, monkeypatch):  # noqa: F811
    """«По вкусу»: стоимость блюда совпадает с корзиной, весового товара берётся 100 г."""
    async def search(queries):
        """Весовой товар по 500 ₽ за кг."""
        return {q: [{'id': 1, 'name': q, 'price': 500, 'unit': 'кг', 'weight': None}] for q in queries}

    monkeypatch.setattr(buyer, '_search', search)
    ing = {'name': 'Зелень', 'qty': 0, 'unit': 'по вкусу', 'price': None, 'xml_id': None, 'kcal': 0,
           'allergens': [], 'buy': None}
    dishes = [{'recipe_id': 'нет', 'servings': 1, 'ingredients': [dict(ing)]} for _ in range(2)]
    buyer.buy({'dishes': dishes}, [])
    cart = build_cart(dishes)
    assert cart['total'] == sum(d['cost'] for d in dishes) == 50
    assert cart['items'][0]['amount'] == 'по вкусу'
