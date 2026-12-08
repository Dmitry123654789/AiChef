"""ИИ Проверка: аллергены и бюджет."""
from cook.schemas import CheckVerdict, Menu, Profile


def check_menu(menu: Menu, profile: Profile) -> CheckVerdict:
    """Проверяет меню с ценами; status ok, menu_problem (вернуть Планировщику) или cart_problem (Закупщику)."""
    # TODO(B-7, P1): реализовать проверку.
    #   - аллергены и итог по бюджету считать кодом (cook.domain.check_allergens,
    #     сумма Dish.cost против profile['budget']), модель не решает,
    #     безопасно блюдо или нет;
    #   - проблема в выборе блюд или бюджет превышен: menu_problem; проблема
    #     в подобранных товарах (замена принесла аллерген, товара нет): cart_problem;
    #   - в comment — конкретно что не так и какое блюдо или продукт: по нему
    #     агент исправляет результат; формулировку может дать дешёвая модель;
    #   - состав «нужно проверить» (allergens=None) не считать безопасным.
    raise NotImplementedError
