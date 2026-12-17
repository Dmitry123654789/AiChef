"""Ручная проверка RAG-поиска по рецептам.

Прогоняет набор тест-запросов через cook.rag.search_recipe и печатает
результат в виде Markdown-таблицы:

    id | вопрос | результат поиска (title) | banned | score

Каждому вопросу присвоен id:
    А1..А9 — ответ ЕСТЬ в корпусе;
    Б1..Б6 — ответа НЕТ в корпусе;
    С1..С4 — ответ с ограничением по аллергенам (banned).

Запуск (нужен собранный индекс data/index/recipes.json и ключи Yandex в .env):
    python -m scripts.check_rag
"""
from cook.rag import search_recipe


LIMIT = 5

_EMPTY = "—"


CASES = [
    ("А1", "как приготовить борщ", ()),
    ("А2", "хочу поесть плов", ()),
    ("А3", "как сделать карбонару", ()),
    ("А4", "расскажи рецепт паннакоты", ()),
    ("А5", "что приготовить из фарша", ()),
    ("А6", "хочу на ужин что-нибудь мясное", ()),
    ("А7", "как сварить суп", ()),
    ("А8", "хочу сладкое на десерт", ()),
    ("А9", "расскажи рецепт блинчиков", ()),

    ("Б1", "хочу поесть суши", ()),
    ("Б2", "как сделать пасту болоньезе", ()),
    ("Б3", "хочу борщ из щавеля", ()),
    ("Б4", "рецепт ризотто", ()),
    ("Б5", "как приготовить фондю", ()),
    ("Б6", "хочу поесть устрицы", ()),

    ("С1", "как приготовить борщ", ("milk",)),
    ("С2", "хочу поесть", ("gluten",)),
    ("С3", "расскажи рецепт паннакоты", ("milk",)),
    ("С4", "что приготовить на десерт", ("milk", "eggs")),
]


def _cell(value) -> str:
    """Экранирует символ '|' и переносы строк в ячейке Markdown-таблицы."""
    return str(value).replace("|", "\\|").replace("\n", " ")


def print_table(cases) -> None:
    """Печатает Markdown-таблицу: одна строка на каждый найденный рецепт."""
    print("| id | вопрос | результат поиска (title) | banned | score |")
    print("| --- | --- | --- | --- | --- |")

    for qid, query, banned in cases:
        banned_str = ", ".join(banned) if banned else _EMPTY
        hits = search_recipe(query, banned, limit=LIMIT)

        if not hits:
            print(
                f"| {_cell(qid)} "
                f"| {_cell(query)} "
                f"| (нет результатов) "
                f"| {_cell(banned_str)} "
                f"| {_EMPTY} |"
            )
            continue

        for hit in hits:
            print(
                f"| {_cell(qid)} "
                f"| {_cell(query)} "
                f"| {_cell(hit['title'])} "
                f"| {_cell(banned_str)} "
                f"| {hit['score']} |"
            )


def main() -> None:
    print_table(CASES)


if __name__ == "__main__":
    main()
