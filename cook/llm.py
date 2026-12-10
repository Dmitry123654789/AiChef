"""Единый клиент LLM для всех агентов (Yandex AI Studio через OpenAI SDK)."""
import logging

from openai import APIConnectionError, APIError, APIStatusError, AsyncOpenAI, OpenAI

from cook.config import (LLM_MAX_TOKENS, LLM_TIMEOUT, YANDEX_API_KEY, YANDEX_BASE_URL,
                         YANDEX_FOLDER_ID, YANDEX_MODEL, ConfigurationError)

logger = logging.getLogger('cook.llm')


class LlmError(Exception):
    """Ошибка модели (сеть, таймаут, лимит); текст можно показать пользователю."""


class DialogueError(LlmError):
    """Модель или инструмент вернули неожиданный результат; текст можно показать пользователю."""


def _client_config() -> dict:
    """Общие параметры клиентов Yandex AI Studio (ключи из .env)."""
    if not YANDEX_API_KEY or not YANDEX_FOLDER_ID:
        raise ConfigurationError("Укажи YANDEX_API_KEY и YANDEX_FOLDER_ID в .env.")
    return {
        'api_key': YANDEX_API_KEY,
        'project': YANDEX_FOLDER_ID,
        'base_url': YANDEX_BASE_URL,
    }


def build_model_client() -> tuple[AsyncOpenAI, str]:
    """Асинхронный клиент Yandex AI Studio и URI модели (cook/pipeline.py)."""
    client = AsyncOpenAI(
        **_client_config(), timeout=LLM_TIMEOUT, max_retries=0)
    return client, YANDEX_MODEL


def build_client() -> OpenAI:
    """Синхронный клиент Yandex Cloud (эмбеддинги для cook/rag.py)."""
    return OpenAI(**_client_config(), timeout=60, max_retries=1)


async def complete(client, model: str, messages: list[dict], tools: list[dict] | None = None):
    """Один запрос чата (при необходимости с инструментами); возвращает первый вариант ответа."""
    kwargs = {'model': model, 'messages': messages, 'max_tokens': LLM_MAX_TOKENS}
    if tools:
        kwargs['tools'] = tools
    try:
        response = await client.chat.completions.create(**kwargs)
    except APIConnectionError as exc:
        raise LlmError("не удалось связаться с Yandex AI Studio.") from exc
    except APIStatusError as exc:
        raise LlmError(f"Yandex AI Studio вернул HTTP {exc.status_code}.") from exc
    except APIError as exc:
        raise LlmError("не удалось получить ответ от модели.") from exc
    if not response.choices:
        raise DialogueError("Модель вернула пустой ответ.")
    return response.choices[0]


def ask_llm(system: str, user: str, *, agent: str, strong: bool = False,
            json_mode: bool = False) -> str:
    """Один запрос к модели; strong=True — дорогая модель, иначе дешёвая."""
    # TODO(B-1, P0): доделать клиент (build_model_client и complete уже готовы).
    #   - две модели: дешёвая (Судья, Профиль, Проверка) и дорогая (Планировщик,
    #     Закупщик); имена в cook/config.py;
    #   - json_mode: вернуть валидный JSON, при невалидном ответе один повтор;
    #   - ограниченное число повторов при сетевой ошибке, затем LlmError;
    #   - накопительный счётчик токенов на ход: при превышении лимита — LlmError;
    #   - в лог 'cook.llm' на каждый вызов: agent, модель, токены, время, статус;
    #     без ключей и без полного текста запроса (по ТЗ).
    raise NotImplementedError
