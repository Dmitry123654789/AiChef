import json
import logging

from django.db import transaction
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from chat import ai_bridge
from chat.models import CanvasItem, Chat, Message, PendingAction
from memory.models import MemoryItem

logger = logging.getLogger('chat')

MAX_MESSAGE_LENGTH = 1000
MAX_INSTRUCTION_LENGTH = 200
COL_WIDTH = 330
ROW_HEIGHT = 240


# ---------- вспомогательные функции ----------

def _body(request):
    """Разбирает JSON-тело запроса; None, если он некорректен."""
    try:
        data = json.loads(request.body)
    except json.JSONDecodeError:
        return None
    return data if isinstance(data, dict) else None


def _bad(message, status=400):
    """Ответ с ошибкой в формате JSON."""
    return JsonResponse({'error': message}, status=status)


def _item_dict(item):
    """Блок холста в виде словаря для клиента."""
    return {'id': item.id, 'kind': item.kind, 'title': item.title,
            'x': item.x, 'y': item.y, 'data': item.data}


def _pending_dict(pending):
    """Ожидающее действие в виде словаря для клиента."""
    return {'id': pending.id, 'kind': pending.kind, 'text': pending.text,
            'summary': pending.payload.get('summary', [])}


def _state(chat):
    """Блоки холста и ожидающие действия чата."""
    return {
        'items': [_item_dict(i) for i in chat.items.all()],
        'pending': [_pending_dict(p) for p in chat.pending.filter(status='pending')],
    }


def _say(chat, text):
    """Сохраняет ответ агента в чат."""
    Message.objects.create(chat=chat, role='assistant', text=text)
    chat.save(update_fields=['updated_at'])


def _brief(dish):
    """Краткие показатели блюда для сравнения «было → стало»."""
    return {k: dish[k] for k in ('title', 'servings', 'cost', 'calories_per_serving', 'minutes')}


def _ids(payload):
    """Список целых id из запроса (не более 50)."""
    raw = payload.get('ids')
    if not isinstance(raw, list):
        return []
    return [i for i in raw if isinstance(i, int)][:50]


def _slot(chat, dish):
    """Блюда одного дня идут слева направо в одной строке, новый день начинает строку ниже."""
    items = list(chat.items.filter(kind='dish'))
    day = dish.get('day')
    same_day = [i for i in items if day and i.data.get('day') == day]
    if same_day:
        return max(i.x for i in same_day) + COL_WIDTH, same_day[0].y
    if items:
        return 24, max(i.y for i in items) + ROW_HEIGHT
    return 24, 24


def _add_dish(chat, dish):
    """Кладёт блюдо на холст в подходящее место."""
    x, y = _slot(chat, dish)
    CanvasItem.objects.create(chat=chat, kind='dish', title=dish['title'], data=dish, x=x, y=y)


def _sync_cart(chat, removed=None):
    """Корзина всегда считается заново по блюдам на холсте.

    Продукты, убранные пользователем, остаются убранными при пересчёте.
    """
    dishes = [i.data for i in chat.items.filter(kind='dish')]
    cart_item = chat.items.filter(kind='cart').first()
    if not dishes:
        if cart_item:
            cart_item.delete()
        return
    if removed is None:
        removed = cart_item.data.get('removed', []) if cart_item else []
    cart = ai_bridge.rebuild_cart(dishes, removed)
    if cart_item:
        cart_item.data = cart
        cart_item.save(update_fields=['data'])
    else:
        CanvasItem.objects.create(chat=chat, kind='cart', title='Корзина', data=cart, x=24, y=540)


def _create_edit(chat, items, instruction):
    """Готовит изменение блюд. Применяется только после подтверждения."""
    dish_ids = [i.data['recipe_id'] for i in chat.items.filter(kind='dish')]
    changes, summary, failures = [], [], []
    for item in items:
        others = [r for r in dish_ids if r != item.data['recipe_id']]
        result = ai_bridge.propose_edit(item.data, instruction, chat.banned, others)
        if not result['ok']:
            failures.append(result['message'])
            continue
        changes.append({'item_id': item.id, 'after': result['after']})
        summary.append({'title': item.title, 'before': _brief(item.data),
                        'after': _brief(result['after'])})
    if not changes:
        return None, failures
    pending = PendingAction.objects.create(
        chat=chat, kind='edit',
        text=f'Изменить блюд: {len(changes)} («{instruction}»)',
        payload={'changes': changes, 'summary': summary},
    )
    return pending, failures


def _remembered_banned():
    """Запрещённые аллергены из памяти пользователя."""
    item = MemoryItem.objects.filter(key='allergies').first()
    return ai_bridge.allergen_codes(item.value) if item else []


# ---------- страницы ----------

def index(request):
    """Открывает последний чат или создаёт новый."""
    chat = Chat.objects.first()
    if chat is None:
        chat = Chat.objects.create(banned=_remembered_banned())
    return redirect('chat:page', chat_id=chat.id)


@require_POST
def new_chat(request):
    """Создаёт новый чат."""
    chat = Chat.objects.create(banned=_remembered_banned())
    return redirect('chat:page', chat_id=chat.id)


@require_POST
def delete_chat(request, chat_id):
    """Удаляет чат."""
    get_object_or_404(Chat, pk=chat_id).delete()
    return redirect('chat:index')


def chat_page(request, chat_id):
    """Страница чата."""
    chat = get_object_or_404(Chat, pk=chat_id)
    page_data = {
        'chat_id': chat.id,
        'messages': [{'role': m.role, 'text': m.text} for m in chat.messages.all()],
        'state': _state(chat),
    }
    return render(request, 'chat/index.html', {
        'chats': Chat.objects.all(), 'chat': chat, 'page_data': page_data,
    })


# ---------- API ----------

@require_POST
def api_message(request, chat_id):
    """Обрабатывает сообщение пользователя через агента."""
    chat = get_object_or_404(Chat, pk=chat_id)
    payload = _body(request)
    text = str((payload or {}).get('message', '')).strip()[:MAX_MESSAGE_LENGTH]
    if not text:
        return _bad('Пустое сообщение')

    Message.objects.create(chat=chat, role='user', text=text)
    dishes = [i.data for i in chat.items.filter(kind='dish')]
    try:
        result = ai_bridge.ask(chat, text, dishes)
    except Exception:
        logger.exception('agent failed')
        reply = 'Агент сейчас недоступен. Повторите запрос позже.'
        _say(chat, reply)
        return JsonResponse({'reply': reply, **_state(chat)})

    chat.people = result['people']
    chat.banned = result['banned']
    if chat.title == 'Новый чат':
        chat.title = text[:60]
    chat.save()

    # номера дней нового запроса продолжают нумерацию дней, уже лежащих на холсте
    day_base = max((d.get('day') or 0 for d in dishes), default=0)
    for dish in result['dishes']:
        if dish.get('day'):
            dish['day'] += day_base
        _add_dish(chat, dish)
    _sync_cart(chat)

    reply = result['reply']
    if result['edit_all']:
        pending, failures = _create_edit(chat, list(chat.items.filter(kind='dish')),
                                         result['edit_all'])
        if failures:
            reply += ' ' + ' '.join(failures)
    if result['memory_suggestion']:
        suggestion = result['memory_suggestion']
        PendingAction.objects.create(
            chat=chat, kind='memory_write',
            text=f'Запомнить для всех чатов: {suggestion["value"]}',
            payload={'key': suggestion['key'], 'value': suggestion['value'],
                     'summary': [{'title': suggestion['value']}]},
        )
    _say(chat, reply)
    return JsonResponse({'reply': reply, 'chat_title': chat.title, **_state(chat)})


@require_POST
def api_move(request, chat_id):
    """Сохраняет новые координаты блоков."""
    chat = get_object_or_404(Chat, pk=chat_id)
    payload = _body(request) or {}
    for move in (payload.get('moves') or [])[:50]:
        try:
            item_id, x, y = int(move['id']), int(move['x']), int(move['y'])
        except (KeyError, TypeError, ValueError):
            continue
        chat.items.filter(pk=item_id).update(x=max(0, min(x, 5000)), y=max(0, min(y, 5000)))
    return JsonResponse({'ok': True})


@require_POST
def api_delete_items(request, chat_id):
    """Создаёт запрос на подтверждение удаления блюд."""
    chat = get_object_or_404(Chat, pk=chat_id)
    items = list(chat.items.filter(kind='dish', pk__in=_ids(_body(request) or {})))
    if not items:
        return _bad('Выберите блюда для удаления')
    PendingAction.objects.create(
        chat=chat, kind='delete',
        text='Удалить блюда: ' + ', '.join(i.title for i in items),
        payload={'item_ids': [i.id for i in items],
                 'summary': [{'title': i.title} for i in items]},
    )
    return JsonResponse(_state(chat))


@require_POST
def api_edit_items(request, chat_id):
    """Создаёт запрос на подтверждение изменения блюд."""
    chat = get_object_or_404(Chat, pk=chat_id)
    payload = _body(request) or {}
    instruction = str(payload.get('instruction', '')).strip()[:MAX_INSTRUCTION_LENGTH]
    items = list(chat.items.filter(kind='dish', pk__in=_ids(payload)))
    if not items or not instruction:
        return _bad('Выберите блюда и опишите, что изменить')
    pending, failures = _create_edit(chat, items, instruction)
    reply = ' '.join(failures)
    if reply:
        _say(chat, reply)
    return JsonResponse({'reply': reply, **_state(chat)})


@require_POST
def api_cart_link(request, chat_id):
    """Создаёт запрос на подтверждение сборки корзины во ВкусВилле."""
    chat = get_object_or_404(Chat, pk=chat_id)
    cart = chat.items.filter(kind='cart').first()
    if cart is None or not cart.data.get('items'):
        return _bad('Корзина пуста')
    if not chat.pending.filter(kind='cart_link', status='pending').exists():
        PendingAction.objects.create(
            chat=chat, kind='cart_link',
            text=(f'Собрать корзину во ВкусВилле: {len(cart.data["items"])} позиций, '
                  f'ориентировочно {cart.data["total"]} ₽'),
            payload={'summary': [{'title': i['name']} for i in cart.data['items']]},
        )
    return JsonResponse(_state(chat))


@require_POST
def api_cart_remove(request, chat_id):
    """Убирает продукт из корзины."""
    chat = get_object_or_404(Chat, pk=chat_id)
    name = str((_body(request) or {}).get('name', '')).strip()[:160]
    cart = chat.items.filter(kind='cart').first()
    if not name or cart is None:
        return _bad('Такого товара нет в корзине')
    removed = list(cart.data.get('removed', []))
    if name not in removed:
        removed.append(name)
    _sync_cart(chat, removed)
    return JsonResponse(_state(chat))


@require_POST
def api_cart_restore(request, chat_id):
    """Возвращает все убранные продукты в корзину."""
    chat = get_object_or_404(Chat, pk=chat_id)
    _sync_cart(chat, [])
    return JsonResponse(_state(chat))


def _execute(chat, pending):
    """Выполняет подтверждённое действие и возвращает текст для чата."""
    payload = pending.payload
    if pending.kind == 'delete':
        chat.items.filter(kind='dish', pk__in=payload['item_ids']).delete()
        _sync_cart(chat)
        return 'Блюда удалены, корзина пересчитана.'
    if pending.kind == 'edit':
        for change in payload['changes']:
            item = chat.items.filter(pk=change['item_id'], kind='dish').first()
            if item:
                item.data = change['after']
                item.title = change['after']['title']
                item.save(update_fields=['data', 'title'])
        _sync_cart(chat)
        return 'Изменения применены, корзина пересчитана.'
    if pending.kind == 'memory_write':
        key = payload['key']
        value = payload['value']
        current = MemoryItem.objects.filter(key=key).first()
        if key == 'allergies' and current:
            value = ai_bridge.merge_allergies(current.value, value)
        MemoryItem.objects.update_or_create(key=key, defaults={'value': value})
        return 'Запомнил. Посмотреть и изменить можно на странице «Память».'
    if pending.kind == 'cart_link':
        cart = chat.items.filter(kind='cart').first()
        if cart is None:
            return 'Корзина уже пуста.'
        try:
            result = ai_bridge.create_cart_link(cart.data)
        except ai_bridge.VkusvillError as exc:
            return f'Не удалось собрать корзину: {exc}'
        cart.data = {**cart.data, 'link': result['url'], 'not_found': result['not_found']}
        cart.save(update_fields=['data'])
        text = f'Корзина во ВкусВилле готова: добавлено позиций {result["found"]}.'
        if result['not_found']:
            text += ' Не найдено в магазине: ' + ', '.join(result['not_found']) + '.'
        return text
    return 'Неизвестное действие.'


@require_POST
def api_confirm(request, pending_id):
    """Подтверждает действие и выполняет его."""
    pending = get_object_or_404(PendingAction, pk=pending_id, status='pending')
    chat = pending.chat
    with transaction.atomic():
        reply = _execute(chat, pending)
        pending.status = 'approved'
        pending.save(update_fields=['status'])
    _say(chat, reply)
    return JsonResponse({'reply': reply, **_state(chat)})


@require_POST
def api_reject(request, pending_id):
    """Отклоняет действие."""
    pending = get_object_or_404(PendingAction, pk=pending_id, status='pending')
    chat = pending.chat
    pending.status = 'rejected'
    pending.save(update_fields=['status'])
    reply = 'Отменено: ' + pending.text
    _say(chat, reply)
    return JsonResponse({'reply': reply, **_state(chat)})
