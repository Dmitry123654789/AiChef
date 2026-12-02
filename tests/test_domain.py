import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from cook.api import propose_edit, run_turn  # noqa: E402
from cook.domain import build_cart, build_dish, check_allergens  # noqa: E402
from cook.parsing import parse_banned, parse_days, parse_people  # noqa: E402
from cook.recipes import get_recipe, load_recipes  # noqa: E402


class DomainTests(unittest.TestCase):
    def test_five_recipes(self):
        self.assertEqual(len(load_recipes()), 5)

    def test_scale_to_three(self):
        recipe = get_recipe('r001')
        two = build_dish(recipe, 2)
        three = build_dish(recipe, 3)
        self.assertEqual(three['ingredients'][0]['qty'], 300.0)
        self.assertAlmostEqual(three['cost'], two['cost'] * 1.5, delta=3)

    def test_unknown_composition_needs_check(self):
        dish = build_dish(get_recipe('r003'), 2, {'nuts'})
        self.assertEqual(dish['allergen_check']['status'], 'needs_check')
        self.assertEqual(dish['allergen_check']['unknown'], ['Соус тартар готовый'])

    def test_substitution_gluten(self):
        dish = build_dish(get_recipe('r001'), 2, {'gluten'})
        names = [i['name'] for i in dish['ingredients']]
        self.assertIn('Рисовая лапша', names)
        self.assertNotEqual(dish['allergen_check']['status'], 'blocked')

    def test_blocked_without_substitute(self):
        dish = build_dish(get_recipe('r001'), 2, {'milk'})
        self.assertEqual(dish['allergen_check']['status'], 'blocked')
        self.assertEqual(dish['allergen_check']['contains'], ['Пармезан'])

    def test_substitute_conflicts_with_second_allergen(self):
        dish = build_dish(get_recipe('r004'), 2, {'milk', 'nuts'})
        self.assertEqual(dish['allergen_check']['status'], 'blocked')

    def test_check_allergens_none_is_not_safe(self):
        res = check_allergens([{'name': 'X', 'allergens': None}], {'milk'})
        self.assertEqual(res['status'], 'needs_check')

    def test_cart_merges(self):
        cart = build_cart([build_dish(get_recipe('r002'), 2), build_dish(get_recipe('r005'), 4)])
        names = [i['name'] for i in cart['items']]
        self.assertEqual(names.count('Морковь'), 1)
        self.assertEqual(cart['total'], sum(i['price'] for i in cart['items']))

    def test_cart_removed_product(self):
        dishes = [build_dish(get_recipe('r002'), 2)]
        full = build_cart(dishes)
        cart = build_cart(dishes, removed=['Рис', 'Нет такого'])
        self.assertEqual(len(cart['items']), len(full['items']) - 1)
        self.assertEqual(cart['removed'], ['Рис'])
        rice = next(i for i in full['items'] if i['name'] == 'Рис')
        self.assertEqual(cart['total'], full['total'] - rice['price'])

    def test_parsing(self):
        self.assertEqual(parse_people('ужин на троих'), 3)
        self.assertEqual(parse_people('на 4'), 4)
        self.assertIsNone(parse_people('меню на 3 дня'))
        self.assertEqual(parse_days('меню на 3 дня'), 3)
        self.assertEqual(parse_banned('без глютена'), {'gluten'})
        self.assertEqual(parse_banned('ужин с орехами'), set())


class TurnTests(unittest.TestCase):
    def test_dinner_for_two_then_three(self):
        first = run_turn('ужин на двоих', {'people': 2, 'banned': [], 'dishes': []})
        self.assertEqual(len(first['dishes']), 1)
        self.assertEqual(first['dishes'][0]['servings'], 2)
        second = run_turn('на троих', {'people': 2, 'banned': [], 'dishes': first['dishes']})
        self.assertEqual(second['edit_all'], 'на троих')
        edit = propose_edit(first['dishes'][0], 'на троих', [])
        self.assertTrue(edit['ok'])
        self.assertEqual(edit['after']['servings'], 3)

    def test_edit_cannot_exclude_allergen(self):
        dish = build_dish(get_recipe('r001'), 2)
        res = propose_edit(dish, 'без молока', [])
        self.assertFalse(res['ok'])
        self.assertIn('Пармезан', res['message'])

    def test_days_and_meals(self):
        res = run_turn('обед и ужин на 2 дня', {'banned': [], 'dishes': []})
        self.assertEqual([d['day'] for d in res['dishes']], [1, 1, 2, 2])
        self.assertEqual([d['meal'] for d in res['dishes']], ['Обед', 'Ужин', 'Обед', 'Ужин'])

    def test_edit_keeps_day(self):
        res = run_turn('обед и ужин', {'banned': [], 'dishes': []})
        edit = propose_edit(res['dishes'][0], 'на троих', [])
        self.assertEqual(edit['after']['day'], 1)
        self.assertEqual(edit['after']['meal'], 'Обед')

    def test_unknown_instruction(self):
        dish = build_dish(get_recipe('r001'), 2)
        self.assertFalse(propose_edit(dish, 'сделай красиво', [])['ok'])

    def test_no_recipes_says_so(self):
        used = [{'recipe_id': r['id']} for r in load_recipes()]
        res = run_turn('ещё ужин', {'banned': [], 'dishes': used})
        self.assertEqual(res['dishes'], [])
        self.assertIn('не нашлось', res['reply'])


if __name__ == '__main__':
    unittest.main()
