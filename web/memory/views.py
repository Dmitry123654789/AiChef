"""Страница и API памяти."""
from django.http import JsonResponse
from django.shortcuts import render
from django.views.decorators.http import require_POST

from chat import progress
from chat.views import _bad, _body
from memory.models import MemoryItem


def _items():
    """Записи памяти в виде списка словарей."""
    return [{'id': m.id, 'key': m.key, 'value': m.value} for m in MemoryItem.objects.all()]


def index(request):
    """Страница памяти пользователя."""
    return render(request, 'memory/index.html', {
        'chats': progress.chat_list(),
        'items': _items(),
    })


@require_POST
def save(request):
    """Создаёт или обновляет запись памяти."""
    payload = _body(request)
    if payload is None:
        return _bad('Некорректный JSON')
    key = str(payload.get('key', '')).strip()[:60]
    value = str(payload.get('value', '')).strip()[:500]
    if not key or not value:
        return _bad('Нужны название и значение')
    MemoryItem.objects.update_or_create(key=key, defaults={'value': value})
    return JsonResponse({'items': _items()})


@require_POST
def delete(request, item_id):
    """Удаляет запись памяти."""
    MemoryItem.objects.filter(pk=item_id).delete()
    return JsonResponse({'items': _items()})
