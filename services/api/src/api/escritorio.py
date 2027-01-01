"""Cadastro do que assina o parecer: a logo do escritório e o CRC de quem aprova."""

import base64

from banco.autenticacao import Acao, PermissaoNegada, pode
from banco.escritorio import (
    TAMANHO_DA_LOGO,
    IdentidadeInvalida,
    Logo,
    gravar_crc,
    gravar_logo,
    obter_identidade,
)
from rest_framework.decorators import api_view
from rest_framework.request import Request
from rest_framework.response import Response

from api.acesso import conexao, usuario_da_sessao
from api.rest import Erro


def em_data_uri(logo: Logo | None) -> str | None:
    return f"data:{logo.tipo};base64,{base64.b64encode(logo.conteudo).decode()}" if logo else None


def _responder(request: Request) -> Response:
    u = usuario_da_sessao(request._request)
    assert u is not None  # IsAuthenticated já barrou quem não entrou
    i = obter_identidade(conexao(request._request), u)
    return Response(
        {
            "nome": i.nome,
            "logo": em_data_uri(i.logo),
            "crc": i.crc,
            "pode_mudar_logo": pode(u.papel, Acao.CONFIGURAR_ESCRITORIO),
            "pode_mudar_crc": pode(u.papel, Acao.APROVAR),
        }
    )


@api_view(["GET"])
def escritorio(request: Request) -> Response:
    return _responder(request)


@api_view(["POST"])
def crc(request: Request) -> Response:
    con, u = conexao(request._request), usuario_da_sessao(request._request)
    assert u is not None
    valor = request.data.get("crc") if isinstance(request.data, dict) else None
    if not isinstance(valor, str):
        raise Erro(422, "Informe o CRC")
    try:
        gravar_crc(con, u, valor)
    except PermissaoNegada:
        raise Erro(403, "Só o contador responsável informa o próprio CRC") from None
    except IdentidadeInvalida as erro:
        raise Erro(422, str(erro)) from None
    con.commit()
    return _responder(request)


@api_view(["POST", "DELETE"])
def logo(request: Request) -> Response:
    con, u = conexao(request._request), usuario_da_sessao(request._request)
    assert u is not None
    conteudo = None
    if request.method == "POST":
        arquivo = request.FILES.get("arquivo")
        if arquivo is None:
            raise Erro(422, "Escolha a imagem da logo")
        conteudo = arquivo.read(TAMANHO_DA_LOGO + 1)
    try:
        gravar_logo(con, u, conteudo)
    except PermissaoNegada:
        raise Erro(403, "Só o administrador e o contador responsável mudam a logo") from None
    except IdentidadeInvalida as erro:
        raise Erro(422, str(erro)) from None
    con.commit()
    return _responder(request)
