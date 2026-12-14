"""Единый клиент LLM для всех агентов (Yandex AI Studio через OpenAI SDK)."""
import json
import logging
import time
from contextvars import ContextVar

from openai import APIConnectionError, APIError, APIStatusError, AsyncOpenAI, OpenAI

from cook.config import (LLM_MAX_TOKENS, LLM_PRICE_CACHED, LLM_PRICE_INPUT, LLM_PRICE_OUTPUT,
                         LLM_REASONING_EFFORT, LLM_STRONG_REASONING_EFFORT, LLM_TIMEOUT,
                         LLM_TURN_TOKEN_LIMIT, YANDEX_API_KEY, YANDEX_BASE_URL, YANDEX_FOLDER_ID,
                         YANDEX_MODEL, ConfigurationError)

logger = logging.getLogger('cook.llm')
_usage = ContextVar('llm_usage', default=(0, 0, 0, 0))
LOG_RESPONSE_CHARS = 4000
_progress = ContextVar('llm_progress', default=None)


class Cancelled(Exception):
    """Пользователь остановил генерацию."""


def watch(callback) -> None:
    """Задаёт получателя этапов хода; чтобы прервать ход, он бросает Cancelled."""
    _progress.set(callback)


def report(stage: str | None = None) -> None:
    """Сообщает этап (None — только проверка, не остановлен ли ход)."""
    callback = _progress.get()
    if callback:
        callback(stage)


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
    """Асинхронный клиент Yandex AI Studio и URI модели (cook/cli.py)."""
    client = AsyncOpenAI(
        **_client_config(), timeout=LLM_TIMEOUT, max_retries=0)
    return client, YANDEX_MODEL


def build_client() -> OpenAI:
    """Синхронный клиент Yandex Cloud (эмбеддинги для cook/rag.py)."""
    return OpenAI(**_client_config(), timeout=60, max_retries=1)


def _llm_error(exc: APIError) -> LlmError:
    """Ошибка SDK в виде, пригодном для показа пользователю."""
    if isinstance(exc, APIConnectionError):
        return LlmError("не удалось связаться с Yandex AI Studio.")
    if isinstance(exc, APIStatusError):
        return LlmError(f"Yandex AI Studio вернул HTTP {exc.status_code}.")
    return LlmError("не удалось получить ответ от модели.")


def reset_usage() -> None:
    """Обнуляет счётчик токенов в начале хода."""
    _usage.set((0, 0, 0, 0))


def _cost(prompt: int, cached: int, output: int) -> float:
    """Оценка стоимости в рублях; цены в конфиге даны за 1000 токенов."""
    return ((prompt - cached) * LLM_PRICE_INPUT + cached * LLM_PRICE_CACHED
            + output * LLM_PRICE_OUTPUT) / 1000


def _count(agent: str, usage, seconds: float, status: str) -> None:
    """Добавляет расход одного вызова к расходу запроса и пишет его в лог."""
    prompt = usage.prompt_tokens if usage else 0
    output = usage.total_tokens - prompt if usage else 0
    details = getattr(usage, 'prompt_tokens_details', None)
    cached = getattr(details, 'cached_tokens', 0) or 0
    calls, *totals = _usage.get()
    _usage.set((calls + 1, *(a + b for a, b in zip(totals, (prompt, cached, output)))))
    logger.info('agent=%s вход=%s из_кэша=%s выход=%s стоимость≈%.4f ₽ секунд=%.1f status=%s',
                agent, prompt, cached, output, _cost(prompt, cached, output), seconds, status)


def log_usage() -> None:
    """Итог расхода модели за один запрос пользователя."""
    calls, prompt, cached, output = _usage.get()
    logger.info('ИТОГО за запрос: вызовов=%s токенов=%s (вход=%s, из_кэша=%s, выход=%s) стоимость≈%.4f ₽',
                calls, prompt + output, prompt, cached, output, _cost(prompt, cached, output))


async def complete(client, model: str, messages: list[dict], tools: list[dict] | None = None):
    """Один запрос чата (при необходимости с инструментами); возвращает первый вариант ответа."""
    kwargs = {'model': model, 'messages': messages, 'max_tokens': LLM_MAX_TOKENS}
    if tools:
        kwargs['tools'] = tools
    try:
        response = await client.chat.completions.create(**kwargs)
    except APIError as exc:
        raise _llm_error(exc) from exc
    if not response.choices:
        raise DialogueError("Модель вернула пустой ответ.")
    return response.choices[0]


def ask_llm(system: str, user, *, agent: str, strong: bool = False,
            schema: dict | None = None) -> str | dict:
    """Один запрос к модели с рассуждениями.

    user — строка или структура (передаётся как JSON). Со schema возвращает dict,
    при невалидном ответе делает один повтор; strong=True — более глубокие рассуждения.
    Если ответ обрезан по длине, повтор идёт с короткими рассуждениями и двойным max_tokens.
    """
    if not isinstance(user, str):
        user = json.dumps(user, ensure_ascii=False)
    kwargs = {
        'model': YANDEX_MODEL,
        'messages': [{'role': 'system', 'content': system}, {'role': 'user', 'content': user}],
        'max_tokens': LLM_MAX_TOKENS,
        'reasoning_effort': LLM_STRONG_REASONING_EFFORT if strong else LLM_REASONING_EFFORT,
    }
    if schema:
        kwargs['response_format'] = {'type': 'json_schema',
                                     'json_schema': {'name': agent, 'schema': schema}}
    client = build_client().with_options(timeout=LLM_TIMEOUT)
    for _ in range(2):
        report()
        _, prompt, _, output = _usage.get()
        if prompt + output >= LLM_TURN_TOKEN_LIMIT:
            raise LlmError("превышен лимит токенов на один запрос.")
        started = time.monotonic()
        try:
            response = client.chat.completions.create(**kwargs)
        except APIError as exc:
            logger.warning('agent=%s status=%s detail=%s', agent, type(exc).__name__,
                           str(getattr(exc, 'body', None) or exc)[:LOG_RESPONSE_CHARS])
            raise _llm_error(exc) from exc
        content = (response.choices[0].message.content or '').strip() if response.choices else ''
        _count(agent, response.usage, time.monotonic() - started, 'ok' if content else 'empty')
        finish = response.choices[0].finish_reason if response.choices else None
        logger.info('agent=%s finish=%s content=%r', agent, finish, content[:LOG_RESPONSE_CHARS])
        if content and not schema:
            return content
        if content:
            try:
                data = json.loads(content)
            except json.JSONDecodeError:
                data = None
            if isinstance(data, dict) and set(schema['required']) <= data.keys():
                return data
        logger.warning('agent=%s: неразборчивый ответ модели (finish=%s)', agent, finish)
        if finish == 'length':
            kwargs.update(max_tokens=LLM_MAX_TOKENS * 2, reasoning_effort=LLM_REASONING_EFFORT)
    raise DialogueError("Модель вернула неразборчивый ответ.")
