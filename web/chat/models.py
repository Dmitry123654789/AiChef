from django.db import models


class Chat(models.Model):
    """Чат: число человек и запрещённые аллергены.

    TODO(C-1, P0): хранить профиль целиком. Агент «Профиль» (cook/schemas.py,
      Profile) возвращает ещё бюджет, число дней, приёмы пищи и предпочтения,
      а здесь есть только people и banned: остальное теряется между ходами,
      и «Проверка» не сможет сверять меню с бюджетом. Добавить
      profile = JSONField, миграцию 0002, передавать его в состояние
      (web/chat/ai_bridge.py, ChatState) и сохранять из ответа в api_message.
      Поле profile в ChatState и TurnResult добавляется вместе с B-4.
    """

    title = models.CharField(max_length=120, default='Новый чат')
    people = models.PositiveSmallIntegerField(default=2)
    banned = models.JSONField(default=list, blank=True)  # коды аллергенов
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-updated_at']

    def __str__(self):
        """Возвращает название чата."""
        return self.title


class Message(models.Model):
    """Сообщение пользователя или агента."""

    ROLES = [('user', 'Пользователь'), ('assistant', 'Агент')]

    chat = models.ForeignKey(Chat, on_delete=models.CASCADE, related_name='messages')
    role = models.CharField(max_length=10, choices=ROLES)
    text = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['id']


class CanvasItem(models.Model):
    """Блок холста: блюдо или корзина."""

    KINDS = [('dish', 'Блюдо'), ('cart', 'Корзина')]

    chat = models.ForeignKey(Chat, on_delete=models.CASCADE, related_name='items')
    kind = models.CharField(max_length=10, choices=KINDS)
    title = models.CharField(max_length=160)
    x = models.IntegerField(default=24)
    y = models.IntegerField(default=24)
    data = models.JSONField(default=dict)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['id']


class PendingAction(models.Model):
    """Действие, ожидающее подтверждения."""

    KINDS = [
        ('delete', 'Удаление блюд'),
        ('edit', 'Изменение блюд'),
        ('memory_write', 'Запись в память'),
        ('cart_link', 'Корзина во ВкусВилле'),
    ]
    STATUSES = [('pending', 'Ждёт'), ('approved', 'Принято'), ('rejected', 'Отклонено')]

    chat = models.ForeignKey(Chat, on_delete=models.CASCADE, related_name='pending')
    kind = models.CharField(max_length=20, choices=KINDS)
    text = models.CharField(max_length=300)
    payload = models.JSONField(default=dict)
    status = models.CharField(max_length=10, choices=STATUSES, default='pending')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['id']
