"""ИИ Судья: проверка текста на промпт-инъекции."""
from cook.schemas import JudgeVerdict


def check_injection(text: str, source: str = 'user') -> JudgeVerdict:
    """Проверяет текст; source: 'user' (сообщение), 'document' (RAG) или 'tool' (ответ MCP)."""
    raise NotImplementedError
