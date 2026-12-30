"""Sessão, conexão e isolamento de cada requisição.

A API usa os módulos do `banco` com uma conexão própria por requisição. O painel usa os modelos
do Django, dentro de uma transação limitada ao escritório de quem entrou.
"""

from collections.abc import Callable
from typing import Any, cast

import psycopg
from banco.autenticacao import Usuario, validar_sessao
from django.contrib.auth.middleware import AuthenticationMiddleware
from django.contrib.auth.models import AnonymousUser
from django.db import connection, transaction
from django.http import HttpRequest
from django.http.response import HttpResponseBase
from django.utils.functional import SimpleLazyObject

from api.configuracao import configuracao

CHAVE_DO_TOKEN = "token"
Resposta = Callable[[HttpRequest], HttpResponseBase]


def conexao(request: HttpRequest) -> psycopg.Connection:
    """A conexão desta requisição, com o papel sem privilégios. Quem fecha é o middleware."""
    base: Any = request
    aberta: psycopg.Connection | None = getattr(base, "_agentico_conexao", None)
    if aberta is None:
        aberta = configuracao().conectar()
        base._agentico_conexao = aberta
        aberta.execute("SET ROLE agentico_app")
        aberta.commit()
    return aberta


class ConexaoMiddleware:
    def __init__(self, get_response: Resposta) -> None:
        self.get_response = get_response

    def __call__(self, request: HttpRequest) -> HttpResponseBase:
        try:
            resposta = self.get_response(request)
        finally:
            aberta = getattr(request, "_agentico_conexao", None)
            if aberta is not None:
                aberta.close()
        if request.path.startswith("/api/"):
            resposta.headers.setdefault("Cache-Control", "no-store")
        return resposta


def usuario_da_sessao(request: HttpRequest) -> Usuario | None:
    """Quem está na sessão, conferido no banco uma única vez por requisição."""
    base: Any = request
    if not hasattr(base, "_agentico_usuario"):
        token = request.session.get(CHAVE_DO_TOKEN)
        encontrado = None
        if isinstance(token, str):
            con = conexao(request)
            encontrado = validar_sessao(con, token)
            con.commit()
        base._agentico_usuario = encontrado
    resultado: Usuario | None = base._agentico_usuario
    return resultado


class UsuarioMiddleware(AuthenticationMiddleware):
    """Põe em `request.user` o usuário da sessão do app, para o painel do Django."""

    def process_request(self, request: HttpRequest) -> None:
        def carregar() -> Any:
            from api.painel.models import Usuario as UsuarioDoPainel

            u = usuario_da_sessao(request)
            if u is None:
                return AnonymousUser()
            return UsuarioDoPainel(
                id=u.id, escritorio_id=u.escritorio_id, email=u.email, nome=u.nome, papel=u.papel.value
            )

        request.user = cast(Any, SimpleLazyObject(carregar))


class PainelMiddleware:
    """Todo acesso do painel ao banco roda em uma transação presa ao escritório de quem entrou.

    Os valores valem só nesta transação. Fora dela, a segurança por linha não mostra nada.
    """

    def __init__(self, get_response: Resposta) -> None:
        self.get_response = get_response

    def __call__(self, request: HttpRequest) -> HttpResponseBase:
        if not request.path.startswith("/admin"):
            return self.get_response(request)
        usuario = usuario_da_sessao(request)
        if usuario is None:
            return self.get_response(request)
        with transaction.atomic():
            with connection.cursor() as cursor:
                cursor.execute(
                    "SELECT set_config('app.escritorio_id', %s, true),"
                    " set_config('app.cliente_id', '', true)",
                    [str(usuario.escritorio_id)],
                )
            resposta = self.get_response(request)
            if resposta.status_code >= 500:
                transaction.set_rollback(True)
        return resposta
