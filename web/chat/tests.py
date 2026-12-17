"""Тесты сайта без обращений к модели и MCP ВкусВилла."""
from unittest.mock import patch

from django.test import TestCase
from django.urls import reverse

from chat import ai_bridge, progress
from chat.models import CanvasItem, Chat, Message, PendingAction
from cook import llm, vkusvill
from memory.models import MemoryItem


def dish(title='Омлет', day=1, **extra):
    """Блюдо в том виде, в каком его отдаёт cook."""
    return {'title': title, 'day': day, 'meal': 'ужин', 'servings': 2, 'cost': 100,
            'ingredients': [{'name': 'Яйца', 'unit': 'шт', 'qty': 2, 'allergens': ['eggs'],
                             'xml_id': '1', 'price': 100}], **extra}


def answer(**extra):
    """TurnResult с пустыми значениями по умолчанию."""
    return {'reply': 'ок', 'dishes': [], 'profile': {}, 'changes': [],
            'memory_suggestions': [], **extra}


def record(key, value, old=None):
    """Предложение записи в память от агента."""
    return {'key': key, 'value': value, 'old': old, 'replaces': {}}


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


class SiteCase(TestCase):
    """Общая подготовка: чат и запрет на настоящие модель и MCP."""

    def setUp(self):
        """Любое обращение к сети роняет тест, а не тратит деньги."""
        for target, name in ((llm, 'build_client'), (vkusvill, 'store_session')):
            guard = patch.object(target, name, side_effect=AssertionError(f'вызван {name}'))
            guard.start()
            self.addCleanup(guard.stop)
        self.chat = Chat.objects.create()

    def post(self, name, *args, data=None):
        """POST с JSON по имени маршрута."""
        return self.client.post(reverse(name, args=args), data or {},
                                content_type='application/json')

    def send(self, result, text='привет'):
        """Отправляет сообщение, подменяя агента готовым ответом."""
        with patch.object(ai_bridge, 'ask', return_value=result):
            return self.post('chat:message', self.chat.id, data={'message': text}).json()


class MessageTests(SiteCase):
    """Приём сообщения и вывод ответа на холст."""

    def test_reply_without_dishes_leaves_canvas_empty(self):
        """Случай из лога: есть ответ и память, блюд нет, значит холст пуст и два вопроса о записи."""
        body = self.send(answer(memory_suggestions=[
            record('Молоко', 'аллергия'), record('Рыба', 'не любит')]))
        self.assertEqual(body['items'], [])
        self.assertEqual([p['kind'] for p in body['pending']], ['memory_write'] * 2)
        self.assertFalse(MemoryItem.objects.exists())

    def test_dishes_appear_with_cart(self):
        """Блюда из ответа попадают на холст, корзина собирается по ним."""
        body = self.send(answer(dishes=[dish()]))
        self.assertEqual([i['kind'] for i in body['items']], ['dish', 'cart'])

    def test_new_days_continue_numbering(self):
        """Второе меню нумерует дни после уже лежащих на холсте и встаёт строкой ниже."""
        self.send(answer(dishes=[dish()]))
        self.send(answer(dishes=[dish('Суп')]))
        first, second = self.chat.items.filter(kind='dish')
        self.assertEqual(second.data['day'], 2)
        self.assertGreater(second.y, first.y)

    def test_empty_message_is_rejected(self):
        """Пустой текст получает 400 и не доходит до агента."""
        with patch.object(ai_bridge, 'ask') as ask:
            response = self.post('chat:message', self.chat.id, data={'message': '  '})
        self.assertEqual(response.status_code, 400)
        ask.assert_not_called()

    def test_cancelled_request_saves_nothing(self):
        """Остановленный запрос не оставляет сообщений и блоков."""
        with patch.object(ai_bridge, 'ask', side_effect=ai_bridge.Cancelled):
            body = self.post('chat:message', self.chat.id, data={'message': 'меню'}).json()
        self.assertTrue(body['cancelled'])
        self.assertFalse(Message.objects.exists())
        self.assertNotIn(self.chat.id, progress.running())


class MemorySuggestionTests(SiteCase):
    """Повторы предложений памяти и сохранение записей."""

    def test_pending_question_is_not_repeated(self):
        """Одинаковое предложение не создаёт второй вопрос."""
        for _ in range(2):
            self.send(answer(memory_suggestions=[record('Молоко', 'аллергия')]))
        self.assertEqual(self.chat.pending.count(), 1)

    def test_rejected_question_is_not_asked_again(self):
        """После отказа то же самое в этом чате не предлагается."""
        result = answer(memory_suggestions=[record('Молоко', 'аллергия')])
        self.send(result)
        self.post('chat:reject', self.chat.pending.get().id)
        self.send(result)
        self.assertEqual(self.chat.pending.count(), 1)

    def test_new_value_replaces_old_question(self):
        """Новое значение того же ключа отменяет прежний неотвеченный вопрос."""
        self.send(answer(memory_suggestions=[record('Рыба', 'любит')]))
        self.send(answer(memory_suggestions=[record('Рыба', 'не любит')]))
        self.assertEqual(list(self.chat.pending.values_list('status', flat=True)),
                         ['rejected', 'pending'])

    def test_save_removes_case_duplicate(self):
        """Запись, отличающаяся только регистром, не задваивается."""
        MemoryItem.objects.create(key='молоко', value='не ест')
        self.post('memory:save', data={'key': 'Молоко', 'value': 'аллергия'})
        self.assertEqual(list(MemoryItem.objects.values_list('key', 'value')),
                         [('Молоко', 'аллергия')])

    def test_save_requires_key_and_value(self):
        """Запись без значения не сохраняется."""
        response = self.post('memory:save', data={'key': 'Молоко', 'value': ' '})
        self.assertEqual(response.status_code, 400)
        self.assertFalse(MemoryItem.objects.exists())


class CanvasTests(SiteCase):
    """Действия с блоками холста и корзиной."""

    def setUp(self):
        """Чат с одним блюдом и корзиной."""
        super().setUp()
        self.send(answer(dishes=[dish()]))
        self.item = self.chat.items.get(kind='dish')

    def test_delete_happens_only_after_confirm(self):
        """Блюдо и корзина исчезают только после согласия."""
        self.post('chat:delete_items', self.chat.id,
                  data={'ids': [self.item.id], 'message': 'удали'})
        self.assertEqual(self.chat.items.count(), 2)
        self.post('chat:confirm', self.chat.pending.get().id)
        self.assertFalse(self.chat.items.exists())

    def test_edit_happens_only_after_confirm(self):
        """Замена блюда применяется после подтверждения."""
        changes = {'changes': [{'index': 0, 'after': dish('Каша')}], 'message': ''}
        with patch.object(ai_bridge, 'propose_edit', return_value=changes):
            self.post('chat:edit_items', self.chat.id, data={
                'ids': [self.item.id], 'instruction': 'замени', 'message': 'замени'})
        self.item.refresh_from_db()
        self.assertEqual(self.item.title, 'Омлет')
        self.post('chat:confirm', self.chat.pending.get().id)
        self.item.refresh_from_db()
        self.assertEqual(self.item.title, 'Каша')

    def test_removed_product_can_be_restored(self):
        """Убранный из корзины продукт возвращается кнопкой восстановления."""
        cart = self.chat.items.get(kind='cart')
        self.post('chat:cart_remove', self.chat.id, data={'name': 'Яйца'})
        cart.refresh_from_db()
        self.assertEqual(cart.data['items'], [])
        self.post('chat:cart_restore', self.chat.id)
        cart.refresh_from_db()
        self.assertEqual([i['name'] for i in cart.data['items']], ['Яйца'])

    def test_cart_link_needs_confirm(self):
        """ВкусВилл вызывается только после подтверждения, ссылка сохраняется в корзине."""
        link = {'url': 'https://vkusvill.ru/?x', 'found': 1, 'not_found': []}
        with patch.object(ai_bridge, 'create_cart_link', return_value=link) as create:
            self.post('chat:cart_link', self.chat.id)
            create.assert_not_called()
            self.post('chat:confirm', self.chat.pending.get().id)
        create.assert_called_once()
        self.assertEqual(self.chat.items.get(kind='cart').data['link'], link['url'])

    def test_move_is_clamped(self):
        """Координаты за пределами холста обрезаются."""
        self.post('chat:move', self.chat.id,
                  data={'moves': [{'id': self.item.id, 'x': 99999, 'y': -99999}]})
        self.item.refresh_from_db()
        self.assertEqual((self.item.x, self.item.y), (5000, -600))
