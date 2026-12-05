"""Единый клиент LLM для всех агентов."""
import logging

logger = logging.getLogger('cook.llm')


class LlmError(Exception):
    """Ошибка модели (сеть, таймаут, лимит); текст можно показать пользователю."""


def ask_llm(system: str, user: str, *, agent: str, strong: bool = False,
            json_mode: bool = False) -> str:
    """Один запрос к модели; strong=True — дорогая модель, иначе дешёвая."""
    # TODO(B-1, P0): реализовать клиент Yandex Cloud (ключи YANDEX_API_KEY и
    #   YANDEX_FOLDER_ID из .env, пакет добавить в requirements.txt).
    #   - две модели: дешёвая (Судья, Профиль, Проверка) и дорогая (Планировщик,
    #     Закупщик); имена в cook/config.py;
    #   - json_mode: вернуть валидный JSON, при невалидном ответе один повтор;
    #   - таймаут и ограниченное число повторов при сетевой ошибке, затем LlmError;
    #   - накопительный счётчик токенов на ход: при превышении лимита — LlmError;
    #   - в лог 'cook.llm' на каждый вызов: agent, модель, токены, время, статус;
    #     без ключей и без полного текста запроса (по ТЗ).
    raise NotImplementedError
