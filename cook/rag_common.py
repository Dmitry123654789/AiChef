"""Общие утилиты для обоих RAG-индексов (recipes / advices)."""
from __future__ import annotations

import hashlib, json, logging, math, os
from functools import lru_cache
from pathlib import Path

from cook.config import (
    DOC_EMBEDDING_MODEL, EMBEDDING_DIM, QUERY_EMBEDDING_MODEL,
)
from cook.llm import build_client

logger = logging.getLogger(__name__)

DEFAULT_MIN_SCORE = 0.30
RELATIVE_CUTOFF  = 0.70


class YandexEmbedder:
    """Обёртка над OpenAI-совместимым клиентом Yandex для эмбеддингов."""

    def __init__(
        self,
        client,
        *,
        doc_model: str = DOC_EMBEDDING_MODEL,
        query_model: str = QUERY_EMBEDDING_MODEL,
        dimensions: int = EMBEDDING_DIM,
    ):
        self._client = client
        self._doc_model = doc_model
        self._query_model = query_model
        self._dimensions = dimensions
        self.doc_api_calls = 0
        self.query_api_calls = 0

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        result: list[list[float]] = []
        for text in texts:                # цикл по одному тексту
            self.doc_api_calls += 1
            response = self._client.embeddings.create(
                input=text,
                model=self._doc_model,
                dimensions=self._dimensions,
                encoding_format="float",
            )
            result.append(response.data[0].embedding)
        return result

    @lru_cache(maxsize=256)
    def embed_query(self, text: str) -> tuple[float, ...]:
        """Эмбеддинг запроса; кэшируется в процессе (одинаковые запросы — 0 вызовов)."""
        self.query_api_calls += 1
        response = self._client.embeddings.create(
            input=text,
            model=self._query_model,
            dimensions=self._dimensions,
            encoding_format="float",
        )
        return tuple(response.data[0].embedding)



@lru_cache(maxsize=1)
def get_embedder() -> YandexEmbedder:
    return YandexEmbedder(build_client())


def text_hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def atomic_write(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, path)


def load_previous_index(path: Path) -> dict | None:
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001
        logger.warning("Старый индекс %s не читается (%s) — соберём заново", path, exc)
        return None


def cosine_scores(query_vec, chunks: list[dict], *,
                  min_score: float = DEFAULT_MIN_SCORE,
                  relative_cutoff: float = RELATIVE_CUTOFF) -> list[tuple[float, dict]]:
    """Отсортированный список (score, chunk) после абсолютного+относительного порога.
    Дедуп и limit — на стороне вызывающего."""
    q_norm = math.sqrt(sum(x * x for x in query_vec))
    if q_norm == 0:
        return []
    scored: list[tuple[float, dict]] = []
    for c in chunks:
        vec = c["embedding"]
        c_norm = math.sqrt(sum(x * x for x in vec))
        if c_norm == 0:
            continue
        dot = sum(a * b for a, b in zip(query_vec, vec))
        scored.append((dot / (q_norm * c_norm), c))
    if not scored:
        return []
    scored.sort(key=lambda t: t[0], reverse=True)
    eff_min = max(min_score, scored[0][0] * relative_cutoff)
    return [(s, c) for s, c in scored if s >= eff_min]
