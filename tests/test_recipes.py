"""Тесты разбора Markdown-рецептов (cook/recipes.py)."""
from __future__ import annotations

from cook import recipes


VALID_RECIPE = """---
id: r001
title: "Тестовый рецепт"
source_url: "https://example.com/r1"
cuisine: "русская"
servings: 2
minutes: 10
allergens: ["gluten"]
tags: ["обед"]
ingredients:
  - name: "Мука"
    qty: 100
    unit: "г"
    kcal: 350
    allergens: ["gluten"]
    substitutes:
      - name: "Безглютеновая мука"
        kcal: 340
        allergens: []
  - name: "Молоко"
    qty: 200
    unit: "мл"
    kcal: 100
    allergens: ["milk"]
    substitutes:
      - name: "Безлактозное молоко"
        kcal: 95
        allergens: []
---

## Рецепт
1. Смешайте всё.
2. Готовьте 10 минут.
"""


# ---------------------------------------------------------------------------
# Корректный файл
# ---------------------------------------------------------------------------

def test_parse_valid_recipe():
    r = recipes.parse_recipe(VALID_RECIPE)
    assert r is not None
    assert r["id"] == "r001"
    assert r["title"] == "Тестовый рецепт"
    assert r["servings"] == 2
    assert r["minutes"] == 10
    assert r["cuisine"] == "русская"
    assert r["tags"] == ["обед"]
    assert r["allergens"] == ["gluten"]
    assert len(r["ingredients"]) == 2
    assert r["steps"] == ["Смешайте всё.", "Готовьте 10 минут."]
    # Замены нормализованы
    flour = r["ingredients"][0]
    assert flour["name"] == "Мука"
    assert flour["substitutes"][0]["name"] == "Безглютеновая мука"
    assert flour["substitutes"][0]["allergens"] == []


# ---------------------------------------------------------------------------
# Битые файлы
# ---------------------------------------------------------------------------

def test_parse_no_front_matter_returns_none():
    assert recipes.parse_recipe("просто текст без метаданных") is None


def test_parse_front_matter_not_a_dict_returns_none():
    bad = "---\n- 1\n- 2\n---\n\n## Рецепт\n1. Шаг.\n"
    assert recipes.parse_recipe(bad) is None


def test_parse_missing_required_field_returns_none():
    bad = VALID_RECIPE.replace("servings: 2\n", "")
    assert recipes.parse_recipe(bad) is None


def test_parse_empty_ingredients_returns_none():
    bad = VALID_RECIPE.replace(
        """ingredients:
  - name: "Мука"
    qty: 100
    unit: "г"
    kcal: 350
    allergens: ["gluten"]
    substitutes:
      - name: "Безглютеновая мука"
        kcal: 340
        allergens: []
  - name: "Молоко"
    qty: 200
    unit: "мл"
    kcal: 100
    allergens: ["milk"]
    substitutes:
      - name: "Безлактозное молоко"
        kcal: 95
        allergens: []""",
        "ingredients: []",
    )
    assert recipes.parse_recipe(bad) is None


def test_parse_no_steps_returns_none():
    bad = VALID_RECIPE.replace(
        "1. Смешайте всё.\n2. Готовьте 10 минут.", "")
    assert recipes.parse_recipe(bad) is None


def test_parse_invalid_yaml_returns_none():
    bad = VALID_RECIPE.replace("servings: 2", "servings: [unclosed")
    assert recipes.parse_recipe(bad) is None


# ---------------------------------------------------------------------------
# Аллергены
# ---------------------------------------------------------------------------

def test_parse_unknown_allergen_code_recipe_level_returns_none():
    bad = VALID_RECIPE.replace(
        'allergens: ["gluten"]', 'allergens: ["xyz"]', 1)
    assert recipes.parse_recipe(bad) is None


def test_parse_unknown_allergen_code_ingredient_returns_none():
    # именно ингредиентный уровень — с отступом 4 пробела
    bad = VALID_RECIPE.replace(
        '    allergens: ["gluten"]', '    allergens: ["xyz"]', 1)
    assert recipes.parse_recipe(bad) is None


def test_ingredient_without_allergens_key_gives_none():
    text = """---
id: r100
title: "Без аллергенов"
servings: 1
minutes: 1
ingredients:
  - name: "Вода"
    qty: 100
    unit: "мл"
    kcal: 0
---
## Рецепт
1. Налейте воду.
"""
    r = recipes.parse_recipe(text)
    assert r is not None
    assert r["ingredients"][0]["allergens"] is None


def test_ingredient_allergens_null_gives_none():
    text = """---
id: r101
title: "Неизвестные аллергены"
servings: 1
minutes: 1
ingredients:
  - name: "Загадочный соус"
    qty: 50
    unit: "мл"
    kcal: 100
    allergens: null
---
## Рецепт
1. Полейте соусом.
"""
    r = recipes.parse_recipe(text)
    assert r is not None
    assert r["ingredients"][0]["allergens"] is None


# ---------------------------------------------------------------------------
# Загрузка из каталога
# ---------------------------------------------------------------------------

def test_load_recipes_skips_broken_files(tmp_path, monkeypatch):
    (tmp_path / "good.md").write_text(VALID_RECIPE, encoding="utf-8")
    (tmp_path / "bad.md").write_text("не рецепт", encoding="utf-8")

    monkeypatch.setattr(recipes, "RECIPES_DIR", tmp_path)
    recipes.load_recipes.cache_clear()
    try:
        loaded = recipes.load_recipes()
    finally:
        recipes.load_recipes.cache_clear()

    assert len(loaded) == 1
    assert loaded[0]["id"] == "r001"


def test_load_recipes_empty_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(recipes, "RECIPES_DIR", tmp_path)
    recipes.load_recipes.cache_clear()
    try:
        assert recipes.load_recipes() == []
    finally:
        recipes.load_recipes.cache_clear()
