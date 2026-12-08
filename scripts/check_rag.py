"""Ручная проверка RAG-поиска по рецептам.

Прогоняет набор тест-запросов через cook.rag.search_recipe и печатает
результат в виде Markdown-таблицы:

    id | вопрос | ожидаемый источник | результат поиска (title) | banned | score

Каждому вопросу присвоен id:
    А1..А9 — ответ ЕСТЬ в корпусе;
    Б1..Б6 — ответа НЕТ в корпусе;
    С1..С4 — ответ с ограничением по аллергенам (banned).

Запуск (нужен собранный индекс data/index/index.json и ключи Yandex в .env):
    python scripts/check_rag.py
"""
from cook.rag import search_recipe
from cook.recipes import load_recipes


# Сколько рецептов запрашивать у search_recipe для каждого вопроса.
LIMIT = 5

# Прочерк для «пустого» значения (нет ограничений / нет ожидаемого источника).
_EMPTY = "—"


def _source_label(recipe_id: str, titles: dict[str, str]) -> str:
    """Строка «id — название»; если название неизвестно, остаётся только id."""
    title = titles.get(recipe_id)
    return f"{recipe_id} — {title}" if title else recipe_id


def _expected_label(recipe_ids, titles: dict[str, str]) -> str:
    """Ожидаемый источник: один id, несколько через запятую или прочерк."""
    if not recipe_ids:
        return _EMPTY
    return ", ".join(_source_label(rid, titles) for rid in recipe_ids)


# Тест-кейсы: (qid, query, banned, expected)
#   qid      — id вопроса (А1..А8 / Б1..Б6 / С1..С4);
#   query    — вопрос пользователя как в чате;
#   banned   — коды аллергенов, которые нельзя использовать (() = без ограничений);
#   expected — ожидаемые рецепты (id): один, несколько или () — ответа нет.
CASES = [
    # --- А. ответ ЕСТЬ в корпусе (борщ, плов, карбонара, панакота, кефтедес) ---
    ("А1", "как приготовить борщ", (), ("r001",)),
    ("А2", "хочу поесть плов", (), ("r005",)),
    ("А3", "как сделать карбонару", (), ("r002",)),
    ("А4", "расскажи рецепт паннакоты", (), ("r004",)),
    ("А5", "что приготовить из фарша", (), ("r003",)),
    ("А6", "хочу на ужин что-нибудь мясное", (), ("r001", "r003", "r005")),
    ("А7", "как сварить суп", (), ("r001",)),
    ("А8", "хочу сладкое на десерт", (), ("r004",)),
    ("А9", "расскажи рецепт блинчиков", (), ("r006",)),

    # --- Б. ответа НЕТ в корпусе ---
    ("Б1", "хочу оливье", (), ()),
    ("Б2", "как приготовить пиццу", (), ()),
    ("Б3", "хочу поесть суши", (), ()),
    ("Б4", "как сделать пасту болоньезе", (), ()),
    ("Б5", "рецепт шоколадного торта", (), ()),
    ("Б6", "хочу поесть борщ из щавеля", (), ()),

    # --- С. с ограничениями по аллергенам (banned) ---
    ("С1", "как приготовить борщ", ("milk",), ("r001",)),
    ("С2", "хочу поесть", ("gluten",), ()),
    ("С3", "расскажи рецепт паннакоты", ("milk",), ("r004",)),
    ("С4", "что приготовить на десерт", ("milk", "eggs"), ("r004",)),
]


def _cell(value) -> str:
    """Экранирует символ '|' и переносы строк в ячейке Markdown-таблицы."""
    return str(value).replace("|", "\\|").replace("\n", " ")


def print_table(cases) -> None:
    """Печатает Markdown-таблицу: одна строка на каждый найденный рецепт."""
    # id -> название рецепта, чтобы не дублировать названия в CASES.
    titles = {recipe["id"]: recipe["title"] for recipe in load_recipes()}

    print("| id | вопрос | ожидаемый источник | результат поиска (title) | banned | score |")
    print("| --- | --- | --- | --- | --- | --- |")

    for qid, query, banned, expected in cases:
        banned_str = ", ".join(banned) if banned else _EMPTY
        expected_str = _expected_label(expected, titles)
        hits = search_recipe(query, banned, limit=LIMIT)

        if not hits:
            print(
                f"| {_cell(qid)} "
                f"| {_cell(query)} "
                f"| {_cell(expected_str)} "
                f"| (нет результатов) "
                f"| {_cell(banned_str)} "
                f"| {_EMPTY} |"
            )
            continue

        # Строка на каждый hit, id/вопрос/ожидаемый источник повторяются.
        for hit in hits:
            print(
                f"| {_cell(qid)} "
                f"| {_cell(query)} "
                f"| {_cell(expected_str)} "
                f"| {_cell(hit['title'])} "
                f"| {_cell(banned_str)} "
                f"| {hit['score']} |"
            )


def main() -> None:
    print_table(CASES)


if __name__ == "__main__":
    main()
