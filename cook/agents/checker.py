"""ИИ Проверка: аллергены и бюджет."""
from cook.config import allergen_label
from cook.domain import check_allergens
from cook.schemas import CheckVerdict, Menu, Profile


def _verdict(status: str, comment: str = '', dishes=()) -> CheckVerdict:
    """Собирает вердикт по списку проблемных блюд."""
    return {'status': status, 'comment': comment, 'recipes': [d['recipe_id'] for d in dishes]}


def check_menu(menu: Menu, profile: Profile, spent: int = 0) -> CheckVerdict:
    """Проверяет меню с ценами кодом: ok, menu_problem (Планировщику) или cart_problem (Закупщику).

    spent — стоимость блюд холста, не входящих в menu, для проверки общего бюджета.
    """
    banned = profile['banned'] or []
    dishes = menu['dishes']
    unsafe = [d for d in dishes
              if banned and check_allergens(d['ingredients'], banned)['status'] != 'safe']
    if unsafe:
        labels = ', '.join(map(allergen_label, banned))
        return _verdict('menu_problem', f'Нельзя гарантировать отсутствие аллергенов ({labels}): '
                        + ', '.join(d['title'] for d in unsafe), unsafe)

    missing = {d['title']: [i['name'] for i in d['ingredients'] if i['xml_id'] is None] for d in dishes}
    if any(missing.values()):
        return _verdict('cart_problem', 'Нет в наличии: ' + '; '.join(
            f'{title}: {", ".join(names)}' for title, names in missing.items() if names),
            [d for d in dishes if missing[d['title']]])

    total = spent + sum(d['cost'] or 0 for d in dishes)
    if profile['budget'] and total > profile['budget']:
        return _verdict('menu_problem', f'Бюджет {profile["budget"]} ₽ превышен: получилось {total} ₽',
                        [max(dishes, key=lambda d: d['cost'] or 0)])
    return _verdict('ok')
