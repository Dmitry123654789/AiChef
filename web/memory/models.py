"""Память пользователя."""
from django.db import models


class MemoryItem(models.Model):
    """Сведения о пользователе, общие для всех чатов (например, аллергии)."""

    key = models.CharField(max_length=60, unique=True)
    value = models.CharField(max_length=500)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        """Сортировка по названию."""
        ordering = ['key']

    def __str__(self):
        """Возвращает запись в виде «ключ: значение»."""
        return f'{self.key}: {self.value}'
