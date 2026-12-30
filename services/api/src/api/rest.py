"""Ligação com o Django REST Framework: quem entrou, CSRF e erros com mensagem."""

from banco.autenticacao import Usuario
from django.http import HttpResponse
from rest_framework.authentication import BaseAuthentication, CSRFCheck
from rest_framework.exceptions import APIException, PermissionDenied
from rest_framework.request import Request

from api.acesso import usuario_da_sessao


class Erro(APIException):
    """Erro com mensagem em português que a interface mostra como está."""

    def __init__(self, status: int, mensagem: str) -> None:
        super().__init__(mensagem)
        self.status_code = status


class SessaoAuthentication(BaseAuthentication):
    def authenticate(self, request: Request) -> tuple[Usuario, None] | None:
        usuario = usuario_da_sessao(request._request)
        if usuario is None:
            return None
        exigir_csrf(request)
        return UsuarioDaApi(usuario), None  # type: ignore[return-value]

    def authenticate_header(self, request: Request) -> str:
        return "Sessao"  # faz o DRF responder 401, e não 403, a quem não entrou


class UsuarioDaApi:
    """O que o DRF pede de um usuário, em volta do usuário do banco."""

    is_authenticated = True
    is_active = True

    def __init__(self, usuario: Usuario) -> None:
        self.dados = usuario
        self.pk = usuario.id


def exigir_csrf(request: Request) -> None:
    verificacao = CSRFCheck(lambda _r: HttpResponse())
    verificacao.process_request(request._request)
    if verificacao.process_view(request._request, lambda *_: HttpResponse(), (), {}):
        raise PermissionDenied("A página ficou aberta por muito tempo. Recarregue e tente de novo")
