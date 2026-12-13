"""Чаты, сообщения, блоки холста и ожидающие действия."""
from django.db import models


class Chat(models.Model):
    """Чат: название и профиль пользователя."""

    title = models.CharField(max_length=120, default='Новый чат')
    profile = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        """Свежие чаты первыми."""
        ordering = ['-updated_at']

    def __str__(self):
        """Возвращает название чата."""
        return self.title

    @classmethod
    def with_requests(cls, running=()):
        """Чаты с запросом, в том числе ещё не отвеченным (running): только они видны в списке."""
        return cls.objects.filter(models.Q(messages__role='user') | models.Q(pk__in=running)).distinct()


class Message(models.Model):
    """Сообщение пользователя или агента."""

    ROLES = [('user', 'Пользователь'), ('assistant', 'Агент')]

    chat = models.ForeignKey(Chat, on_delete=models.CASCADE, related_name='messages')
    role = models.CharField(max_length=10, choices=ROLES)
    text = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        """Порядок создания."""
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
        """Порядок создания."""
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
        """Порядок создания."""
        ordering = ['id']
