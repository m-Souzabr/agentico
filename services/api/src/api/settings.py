"""Configuração do Django. Tudo que muda entre ambientes vem de variáveis de ambiente."""

import os
from pathlib import Path
from typing import Any

from banco.ambiente import Ambiente, AmbienteInseguro, ambiente_atual, url_do_banco
from psycopg.conninfo import conninfo_to_dict

PRODUCAO = ambiente_atual() is Ambiente.PRODUCAO


def _lista(nome: str, padrao: str = "") -> list[str]:
    return [v.strip() for v in os.environ.get(nome, padrao).split(",") if v.strip()]


def _obrigatoria_em_producao(nome: str, padrao: str) -> str:
    valor = os.environ.get(nome, "")
    if not valor and PRODUCAO:
        raise AmbienteInseguro(f"{nome} é obrigatória em produção")
    return valor or padrao


SECRET_KEY = _obrigatoria_em_producao("AGENTICO_CHAVE_SECRETA", "so-para-desenvolvimento-local")
# Endereços do app, separados por vírgula, sem https://
ALLOWED_HOSTS = [
    h.strip()
    for h in _obrigatoria_em_producao("AGENTICO_ENDERECOS", "localhost,127.0.0.1,testserver").split(",")
]
if PRODUCAO:
    ALLOWED_HOSTS.append("healthcheck.railway.app")  # quem confere /api/saude ao publicar
DEBUG = False  # a página de erro do Django mostraria dados internos

INSTALLED_APPS = [
    "api.painel",  # antes do admin e do núcleo: troca o `migrate`
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "rest_framework",
]
MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "api.acesso.ConexaoMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "api.acesso.UsuarioMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "api.acesso.PainelMiddleware",
]
ROOT_URLCONF = "api.urls"
ASGI_APPLICATION = "api.asgi.application"
TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [Path(__file__).parent / "modelos"],
        "APP_DIRS": True,
        "OPTIONS": {
            "libraries": {"parecer": "api.parecer_tags"},
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ]
        },
    }
]


def _banco() -> dict[str, Any]:
    """O Django usa a mesma URL do app e sempre assume o papel sem privilégios.

    Sem escritório definido na transação, a segurança por linha não devolve nenhuma linha.
    """
    partes = conninfo_to_dict(url_do_banco(os.environ)) if os.environ.get("AGENTICO_DATABASE_URL") else {}
    nome = partes.pop("dbname", "") or "agentico_dev"
    return {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": nome,
        "OPTIONS": {**partes, "assume_role": "agentico_app"},
    }


DATABASES = {"default": _banco()}
DEFAULT_AUTO_FIELD = "django.db.models.AutoField"

# Uma única sessão para o app e o painel. O cookie só leva o token de `banco.autenticacao`,
# que guarda o hash, a validade de 12 horas e o encerramento no banco.
AUTH_USER_MODEL = "painel.Usuario"
AUTHENTICATION_BACKENDS: list[str] = []
SESSION_ENGINE = "django.contrib.sessions.backends.signed_cookies"
SESSION_COOKIE_NAME = "agentico_sessao"
SESSION_COOKIE_AGE = 60 * 60 * 12
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
SESSION_COOKIE_SECURE = PRODUCAO
CSRF_COOKIE_SECURE = PRODUCAO
CSRF_FAILURE_VIEW = "api.views.csrf_recusado"
MESSAGE_STORAGE = "django.contrib.messages.storage.session.SessionStorage"
if PRODUCAO:
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
    SECURE_HSTS_SECONDS = 60 * 60 * 24 * 30

REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": ["api.rest.SessaoAuthentication"],
    "DEFAULT_PERMISSION_CLASSES": ["rest_framework.permissions.IsAuthenticated"],
    "DEFAULT_RENDERER_CLASSES": ["rest_framework.renderers.JSONRenderer"],
    "DEFAULT_PARSER_CLASSES": [
        "rest_framework.parsers.JSONParser",
        "rest_framework.parsers.MultiPartParser",
    ],
    "EXCEPTION_HANDLER": "api.erros.tratar_erro",
}
# A visão recusa a partir de 201 com uma mensagem clara; este é o limite do próprio leitor.
DATA_UPLOAD_MAX_NUMBER_FILES = 201

LANGUAGE_CODE = "pt-br"
TIME_ZONE = "America/Sao_Paulo"
USE_TZ = True

STATIC_URL = "/static/"
WHITENOISE_USE_FINDERS = True  # arquivos do painel direto do pacote, sem collectstatic
# Interface montada pelo Vite (`npm run build`). Em desenvolvimento quem serve é o próprio Vite.
PASTA_DA_INTERFACE = Path(
    os.environ.get("AGENTICO_INTERFACE_DIR", Path(__file__).parents[4] / "apps" / "web" / "dist")
)
if PASTA_DA_INTERFACE.is_dir():
    WHITENOISE_ROOT = PASTA_DA_INTERFACE
WHITENOISE_IMMUTABLE_FILE_TEST = r"^/assets/.+$"  # o Vite põe o hash do conteúdo no nome

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "handlers": {"console": {"class": "logging.StreamHandler"}},
    "loggers": {"django": {"handlers": ["console"], "level": "WARNING", "propagate": False}},
}
