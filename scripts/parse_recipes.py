"""Парсер рецептов с russianfood.com -> data/recipes/*.md"""

from __future__ import annotations

import logging
import re
import sys
from pathlib import Path
from urllib.request import Request, urlopen

import yaml
from recipe_scrapers import scrape_html

from cook.config import ALLERGENS, RECIPES_DIR
from cook.recipes import load_recipes


logger = logging.getLogger('scripts.parse_recipe')


HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120 Safari/537.36"
    )
}

# транслитерация
TRANSLIT = {
    "а": "a", "б": "b", "в": "v", "г": "g", "д": "d", "е": "e", "ё": "yo",
    "ж": "zh", "з": "z", "и": "i", "й": "y", "к": "k", "л": "l", "м": "m",
    "н": "n", "о": "o", "п": "p", "р": "r", "с": "s", "т": "t", "у": "u",
    "ф": "f", "х": "kh", "ц": "ts", "ч": "ch", "ш": "sh", "щ": "shch",
    "ъ": "", "ы": "y", "ь": "", "э": "e", "ю": "yu", "я": "ya",
}

ING_RE = re.compile(r"^(?P<name>.+?)\s*[-–—]\s*(?P<rest>.+)$")
QTY_RE = re.compile(
    r"^(?P<qty>\d+(?:[.,]\d+)?(?:\s*[-–]\s*\d+(?:[.,]\d+)?)?)\s*(?P<unit>.*)$"
)


def transliterate(text: str) -> str:
    """Транслитерирует текст в латиницу для формирования slug имени файла. """
    out: list[str] = []
    for ch in text.lower():
        if ch in TRANSLIT:
            out.append(TRANSLIT[ch])
        elif ch.isalnum():
            out.append(ch)
        else:
            out.append("_")
    slug = re.sub(r"_+", "_", "".join(out)).strip("_")
    return slug or "recipe"


def detect_allergens(names: list[str]) -> list[str] | None:
    """Проверяет имена ингредиентов на вхождение русских слов из ALLERGENS."""
    haystack = " | ".join(n.lower() for n in names if n)
    found = [key for key, word in ALLERGENS.items() if word.lower() in haystack]
    return found or None


def parse_ingredient(raw: str) -> dict:
    """Разбирает строку ингредиента на имя, количество и единицу измерения. """
    raw = raw.strip()
    empty = {"name": raw, "qty": 0, "unit": "", "kcal": 0, "allergens": None}

    m = ING_RE.match(raw)
    if not m:
        return empty

    name = m.group("name").strip()
    rest = m.group("rest").strip()

    m2 = QTY_RE.match(rest)
    if not m2:
        return {"name": name, "qty": 0, "unit": rest or "",
                "kcal": 0, "allergens": None}

    qty_raw = m2.group("qty").replace(",", ".")
    qty: float | int | str = qty_raw
    if "-" not in qty_raw and "–" not in qty_raw:
        try:
            f = float(qty_raw)
            qty = int(f) if f.is_integer() else f
        except ValueError:
            pass

    unit = m2.group("unit").strip() or None
    return {"name": name, "qty": qty, "unit": unit, "kcal": 0, "allergens": None}


# --- загрузка и парсинг одного рецепта ----------------------------------------
def fetch_html(url: str) -> str:
    """Загружает HTML-страницу по URL с браузерным User-Agent. """
    req = Request(url, headers=HEADERS)
    with urlopen(req) as resp:
        raw = resp.read()
    try:
        return raw.decode("windows-1251")
    except UnicodeDecodeError:
        return raw.decode("utf-8", errors="replace")


def parse_recipe(url: str) -> dict:
    """Парсит страницу рецепта и возвращает нормализованный словарь."""
    html = fetch_html(url)
    scraper = scrape_html(html, org_url=url)
    data = scraper.to_json()

    ingredients_raw: list[str] = data.get("ingredients") or []
    instructions_list: list[str] = data.get("instructions_list") or []
    instructions: str = data.get("instructions") or ""

    if not ingredients_raw:
        raise ValueError("поле 'ingredients' пустое — не удалось спарсить ингредиенты")

    if not instructions_list and not instructions:
        raise ValueError(
            "поля 'instructions'/'instructions_list' пустые — "
            "не удалось спарсить инструкции"
        )

    if not instructions_list and instructions:
        instructions_list = [s.strip() for s in instructions.split("\n") if s.strip()]

    ingredients = [parse_ingredient(s) for s in ingredients_raw]
    for ing in ingredients:
        ing["allergens"] = detect_allergens([ing["name"]])

    recipe_allergens = detect_allergens([i["name"] for i in ingredients])

    servings = None
    yields = data.get("yields")
    if yields:
        m = re.search(r"\d+", str(yields))
        if m:
            servings = int(m.group())

    minutes = data.get("total_time") or data.get("cook_time")
    try:
        minutes = int(minutes) if minutes is not None else None
    except (TypeError, ValueError):
        minutes = None

    body = "## Рецепт\n" + "\n".join(
        f"{i}. {step}" for i, step in enumerate(instructions_list, 1)
    )

    return {
        "id": None,  # заполним при сохранении
        "title": data.get("title") or "",
        "source_url": data.get("canonical_url") or url,
        "cuisine": None,
        "servings": servings,
        "minutes": minutes,
        "allergens": recipe_allergens,
        "tags": [],
        "ingredients": ingredients,
        "body": body,
    }


def save_recipe(recipe: dict, path: Path) -> None:
    """Сохраняет рецепт в Markdown-файл с YAML-фронтматтером. """
    front = {k: v for k, v in recipe.items() if k != "body"}
    content = (
        "---\n"
        + yaml.safe_dump(front, allow_unicode=True, sort_keys=False,
                         default_flow_style=False)
        + "---\n\n"
        + recipe["body"]
        + "\n"
    )
    path.write_text(content, encoding="utf-8")


def parse_and_save(url: str) -> Path | None:
    """Парсит рецепт по URL и сохраняет его в data/recipes.

    Присваивает id вида "rNNN", формирует slug из названия и пропускает
    файл, если он уже существует. Ошибки парсинга/загрузки логируются"""
    try:
        recipe = parse_recipe(url)
    except ValueError as e:
        logger.error("%s: %s", url, e)
        return None
    except Exception as e:
        logger.error("%s: ошибка загрузки/парсинга — %s: %s",
                     url, type(e).__name__, e)
        return None

    # id = количество уже сохранённых + 1
    recipe["id"] = f"r{len(load_recipes()) + 1:03d}"

    RECIPES_DIR.mkdir(parents=True, exist_ok=True)
    slug = transliterate(recipe["title"])
    path = RECIPES_DIR / f"{slug}.md"

    if path.exists():
        logger.warning("Файл уже существует, пропускаю: %s", path)
        return None

    save_recipe(recipe, path)
    logger.info("Сохранён: %s", path)
    return path


def parse_recipes(urls: list[str]) -> list[Path]:
    """Батч-обёртка: идёт по списку, не падает из-за одного плохого URL. """
    saved: list[Path] = []
    for url in urls:
        p = parse_and_save(url)
        if p:
            saved.append(p)
    return saved


if __name__ == "__main__":
    logging.basicConfig(
        level=logging.INFO,
        format="%(levelname)s %(name)s: %(message)s",
    )
    urls = sys.argv[1:]
    parse_recipes(urls)