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

    @classmethod
    def remember(cls, key, value, replaces=()):
        """Сохраняет запись, убирая заменяемые и отличающиеся только регистром или «ё»."""
        def norm(text):
            """Сравнение в Python: SQLite не меняет регистр кириллицы."""
            return ' '.join(text.casefold().replace('ё', 'е').split())

        stale = [m.pk for m in cls.objects.all()
                 if m.key != key and (m.key in replaces or norm(m.key) == norm(key))]
        cls.objects.filter(pk__in=stale).delete()
        cls.objects.update_or_create(key=key, defaults={'value': value})
