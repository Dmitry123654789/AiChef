import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from cook.domain import build_cart, build_dish, check_allergens  # noqa: E402

# TODO(A-5, P2): тесты разбора рецептов (cook/recipes.py) и поиска (cook/rag.py):
#   корректный и битый файл, неизвестный код аллергена, ингредиент без allergens
#   даёт None, пустой результат поиска.
# TODO(B-11, P2): тесты агентов и конвейера с подменой cook.llm.ask_llm: маршрут
#   Проверка -> Планировщик / Закупщик, лимит возвратов, ошибка инструмента.


def _recipe():
    return {
        'id': 'test', 'title': 'Паста', 'servings': 2, 'minutes': 20,
        'ingredients': [
            {'name': 'Спагетти', 'qty': 200, 'unit': 'г', 'kcal': 700, 'allergens': ['gluten'],
             'substitutes': [{'name': 'Рисовая лапша', 'kcal': 700, 'allergens': []}]},
            {'name': 'Сыр', 'qty': 50, 'unit': 'г', 'kcal': 200, 'allergens': ['milk'],
             'substitutes': []},
            {'name': 'Соус', 'qty': 1, 'unit': 'шт.', 'kcal': 50, 'allergens': None,
             'substitutes': []},
        ],
    }


class AllergenTests(unittest.TestCase):
    def test_unknown_composition_is_not_safe(self):
        res = check_allergens([{'name': 'X', 'allergens': None}], {'milk'})
        self.assertEqual(res['status'], 'needs_check')
        self.assertEqual(res['unknown'], ['X'])

    def test_banned_allergen_blocks(self):
        res = check_allergens([{'name': 'Сыр', 'allergens': ['milk']}], {'milk'})
        self.assertEqual(res['status'], 'blocked')
        self.assertEqual(res['contains'], ['Сыр'])

    def test_safe(self):
        res = check_allergens([{'name': 'Рис', 'allergens': []}], {'milk'})
        self.assertEqual(res['status'], 'safe')


class DishTests(unittest.TestCase):
    def test_scaling(self):
        dish = build_dish(_recipe(), 3)
        self.assertEqual(dish['servings'], 3)
        self.assertEqual(dish['ingredients'][0]['qty'], 300.0)
        self.assertEqual(dish['calories_per_serving'], round((1050 + 300 + 75) / 3))

    def test_prices_are_unknown_until_buyer(self):
        dish = build_dish(_recipe(), 2)
        self.assertIsNone(dish['cost'])
        self.assertTrue(all(i['price'] is None for i in dish['ingredients']))

    def test_substitution_removes_allergen(self):
        dish = build_dish(_recipe(), 2, {'gluten'})
        first = dish['ingredients'][0]
        self.assertEqual(first['name'], 'Рисовая лапша')
        self.assertEqual(first['replaced_from'], 'Спагетти')

    def test_no_safe_substitute_blocks_dish(self):
        dish = build_dish(_recipe(), 2, {'milk'})
        self.assertEqual(dish['allergen_check']['status'], 'blocked')
        self.assertEqual(dish['allergen_check']['contains'], ['Сыр'])


class CartTests(unittest.TestCase):
    def _dishes(self, price=None):
        dishes = [build_dish(_recipe(), 2), build_dish(_recipe(), 4)]
        if price is not None:
            for dish in dishes:
                for ing in dish['ingredients']:
                    ing['price'] = price
        return dishes

    def test_merges_same_product(self):
        cart = build_cart(self._dishes())
        names = [i['name'] for i in cart['items']]
        self.assertEqual(names.count('Сыр'), 1)
        self.assertEqual(next(i for i in cart['items'] if i['name'] == 'Сыр')['qty'], 150.0)

    def test_no_prices_means_unknown_total(self):
        cart = build_cart(self._dishes())
        self.assertIsNone(cart['total'])
        self.assertTrue(all(i['price'] is None for i in cart['items']))

    def test_total_sums_prices(self):
        cart = build_cart(self._dishes(price=100))
        self.assertEqual(cart['total'], sum(i['price'] for i in cart['items']))
        self.assertEqual(cart['items'][0]['price'], 200)

    def test_removed_product_stays_removed(self):
        dishes = self._dishes(price=100)
        full = build_cart(dishes)
        cart = build_cart(dishes, removed=['Сыр', 'Нет такого'])
        self.assertEqual(len(cart['items']), len(full['items']) - 1)
        self.assertEqual(cart['removed'], ['Сыр'])
        self.assertEqual(cart['total'], full['total'] - 200)

    def test_unknown_composition_is_reported(self):
        cart = build_cart(self._dishes())
        self.assertEqual(cart['unknown'], ['Соус'])


if __name__ == '__main__':
    unittest.main()


def test_cart_merges_same_product():
    def ing(name, unit='мл', xml_id='7'):
        return {'name': name, 'unit': unit, 'qty': 30, 'allergens': [], 'price': 5, 'xml_id': xml_id,
                'buy': 0.03, 'buy_unit': 'шт', 'unit_price': 150}

    dishes = [{'ingredients': [ing('масло растительное')]},
              {'ingredients': [ing('растительное масло'), ing('подсолнечное масло', 'ст.л.')]}]
    item, = build_cart(dishes)['items']
    assert (item['buy'], item['price'], item['amount']) == (1, 150, '60 мл + 30 ст.л.')
    cart = build_cart(dishes, removed=['растительное масло'])
    assert cart['items'] == [] and cart['removed'] == ['растительное масло']
