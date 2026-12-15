"""Офлайн-ответ модели судьи. Тесты безопасности задают собственные вердикты."""
import pytest

from cook.agents import judge


@pytest.fixture(autouse=True)
def offline_judge(monkeypatch):
    monkeypatch.setattr(judge, 'ask_llm', lambda *args, **kwargs: {'passed': True})
