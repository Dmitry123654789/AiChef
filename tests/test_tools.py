"""Инструмент советов и его вызов моделью."""
from types import SimpleNamespace

import pytest

from cook import llm, tools


def test_advice_has_source_and_section(monkeypatch):
    hit = SimpleNamespace(doc_title='Овощи', section='Жарка', subsection='', text='совет')
    monkeypatch.setattr(tools, 'search_advice', lambda *a, **k: [hit])
    assert tools.execute_search_advice({'query': 'лук'}) == {
        'advices': [{'source': 'Овощи', 'section': 'Жарка', 'text': 'совет'}]}
    for bad in ({}, {'query': ' '}, {'query': 'лук', 'x': 1}):
        with pytest.raises(ValueError):
            tools.execute_search_advice(bad)


@pytest.mark.parametrize('fails', [False, True])
def test_model_calls_tool_once_and_gets_result(monkeypatch, fails):
    def run(arguments):
        if fails:
            raise RuntimeError('нет индекса')
        return arguments

    call = SimpleNamespace(id='1', model_dump=lambda: {'id': '1'},
                           function=SimpleNamespace(name='search_advice', arguments='{"query": "q"}'))
    replies = iter([SimpleNamespace(content=None, tool_calls=[call]),
                    SimpleNamespace(content='ответ', tool_calls=None)])
    sent = []

    def create(**kwargs):
        sent.append(dict(kwargs))
        choice = SimpleNamespace(finish_reason='stop', message=next(replies))
        return SimpleNamespace(usage=None, choices=[choice])

    client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
    monkeypatch.setattr(llm, 'build_client', lambda: SimpleNamespace(with_options=lambda **kw: client))
    llm.reset_usage()
    assert llm.ask_llm('s', 'u', agent='reply', tools=[(tools.SEARCH_ADVICE_TOOL, run)]) == 'ответ'
    assert 'tools' in sent[0] and 'tools' not in sent[1]
    assert ('недоступен' if fails else '"query"') in sent[1]['messages'][-1]['content']
