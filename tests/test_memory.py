"""Агент «Память»: повторы, замены и перенос памяти в новый чат."""
from cook.agents import memory
from cook.domain import memory_codes, memory_people, memory_preferences

SAVED = {'Молоко': 'непереносимость', 'Количество человек': '3', 'семья': 'нас трое',
         'Свинина': 'не ест'}


def _record(key, value, action='save', replaces=()):
    return {'action': action, 'key': key, 'value': value, 'replaces': list(replaces)}


def test_similar_records_are_not_duplicated(monkeypatch):
    records = [_record('молоко ', 'Непереносимость'),
               _record('количество человек', '4', replaces=['семья', 'нет такой'])]
    monkeypatch.setattr(memory, 'ask_llm', lambda *a, **k: {'preferences': [], 'records': records})
    _, changes = memory.update_memory('нас четверо', (), [], SAVED)
    assert changes == [{'key': 'Количество человек', 'value': '4', 'old': '3',
                        'replaces': {'семья': 'нас трое'}}]


def test_only_saved_record_can_be_deleted():
    changes = memory._changes([_record('свинина', '', 'delete'),
                               _record('Рыба', '', 'delete')], SAVED)
    assert changes == [{'key': 'Свинина', 'value': None, 'old': 'не ест', 'replaces': {}}]


def test_saved_allergy_is_not_offered_again():
    assert memory.allergy_changes({'milk'}, {'Молоко': 'не употреблять'}, []) == []


def test_memory_is_read_by_code():
    assert memory_codes({**SAVED, 'Рыба': 'любит'}) == {'milk'}
    assert memory_people(SAVED) == 3
    assert memory_preferences(SAVED) == ['семья: нас трое', 'Свинина: не ест']
