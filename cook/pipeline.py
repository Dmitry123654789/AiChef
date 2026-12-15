"""Конвейер агентов (координатор). Схема работы (AiChef.png):

    запрос пользователя
      -> Судья (agents/judge.py): проверка нового запроса на инъекции
           не прошёл -> ответить пользователю, что так делать нельзя; конец хода
      -> Профиль (agents/profile.py): люди, дни, приёмы пищи, бюджет, аллергии,
           предпочтения + память -> JSON schemas.Profile
           не хватает данных -> задать вопрос пользователю; конец хода
         Заметил возможное предпочтение -> Память (agents/memory.py): пожелания чата и изменения
           долговременной памяти с проверкой похожих записей
      -> Планировщик меню (agents/planner.py): план по дням из рецептов RAG
           -> JSON schemas.Menu; рецептов нет -> честно сказать об этом
      -> Закупщик (agents/buyer.py): меню + профиль, поиск в MCP ВкусВилла,
           замены без запрещённых аллергенов -> Menu с ценами и xml_id
      -> Проверка (agents/checker.py): аллергены и бюджет кодом -> schemas.CheckVerdict
           ok            -> только теперь корзина, блюда на холст, ответ с источниками
           menu_problem  -> назад к Планировщику с комментарием
           cart_problem  -> назад к Закупщику с комментарием; не помогло -> к Планировщику
         Возвратов не больше лимита, затем честный ответ, что собрать не удалось.

    Изменение холста (реплика в чате или кнопка «Изменить»): Профиль разбирает операции (edits),
    Планировщик подбирает замены и новые блюда, Закупщик и Проверка работают как обычно.
    Всё применяется после подтверждения «было → стало».
    Удаление, запись в память и ссылка на корзину — только после подтверждения.
"""
import logging
import re
from urllib.parse import urlsplit

from cook.agents import judge
from cook.agents.buyer import buy
from cook.agents.checker import check_menu
from cook.agents.memory import allergy_changes, update_memory
from cook.agents.planner import fill_slots, plan_menu, take_slot
from cook.agents.profile import REQUIRED, extract_profile
from cook.config import (DEFAULT_MEALS, MAX_DAYS, MAX_PEOPLE, MEALS, PIPELINE_MAX_RETRIES,
                         allergen_label)
from cook.domain import blocked_message, build_dish, day_meals, memory_codes
from cook.llm import Cancelled, LlmError, ask_llm, log_usage, report, reset_usage, watch
from cook.recipes import get_recipe
from cook.schemas import ChatState, Menu, Profile, TurnResult
from cook.tools import ADVICE_TOOLS
from cook.vkusvill import VkusvillError

logger = logging.getLogger('cook.pipeline')

_REPLY = """Ты AiChef, дружелюбный ИИ-повар. Напиши пользователю ответ на его сообщение по фактам из JSON.
По-русски, живо и по делу. Ничего не добавляй сверх фактов.
Оформляй в Markdown: короткие абзацы, списки, **жирный**, при необходимости заголовки ###; без таблиц.
Любую ссылку пиши только как [Текст ссылки](URL), например [название рецепта](https://…).
Меню составлено, только если в JSON есть непустой dishes. Если dishes нет или он пуст, не говори,
что составил меню, и не описывай блюда. Названия полей JSON не упоминай.
Непустой changes — это предложенные изменения холста (was — было, now — стало): они ещё НЕ применены,
кратко перечисли их и попроси подтвердить в открывшемся окне. failures — честно объясни, что не вышло.
Если чего-то не хватает в missing — спроси сразу обо всём. Если есть меню: объясни выбор, назови
источники (рецепт и раздел), честно скажи о незаполненных местах, товарах не в наличии, превышении
бюджета или недоступности магазина и напомни проверить состав, если это отмечено."""


_ADVICE = """
Если сообщение — вопрос о технике готовки, вызови search_advice, ответь только на него по найденным
советам и назови источник и раздел; про missing тогда не спрашивай. Подходящих советов нет или
инструмент недоступен — честно скажи об этом, сам не придумывай."""


_LINKS = re.compile(r'(\[[^\]\n]*\]\((?:[^\s()]|\([^\s()]*\))+\))|<?(https?://[^\s<>\[\]"`«»]+)>?')


def _pack_links(text: str) -> str:
    """Оборачивает голые адреса в [домен](URL); готовые Markdown-ссылки не меняет."""
    def pack(match):
        """Оформляет один найденный адрес."""
        if match[1]:
            return match[1]
        url = match[2].rstrip('.,;:!?*_')
        while url.endswith(')') and url.count(')') > url.count('('):
            url = url[:-1].rstrip('.,;:!?*_')
        tail = match[2][len(url):]
        return f'[{urlsplit(url).netloc.removeprefix("www.")}]({url}){tail}'

    return _LINKS.sub(pack, text)


def _reply(text: str, facts: dict, tools=()) -> str:
    """Ответ пользователю, написанный моделью по фактам хода."""
    report('reply')
    return ask_llm(_REPLY + (_ADVICE if tools else ''), {'message': text, **facts},
                   agent='reply', tools=tools)


def _assemble(profile: Profile, menu: Menu | None = None, skip=(), spent: int = 0,
              replan: bool = True) -> tuple[Menu, str | None, str | None]:
    """Планировщик -> Закупщик -> Проверка с возвратами; (меню, нерешённая проблема, ошибка магазина).

    menu — готовые блюда вместо плана с нуля; skip и spent — см. plan_menu и check_menu;
    replan=False — рецепты не менять (пересчёт того же блюда).
    """
    if menu is None:
        report('plan')
        menu = plan_menu(profile)
    comment = None
    for attempt in range(PIPELINE_MAX_RETRIES + 1):
        report('retry' if attempt else 'cart')
        try:
            menu = buy(menu, profile['banned'], comment)
        except VkusvillError as exc:
            return menu, None, str(exc)
        report('check')
        verdict = check_menu(menu, profile, spent)
        logger.info('check attempt=%s status=%s', attempt, verdict['status'])
        if verdict['status'] == 'ok':
            return menu, None, None
        if attempt == PIPELINE_MAX_RETRIES:
            break
        if verdict['status'] == 'cart_problem' and comment is None:
            comment = verdict['comment']
            continue
        if not replan:
            break
        before = [d['recipe_id'] for d in menu['dishes']]
        report('retry')
        menu = plan_menu(profile, verdict['comment'], menu, verdict['recipes'], skip)
        if before == [d['recipe_id'] for d in menu['dishes']]:
            break
        comment = None
    return menu, verdict['comment'], None


def _new_places(edit: dict, profile: Profile, last_day: int) -> list:
    """Места (день, приём пищи) для операции add; дни не выходят за MAX_DAYS."""
    if edit['new_days'] > 0:
        days = range(last_day + 1, min(last_day + edit['new_days'], MAX_DAYS) + 1)
        meals = edit['meals'] or profile.get('meals') or DEFAULT_MEALS
    else:
        days = [max(1, min(edit['day'] or last_day or 1, MAX_DAYS))]
        meals = edit['meals'] or ['ужин']
    return [(day, meal) for day in days for meal in MEALS if meal in meals]


def _edit(profile: Profile, dishes: list, edits: list, selected=None) -> tuple[list, list]:
    """Выполняет операции «Профиля» над холстом; (изменения CanvasChange, причины отказов).

    selected — номера выделенных блюд: другие блюда операции не затрагивают.
    """
    banned = set(profile.get('banned') or ())
    canvas = {d['recipe_id'] for d in dishes}
    last_day = max((d.get('day') or 0 for d in dishes), default=0)
    changes, failures, touched, picked = [], [], set(), set()
    # блюда с одинаковыми аллергенами и режимом замены проверяются вместе
    batches, wishes = {}, []
    for edit in edits:
        action = edit['action']
        targets = [n for n in dict.fromkeys(edit['targets']) if 0 <= n < len(dishes)
                   and n not in touched and (selected is None or n in selected)]
        if action != 'add':
            if not targets and selected is not None:
                targets = [n for n in selected if n not in touched]
            if not targets:
                failures.append('Не удалось понять, какое блюдо изменить: назовите его и день.')
                continue
            touched.update(targets)
        people = edit['people'] and max(1, min(edit['people'], MAX_PEOPLE))
        codes = banned | set(edit['exclude'])

        if action == 'delete':
            changes += [{'index': n, 'after': None} for n in targets]
        elif action == 'adjust':
            for n in targets:
                old = dishes[n]
                own = tuple(sorted(codes | set(old.get('excluded', ()))))
                recipe = get_recipe(old['recipe_id'])
                if recipe is None:
                    failures.append(f'«{old["title"]}»: рецепт больше не найден в базе.')
                    continue
                dish = build_dish(recipe, people or old['servings'], own)
                check = dish['allergen_check']
                if own and check['status'] != 'safe':
                    reason = (blocked_message(check, own) if check['contains']
                              else 'Состав части продуктов неизвестен, без аллергена не гарантировать.')
                    failures.append(f'«{old["title"]}»: {reason}')
                    continue
                dish.update(day=old.get('day'), meal=old.get('meal'), section=old.get('section'))
                batches.setdefault((own, False, None), []).append((n, dish))
        else:
            for n in targets:
                codes |= set(dishes[n].get('excluded', ()))
            places = ([(dishes[n]['day'], dishes[n]['meal']) for n in targets] if action == 'replace'
                      else _new_places(edit, profile, last_day))
            if not places:
                failures.append(f'Меню можно составить не больше чем на {MAX_DAYS} дней.')
                continue
            if action == 'add':
                last_day = max(last_day, *(day for day, _ in places))
            servings = (people or (dishes[targets[0]]['servings'] if targets else None)
                        or profile.get('people') or dishes[0]['servings'])
            wish = [edit['wish']] if edit['wish'] else []
            wishes += wish
            report('plan')
            found = fill_slots({
                **profile, 'people': servings, 'banned': sorted(codes),
                'preferences': [*profile['preferences'], *wish],
                'meals': list(dict.fromkeys(meal for _, meal in places)),
                'meals_by_day': [], 
            }, places, [d for n, d in enumerate(dishes) if n not in targets], canvas | picked)['dishes']
            picked.update(d['recipe_id'] for d in found)
            if len(found) < len(places):
                failures.append(f'Подходящих рецептов, которых ещё нет на холсте, хватило на '
                                f'{len(found)} из {len(places)} мест.')
            indexes = targets if action == 'replace' else [None] * len(places)
            for n, place in zip(indexes, places):
                dish = take_slot(found, *place)
                if not dish:
                    continue
                # замена сохраняет число порций именно того блюда, вместо которого пришла
                if action == 'replace' and not people and dish['servings'] != dishes[n]['servings']:
                    section = dish.get('section')
                    dish = build_dish(get_recipe(dish['recipe_id']), dishes[n]['servings'], codes)
                    dish.update(day=place[0], meal=place[1], section=section)
                key = (tuple(sorted(codes)), True, dish['servings'])
                batches.setdefault(key, []).append((n, dish))

    planned = {c['index'] for c in changes} | {n for batch in batches.values() for n, _ in batch}
    spent = sum(d['cost'] or 0 for n, d in enumerate(dishes) if n not in planned)
    for (codes, replan, _), batch in batches.items():
        new = [dish for _, dish in batch]
        menu, problem, store_error = _assemble({
            **profile, 'people': new[0]['servings'], 'banned': list(codes),
            'preferences': [*profile['preferences'], *wishes],
            'meals': list(dict.fromkeys(d['meal'] for d in new)),
            'meals_by_day': [], 
        }, {'dishes': new, 'rationale': ''}, canvas | picked, spent, replan)
        failures += [x for x in (problem, store_error) if x]
        for (n, _), dish in zip(batch, menu['dishes']):
            if codes and dish['allergen_check']['status'] != 'safe':
                continue
            changes.append({'index': n, 'after': {**dish, 'excluded': list(codes)}})
            spent += dish['cost'] or 0
    return changes, list(dict.fromkeys(failures))


def propose(instruction: str, profile: dict, dishes: list, selected: list, on_stage=None) -> dict:
    """Изменения выделенных блюд для кнопки «Изменить»: {'changes': [...], 'message': str}."""
    reset_usage()
    watch(on_stage)
    try:
        report('profile')
        judge.require_safe(instruction)
        updated, data = extract_profile(instruction, profile, {}, dishes=dishes, selected=selected)
        updated.update({k: profile[k] for k in ('days', 'meals') if profile.get(k)})
        changes, failures = _edit(updated, dishes, data['edits'], selected)
        if not changes and not failures:
            failures = ['Не удалось понять, что изменить. Опишите подробнее.']
        return {'changes': changes, 'message': ' '.join(failures)}
    except Cancelled:
        logger.info('edit cancelled')
        raise
    except LlmError as exc:
        logger.error('edit failed: %s', exc)
        return {'changes': [], 'message': f'Не получилось подготовить изменения: {exc}'}
    finally:
        log_usage()
        watch(None)


def _brief_change(change: dict, dishes: list) -> dict:
    """Изменение холста в виде фактов для ответа модели."""
    old = None if change['index'] is None else dishes[change['index']]
    new = change['after']
    dish = new or old
    return {'day': dish['day'], 'meal': dish['meal'], 'was': old and old['title'],
            'now': new and new['title'], 'servings': dish['servings'], 'cost': dish['cost']}


_JUDGE_REFUSALS = {prefix + reason
                   for prefix in ('Не получилось ответить: ', 'Не получилось подготовить изменения: ')
                   for reason in (judge.BLOCKED, judge.UNAVAILABLE)}


def _remember(text: str, state: ChatState, profile: Profile, hint: bool) -> list:
    """Вызывает «Память», если есть что разбирать; обновляет пожелания и возвращает изменения памяти."""
    memory = state['memory']
    added = (set(profile['banned'] or ()) - set(state['profile'].get('banned') or ())
             - memory_codes(memory))
    if not hint and not added:
        return []
    report('memory')
    changes = []
    try:
        profile['preferences'], changes = update_memory(
            text, state.get('history', ()), profile['preferences'], memory)
    except LlmError as exc:
        # память вспомогательная: её сбой не должен отменять ход
        logger.warning('memory failed: %s', exc)
    return changes + allergy_changes(added, memory, changes)


def _turn(text: str, state: ChatState) -> TurnResult:
    """Ход без обработки ошибок модели."""
    judge.require_safe(text)
    history = []
    for entry in state.get('history', ()):
        # Исключаем ранее отклонённую реплику по сохранённому ответу приложения.
        if entry['role'] == 'assistant' and entry['text'] in _JUDGE_REFUSALS:
            if history and history[-1]['role'] == 'user':
                history.pop()
            continue
        history.append(entry)
    state = {**state, 'history': history}
    report('profile')
    profile, data = extract_profile(text, state['profile'], state['memory'],
                                    state.get('history', ()), state['dishes'])
    suggestions = _remember(text, state, profile, data['has_preferences'])
    edits = data['edits'] if state['dishes'] else []
    if edits:
        # «замени ужин 1 дня» не должно превращать меню на неделю в меню на день
        for k in ('days', 'meals', 'meals_by_day'):
            if k in state['profile']:
                profile[k] = state['profile'][k]
    result = {
        'reply': '', 'dishes': [], 'profile': profile, 'changes': [],
        'memory_suggestions': suggestions,
    }
    if edits:
        result['changes'], failures = _edit(profile, state['dishes'], edits)
        result['reply'] = _reply(text, {
            'history': list(state.get('history', ())), 'failures': failures,
            'changes': [_brief_change(c, state['dishes']) for c in result['changes']],
        })
        return result

    missing = [key for key in REQUIRED if profile[key] is None]
    changed = any(profile[key] != state['profile'].get(key) for key in (*REQUIRED, 'meals', 'meals_by_day'))
    wants_menu = data['make_menu'] or (changed and not state['dishes'])
    logger.info('profile make_menu=%s changed=%s missing=%s', data['make_menu'], changed, missing)
    if not wants_menu or missing:
        result['reply'] = _reply(text, {
            'history': list(state.get('history', ())), 'profile': profile, 'missing': missing,
            'canvas': [d['title'] for d in state['dishes']],
        }, ADVICE_TOOLS)
        return result

    menu, problem, store_error = _assemble(profile)
    banned = profile['banned']
    dishes = [d for d in menu['dishes'] if not banned or d['allergen_check']['status'] == 'safe']
    result['dishes'] = dishes
    # сайт нумерует новые дни после уже лежащих на холсте: в ответе нужны те же номера
    day_base = max((d.get('day') or 0 for d in state['dishes']), default=0)
    if problem or not dishes:
        logger.error('%s', problem or 'меню пустое')
    result['reply'] = _reply(text, {
        'profile': profile,
        'banned': [allergen_label(c) for c in banned],
        'rationale': menu['rationale'],
        'slots_total': sum(len(m) for m in day_meals(profile)),
        'slots_filled': len(dishes),
        'dishes': [{
            'day': d['day'] + day_base, 'meal': d['meal'], 'title': d['title'], 'cost': d['cost'],
            'source': d['source_url'] or d['source_note'], 'section': d.get('section'),
            'replaced': [f'{i["replaced_from"]} -> {i["name"]}' for i in d['ingredients']
                         if i['replaced_from']],
            'check_composition': d['allergen_check']['unknown'],
        } for d in dishes],
        'total': sum(d['cost'] or 0 for d in dishes),
        'problem': problem or (None if dishes else 'Не удалось подобрать ни одного блюда.'),
        'store_error': store_error,
    })
    return result


def run(text: str, state: ChatState, on_stage=None) -> TurnResult:
    """Один ход диалога: прогоняет реплику через агентов и собирает TurnResult."""
    reset_usage()
    watch(on_stage)
    try:
        result = _turn(text, state)
        result['reply'] = _pack_links(result['reply'])
        return result
    except Cancelled:
        logger.info('turn cancelled')
        raise
    except LlmError as exc:
        logger.error('turn failed: %s', exc)
        return {'reply': f'Не получилось ответить: {exc}', 'dishes': [], 'profile': state['profile'],
                'changes': [], 'memory_suggestions': []}
    finally:
        log_usage()
        watch(None)
