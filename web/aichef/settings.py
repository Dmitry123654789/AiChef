"""Настройки Django; cook лежит в корне репозитория, рядом с web/."""
import os
import sys
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
REPO_ROOT = BASE_DIR.parent

if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

load_dotenv(REPO_ROOT / '.env')

SECRET_KEY = os.getenv('DJANGO_SECRET_KEY', 'dev-insecure-key')
DEBUG = os.getenv('DJANGO_DEBUG', 'True').lower() in ('true', '1', 'yes')
ALLOWED_HOSTS = os.getenv('DJANGO_ALLOWED_HOSTS', 'localhost,127.0.0.1').split(',')

INSTALLED_APPS = [
    'django.contrib.staticfiles',
    'chat.apps.ChatConfig',
    'memory.apps.MemoryConfig',
]

MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
]

ROOT_URLCONF = 'aichef.urls'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [BASE_DIR / 'templates'],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.request',
                'aichef.context.assets',
            ],
        },
    },
]

WSGI_APPLICATION = 'aichef.wsgi.application'

DATABASES = {
    'default': {
        'ENGINE': 'django.db.backends.sqlite3',
        'NAME': BASE_DIR / 'db.sqlite3',
    },
}

LANGUAGE_CODE = 'ru-ru'
TIME_ZONE = 'Europe/Moscow'
USE_I18N = True
USE_TZ = True

STATIC_URL = "/static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
STATICFILES_DIRS = [
    BASE_DIR / "static_dev",
]

DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'

LOG_DIR = REPO_ROOT / 'logs'
LOG_DIR.mkdir(exist_ok=True)
LOGGING = {
    'version': 1,
    'disable_existing_loggers': False,
    'filters': {'tag': {'()': 'cook.logs.TagFilter'}},
    'formatters': {'full': {'()': 'cook.logs.LineFormatter',
                            'format': '%(asctime)s %(levelname)s %(name)s [%(tag)s] %(message)s'}},
    'handlers': {
        'console': {'class': 'logging.StreamHandler', 'filters': ['tag'], 'formatter': 'full'},
        'file': {'class': 'logging.handlers.RotatingFileHandler', 'filename': LOG_DIR / 'aichef.log',
                 'maxBytes': 5_000_000, 'backupCount': 5, 'encoding': 'utf-8', 'delay': True,
                 'filters': ['tag'], 'formatter': 'full'},
    },
    'root': {'handlers': ['console', 'file'], 'level': 'WARNING'},
    'loggers': {
        'django': {'handlers': [], 'level': 'INFO', 'propagate': True},
        'django.server': {'handlers': [], 'level': 'WARNING', 'propagate': True},
        'mcp': {'level': 'CRITICAL'},
        'httpx': {'level': 'WARNING'},
        'cook': {'level': 'INFO'},
        'chat': {'level': 'INFO'},
    },
}
