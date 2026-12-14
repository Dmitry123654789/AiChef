"""Инструменты агентов: схема для LLM и исполнение; их же отдаёт cook/mcp_server.py."""
from __future__ import annotations

from cook.rag_advices import search_advice

SEARCH_ADVICE_TOOL = {
    "type": "function",
    "function": {
        "name": "search_advice",
        "description": "Ищет советы по готовке (выпечка, мясо и рыба, овощи): почему "
        "не получилось блюдо и как это исправить. Вызывай на вопросы о технике "
        "приготовления; не выдумывай советы сам.",
        "parameters": {
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": "Вопрос пользователя, например 'почему опадает бисквит'",
                },
            },
            "required": ["query"],
            "additionalProperties": False,
        },
    },
}


def execute_search_advice(tool_input: dict) -> dict:
    """Три ближайших совета с источником и разделом; пустой список — в базе ответа нет."""
    if not isinstance(tool_input, dict) or tool_input.keys() - {"query"}:
        raise ValueError("Неверные аргументы поиска советов")
    query = tool_input.get("query")
    if not isinstance(query, str) or not query.strip():
        raise ValueError("Нужен непустой вопрос")
    return {
        "advices": [
            {"source": h.doc_title, "section": f"{h.section} / {h.subsection}".rstrip(" /"),
             "text": h.text}
            for h in search_advice(query, limit=3)
        ]
    }


ADVICE_TOOLS = ((SEARCH_ADVICE_TOOL, execute_search_advice),)
