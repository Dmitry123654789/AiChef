"""Проверки подтверждений и ошибок агента на сайте."""
from unittest.mock import patch

from django.test import TestCase
from django.urls import reverse

from chat import ai_bridge, progress
from chat.models import CanvasItem, Chat, PendingAction
from memory.models import MemoryItem


class ConfirmTests(TestCase):
    """Подтверждение и отказ."""

    def setUp(self):
        """Чат для каждого теста."""
        self.chat = Chat.objects.create()

    def _post(self, name, *args, data=None):
        """POST с JSON по имени маршрута."""
        return self.client.post(reverse(f'chat:{name}', args=args), data or {},
                                content_type='application/json')

    def _pending(self, kind, payload):
        """Ожидающее действие."""
        return PendingAction.objects.create(chat=self.chat, kind=kind, text='t', payload=payload)

    def test_second_confirm_and_late_reject_change_nothing(self):
        """Действие из другой вкладки выполняется один раз."""
        pending = self._pending('memory_write', {'key': 'семья', 'value': 'двое'})
        self.assertIn('reply', self._post('confirm', pending.id).json())
        for name in ('confirm', 'reject'):
            response = self._post(name, pending.id)
            self.assertEqual(response.status_code, 200)
            self.assertNotIn('reply', response.json())
        pending.refresh_from_db()
        self.assertEqual(pending.status, 'approved')
        self.assertEqual(self.chat.messages.count(), 1)

    def test_memory_replaces_similar_records_only_after_confirm(self):
        """Дубли и заменяемые записи исчезают только после согласия."""
        MemoryItem.objects.create(key='семья', value='нас трое')
        MemoryItem.objects.create(key='количество человек', value='2')
        pending = self._pending('memory_write', {
            'key': 'Количество человек', 'value': '3', 'replaces': ['семья']})
        self.assertEqual(MemoryItem.objects.count(), 2)
        self._post('confirm', pending.id)
        self.assertEqual(list(MemoryItem.objects.values_list('key', 'value')),
                         [('Количество человек', '3')])

    def test_confirm_waits_for_running_request(self):
        """Пока чат ждёт ответа, действие не выполняется."""
        pending = self._pending('delete', {'item_ids': []})
        progress.start('busy-test', self.chat.id, 'x')
        try:
            self.assertEqual(self._post('confirm', pending.id).status_code, 409)
        finally:
            progress.release('busy-test')

    def test_link_is_not_saved_over_changed_cart(self):
        """Правка корзины во время сборки ссылки не теряется."""
        cart = CanvasItem.objects.create(chat=self.chat, kind='cart', title='Корзина',
                                         data={'items': [{'name': 'a'}]})
        pending = self._pending('cart_link', {})

        def slow_link(_data):
            """Пока «идёт запрос», корзина меняется."""
            CanvasItem.objects.filter(pk=cart.pk).update(data={'items': [], 'removed': ['a']})
            return {'url': 'https://vkusvill.ru/?x', 'found': 1, 'not_found': []}

        with patch.object(ai_bridge, 'create_cart_link', slow_link):
            self._post('confirm', pending.id)
        cart.refresh_from_db()
        self.assertEqual(cart.data, {'items': [], 'removed': ['a']})

    def test_failed_agent_still_names_chat(self):
        """При сбое агента чат не остаётся «Новым чатом»."""
        with patch.object(ai_bridge, 'ask', side_effect=RuntimeError), self.assertLogs('chat', 'ERROR'):
            response = self._post('message', self.chat.id, data={'message': 'борщ'})
        self.assertEqual(response.json()['chat_title'], 'борщ')
