"""Договор между агентами, сайтом и ИИ-частью: форматы данных (JSON).
"""
from typing import TypedDict

from cook.config import ALLERGENS, MAX_DAYS, MAX_PEOPLE, MEALS


class RecipeSubstitute(TypedDict):
    """Безопасная замена ингредиента."""
    name: str
    kcal: int
    allergens: list | None


class RecipeIngredient(TypedDict):
    """Ингредиент рецепта на servings порций.

    allergens None — состав неизвестен; substitutes — список RecipeSubstitute, может отсутствовать.
    """
    name: str
    qty: float
    unit: str
    kcal: int
    allergens: list | None
    substitutes: list


class Recipe(TypedDict):
    """Рецепт из Markdown-файла: front-matter + шаги."""
    id: str
    title: str
    source_url: str | None
    source_note: str | None
    cuisine: str | None
    servings: int
    minutes: int
    allergens: list
    tags: list
    photo_url: str           # ссылка на фото блюда ("" если не найдена)
    ingredients: list        # список RecipeIngredient
    steps: list


class RecipeHit(TypedDict):
    """Результат поиска по рецептам (cook/rag.py)."""
    recipe_id: str
    title: str
    source_url: str | None
    section: str             # раздел документа, откуда взят фрагмент
    score: float


class Profile(TypedDict):
    """Профиль: days 1..MAX_DAYS; budget в ₽, 0 — без ограничений; banned — коды, None — ещё не спрашивали."""
    people: int | None
    days: int | None
    meals: list              # приёмы пищи по умолчанию (если meals_by_day пуст)
    meals_by_day: list       # список списков: приёмы пищи по каждому дню; [] — одинаковые все дни
    budget: int | None
    banned: list | None
    preferences: list


class AllergenCheck(TypedDict):
    """status: safe | needs_check | blocked; contains и unknown — названия ингредиентов."""
    status: str
    contains: list
    unknown: list


class Ingredient(TypedDict):
    """Ингредиент блюда, пересчитанный на нужное число порций."""
    name: str
    qty: float
    unit: str
    price: int | None
    xml_id: str | None
    kcal: int
    allergens: list | None
    replaced_from: str | None
    buy: float | None
    buy_unit: str | None
    unit_price: float | None


class Dish(TypedDict):
    """Блюдо; cost None, пока нет цен; day и meal ставит планировщик."""
    recipe_id: str
    title: str
    source_url: str | None
    source_note: str | None
    servings: int
    cost: int | None
    calories_per_serving: int
    minutes: int
    allergen_check: AllergenCheck
    ingredients: list
    steps: list
    day: int | None
    meal: str | None


class Menu(TypedDict):
    """«Меню» (Планировщик → Закупщик → Проверка)."""
    dishes: list
    rationale: str


class CartItem(TypedDict):
    """Позиция корзины; amount — количество для показа («30 г + 2 ст.л.»)."""
    name: str
    unit: str
    qty: float
    amount: str
    price: int | None
    xml_id: str | None
    allergens: list | None
    buy: float | None
    buy_unit: str | None


class Cart(TypedDict):
    """Корзина; total None без цен; unknown — состав неизвестен; removed — убрано пользователем."""
    items: list
    total: int | None
    unknown: list
    removed: list
    link: str | None


class JudgeVerdict(TypedDict):
    """reason — что сказать пользователю, если passed=False."""
    passed: bool
    reason: str


class CheckVerdict(TypedDict):
    """status: ok | menu_problem | cart_problem; recipes — recipe_id проблемных блюд."""
    status: str
    comment: str
    recipes: list


class CanvasChange(TypedDict):
    """Предлагаемое изменение холста."""
    index: int | None
    after: Dish | None


class MemoryChange(TypedDict):
    """Изменение памяти: value None — удалить; old — прежнее значение; replaces — записи-дубли."""
    key: str
    value: str | None
    old: str | None
    replaces: dict


class ChatState(TypedDict):
    """Состояние чата, которое сайт передаёт в cook.api.run_turn."""
    profile: dict
    dishes: list
    memory: dict
    history: list


class TurnResult(TypedDict):
    """dishes — только новые; changes и memory_suggestions применяются после согласия."""
    reply: str
    dishes: list
    profile: Profile
    changes: list
    memory_suggestions: list  # список MemoryChange


def _object(properties: dict) -> dict:
    """Объект, все поля которого обязательны."""
    return {'type': 'object', 'properties': properties,
            'required': list(properties), 'additionalProperties': False}


def _field(kind, description: str, **extra) -> dict:
    """Поле схемы с описанием."""
    return {'type': kind, 'description': description, **extra}


def _list(items: dict, description: str) -> dict:
    """Массив с описанием."""
    return _field('array', description, items=items)


_CODES = ', '.join(f'{code} = {label}' for code, label in ALLERGENS.items())
_CODE = {'type': 'string', 'enum': list(ALLERGENS)}

_EDIT = _object({
    'action': _field('string', 'adjust — то же блюдо с другим числом порций или без аллергена; replace — '
                     'другое блюдо вместо прежнего; delete — убрать блюдо; add — новые блюда или дни',
                     enum=['adjust', 'replace', 'delete', 'add']),
    'targets': _list({'type': 'integer'}, 'Номера n блюд из canvas; для add пустой массив'),
    'new_days': _field('integer', 'Для add: сколько новых дней добавить; 0 — блюдо в уже имеющийся день'),
    'day': _field(['integer', 'null'], 'Для add с new_days=0: номер дня'),
    'meals': _list({'type': 'string', 'enum': list(MEALS)},
                   'Для add: названные приёмы пищи; пустой массив — не названы'),
    'people': _field(['integer', 'null'], 'Новое число порций именно для этих блюд; null — не менять'),
    'exclude': _list(_CODE, 'Аллергены, которые нужно убрать из этих блюд'),
    'wish': _field('string', 'Для replace и add — каким должно быть блюдо: «борщ», «рыбное», «без лука»; '
                   'пустая строка — любое другое'),
})

PROFILE_SCHEMA = _object({
    'people': _field(['integer', 'null'], f'Число едоков от 1 до {MAX_PEOPLE}; «на двоих» = 2, «мне» = 1, '
                     '«я с женой и ребёнком» = 3. null — пользователь нигде этого не говорил'),
    'days': _field(['integer', 'null'], f'На сколько дней меню, от 1 до {MAX_DAYS}; «на неделю» = 7, '
                   '«на выходные» = 2, «ужин на сегодня» = 1. null — не говорил'),
    'meals_count': _field('integer', 'Сколько приёмов пищи в день назвал пользователь в реплике или истории: '
                          '1–4; 0 — количество не называл'),
    'meals': _list({'type': 'string', 'enum': list(MEALS)},
               'Приёмы пищи по умолчанию (используются, если meals_by_day пуст). '
               'Если названо только их количество, выбери сам: 1 — ужин, 2 — обед и ужин, '
               '3 — завтрак, обед и ужин, 4 — все четыре вместе с перекусом. '
               'Если приёмы пищи различаются по дням — здесь объединение всех дней. '
               'Пустой массив, если пользователь о них не говорил'),
    'meals_by_day': _list(
        _field('array', 'Приёмы пищи этого дня', items={'type': 'string', 'enum': list(MEALS)}),
        'Приёмы пищи по дням, если они различаются. Длина равна days. '
        'Пустой массив — приёмы пищи одинаковые все дни (тогда используется meals). '
        'Для дня с одним приёмом пищи — [«ужин»], с двумя — [«обед», «ужин»]. ' 
        'Пример: меню на 2 дня: в первый день 2 приема пищи, а во второй три ->'
        ' [["обед","ужин"],["завтрак","обед","ужин"]].'),
    'budget': _field(['integer', 'null'], 'Бюджет в рублях на всё меню; 0 — пользователь сказал, что '
                     'ограничений нет или сумма не важна (строго 0, а не большое число); null — о бюджете не говорил'),
    'budget_unlimited': _field('boolean', 'true — в реплике, истории или профиле пользователь сказал, что '
                               'бюджет не ограничен или сумма не важна («без ограничений по бюджету») и после '
                               'этого не называл сумму'),
    'banned': _field(['array', 'null'], f'Коды всех известных аллергенов и непереносимостей ({_CODES}). '
                     'Пустой массив — пользователь сказал, что аллергий нет; null — об этом не было речи '
                    'ни в реплике, ни в профиле, ни в памяти, ни в истории. '
                    'Если пользователь пишет: «у меня непереносимость глютена» -> ["gluten"]; '
                    '«не ем молочку»/«не переношу лактозу» -> ["milk"]. '
                    'Указывай ТОЛЬКО коды, прямо названные пользователем. '
                    'Не добавляй аллергены, которые пользователь не указывал, не выводи их из состава блюд, кухни '
                    'или предпочтений.'
                    'Если пользователь назвал ровно один аллерген, в массиве должен быть ровно '
                    'только этот аллерген.',
                    items=_CODE, uniqueItems=True),
    'removed_banned': _list(_CODE, 'Коды из прежнего профиля или памяти, которые пользователь в этой '
                            'реплике явно отменил'),
    'has_preferences': _field('boolean', 'true — в реплике может быть предпочтение, аллергия, '
                              'непереносимость, сведение о семье или отмена такого; false — точно нет'),
    'make_menu': _field('boolean', 'true — пользователь просит составить меню (в том числе «создай», '
                        '«сгенерируй», «давай») или отвечает на вопрос, нужный для уже запрошенного меню; '
                        'false — приветствие, посторонний вопрос или изменение холста (тогда заполни edits)'),
    'edits': _list(_EDIT, 'Изменения блюд на непустом canvas, о которых просит реплика; иначе пустой массив'),
})

MEMORY_SCHEMA = _object({
    'preferences': _list({'type': 'string'}, 'Полный актуальный список пожеланий этого чата: кухня, '
                         '«без свинины», «быстро», «аллергия: клубника»'),
    'records': _list(_object({
        'action': _field('string', 'save — добавить или обновить запись; delete — пользователь отменил факт',
                         enum=['save', 'delete']),
        'key': _field('string', 'О чём факт: «Молоко», «Свинина», «Количество человек». Если похожая запись '
                      'есть в memory — её key без изменений'),
        'value': _field('string', 'Что известно: «непереносимость», «не ест», «3»; для delete — пустая строка'),
        'replaces': _list({'type': 'string'}, 'key других записей memory о том же, которые нужно убрать; '
                          'обычно пустой массив'),
    }), 'Долговременные факты из новой реплики; пустой массив, если сохранять нечего'),
})

PLAN_SCHEMA = _object({
    'slots': _list(_object({
        'day': _field('integer', 'Номер дня из списка свободных мест'),
        'meal': _field('string', 'Приём пищи из списка свободных мест', enum=list(MEALS)),
        'recipe_id': _field('string', 'id рецепта из списка кандидатов, без повторов'),
    }), 'Заполненные места меню; место без подходящего рецепта не включай'),
    'rationale': _field('string', 'Почему выбраны эти блюда: бюджет, ограничения, пожелания; '
                        'и почему что-то не заполнено. Только по данным кандидатов'),
})

QUERIES_SCHEMA = _object({
    'queries': _list(_object({
        'name': _field('string', 'Название ингредиента из входных данных без изменений'),
        'query': _field('string', 'Другой, более простой поисковый запрос товара в магазине'),
    }), 'По одному запросу на каждый ненайденный ингредиент'),
})

PICK_SCHEMA = _object({
    'picks': _list(_object({
        'n': _field('integer', 'Номер ингредиента из входных данных'),
        'product_id': _field(['integer', 'null'], 'id товара из кандидатов этого ингредиента; null, если '
                             'подходящего сырого продукта нет или в нём запрещённый аллерген'),
        'grams': _field('number', 'Сколько весит всё нужное количество ингредиента (qty в unit) в граммах: '
                        'например, 2 яйца ≈ 110, 3 зубчика чеснока ≈ 15'),
    }), 'Ровно по одной записи на каждый ингредиент'),
})
