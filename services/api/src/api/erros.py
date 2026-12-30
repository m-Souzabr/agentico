"""Formato único dos erros da API: `{"detail": "mensagem"}`.

Fica separado de `rest.py` porque o DRF importa a classe de login antes de `rest_framework.views`.
"""

from typing import Any

from banco.autenticacao import PermissaoNegada
from django.core.exceptions import TooManyFilesSent
from rest_framework.response import Response
from rest_framework.views import exception_handler


def tratar_erro(erro: Exception, contexto: dict[str, Any]) -> Response | None:
    if isinstance(erro, PermissaoNegada):
        return Response({"detail": str(erro)}, status=403)
    if isinstance(erro, TooManyFilesSent):
        return Response({"detail": "Arquivos demais em um único envio"}, status=422)
    return exception_handler(erro, contexto)
