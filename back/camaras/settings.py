import os
from pathlib import Path

from django.core.management.utils import get_random_secret_key

DATOS = Path(os.environ.get("DATOS", "/datos"))


def _clave():
    archivo = DATOS / "secret_key"
    if not archivo.exists():
        archivo.touch(mode=0o600)
        archivo.write_text(get_random_secret_key())
    return archivo.read_text()


SECRET_KEY = _clave()
DEBUG = False
# Se entra por IP local o por el nombre de Tailscale; Django no está publicado.
ALLOWED_HOSTS = ["*"]
ROOT_URLCONF = "camaras.urls"

INSTALLED_APPS = [
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "camaras",
]
MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]
TEMPLATES = [{
    "BACKEND": "django.template.backends.django.DjangoTemplates",
    "APP_DIRS": True,
    "OPTIONS": {"context_processors": ["django.template.context_processors.request"]},
}]
DATABASES = {"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": DATOS / "db.sqlite3"}}

LOGIN_REDIRECT_URL = "/"
SESSION_COOKIE_AGE = 60 * 60 * 24 * 365  # la tele no debería pedir la contraseña
LANGUAGE_CODE = "es"
USE_TZ = True
TIME_ZONE = "Atlantic/Canary"  # para el horario de detección
