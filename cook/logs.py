"""Метка «чат и запрос» на каждой записи лога."""
import logging
import re
from contextlib import contextmanager
from contextvars import ContextVar

_tag = ContextVar('log_tag', default='chat=- req=-')


@contextmanager
def tagged(chat_id, request_id):
    """Помечает все записи лога внутри блока номером чата и id запроса."""
    token = _tag.set(f'chat={chat_id} req={re.sub(r"[^A-Za-z0-9-]", "", str(request_id))[:40]}')
    try:
        yield
    finally:
        _tag.reset(token)


class LineFormatter(logging.Formatter):
    """Начинает временем и меткой каждую строку записи, в том числе трассировки."""

    def format(self, record):
        """Добавляет метку к каждой строке записи."""
        first, *rest = super().format(record).splitlines() or ['']
        head = f'{record.asctime} {record.levelname} {record.name} [{record.tag}]'
        return '\n'.join([first, *(f'{head} {line}' for line in rest)])


class TagFilter(logging.Filter):
    """Добавляет метку в поле tag записи."""

    def filter(self, record):
        """Проставляет метку текущего запроса."""
        record.tag = _tag.get()
        return True
