"""RAG по советам (md-файлы в data/advices)."""
from __future__ import annotations

import logging, re
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from functools import lru_cache
import json
from pathlib import Path

import yaml

from cook.config import (
    ADVICES_DIR, ADVICES_INDEX_PATH,
    DOC_EMBEDDING_MODEL, EMBEDDING_DIM,
)
from cook.rag_common import (
    YandexEmbedder, get_embedder, text_hash,
    atomic_write, load_previous_index, cosine_scores,
    DEFAULT_MIN_SCORE, RELATIVE_CUTOFF,
)

logger = logging.getLogger(__name__)


# ---------- схема ----------

@dataclass
class AdviceChunk:
    doc_id: str                       # "<stem>#<slug(section)>--<slug(subsection)>"
    doc_title: str
    section: str                      # "## ..." — тема
    subsection: str                   # "### ..." — вопрос/проблема
    source_note: str | None
    related_recipe_ids: list[str]
    text: str


@dataclass
class AdviceHit:
    doc_title: str
    section: str
    subsection: str
    text: str
    source_note: str | None
    related_recipe_ids: list[str]
    score: float

# ---------- парсинг md ----------

_FM_RE = re.compile(r"^---\s*\n(.*?)\n---\s*\n", re.DOTALL)
_H2_RE = re.compile(r"^## (.+)$", re.MULTILINE)
_H3_RE = re.compile(r"^### (.+)$", re.MULTILINE)


def _slug(s: str) -> str:
    s = s.lower().strip()
    s = re.sub(r"[^\w\s-]", "", s, flags=re.UNICODE)
    s = re.sub(r"[\s_-]+", "-", s).strip("-")
    return s or "x"


def _parse_frontmatter(raw: str) -> tuple[dict, str]:
    m = _FM_RE.match(raw)
    if not m:
        return {}, raw
    meta = yaml.safe_load(m.group(1)) or {}
    return meta, raw[m.end():]


def _split_by(regex: re.Pattern, body: str) -> list[tuple[str, str]]:
    """Возвращает [(heading, content)] по указанному уровню ##/###."""
    matches = list(regex.finditer(body))
    out: list[tuple[str, str]] = []
    for i, m in enumerate(matches):
        start = m.end()
        end = matches[i + 1].start() if i + 1 < len(matches) else len(body)
        out.append((m.group(1).strip(), body[start:end].strip()))
    return out


def _make_advice_chunks(path: Path) -> list[AdviceChunk]:
    raw = path.read_text(encoding="utf-8")
    meta, body = _parse_frontmatter(raw)
    stem = path.stem
    doc_title = meta.get("title") or stem
    common = dict(
        doc_title=doc_title,
        source_note=meta.get("source_note"),
        related_recipe_ids=meta.get("related_recipe_ids") or [],
    )
    chunks: list[AdviceChunk] = []
    for section, sec_body in _split_by(_H2_RE, body):
        subs = _split_by(_H3_RE, sec_body)
        if not subs:
            # ## без ### — весь раздел как один чанк (защита от нестандартной разметки)
            chunks.append(AdviceChunk(
                doc_id=f"{stem}#{_slug(section)}",
                section=section, subsection="",
                text=f"{doc_title}. {section}\n\n{sec_body}",
                **common,
            ))
            continue
        for sub, sub_body in subs:
            chunks.append(AdviceChunk(
                doc_id=f"{stem}#{_slug(section)}--{_slug(sub)}",
                section=section, subsection=sub,
                text=f"{section} / {sub}\n\n{sub_body}",
                **common,
            ))
    return chunks


@lru_cache(maxsize=1)
def _load_advices_index() -> dict:
    if not ADVICES_INDEX_PATH.exists():
        raise RuntimeError(
            f"Индекс советов не найден: {ADVICES_INDEX_PATH}. "
            f"Запустите: python -m cook.rag_advices build-index"
        )
    return json.loads(ADVICES_INDEX_PATH.read_text(encoding="utf-8"))

# ---------- сборка индекса ----------

def build_advices_index(force: bool = False, *,
                        embedder: YandexEmbedder | None = None) -> dict:
    embedder = embedder or get_embedder()

    files = sorted(ADVICES_DIR.glob("*.md"))
    if not files:
        raise RuntimeError(f"Нет .md файлов в {ADVICES_DIR}")

    all_chunks: list[AdviceChunk] = []
    errors: list[str] = []
    seen: set[str] = set()

    for path in files:
        try:
            for c in _make_advice_chunks(path):
                if c.doc_id in seen:
                    errors.append(f"дубликат doc_id={c.doc_id}")
                    continue
                seen.add(c.doc_id)
                all_chunks.append(c)
        except Exception as exc:  # noqa: BLE001
            errors.append(f"{path.name}: {exc}")

    if not all_chunks:
        raise RuntimeError("Индекс советов пуст")

    prev = load_previous_index(ADVICES_INDEX_PATH)
    cache: dict[str, list[float]] = {}
    if prev and not force \
       and prev.get("model_doc") == DOC_EMBEDDING_MODEL \
       and prev.get("dim") == EMBEDDING_DIM:
        for old in prev.get("chunks", []):
            try:
                cache[text_hash(old["text"])] = old["embedding"]
            except KeyError:
                continue

    hashes = [text_hash(c.text) for c in all_chunks]
    to_embed_idx = [i for i, h in enumerate(hashes) if h not in cache]
    to_embed_texts = [all_chunks[i].text for i in to_embed_idx]
    if to_embed_texts:
        logger.info("Эмбеддинги: %s новых чанков", len(to_embed_texts))
        new_vecs = embedder.embed_documents(to_embed_texts)
        for i, vec in zip(to_embed_idx, new_vecs):
            cache[hashes[i]] = vec

    chunks_out = []
    for c, h in zip(all_chunks, hashes):
        d = asdict(c)
        d["text"] = c.text
        d["embedding"] = cache[h]
        chunks_out.append(d)

    payload = {
        "version": 1,
        "kind": "advices",
        "model_doc": DOC_EMBEDDING_MODEL,
        "dim": EMBEDDING_DIM,
        "built_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "chunks": chunks_out,
    }
    atomic_write(ADVICES_INDEX_PATH, payload)
    _load_advices_index.cache_clear()
    return {
        "chunks": len(chunks_out),
        "embedded": len(to_embed_texts),
        "reused": len(chunks_out) - len(to_embed_texts),
        "errors": errors,
    }


def search_advice(
    query: str,
    limit: int = 5,
    min_score: float = DEFAULT_MIN_SCORE,
    relative_cutoff: float = RELATIVE_CUTOFF,
    *,
    embedder: YandexEmbedder | None = None,
) -> list[AdviceHit]:
    if not query or not query.strip():
        return []
    embedder = embedder or get_embedder()
    chunks = _load_advices_index().get("chunks", [])
    if not chunks:
        return []

    qvec = embedder.embed_query(query)
    pairs = cosine_scores(qvec, chunks,
                          min_score=min_score,
                          relative_cutoff=relative_cutoff)

    hits: list[AdviceHit] = []
    for score, c in pairs:
        hit = AdviceHit(
            doc_title=c["doc_title"],
            section=c["section"],
            subsection=c["subsection"],
            text=c["text"],
            source_note=c.get("source_note"),
            related_recipe_ids=c.get("related_recipe_ids") or [],
            score=round(float(score), 4),
        )
        hits.append(hit)
        if len(hits) >= limit:
            break
    return hits


def _main() -> None:
    import argparse
    logging.basicConfig(level=logging.INFO,
                        format="%(levelname)s %(name)s: %(message)s")
    p = argparse.ArgumentParser(prog="python -m cook.rag_advices")
    sub = p.add_subparsers(dest="cmd", required=True)

    b = sub.add_parser("build-index")
    b.add_argument("--force", action="store_true")

    s = sub.add_parser("search")
    s.add_argument("query")
    s.add_argument("--limit", type=int, default=5)

    args = p.parse_args()
    if args.cmd == "build-index":
        print(json.dumps(build_advices_index(force=args.force),
                         ensure_ascii=False, indent=2))
    elif args.cmd == "search":
        for h in search_advice(args.query, limit=args.limit):
            head = " / ".join(x for x in (h.section, h.subsection) if x)
            print(f"{h.score:.3f}  {h.doc_title} / {head}")
            print(h.text)
            print("-" * 60)


if __name__ == "__main__":
    _main()
