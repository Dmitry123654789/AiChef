"""Общие переменные шаблонов."""
from pathlib import Path

from django.conf import settings


def assets(request):
    """Версия статики: меняется при любом изменении файлов, поэтому кэш браузера не мешает."""
    version = 0
    for root in settings.STATICFILES_DIRS:
        for path in Path(root).rglob('*'):
            if path.is_file():
                version = max(version, path.stat().st_mtime_ns)
    return {'ASSET_VERSION': version}
