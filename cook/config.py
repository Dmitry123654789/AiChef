import os
from pathlib import Path

from dotenv import load_dotenv
from openai import OpenAI

load_dotenv()

ROOT = Path(__file__).resolve().parent.parent

RECIPES_DIR = Path(os.getenv(
    'AICHEF_RECIPES_DIR', ROOT / 'data' / 'recipes'))

# Yandex Cloud: ключ и folder_id нужны для эмбеддингов и LLM.
FOLDER_ID = os.getenv("YANDEX_FOLDER_ID", "")
API_KEY = os.getenv("YANDEX_API_KEY", "")

DOC_EMBEDDING_MODEL = (
    f"emb://{FOLDER_ID}/text-embeddings-v2-doc/latest"
)
QUERY_EMBEDDING_MODEL = (
    f"emb://{FOLDER_ID}/text-embeddings-v2-query/latest"
)
EMBEDDING_DIM = 256

INDEX_PATH = ROOT / "data" / "index" / "index.json"

ALLERGENS: dict[str, str] = {
    'gluten': 'глютен', 'milk': 'молоко', 'eggs': 'яйца',
    'soy': 'соя', 'fish': 'рыба', 'seafood': 'морепродукты',
    'nuts': 'орехи', 'peanuts': 'арахис', 'sesame': 'кунжут',
    'mustard': 'горчица', 'celery': 'сельдерей', 'sulphites': 'сульфиты',
}


def allergen_label(code: str) -> str:
    """Название аллергена для пользователя; неизвестный код возвращается как есть."""
    return ALLERGENS.get(code, code)


def build_client() -> OpenAI:
    """OpenAI-совместимый клиент Yandex Cloud (эмбеддинги + LLM)."""
    if not API_KEY or not FOLDER_ID:
        raise RuntimeError("Заполните YANDEX_API_KEY и YANDEX_FOLDER_ID в .env")
    return OpenAI(
        api_key=API_KEY,
        project=FOLDER_ID,
        base_url="https://ai.api.cloud.yandex.net/v1",
        timeout=60,
        max_retries=1,
    )