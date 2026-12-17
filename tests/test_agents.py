"""Конвейер агентов с подменой модели, поиска рецептов и магазина."""
import asyncio
import sys
from collections import deque
from contextlib import asynccontextmanager
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from cook import llm, pipeline, vkusvill  # noqa: E402
from cook.config import BUYER_BATCH, MEALS  # noqa: E402
from cook.agents import buyer, memory, planner, profile  # noqa: E402
from cook.domain import build_cart  # noqa: E402
from cook.logs import TagFilter, tagged  # noqa: E402
from cook.recipes import load_recipes  # noqa: E402
from cook.vkusvill import VkusvillError, call_store, parse_products  # noqa: E402


@pytest.fixture
def world(monkeypatch, tmp_path):
    """Настройки сценария: ответ Профиля и ингредиенты, которых нет в магазине."""
    setup = {'missing': set(), 'profile': {
        'make_menu': True, 'people': 2, 'days': 1, 'meals': ['ужин'], 'budget': 0, 'banned': [],
        'removed_banned': [], 'has_preferences': False,
        'meals_count': 0, 'budget_unlimited': False, 'edits': []}}

    setup['memory'] = {'preferences': [], 'records': []}

    def fake_llm(system, user, *, agent, strong=False, schema=None, tools=()):
        if agent == 'profile':
            return dict(setup['profile'])
        if agent == 'memory':
            return setup['memory']
        if agent == 'planner':
            return {'rationale': 'ok', 'slots': [
                {**slot, 'recipe_id': c['recipe_id']}
                for slot, c in zip(user['free_slots'], user['candidates'])]}
        if agent == 'buyer_queries':
            return {'queries': []}
        if agent == 'buyer':
            return {'picks': [{'n': i['n'], 'grams': 100,
                               'product_id': i['candidates'][0]['id'] if i['candidates'] else None}
                              for i in user['ingredients']]}
        setup['facts'] = user
        return 'ответ'

    async def search(queries):
        return {q: [] if q in setup['missing'] else
                [{'id': abs(hash(q)) + 1, 'name': q, 'price': 100, 'unit': 'шт', 'weight': None}]
                for q in queries}

    hits = [{'recipe_id': r['id'], 'section': 'Рецепт'} for r in load_recipes()]
    for module in (profile, memory, planner, buyer, pipeline):
        monkeypatch.setattr(module, 'ask_llm', fake_llm)
    monkeypatch.setattr(planner, 'search_recipe', lambda *a, **k: hits)
    monkeypatch.setattr(buyer, '_search', search)
    monkeypatch.setattr(buyer, 'PICKS_PATH', tmp_path / 'picks.json')
    return setup


def _run(**state):
    return pipeline.run('меню', {'profile': {}, 'dishes': [], 'memory': {}, **state})


def _offer_first(monkeypatch, suits):
    """Ставит первым в поиске рецепт с нужным свойством: тест не зависит от порядка файлов."""
    recipes = sorted(load_recipes(), key=lambda r: not suits(r))
    hits = [{'recipe_id': r['id'], 'section': 'Рецепт'} for r in recipes]
    monkeypatch.setattr(planner, 'search_recipe', lambda *a, **k: hits)
    return recipes[0]


def test_menu_is_priced_and_shares_add_up(world):
    result = _run()
    cart = build_cart(result['dishes'])
    assert len(result['dishes']) == 1
    assert cart['total'] == sum(d['cost'] for d in result['dishes']) == 100 * len(cart['items'])


def test_one_judge_call_for_whole_menu(world, monkeypatch):
    from cook.agents import judge

    checked = []

    def classify(system, data, **kwargs):
        checked.append(data)
        return {'passed': True}

    monkeypatch.setattr(judge, 'ask_llm', classify)
    text = 'Хочу пиццу и бананы для меня'
    result = pipeline.run(text, {'profile': {}, 'memory': {}, 'dishes': [],
                                 'history': [{'role': 'user', 'text': 'На одного'}]})
    assert result['dishes'] and build_cart(result['dishes'])['items']
    assert checked == [{'text': text}]


def test_missing_product_switches_recipe(world, monkeypatch):
    first = _offer_first(monkeypatch, lambda r: r['ingredients'][0]['substitutes'])
    world['missing'] = {first['ingredients'][0]['name']}
    result = _run()
    used = result['dishes'][0]
    assert used['recipe_id'] == first['id']
    assert used['ingredients'][0]['replaced_from'] == first['ingredients'][0]['name']


def test_no_product_and_no_substitute_switches_recipe(world):
    first = load_recipes()[0]
    world['missing'] = {first['ingredients'][2]['name']}
    assert _run()['dishes'][0]['recipe_id'] != first['id']


def test_missing_product_without_alternative_is_kept_and_reported(world):
    world['missing'] = {i['name'] for r in load_recipes() for i in r['ingredients']}
    result = _run()
    assert len(result['dishes']) == 1
    assert world['facts']['problem'].startswith('Нет в наличии')


def test_planner_is_restarted_after_broken_ids(world, monkeypatch):
    answers = []
    fake = planner.ask_llm

    def broken_first(system, user, **kwargs):
        data = fake(system, user, **kwargs)
        if not answers:
            data['slots'] = [{**slot, 'recipe_id': 'r068r0550505064, '} for slot in data['slots']]
        answers.append(data)
        return data

    monkeypatch.setattr(planner, 'ask_llm', broken_first)
    assert len(_run()['dishes']) == 1 and len(answers) == 2


def test_buyer_asks_again_about_skipped_ingredients(world, monkeypatch):
    asked, fake = [], buyer.ask_llm

    def first_only(system, user, **kwargs):
        data = fake(system, user, **kwargs)
        if kwargs['agent'] == 'buyer':
            asked.append([i['n'] for i in user['ingredients']])
            data['picks'] = data['picks'][:1] * len(data['picks'])
        return data

    monkeypatch.setattr(buyer, 'ask_llm', first_only)
    _run()
    assert any(second == first[1:] for first in asked for second in asked if len(first) > 1)


def test_allergies_exclude_unsafe_dishes_and_are_remembered(world):
    world['profile'].update(banned=['milk'], days=7)
    result = _run()
    assert all(d['allergen_check']['status'] == 'safe' for d in result['dishes'])
    assert result['memory_suggestions'] == [
        {'key': 'Молоко', 'value': 'не употреблять', 'old': None, 'replaces': {}}]
    assert _run(profile=result['profile'])['memory_suggestions'] == []


def test_known_values_are_kept(world):
    previous = _run()['profile']
    world['profile'].update(people=None, days=None, budget=None, banned=None, meals=[])
    assert _run(profile=previous)['profile'] == previous


def test_full_conditions_on_empty_canvas_make_menu_even_if_model_says_no(world):
    world['profile'].update(make_menu=False, meals=['обед', 'ужин'])
    result = _run()
    assert [d['meal'] for d in result['dishes']] == ['обед', 'ужин']
    assert result['reply'] == 'ответ'


def test_bad_model_answer_is_logged(monkeypatch, caplog):
    choice = SimpleNamespace(finish_reason='length', message=SimpleNamespace(content='{"people": 1'))
    response = SimpleNamespace(usage=None, choices=[choice])
    client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=lambda **kw: response)))
    monkeypatch.setattr(llm, 'build_client', lambda: SimpleNamespace(with_options=lambda **kw: client))
    caplog.set_level('INFO')
    caplog.set_level('INFO')
    result = _run()
    assert result['dishes'] == []
    assert 'finish=length' in caplog.text and '{"people": 1' in caplog.text


def test_four_meals_and_buyer_works_in_batches(world, monkeypatch):
    sizes = []
    fake = buyer.ask_llm

    def spy(system, user, **kwargs):
        if kwargs['agent'] == 'buyer':
            sizes.append(len(user['ingredients']))
        return fake(system, user, **kwargs)

    monkeypatch.setattr(buyer, 'ask_llm', spy)
    world['profile'].update(meals=list(MEALS))
    result = _run()
    assert [d['meal'] for d in result['dishes']] == list(MEALS)
    assert max(sizes) <= BUYER_BATCH < sum(sizes)
    assert all(i['xml_id'] for d in result['dishes'] for i in d['ingredients'])


def test_truncated_answer_is_retried_with_more_tokens(monkeypatch):
    calls = []

    def create(**kwargs):
        calls.append(kwargs)
        done = len(calls) > 1
        choice = SimpleNamespace(finish_reason='stop' if done else 'length',
                                 message=SimpleNamespace(content='{"a": 1}' if done else ''))
        return SimpleNamespace(usage=None, choices=[choice])

    client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
    monkeypatch.setattr(llm, 'build_client', lambda: SimpleNamespace(with_options=lambda **kw: client))
    llm.reset_usage()
    assert llm.ask_llm('s', 'u', agent='buyer', strong=True, schema={'required': ['a']}) == {'a': 1}
    assert calls[1]['max_tokens'] == 2 * calls[0]['max_tokens']
    assert calls[1]['reasoning_effort'] == 'low'


def test_bare_links_are_packed_as_markdown():
    text = 'См. https://www.a.ru/x_(1). И [рецепт](https://b.ru/y), (https://c.ru/z)'
    assert pipeline._pack_links(text) == (
        'См. [a.ru](https://www.a.ru/x_(1)). И [рецепт](https://b.ru/y), ([c.ru](https://c.ru/z))')


def test_unlimited_budget_and_four_meals_from_flags(world):
    world['profile'].update(budget=None, budget_unlimited=True, meals=['завтрак', 'ужин', 'ужин'],
                            meals_count=4)
    result = _run()
    assert result['profile']['budget'] == 0
    assert [d['meal'] for d in result['dishes']] == list(MEALS)


def test_missing_data_is_asked_by_reply_agent(world):
    world['profile'].update(budget=None)
    result = _run()
    assert result['dishes'] == []
    assert world['facts']['missing'] == ['budget']


def test_stages_are_reported_and_turn_can_be_cancelled(world):
    state = {'profile': {}, 'dishes': [], 'memory': {}}
    stages = []
    pipeline.run('меню', state, stages.append)
    assert stages == ['profile', 'plan', 'cart', 'check', 'reply']

    def stop_on_cart(stage):
        if stage == 'cart':
            raise llm.Cancelled

    with pytest.raises(llm.Cancelled):
        pipeline.run('меню', state, stop_on_cart)


def test_amount_is_in_store_units_not_grams():
    def amount(qty, unit, name='Товар', store='шт', weight=None, grams=0):
        item = {'qty': qty, 'unit': unit}
        return buyer._amount(item, {'name': name, 'unit': store, 'weight': weight}, grams)

    assert amount(125, 'г', store='кг') == 0.13
    assert amount(0.1, 'ч. л.', weight={'unit': 'г', 'value': 900}) == 1
    assert amount(1, 'шт.', name='Яйца куриные, 10 шт') == 1
    assert amount(3, 'шт.', store='кг', grams=300) == 0.3


def test_cart_charges_whole_packs():
    ing = {'name': 'Яйца', 'unit': 'шт.', 'qty': 1, 'allergens': [], 'price': 40,
           'buy': 0.3, 'buy_unit': 'шт', 'unit_price': 120}
    item = build_cart([{'ingredients': [ing]}])['items'][0]
    assert (item['buy'], item['price']) == (1, 120)


def test_long_cart_is_split_into_several_links(monkeypatch):
    from contextlib import asynccontextmanager

    sizes = []

    @asynccontextmanager
    async def store():
        yield None

    async def link(session, products):
        sizes.append(len(products))
        return f'https://vkusvill.ru/?share_basket={len(sizes)}'

    monkeypatch.setattr(vkusvill, 'store_session', store)
    monkeypatch.setattr(vkusvill, '_cart_link', link)
    result = vkusvill.create_cart_link([{'name': str(n), 'xml_id': str(n + 1)} for n in range(245)])
    assert sizes == [100, 100, 45]
    assert result['found'] == 245 and len(result['urls']) == 3


def test_store_answer_is_parsed():
    body = {'ok': True, 'data': {'meta': {'q': 'молоко'}, 'items': [{
        'id': 36296, 'name': 'Молоко 2,5% в бутылке, 900&nbsp;мл', 'unit': 'шт',
        'weight': {'value': 0.9, 'unit': 'кг'}, 'price': {'current': 100, 'currency': 'RUB'}}]}}

    async def call_tool(tool, arguments):
        return SimpleNamespace(isError=False, structuredContent=body)

    data = asyncio.run(call_store(SimpleNamespace(call_tool=call_tool), 'search', {}))
    assert parse_products(data) == [{
        'id': 36296, 'name': 'Молоко 2,5% в бутылке, 900 мл', 'price': 100, 'unit': 'шт',
        'weight': {'value': 0.9, 'unit': 'кг'}}]


def test_product_without_weight_is_parsed():
    item = {'id': 1, 'name': 'Морковь', 'unit': 'кг', 'price': {'current': 60}}
    assert parse_products({'items': [item]})[0]['weight'] is None


def test_request_cost_and_tag_are_logged(monkeypatch, caplog):
    usage = SimpleNamespace(prompt_tokens=1000, total_tokens=3000,
                            prompt_tokens_details=SimpleNamespace(cached_tokens=400))
    choice = SimpleNamespace(finish_reason='stop', message=SimpleNamespace(content='привет'))
    client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(
        create=lambda **kw: SimpleNamespace(usage=usage, choices=[choice]))))
    monkeypatch.setattr(llm, 'build_client', lambda: SimpleNamespace(with_options=lambda **kw: client))
    caplog.handler.addFilter(TagFilter())
    caplog.set_level('INFO')
    with tagged(3, '17-ab<c\n'):
        llm.reset_usage()
        llm.ask_llm('s', 'u', agent='reply')
        llm.log_usage()
    assert 'стоимость≈0.7400 ₽' in caplog.text
    assert caplog.records[-1].tag == 'chat=3 req=17-abc'


def test_buyer_asks_model_only_about_new_products(world, monkeypatch):
    asked, fake = [], buyer.ask_llm

    def spy(system, user, **kwargs):
        if kwargs['agent'] == 'buyer':
            asked.extend(i['name'] for i in user['ingredients'])
        return fake(system, user, **kwargs)

    monkeypatch.setattr(buyer, 'ask_llm', spy)
    first = _run()
    names = [i['name'] for i in build_cart(first['dishes'])['items']]
    assert sorted(asked) == sorted(names)
    asked.clear()
    assert _run()['dishes'][0]['cost'] == first['dishes'][0]['cost'] and not asked

    world['missing'] = {names[0]}
    buyer.PICKS_PATH.unlink()
    menu = {'dishes': _run()['dishes'], 'rationale': ''}
    asked.clear()
    world['missing'] = set()
    buyer.buy(menu, [], 'не нашлось')
    assert len(asked) <= 1


def test_rate_limited_request_is_repeated(monkeypatch):
    statuses = [429, 429, 200]
    transport = httpx.MockTransport(lambda request: httpx.Response(statuses.pop(0)))
    monkeypatch.setattr(vkusvill, 'VKUSVILL_RETRY_DELAYS', (0, 0, 0))

    async def post():
        async with vkusvill._PatientClient(transport=transport) as client:
            async with client.stream('POST', 'https://mcp.vkusvill.ru/mcp', json={}) as response:
                return response.status_code

    assert asyncio.run(post()) == 200 and not statuses


def test_requests_wait_when_limit_is_used_up(monkeypatch):
    pauses, clock = [], [0.0]

    async def sleep(delay):
        pauses.append(delay)
        clock[0] += delay

    monkeypatch.setattr(vkusvill, 'VKUSVILL_RATE_LIMIT', 2)
    monkeypatch.setattr(vkusvill, '_sent', deque())
    monkeypatch.setattr(vkusvill, 'time', SimpleNamespace(monotonic=lambda: clock[0]))
    monkeypatch.setattr(vkusvill, 'asyncio', SimpleNamespace(sleep=sleep))

    async def three():
        for _ in range(3):
            await vkusvill._wait_turn()

    asyncio.run(three())
    assert pauses == [60]


def test_egg_pack_closest_to_need_is_chosen():
    def eggs(name, price):
        return {'name': name, 'unit': 'шт', 'price': price, 'substitute': None}

    found = {1: eggs('Яйцо куриное С1, 20 шт', 200), 2: eggs('Яйца куриные С0, 10 шт', 130),
             3: eggs('Яйца перепелиные, 6 шт', 90)}
    assert buyer._best_pack({'qty': 1, 'unit': 'шт.'}, found[1], found) == found[2]


def _edit(action, targets=(), **fields):
    return {'action': action, 'targets': list(targets), 'new_days': 0, 'day': None, 'meals': [],
            'people': None, 'exclude': [], 'wish': '', **fields}


def test_chat_edits_replace_delete_and_add_day(world):
    first = _run()
    canvas = first['dishes']
    world['profile'].update(make_menu=False, edits=[_edit('replace', [0])])
    change, = _run(profile=first['profile'], dishes=canvas)['changes']
    assert change['index'] == 0 and change['after']['recipe_id'] != canvas[0]['recipe_id']
    assert (change['after']['day'], change['after']['meal']) == (1, 'ужин')

    world['profile'].update(edits=[_edit('delete', [0, 99])])
    assert _run(profile=first['profile'], dishes=canvas)['changes'] == [{'index': 0, 'after': None}]

    world['profile'].update(edits=[_edit('add', new_days=2)])
    changes = _run(profile=first['profile'], dishes=canvas)['changes']
    assert [(c['index'], c['after']['day']) for c in changes] == [(None, 2), (None, 3)]
    assert len({canvas[0]['recipe_id'], *(c['after']['recipe_id'] for c in changes)}) == 3


def test_button_edit_touches_only_selected(world):
    first = _run()
    world['profile'].update(edits=[_edit('adjust', [0, 1], people=3)])
    result = pipeline.propose('на троих', first['profile'], first['dishes'] * 2, [1])
    change, = result['changes']
    assert change['index'] == 1 and change['after']['servings'] == 3 and change['after']['cost']


def test_edit_that_cannot_exclude_allergen_is_refused(world, monkeypatch):
    _offer_first(monkeypatch, lambda r: any(i['allergens'] and not i['substitutes'] for i in r['ingredients']))
    first = _run()
    recipe = next(r for r in load_recipes() if r['id'] == first['dishes'][0]['recipe_id'])
    code = next(c for i in recipe['ingredients'] if not i['substitutes'] for c in i['allergens'] or [])
    world['profile'].update(edits=[_edit('adjust', [0], exclude=[code])])
    result = pipeline.propose('без аллергена', first['profile'], first['dishes'], [0])
    assert result['changes'] == [] and first['dishes'][0]['title'] in result['message']


def test_site_cart_link_uses_shared_client(monkeypatch):
    async def call_tool(name, args):
        # позиции без xml_id не ищутся по названию и в ссылку не попадают
        assert name == "vkusvill_cart_link_create" and args == {"products": [{"id": 7, "q": 1}]}
        data = {"link": "https://vkusvill.ru/?share_basket=1"}
        return SimpleNamespace(isError=False, structuredContent={"ok": True, "data": data})

    @asynccontextmanager
    async def store():
        yield SimpleNamespace(call_tool=call_tool)

    monkeypatch.setattr(vkusvill, "store_session", store)
    assert vkusvill.create_cart_link([{"name": "Картофель", "xml_id": "7"}, {"name": "Арахис", "xml_id": None}]) == {
        "url": "https://vkusvill.ru/?share_basket=1", "found": 1, "not_found": ["Арахис"]}
    with pytest.raises(VkusvillError):
        vkusvill.create_cart_link([{"name": "Арахис", "xml_id": None}])
