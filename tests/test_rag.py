"""Тесты RAG-слоя (cook/rag.py): чанки, профиль аллергенов, поиск, индексация."""
from __future__ import annotations

import json

import pytest

from cook import rag, recipes
from tests.test_recipes import VALID_RECIPE


# ---------------------------------------------------------------------------
# Фикстуры
# ---------------------------------------------------------------------------

class FakeEmbedder:
    """Детерминированный эмбеддер: все вектора — один и тот же единичный вектор."""

    def __init__(self, vec=(0.1,)):
        self.vec = list(vec)
        self.doc_api_calls = 0
        self.query_api_calls = 0

    def embed_documents(self, texts):
        self.doc_api_calls += len(texts)
        return [list(self.vec) for _ in texts]

    def embed_query(self, text):
        self.query_api_calls += 1
        return tuple(self.vec)


class ConstEmbedder:
    """Возвращает заданный вектор на query, для проверки порогов."""

    def __init__(self, query_vec):
        self.query_vec = list(query_vec)

    def embed_documents(self, texts):
        return [self.query_vec for _ in texts]

    def embed_query(self, text):
        return tuple(self.query_vec)


def _parsed():
    r = recipes.parse_recipe(VALID_RECIPE)
    assert r is not None
    return r


def _chunk(**over):
    base = {
        "doc_id": "r001",
        "title": "Тест",
        "section": "Рецепт",
        "source_url": None,
        "source_note": None,
        "allergens": [],
        "removable_allergens": [],
        "text": "text",
        "embedding": [1.0, 0.0, 0.0, 0.0],
    }
    base.update(over)
    return base


def _index(chunks):
    return {
        "version": 1,
        "model_doc": "x",
        "dim": 4,
        "built_at": "now",
        "chunks": chunks,
    }


# ---------------------------------------------------------------------------
# _ingredient_profile
# ---------------------------------------------------------------------------

def test_ingredient_profile_soft_when_substitute_has_fewer_allergens():
    hard, soft = rag._ingredient_profile(_parsed())
    assert hard == []
    assert soft == ["gluten", "milk"]


def test_ingredient_profile_hard_when_no_substitute():
    recipe = {"ingredients": [
        {"name": "Сыр", "allergens": ["milk"], "substitutes": []},
    ]}
    hard, soft = rag._ingredient_profile(recipe)
    assert hard == ["milk"]
    assert soft == []


def test_ingredient_profile_soft_is_subtracted_by_hard():
    recipe = {"ingredients": [
        {"name": "Сливки", "allergens": ["milk"],
         "substitutes": [{"allergens": []}]},
        {"name": "Сыр", "allergens": ["milk"], "substitutes": []},
    ]}
    hard, soft = rag._ingredient_profile(recipe)
    assert hard == ["milk"]
    assert soft == []


def test_ingredient_profile_ingredient_without_allergens_skipped():
    recipe = {"ingredients": [
        {"name": "Вода", "allergens": None, "substitutes": []},
        {"name": "Соль", "substitutes": []},
    ]}
    hard, soft = rag._ingredient_profile(recipe)
    assert hard == []
    assert soft == []


# ---------------------------------------------------------------------------
# _make_chunks
# ---------------------------------------------------------------------------

def test_make_chunks_produces_two_sections():
    chunks = rag._make_chunks(_parsed())
    assert len(chunks) == 2
    assert chunks[0].section == "Ингредиенты"
    assert chunks[1].section == "Рецепт"
    for c in chunks:
        assert c.doc_id == "r001"
        assert c.title == "Тестовый рецепт"
        assert c.source_url == "https://example.com/r1"
        assert c.allergens == []
        assert c.removable_allergens == ["gluten", "milk"]


def test_make_chunks_ingredients_text_contains_metadata_and_substitutes():
    t = rag._make_chunks(_parsed())[0].text
    assert "Кухня: русская" in t
    assert "Время: 10 мин" in t
    assert "Порций: 2" in t
    assert "Теги: обед" in t
    assert "Мука — 100 г (350 ккал)" in t
    assert "аллергены: gluten" in t
    assert "замена: Безглютеновая мука" in t
    assert "замена: Безлактозное молоко" in t


def test_make_chunks_recipe_text_contains_numbered_steps():
    t = rag._make_chunks(_parsed())[1].text
    assert "1. Смешайте всё." in t
    assert "2. Готовьте 10 минут." in t


# ---------------------------------------------------------------------------
# search_recipe — пустые результаты
# ---------------------------------------------------------------------------

def test_search_empty_query_returns_empty(monkeypatch):
    monkeypatch.setattr(rag, "_load_index", lambda: _index([_chunk()]))
    assert rag.search_recipe("", embedder=FakeEmbedder()) == []
    assert rag.search_recipe("   ", embedder=FakeEmbedder()) == []


def test_search_empty_index_returns_empty(monkeypatch):
    monkeypatch.setattr(rag, "_load_index", lambda: _index([]))
    assert rag.search_recipe("карбонара", embedder=FakeEmbedder()) == []


def test_search_zero_query_vector_returns_empty(monkeypatch):
    monkeypatch.setattr(rag, "_load_index", lambda: _index([_chunk()]))
    emb = ConstEmbedder([0.0, 0.0, 0.0, 0.0])
    assert rag.search_recipe("карбонара", embedder=emb) == []


def test_search_below_threshold_returns_empty(monkeypatch):
    # ортогональный чанк → cosine 0 < min_score
    monkeypatch.setattr(rag, "_load_index", lambda: _index(
        [_chunk(embedding=[0.0, 1.0, 0.0, 0.0])]))
    emb = ConstEmbedder([1.0, 0.0, 0.0, 0.0])
    assert rag.search_recipe("карбонара", embedder=emb) == []


# ---------------------------------------------------------------------------
# search_recipe — фильтр по аллергенам
# ---------------------------------------------------------------------------

def test_search_hard_allergen_filters_chunk(monkeypatch):
    monkeypatch.setattr(rag, "_load_index", lambda: _index(
        [_chunk(allergens=["gluten"], removable_allergens=[])]))
    emb = FakeEmbedder((1.0, 0.0, 0.0, 0.0))
    assert rag.search_recipe("q", banned=("gluten",), embedder=emb) == []


def test_search_soft_allergen_still_returns_hit(monkeypatch):
    monkeypatch.setattr(rag, "_load_index", lambda: _index(
        [_chunk(allergens=[], removable_allergens=["milk"])]))
    emb = FakeEmbedder((1.0, 0.0, 0.0, 0.0))
    hits = rag.search_recipe("q", banned=("milk",), embedder=emb)
    assert len(hits) == 1


# ---------------------------------------------------------------------------
# search_recipe — успешный поиск и дедупликация
# ---------------------------------------------------------------------------

def test_search_returns_hit(monkeypatch):
    monkeypatch.setattr(rag, "_load_index", lambda: _index(
        [_chunk(doc_id="r001", title="Тестовый рецепт",
                source_url="https://example.com/r1")]))
    hits = rag.search_recipe("карбонара", embedder=FakeEmbedder((1.0, 0.0, 0.0, 0.0)))
    assert len(hits) == 1
    h = hits[0]
    assert h["recipe_id"] == "r001"
    assert h["title"] == "Тестовый рецепт"
    assert h["section"] == "Рецепт"
    assert h["source_url"] == "https://example.com/r1"
    assert h["score"] == pytest.approx(1.0, abs=1e-6)


def test_search_deduplicates_by_recipe_id(monkeypatch):
    chunks = [
        _chunk(doc_id="r001", section="Ингредиенты"),
        _chunk(doc_id="r001", section="Рецепт"),
        _chunk(doc_id="r002", section="Ингредиенты"),
    ]
    monkeypatch.setattr(rag, "_load_index", lambda: _index(chunks))
    hits = rag.search_recipe("q", embedder=FakeEmbedder((1.0, 0.0, 0.0, 0.0)))
    assert {h["recipe_id"] for h in hits} == {"r001", "r002"}
    assert len(hits) == 2


def test_search_respects_limit(monkeypatch):
    chunks = [_chunk(doc_id=f"r{i}") for i in range(10)]
    monkeypatch.setattr(rag, "_load_index", lambda: _index(chunks))
    hits = rag.search_recipe("q", limit=3, embedder=FakeEmbedder((1.0, 0.0, 0.0, 0.0)))
    assert len(hits) == 3


# ---------------------------------------------------------------------------
# build_index
# ---------------------------------------------------------------------------

def test_build_index_writes_payload(tmp_path, monkeypatch):
    monkeypatch.setattr(rag, "load_recipes", lambda: [_parsed()])
    idx_path = tmp_path / "index.json"
    monkeypatch.setattr(rag, "RECIPES_INDEX_PATH", idx_path)

    emb = FakeEmbedder((0.1,) * 8)
    summary = rag.build_index(embedder=emb)

    assert summary == {
        "chunks": 2, "reused": 0, "embedded": 2, "errors": [],
    }
    payload = json.loads(idx_path.read_text(encoding="utf-8"))
    assert payload["version"] == 1
    assert len(payload["chunks"]) == 2
    assert all("embedding" in c for c in payload["chunks"])
    assert {c["section"] for c in payload["chunks"]} == {"Ингредиенты", "Рецепт"}


def test_build_index_reports_duplicate_ids(tmp_path, monkeypatch):
    r = _parsed()
    monkeypatch.setattr(rag, "load_recipes", lambda: [r, r])
    monkeypatch.setattr(rag, "RECIPES_INDEX_PATH", tmp_path / "index.json")

    summary = rag.build_index(embedder=FakeEmbedder((0.1,) * 8))

    assert summary["chunks"] == 2                 # второй рецепт отброшен
    assert len(summary["errors"]) == 1
    assert "дубликат" in summary["errors"][0]


def test_build_index_empty_recipes_raises(monkeypatch):
    monkeypatch.setattr(rag, "load_recipes", lambda: [])
    with pytest.raises(RuntimeError, match="Нет рецептов"):
        rag.build_index(embedder=FakeEmbedder((0.1,) * 8))


def test_build_index_reuses_cache(tmp_path, monkeypatch):
    """Повторный build_index не должен эмбеддить то же самое дважды."""
    monkeypatch.setattr(rag, "load_recipes", lambda: [_parsed()])
    idx_path = tmp_path / "index.json"
    monkeypatch.setattr(rag, "RECIPES_INDEX_PATH", idx_path)

    emb1 = FakeEmbedder((0.1,) * 8)
    rag.build_index(embedder=emb1)
    assert emb1.doc_api_calls == 2

    emb2 = FakeEmbedder((0.1,) * 8)
    summary = rag.build_index(embedder=emb2)
    assert emb2.doc_api_calls == 0
    assert summary == {"chunks": 2, "reused": 2, "embedded": 0, "errors": []}
