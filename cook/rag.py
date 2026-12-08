"""RAG по рецептам: индекс и поиск с источником и разделом."""
from __future__ import annotations

import hashlib
import json
import logging
import math
import os

from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path


from cook.config import (
    DOC_EMBEDDING_MODEL,
    EMBEDDING_DIM,
    INDEX_PATH,
    QUERY_EMBEDDING_MODEL,
    RECIPES_DIR,
)
from cook.llm import build_client
from cook.recipes import load_recipes
from cook.schemas import RecipeHit


logger = logging.getLogger(__name__)

DEFAULT_MIN_SCORE = 0.30      # абсолютный порог косинуса
RELATIVE_CUTOFF = 0.70        # отсекаем всё, что ниже top_score * 0.7

@dataclass
class Chunk:
    """Фрагмент документа: то, что индексируем и из чего строим RecipeHit."""
    doc_id: str            # = recipe_id
    title: str
    section: str           # '## <Раздел>' без '## ' или 'Ингредиенты'
    source_url: str | None
    source_note: str | None
    allergens: list[str]   # hard: нельзя убрать заменителем
    removable_allergens: list[str]  # soft: убираются заменителем
    text: str

    def to_dict(self) -> dict:
        return asdict(self)


def _ingredient_profile(recipe: dict) -> tuple[list[str], list[str]]:
    """Разделить аллергены рецепта на hard (не убрать заменой) и soft (убрать можно). """
    hard: set[str] = set()
    soft: set[str] = set()
    for ing in recipe.get("ingredients", []):
        ing_all = set(ing.get("allergens") or [])
        if not ing_all:
            continue
        subs = ing.get("substitutes") or []
        if not subs:
            hard |= ing_all
            continue
        best_sub_all = min(
            (set(s.get("allergens") or []) for s in subs),
            key=len,
        )
        soft |= (ing_all - best_sub_all)
        hard |= best_sub_all
    soft -= hard
    return sorted(hard), sorted(soft)

# ---------------------------------------------------------------------------
# Чанкинг
# ---------------------------------------------------------------------------

def _make_chunks(recipe: dict) -> list[Chunk]:
    """Два чанка на рецепт: 'Ингредиенты' (с метаданными) и 'Рецепт'."""
    hard, soft = _ingredient_profile(recipe)
    common = dict(
        doc_id=recipe["id"],
        title=recipe["title"],
        source_url=recipe.get("source_url"),
        source_note=recipe.get("source_note"),
        allergens=hard,
        removable_allergens=soft,
    )

    # A. «Ингредиенты»
    # Метаданные — префиксом к «Ингредиентам».
    meta_bits = [recipe["title"]]
    if recipe.get("cuisine"):
        meta_bits.append(f"Кухня: {recipe['cuisine']}")
    meta_bits.append(f"Время: {recipe['minutes']} мин")
    meta_bits.append(f"Порций: {recipe['servings']}")
    if recipe.get("tags"):
        meta_bits.append("Теги: " + ", ".join(recipe["tags"]))
    meta_line = ". ".join(meta_bits) + "."

    # Ингредиенты
    lines: list[str] = []
    for ing in recipe["ingredients"]:
        line = f"{ing['name']} — {ing['qty']} {ing['unit']} ({ing['kcal']} ккал)"
        if ing.get("allergens"):
            line += "; аллергены: " + ", ".join(ing["allergens"])
        lines.append(line)
        for sub in (ing.get("substitutes") or []):
            sub_line = f"  замена: {sub['name']} ({sub['kcal']} ккал)"
            if sub.get("allergens"):
                sub_line += "; аллергены: " + ", ".join(sub["allergens"])
            lines.append(sub_line)
    chunks = [Chunk(
        section="Ингредиенты",
        text=meta_line + "\n" + "\n".join(lines),
        **common,
    )]

    # B. «Рецепт»
    steps_text = "\n".join(
        f"{i}. {step}" for i, step in enumerate(recipe["steps"], 1)
    )
    chunks.append(Chunk(
        section="Рецепт",
        text=f"{recipe['title']}. Рецепт приготовления.\n{steps_text}",
        **common,
    ))

    return chunks


# ---------------------------------------------------------------------------
# Хэш и кэш эмбеддингов
# ---------------------------------------------------------------------------

def _text_hash(text: str) -> str:

    return hashlib.sha256(text.encode("utf-8")).hexdigest()

def _chunk_hash(chunk: Chunk) -> str:
    return _text_hash(chunk.text)


def _load_previous_index() -> dict | None:
    if not INDEX_PATH.exists():
        return None
    try:
        return json.loads(INDEX_PATH.read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001
        logger.warning("Старый индекс не читается (%s) — соберём заново", exc)
        return None


# ---------------------------------------------------------------------------
# Yandex Embeddings
# ---------------------------------------------------------------------------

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
def _get_embedder() -> YandexEmbedder:
    return YandexEmbedder(build_client())


# ---------------------------------------------------------------------------
# Запись индекса
# ---------------------------------------------------------------------------

def _atomic_write(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, path)


# ---------------------------------------------------------------------------
# build_index
# ---------------------------------------------------------------------------

def build_index(force: bool = False, *, embedder: YandexEmbedder | None = None) -> dict:
    embedder = embedder or _get_embedder()

    recipes = load_recipes()
    if not recipes:
        raise RuntimeError(f"Нет рецептов в {RECIPES_DIR}")

    # 1. Чанки + дедуп по id
    seen_ids: set[str] = set()
    all_chunks: list[Chunk] = []
    errors: list[str] = []

    for recipe in recipes:
        rid = recipe["id"]
        if rid in seen_ids:
            msg = f"дубликат id={rid} ({recipe.get('title')!r}), пропускаю"
            logger.error(msg)
            errors.append(msg)
            continue
        seen_ids.add(rid)
        try:
            all_chunks.extend(_make_chunks(recipe))
        except Exception as exc:  # noqa: BLE001 — один рецепт не валит сборку
            msg = f"{rid}: не удалось собрать чанки: {exc}"
            logger.error(msg)
            errors.append(msg)

    if not all_chunks:
        raise RuntimeError("Индекс пуст: нет ни одного чанка")

    # 2. Кэш эмбеддингов по хэшу из предыдущего индекса
    prev = _load_previous_index()
    cache: dict[str, list[float]] = {}
    if prev and not force:
        if (
            prev.get("model_doc") != DOC_EMBEDDING_MODEL
            or prev.get("dim") != EMBEDDING_DIM
        ):
            logger.info(
                "Модель/размерность изменилась (%s/%s → %s/%s) — переиндексация",
                prev.get("model_doc"), prev.get("dim"),
                DOC_EMBEDDING_MODEL, EMBEDDING_DIM,
            )
        else:
            for old in prev.get("chunks", []):
                try:
                    cache[_text_hash(old["text"])] = old["embedding"]
                except (KeyError, TypeError):
                     continue

    # 3. Какие чанки нужно эмбеддить
    hashes: list[str] = []
    to_embed_texts: list[str] = []
    to_embed_idx: list[int] = []
    for i, chunk in enumerate(all_chunks):
        h = _chunk_hash(chunk)
        hashes.append(h)
        if h not in cache:
            to_embed_texts.append(chunk.text)
            to_embed_idx.append(i)

    if to_embed_texts:
        logger.info("Эмбеддинги: %s новых чанков", len(to_embed_texts))
        new_vecs = embedder.embed_documents(to_embed_texts)
        for i, vec in zip(to_embed_idx, new_vecs):
            cache[hashes[i]] = vec

    # 4. Сборка и запись
    chunks_out: list[dict] = []
    for chunk, h in zip(all_chunks, hashes):
        d = chunk.to_dict()
        d["embedding"] = cache[h]
        chunks_out.append(d)

    payload = {
        "version": 1,
        "model_doc": DOC_EMBEDDING_MODEL,
        "dim": EMBEDDING_DIM,
        "built_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "chunks": chunks_out,
    }
    _atomic_write(INDEX_PATH, payload)
    _load_index.cache_clear()  # сбросить кэш, если build_index вызван в том же процессе

    summary = {
        "chunks": len(chunks_out),
        "reused": len(chunks_out) - len(to_embed_texts),
        "embedded": len(to_embed_texts),
        "errors": errors,
    }
    logger.info("build_index: %s", summary)
    return summary


# ---------------------------------------------------------------------------
# Загрузка индекса и поиск
# ---------------------------------------------------------------------------

@lru_cache(maxsize=1)
def _load_index() -> dict:
    if not INDEX_PATH.exists():
        raise RuntimeError(
            f"Индекс не найден: {INDEX_PATH}. "
            f"Запустите: python -m cook.rag build-index"
        )
    return json.loads(INDEX_PATH.read_text(encoding="utf-8"))


def search_recipe(
    query: str,
    banned=(),  
    limit: int = 5,
    min_score: float = DEFAULT_MIN_SCORE,
    relative_cutoff: float = RELATIVE_CUTOFF,
    *,
    embedder: YandexEmbedder | None = None,
 ) -> list[RecipeHit]:
    if not query or not query.strip():
        return []
    
    embedder = embedder or _get_embedder()

    banned_set = set(banned or ())
    index = _load_index()
    chunks = index.get("chunks", [])
    if not chunks:
        return []

    query_vec = embedder.embed_query(query)
    q_norm = math.sqrt(sum(x * x for x in query_vec))
    if q_norm == 0:
        return []

    scored: list[tuple[float, dict, list[str]]] = []
    for c in chunks:
        hard = set(c.get("allergens") or [])
        if banned_set and (banned_set & hard):
            continue
        soft_hit = sorted(banned_set & set(c.get("removable_allergens") or []))
        vec = c["embedding"]
        c_norm = math.sqrt(sum(x * x for x in vec))
        if c_norm == 0:
            continue
        dot = sum(a * b for a, b in zip(query_vec, vec))
        scored.append((dot / (q_norm * c_norm), c, soft_hit))

    if not scored:
        return []

    scored.sort(key=lambda t: t[0], reverse=True)

    # Абсолютный + относительный порог
    top_score = scored[0][0]
    effective_min = max(min_score, top_score * relative_cutoff)

    hits: list[RecipeHit] = []
    seen_recipes: set[str] = set()
    for score, c, soft_hit in scored:
        if score < effective_min:
            break                    # отсортировано — дальше только хуже
        rid = c["doc_id"]
        if rid in seen_recipes:
            continue
        seen_recipes.add(rid)
        hits.append(RecipeHit(
            recipe_id=rid,
            title=c["title"],
            source_url=c.get("source_url"),
            section=c["section"],
            score=round(float(score), 4),
        #  requires_substitutions=soft_hit,
        ))
        if len(hits) >= limit:
            break

    return hits


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def _main() -> None:
    import argparse

    logging.basicConfig(
        level=logging.INFO,
        format="%(levelname)s %(name)s: %(message)s",
    )

    parser = argparse.ArgumentParser(prog="python -m cook.rag")
    sub = parser.add_subparsers(dest="cmd", required=True)

    bi = sub.add_parser("build-index", help="Собрать/обновить поисковый индекс")
    bi.add_argument(
        "--force", action="store_true",
        help="Переиндексировать всё, игнорируя кэш по хэшу",
    )

    args = parser.parse_args()

    if args.cmd == "build-index":
        summary = build_index(force=args.force)
        print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    _main()
