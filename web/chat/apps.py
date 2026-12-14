"""Приложение chat."""
from django.apps import AppConfig


class ChatConfig(AppConfig):
    """Настройки приложения chat."""

    default_auto_field = 'django.db.models.BigAutoField'
    name = 'chat'
