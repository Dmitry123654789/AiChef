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
from cook.recipes import parse_recipe as parse_recipe_yaml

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

ING_RE = re.compile(r"^(?P<name>.+?)\s+[-–—−‐‑‒―]\s+(?P<rest>.+)$")
QTY_RE = re.compile(
    r"^(?P<qty>\d+(?:[.,]\d+)?(?:\s*[-–]\s*\d+(?:[.,]\d+)?)?)\s*(?P<unit>.*)$"
)
_ID_RE = re.compile(r"^r(\d+)$")

# извлечение порций и времени из HTML, 
# так как recipe_scrapers их не возвращает
_HOURS_RE = re.compile(r"(\d+)\s*час", re.IGNORECASE)
_MINS_RE = re.compile(r"(\d+)\s*мин", re.IGNORECASE)
# russianfood: "50 мин (ваши 20 мин)" / "1 час (ваши 30 мин)" —
# внешнее значение = общее время, в скобках "ваши" = персональное
_VASHI_TIME_RE = re.compile(
    r"(\d+\s*(?:час\w*|мин\w*)(?:\s+\d+\s*(?:час\w*|мин\w*))?)\s*\(\s*ваши\b",
    re.IGNORECASE,
)
_VASHI_INNER_RE = re.compile(r"\(\s*ваши\s+([^)]*)\)", re.IGNORECASE)
# schema.org: totalTime / cookTime в ISO 8601 (PT1H30M)
_SCHEMA_TIME_RE = re.compile(
    r'itemprop="(?:total|cook)Time"\s+content="PT(?:(\d+)H)?(?:(\d+)M)?"',
    re.IGNORECASE,
)

SERVINGS = 2  # значение по умолчанию, если не найдем порции
MINUTES = 30  # значение по умолчанию, если не найдем время

def _duration_to_minutes(text: str) -> int | None:
    """Парсит '1 час 30 мин' → 90. Возвращает None, если ничего не нашло.

    Содержимое круглых скобок (например, «(ваши 20 мин)») игнорируется,
    чтобы внешнее и персональное значения не суммировались.
    """
    text = re.sub(r"\([^)]*\)", " ", text)
    total, found = 0, False
    m = _HOURS_RE.search(text)
    if m:
        total += int(m.group(1)) * 60
        found = True
    m = _MINS_RE.search(text)
    if m:
        total += int(m.group(1))
        found = True
    return total if found else None


def extract_servings_and_minutes(html: str) -> tuple[int | None, int | None]:
    """Извлекает (порции, минуты) из HTML-страницы russianfood.

    Порядок поиска:
      порции  — "Продукты (на N ...)" → "N порций";
      время   — schema.org (totalTime/cookTime) → "X (ваши Y)" →
                "Время приготовления: ...".
    Возвращает None для того, что найти не удалось.
    """
    servings: int | None = None
    minutes: int | None = None

    # 1) время из schema.org
    m = _SCHEMA_TIME_RE.search(html)
    if m:
        h, mi = int(m.group(1) or 0), int(m.group(2) or 0)
        if h or mi:
            minutes = h * 60 + mi

    # 2) чистим теги — для текстовых шаблонов
    text = re.sub(r"<[^>]+>", " ", html)
    text = re.sub(r"&nbsp;?", " ", text)
    text = re.sub(r"\s+", " ", text)

    # 3) порции
    m = re.search(r"Продукты\s*\(на\s*(\d+)", text, re.IGNORECASE)
    if m:
        servings = int(m.group(1))
    else:
        m = re.search(r"(\d+)\s*порци[йя]", text, re.IGNORECASE)
        if m:
            servings = int(m.group(1))

    # 4) время из текста (если schema.org не сработал)
    if minutes is None:
        # 4a) бейдж "50 мин (ваши 20 мин)" / "1 час (ваши 30 мин)":
        #     приоритет — внешнее значение, иначе значение из скобок "ваши"
        m = _VASHI_TIME_RE.search(text)
        if m:
            minutes = _duration_to_minutes(m.group(1))
        if minutes is None:
            m = _VASHI_INNER_RE.search(text)
            if m:
                minutes = _duration_to_minutes(m.group(1))

        # 4b) явные подписи "Время приготовления: ..."
        if minutes is None:
            for pat in (
                r"Время\s+приготовления[:\s]*([^.]{1,60})",
                r"Время[:\s]+([^.]{1,40}?мин[^.]{0,20})",
            ):
                m = re.search(pat, text, re.IGNORECASE)
                if m:
                    minutes = _duration_to_minutes(m.group(1))
                    if minutes is not None:
                        break

    return servings, minutes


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


def _max_recipe_number(folder: Path) -> int:
    """Максимальный числовой суффикс среди id вида rNNN в папке (0, если нет)."""
    if not folder.is_dir():
        return 0
    max_n = 0
    for path in folder.glob("*.md"):
        try:
            text = path.read_text(encoding="utf-8")
        except OSError:
            continue
        meta = parse_recipe_yaml(text)
        if not isinstance(meta, dict):
            continue
        rid = meta.get("id")
        if isinstance(rid, str):
            mm = _ID_RE.match(rid)
            if mm:
                n = int(mm.group(1))
                if n > max_n:
                    max_n = n
    return max_n


def next_recipe_id(folder: Path) -> str:
    """Следующий id вида rNNN = max(существующих) + 1."""
    return f"r{_max_recipe_number(folder) + 1:03d}"

def detect_allergens(names: list[str]) -> list[str] | None:
    """Проверяет имена ингредиентов на вхождение русских слов из ALLERGENS."""
    haystack = " | ".join(n.lower() for n in names if n)
    found = [key for key, word in ALLERGENS.items() if word.lower() in haystack]
    return found or []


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
    if "-" in qty_raw or "–" in qty_raw:
        # диапазон вида "250-320" -> берём максимальное значение
        candidates = []
        for part in re.split(r"\s*[-–]\s*", qty_raw):
            try:
                candidates.append(float(part))
            except ValueError:
                pass
        value = max(candidates) if candidates else None
    else:
        try:
            value = float(qty_raw)
        except ValueError:
            value = None

    qty: float | int | str
    if value is None:
        qty = qty_raw
    else:
        qty = int(value) if value.is_integer() else value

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

    servings: int | None = None
    yields = data.get("yields")
    if yields:
        m = re.search(r"\d+", str(yields))
        if m:
            servings = int(m.group())

    # --- время: scraper → HTML → дефолт ---
    minutes: int | None = None
    raw_minutes = data.get("total_time") or data.get("cook_time")
    if raw_minutes:
        try:
            minutes = int(raw_minutes)
        except (TypeError, ValueError):
            minutes = None

    # fallback: регулярки по HTML (порции/время)
    if servings is None or minutes is None:
        html_servings, html_minutes = extract_servings_and_minutes(html)
        if servings is None:
            servings = html_servings
        if minutes is None:
            minutes = html_minutes

    if servings is None:
        logger.warning(
            "Не удалось найти порции для %s — использую %d", url, SERVINGS
        )
        servings = SERVINGS

    if minutes is None:
        logger.warning(
            "Не удалось найти время для %s — использую %d мин", url, MINUTES
        )
        minutes = MINUTES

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
        "photo_url": data.get("image") or "",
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
    recipe["id"] = next_recipe_id(RECIPES_DIR)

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
    recipes_urls = []
    urls = sys.argv[1:] or recipes_urls
    parse_recipes(urls)
