"""Страницы и API чата."""
import json
import logging
import uuid
from contextlib import nullcontext
from functools import wraps

from django.db import transaction
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from chat import ai_bridge, progress
from chat.models import CanvasItem, Chat, Message, PendingAction
from memory.models import MemoryItem

logger = logging.getLogger('chat')

MAX_MESSAGE_LENGTH = 1000
MAX_INSTRUCTION_LENGTH = 200
COL_WIDTH = 330
ROW_HEIGHT = 240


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


def _busy():
    """Отказ в действии, пока чат ждёт ответа."""
    return _bad('Дождитесь ответа на предыдущий запрос', 409)


def _idle(view):
    """Не выполняет действие над чатом, пока тот ждёт ответа."""
    @wraps(view)
    def wrapper(request, chat_id):
        """Проверяет, свободен ли чат."""
        return _busy() if chat_id in progress.running() else view(request, chat_id)
    return wrapper


def _text(payload):
    """Текст сообщения пользователя из тела запроса."""
    return str((payload or {}).get('message', '')).strip()[:MAX_MESSAGE_LENGTH]


def _tracked(chat, text, payload, work):
    """Выполняет work(request_id) как запрос чата: пока он идёт, другие действия отклоняются."""
    request_id = str(payload.get('request_id') or uuid.uuid4())[:64]
    with ai_bridge.log_context(chat.id, request_id):
        logger.info('запрос: %r', text[:100])
        if not progress.start(request_id, chat.id, text):
            return _busy()
        try:
            return work(request_id)
        finally:
            progress.release(request_id)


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


def _name_chat(chat, text):
    """Называет новый чат по первому сообщению и сохраняет его."""
    if chat.title == 'Новый чат':
        chat.title = text[:60]
    chat.save()


def _brief(dish):
    """Краткие показатели блюда для сравнения «было → стало»."""
    return {k: dish.get(k) for k in ('title', 'day', 'meal', 'servings', 'cost',
                                     'calories_per_serving', 'minutes')}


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
    stale = chat.pending.filter(kind='cart_link', status='pending')
    if not dishes:
        if cart_item:
            cart_item.delete()
        stale.update(status='rejected')
        return
    if removed is None:
        removed = cart_item.data.get('removed', []) if cart_item else []
    cart = ai_bridge.rebuild_cart(dishes, removed)
    if cart_item and cart_item.data.get('items') == cart['items']:
        cart.update(link=cart_item.data.get('link'), links=cart_item.data.get('links', []), not_found=cart_item.data.get('not_found', []))
    else:
        stale.update(status='rejected')
    if cart_item:
        cart_item.data = cart
        cart_item.save(update_fields=['data'])
    else:
        CanvasItem.objects.create(chat=chat, kind='cart', title='Корзина', data=cart)


def _create_edit(chat, items, changes, instruction):
    """Готовит изменение холста по CanvasChange. Применяется только после подтверждения."""
    payload, summary = [], []
    for change in changes:
        item = None if change['index'] is None else items[change['index']]
        after = change['after']
        payload.append({'item_id': item and item.id, 'after': after})
        summary.append({'before': item and _brief(item.data), 'after': after and _brief(after)})
    if payload:
        PendingAction.objects.create(
            chat=chat, kind='edit',
            text=f'Изменить блюд: {len(payload)} («{instruction[:MAX_INSTRUCTION_LENGTH]}»)',
            payload={'changes': payload, 'summary': summary},
        )


def _suggest_memory(chat, record):
    """Готовит изменение памяти по MemoryChange. Применяется только после подтверждения."""
    key, value, old = record['key'], record['value'], record['old']
    asked = chat.pending.filter(kind='memory_write', payload__key=key)
    if asked.filter(payload__value=value).exclude(status='approved').exists():
        return
    # более ранний неотвеченный вопрос о том же устарел
    asked.filter(status='pending').update(status='rejected')
    summary = [{'title': f'Заменит запись: {k} — {v}'} for k, v in record['replaces'].items()]
    if value is None:
        text = f'Удалить из памяти: {key} — {old}'
    else:
        text = f'Запомнить для всех чатов: {key} — {value}'
        if old and old != value:
            summary.insert(0, {'title': f'Сейчас сохранено: {key} — {old}'})
    PendingAction.objects.create(
        chat=chat, kind='memory_write', text=text[:300],
        payload={'key': key, 'value': value, 'replaces': list(record['replaces']),
                 'summary': summary},
    )


def index(request):
    """Открывает последний чат или создаёт новый."""
    chat = Chat.objects.first()
    if chat is None:
        chat = Chat.objects.create()
    return redirect('chat:page', chat_id=chat.id)


@require_POST
def new_chat(request):
    """Открывает пустой чат; новый создаётся, только если пустого нет."""
    empty = Chat.objects.exclude(messages__role='user').exclude(pk__in=progress.running())
    chat = empty.first() or Chat.objects.create()
    return redirect('chat:page', chat_id=chat.id)


@require_POST
def delete_chat(request, chat_id):
    """Удаляет чат."""
    get_object_or_404(Chat, pk=chat_id).delete()
    return redirect('chat:index')


def chat_page(request, chat_id):
    """Страница чата."""
    chat = get_object_or_404(Chat, pk=chat_id)
    chats = progress.chat_list()
    job = progress.running().get(chat.pk)
    is_new = chat not in chats
    page_data = {
        'chat_id': chat.id,
        'messages': [{'role': m.role, 'text': m.text, 'created': m.created_at.isoformat()}
                     for m in chat.messages.all()],
        'state': _state(chat),
        'allergen_labels': ai_bridge.allergen_labels(),
        'running': job and {'id': job[0], 'text': job[1]},
    }
    return render(request, 'chat/index.html', {
        'chats': [chat, *chats] if is_new else chats, 'chat': chat, 'is_new': is_new,
        'page_data': page_data,
    })


@require_POST
def api_message(request, chat_id):
    """Обрабатывает сообщение пользователя через агента."""
    chat = get_object_or_404(Chat, pk=chat_id)
    payload = _body(request)
    text = _text(payload)
    if not text:
        return _bad('Пустое сообщение')
    return _tracked(chat, text, payload, lambda request_id: _answer(chat, text, request_id))


def _save_question(chat, text, sent):
    """Сохраняет сообщение пользователя со временем отправки (не ответа) и пишет его номер в лог."""
    message = Message.objects.create(chat=chat, role='user', text=text)
    Message.objects.filter(pk=message.pk).update(created_at=sent)
    logger.info('сообщение сохранено: message_id=%s', message.id)


def _commit(chat, request_id):
    """True, если ответ можно сохранять: запрос не остановлен и чат не удалён."""
    return progress.commit(request_id) and Chat.objects.filter(pk=chat.pk).exists()


def _answer(chat, text, request_id):
    """Прогоняет сообщение через агента и сохраняет результат."""
    sent = timezone.now()
    items = list(chat.items.filter(kind='dish'))
    dishes = [i.data for i in items]
    try:
        result = ai_bridge.ask(chat, text, dishes, progress.reporter(request_id))
    except ai_bridge.Cancelled:
        return JsonResponse({'cancelled': True})
    except Exception:
        logger.exception('agent failed')
        if not _commit(chat, request_id):
            return JsonResponse({'cancelled': True})
        _save_question(chat, text, sent)
        reply = 'Агент сейчас недоступен. Повторите запрос позже.'
        _name_chat(chat, text)
        _say(chat, reply)
        return JsonResponse({'reply': reply, 'chat_title': chat.title, **_state(chat)})

    # до этой точки в базу ничего не записано, поэтому остановка не оставляет следов
    if not _commit(chat, request_id):
        return JsonResponse({'cancelled': True})
    _save_question(chat, text, sent)
    chat.profile = result['profile']
    _name_chat(chat, text)

    # номера дней нового запроса продолжают нумерацию дней, уже лежащих на холсте
    day_base = max((d.get('day') or 0 for d in dishes), default=0)
    for dish in result['dishes']:
        if dish.get('day'):
            dish['day'] += day_base
        _add_dish(chat, dish)
    _sync_cart(chat)

    reply = result['reply']
    _create_edit(chat, items, result['changes'], text)
    for record in result['memory_suggestions']:
        _suggest_memory(chat, record)
    _say(chat, reply)
    return JsonResponse({'reply': reply, 'chat_title': chat.title, **_state(chat)})


def api_progress(request, request_id):
    """Текущий этап генерации."""
    waiting = any(request_id == rid for rid, _ in progress.running().values())
    return JsonResponse({'stage': progress.stage(request_id), 'running': waiting})


@require_POST
def api_cancel(request, request_id):
    """Останавливает генерацию."""
    return JsonResponse({'cancelled': progress.cancel(request_id)})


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
        chat.items.filter(pk=item_id).update(x=max(-600, min(x, 5000)), y=max(-600, min(y, 5000)))
    return JsonResponse({'ok': True})


@require_POST
def api_delete_items(request, chat_id):
    """Создаёт запрос на подтверждение удаления блюд."""
    chat = get_object_or_404(Chat, pk=chat_id)
    payload = _body(request) or {}
    text = _text(payload)
    items = list(chat.items.filter(kind='dish', pk__in=_ids(payload)))
    if not items or not text:
        return _bad('Выберите блюда для удаления')

    def work(request_id):
        """Создаёт запрос на удаление."""
        if not _commit(chat, request_id):
            return JsonResponse({'cancelled': True})
        _save_question(chat, text, timezone.now())
        chat.save(update_fields=['updated_at'])
        PendingAction.objects.create(
            chat=chat, kind='delete',
            text='Удалить блюда: ' + ', '.join(i.title for i in items),
            payload={'item_ids': [i.id for i in items],
                     'summary': [{'title': i.title} for i in items]},
        )
        return JsonResponse(_state(chat))

    return _tracked(chat, text, payload, work)


@require_POST
def api_edit_items(request, chat_id):
    """Создаёт запрос на подтверждение изменения блюд."""
    chat = get_object_or_404(Chat, pk=chat_id)
    payload = _body(request) or {}
    instruction = str(payload.get('instruction', '')).strip()[:MAX_INSTRUCTION_LENGTH]
    text = _text(payload)
    items = list(chat.items.filter(kind='dish'))
    ids = set(_ids(payload))
    selected = [n for n, item in enumerate(items) if item.id in ids]
    if not selected or not instruction or not text:
        return _bad('Выберите блюда и опишите, что изменить')

    def work(request_id):
        """Получает изменения и ждёт подтверждения."""
        sent = timezone.now()
        try:
            result = ai_bridge.propose_edit([i.data for i in items], selected, instruction,
                                            chat.profile, progress.reporter(request_id))
        except ai_bridge.Cancelled:
            return JsonResponse({'cancelled': True})
        except Exception:
            logger.exception('propose_edit failed')
            result = {'changes': [], 'message': 'Не удалось подготовить изменения. Повторите позже.'}
        if not _commit(chat, request_id):
            return JsonResponse({'cancelled': True})
        _save_question(chat, text, sent)
        chat.save(update_fields=['updated_at'])
        _create_edit(chat, items, result['changes'], instruction)
        reply = result['message']
        if reply:
            _say(chat, reply)
        return JsonResponse({'reply': reply, **_state(chat)})

    return _tracked(chat, text, payload, work)


@require_POST
@_idle
def api_cart_link(request, chat_id):
    """Создаёт запрос на подтверждение сборки корзины во ВкусВилле."""
    chat = get_object_or_404(Chat, pk=chat_id)
    cart = chat.items.filter(kind='cart').first()
    if cart is None or not cart.data.get('items'):
        return _bad('Корзина пуста')
    if not chat.pending.filter(kind='cart_link', status='pending').exists():
        total = cart.data['total']
        PendingAction.objects.create(
            chat=chat, kind='cart_link',
            text=(f'Собрать корзину во ВкусВилле: {len(cart.data["items"])} позиций'
                  + ('' if total is None else f', ориентировочно {total} ₽')),
            payload={'summary': [{'title': i['name']} for i in cart.data['items']]},
        )
    return JsonResponse(_state(chat))


@require_POST
@_idle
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
@_idle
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
            after = change['after']
            if change['item_id'] is None:
                _add_dish(chat, after)
                continue
            item = chat.items.filter(pk=change['item_id'], kind='dish').first()
            if item is None:
                continue
            if after is None:
                item.delete()
            else:
                item.data = after
                item.title = after['title']
                item.save(update_fields=['data', 'title'])
        _sync_cart(chat)
        return 'Изменения применены, корзина пересчитана.'
    if pending.kind == 'memory_write':
        key, value = payload['key'], payload['value']
        if value is None:
            MemoryItem.objects.filter(key=key).delete()
            return f'Удалил из памяти: {key}.'
        MemoryItem.remember(key, value, payload.get('replaces', ()))
        return f'Запомнил: {key} — {value}. Посмотреть и изменить можно на странице «Память».'
    if pending.kind == 'cart_link':
        cart = chat.items.filter(kind='cart').first()
        if cart is None:
            return 'Корзина уже пуста.'
        try:
            result = ai_bridge.create_cart_link(cart.data)
        except ai_bridge.VkusvillError as exc:
            return f'Не удалось собрать корзину: {exc}'
        # пока ждали ВкусВилл, корзину могли изменить: старую копию поверх новой не пишем
        current = chat.items.filter(kind='cart').first()
        if current is None or current.data.get('items') != cart.data['items']:
            return 'Корзина изменилась, пока собиралась ссылка. Соберите её ещё раз.'
        cart.data = {**cart.data, 'link': result['url'], 'links': result.get('urls', []), 'not_found': result['not_found']}
        cart.save(update_fields=['data'])
        text = f'Корзина во ВкусВилле готова: добавлено позиций {result["found"]}.'
        if result['not_found']:
            text += ' Не найдено в магазине: ' + ', '.join(result['not_found']) + '.'
        if result.get('urls'):
            text += f' Корзина разделена на части: {len(result["urls"])}, откройте каждую ссылку в панели справа.'
        return text
    return 'Неизвестное действие.'


def _resolve(pending, status):
    """Атомарно закрывает ожидающее действие; False, если его уже закрыли."""
    return bool(PendingAction.objects.filter(pk=pending.pk, status='pending').update(status=status))


@require_POST
def api_confirm(request, pending_id):
    """Подтверждает действие и выполняет его."""
    pending = get_object_or_404(PendingAction, pk=pending_id)
    chat = pending.chat
    if chat.pk in progress.running():
        return _busy()
    if not _resolve(pending, 'approved'):
        return JsonResponse(_state(chat))
    # ссылка строится долгим сетевым запросом: транзакция на это время заблокировала бы SQLite
    guard = nullcontext() if pending.kind == 'cart_link' else transaction.atomic()
    try:
        with ai_bridge.log_context(chat.id, f'confirm-{pending.id}'), guard:
            logger.info('подтверждено действие: %s', pending.kind)
            reply = _execute(chat, pending)
    except Exception:
        PendingAction.objects.filter(pk=pending.pk).update(status='pending')
        raise
    _say(chat, reply)
    return JsonResponse({'reply': reply, **_state(chat)})


@require_POST
def api_reject(request, pending_id):
    """Отклоняет действие."""
    pending = get_object_or_404(PendingAction, pk=pending_id)
    chat = pending.chat
    if not _resolve(pending, 'rejected'):
        return JsonResponse(_state(chat))
    reply = 'Отменено: ' + pending.text
    _say(chat, reply)
    return JsonResponse({'reply': reply, **_state(chat)})
