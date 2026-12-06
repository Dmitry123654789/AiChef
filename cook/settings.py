import os
from pathlib import Path

from dotenv import dotenv_values
from openai import AsyncOpenAI


PROJECT_ROOT = Path(__file__).parent.parent


class ConfigurationError(RuntimeError):
    pass


def build_model_client() -> tuple[AsyncOpenAI, str]:
    values = dotenv_values(PROJECT_ROOT / ".env")
    api_key = os.getenv("YANDEX_API_KEY") or values.get("YANDEX_API_KEY")
    folder_id = os.getenv("YANDEX_FOLDER_ID") or values.get("YANDEX_FOLDER_ID")
    if not api_key or not folder_id:
        raise ConfigurationError("Укажи YANDEX_API_KEY и YANDEX_FOLDER_ID в .env.")

    model = os.getenv("YANDEX_MODEL") or values.get("YANDEX_MODEL")
    if not model:
        model = f"gpt://{folder_id}/qwen3.6-35b-a3b/latest"
    client = AsyncOpenAI(
        api_key=api_key,
        project=folder_id,
        base_url="https://ai.api.cloud.yandex.net/v1",
        timeout=30.0,
        max_retries=0,
    )
    return client, model
