"""Этапы и остановка генерации. Хранится в памяти процесса: сервер должен быть один."""
import threading

from chat import ai_bridge
from chat.models import Chat

_lock = threading.Lock()
_jobs = {}


def _job(request_id):
    """Запись о запросе; старые записи вытесняются."""
    if request_id not in _jobs and len(_jobs) >= 200:
        del _jobs[next(iter(_jobs))]
    return _jobs.setdefault(request_id, {'stage': 'profile', 'state': 'running'})


def reporter(request_id):
    """Получатель этапов для cook; после остановки бросает Cancelled."""
    def report(stage):
        """Запоминает этап или прерывает отменённый запрос."""
        with _lock:
            job = _job(request_id)
            if job['state'] == 'cancelled':
                raise ai_bridge.Cancelled
            job['stage'] = stage or job['stage']
    return report


def start(request_id, chat_id, text):
    """Отмечает, что чат ждёт ответа; False, если он уже ждёт ответа на другой запрос."""
    with _lock:
        if any(job.get('chat') == chat_id and job['state'] != 'cancelled' for job in _jobs.values()):
            return False
        _job(request_id).update(chat=chat_id, text=text)
        return True


def release(request_id):
    """Ответ сохранён или отброшен: чат больше не ждёт."""
    with _lock:
        _jobs.get(request_id, {}).pop('chat', None)


def running():
    """Чаты, ждущие ответа: {id чата: (request_id, текст запроса)}."""
    with _lock:
        return {job['chat']: (request_id, job['text']) for request_id, job in _jobs.items()
                if 'chat' in job and job['state'] != 'cancelled'}


def chat_list():
    """Чаты для боковой панели, включая те, где первый ответ ещё готовится."""
    active = running()
    chats = list(Chat.with_requests(active))
    for chat in chats:
        if chat.pk in active and chat.title == 'Новый чат':
            chat.title = active[chat.pk][1][:60]
    return chats


def stage(request_id):
    """Текущий этап запроса или None."""
    with _lock:
        job = _jobs.get(request_id)
        return job and job['stage']


def _finish(request_id, state):
    """Переводит запрос в state, если он ещё не завершён другим исходом."""
    with _lock:
        job = _job(request_id)
        if job['state'] == 'running':
            job['state'] = state
        return job['state'] == state


def cancel(request_id):
    """True, если запрос остановлен; False — результат уже сохраняется."""
    return _finish(request_id, 'cancelled')


def commit(request_id):
    """True, если результат можно сохранять (запрос не остановлен)."""
    return _finish(request_id, 'done')
