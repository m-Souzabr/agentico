"""Importar clientes do Domínio: recebe os relatórios, lê sem IA e entrega cada etapa à interface.

O app não entra no Domínio: a pessoa salva os relatórios lá e envia os arquivos aqui.
"""

from datetime import date
from typing import Any
from uuid import UUID

import psycopg
from banco import importacoes
from banco.autenticacao import Usuario
from banco.clientes import ClienteInvalido
from banco.importacoes import (
    ArquivoParaImportar,
    Empresa,
    EmpresaParaImportar,
    Importacao,
    ImportacaoInvalida,
    ImportacaoNaoEncontrada,
    Mes,
)
from leitores import (
    ArquivoInvalido,
    Balancete,
    ExtratoPgdas,
    Faturamento,
    Valor,
    ler_balancete,
    ler_faturamento_pdf,
    ler_pgdas_pdf,
    ler_relacao_de_empresas,
    linhas_do_pdf,
    tipo_do_pdf,
)
from rest_framework import serializers
from rest_framework.decorators import api_view
from rest_framework.request import Request
from rest_framework.response import Response

from api.acesso import conexao
from api.configuracao import configuracao
from api.rest import Erro

MAX_ARQUIVOS = 100
MAX_BYTES_POR_ARQUIVO = 10 * 1024 * 1024
MAX_BYTES = 100 * 1024 * 1024


class MudancaDeEmpresa(serializers.Serializer[Any]):
    escolhida = serializers.BooleanField(required=False, allow_null=True, default=None)
    regime = serializers.CharField(required=False, allow_null=True, default=None, max_length=20)


class LigacaoDeArquivo(serializers.Serializer[Any]):
    cnpj = serializers.CharField(max_length=40)


class RespostaDeConta(serializers.Serializer[Any]):
    empresa_id = serializers.UUIDField()
    codigo = serializers.CharField(max_length=60)
    nome = serializers.CharField(max_length=300)
    resposta = serializers.CharField(max_length=20)


# Do que os leitores entregam para o que o banco guarda


def _valor(v: Valor | None) -> dict[str, Any] | None:
    if v is None:
        return None
    return {"valor": str(v.valor), "origem": v.origem, "aproximado": v.aproximado}


def _do_balancete(nome: str, conteudo: bytes, b: Balancete) -> ArquivoParaImportar:
    if (b.inicio.year, b.inicio.month) != (b.fim.year, b.fim.month):
        raise ArquivoInvalido("O balancete cobre mais de um mês. Emita um por mês no Domínio.")
    return ArquivoParaImportar(
        nome=nome, tipo="balancete", conteudo=conteudo, empresa=b.empresa, cnpj=b.cnpj,
        competencia=date(b.inicio.year, b.inicio.month, 1),
        dados={
            "receita": _valor(b.receita), "compras": _valor(b.compras), "folha": _valor(b.folha),
            "fecha": b.fecha, "avisos": b.avisos[:50],
            "duvidas": [{"codigo": c.codigo, "nome": c.nome, "valor": str(c.credito - c.debito)}
                        for c in b.duvidas],
        },
    )  # fmt: skip


def _do_pgdas(nome: str, conteudo: bytes, e: ExtratoPgdas) -> ArquivoParaImportar:
    folha = e.folhas.get(e.competencia)
    return ArquivoParaImportar(
        nome=nome, tipo="pgdas", conteudo=conteudo, empresa=e.empresa, cnpj=e.cnpj,
        competencia=e.competencia, regime="simples" if e.optante else None,
        dados={
            "receita": {"valor": str(e.receita), "origem": f"{nome}: receita bruta do PA"},
            "folha": None if folha is None else {
                "valor": str(folha), "origem": f"{nome}: folha de {e.competencia:%m/%Y}"},
            "avisos": e.avisos,
            "rbt12": str(e.rbt12),
            "fator_r": None if e.fator_r is None else str(e.fator_r),
            "receitas_anteriores": {m.isoformat(): str(v) for m, v in e.receitas_anteriores.items()},
            "folhas": {m.isoformat(): str(v) for m, v in e.folhas.items()},
            "debitos": {t: str(v) for t, v in e.debitos.items()},
        },
    )  # fmt: skip


def _do_faturamento(nome: str, conteudo: bytes, f: Faturamento) -> ArquivoParaImportar:
    if not f.meses:
        raise ArquivoInvalido("O relatório de faturamento não tem nenhum mês.")
    meses = [m.mes for m in f.meses]
    if len(set(meses)) != len(meses):
        raise ArquivoInvalido("O relatório de faturamento traz o mesmo mês mais de uma vez.")
    return ArquivoParaImportar(
        nome=nome, tipo="faturamento", conteudo=conteudo, empresa=f.empresa, cnpj=f.cnpj,
        competencia=max(meses),
        dados={
            "receitas": {m.mes.isoformat(): {"valor": str(m.total), "origem": f"{nome}: {m.mes:%m/%Y}"}
                         for m in f.meses},
            "avisos": f.avisos,
        },
    )  # fmt: skip


def ler_arquivo(nome: str, conteudo: bytes) -> ArquivoParaImportar:
    if len(conteudo) > MAX_BYTES_POR_ARQUIVO:
        raise ArquivoInvalido("O arquivo passa de 10 MB.")
    if conteudo[:5] == b"%PDF-":
        tipo = tipo_do_pdf(linhas_do_pdf(conteudo))
        if tipo == "pgdas":
            return _do_pgdas(nome, conteudo, ler_pgdas_pdf(conteudo))
        if tipo == "faturamento":
            return _do_faturamento(nome, conteudo, ler_faturamento_pdf(conteudo))
        if tipo is None:
            raise ArquivoInvalido(
                "Não reconheci este PDF. Envie o balancete, o extrato do PGDAS-D ou o relatório de"
                " faturamento."
            )
    return _do_balancete(nome, conteudo, ler_balancete(conteudo, nome))


# O que a interface recebe


def _texto(v: Any) -> str | None:
    return None if v is None else str(v)


def _mes(m: Mes) -> dict[str, Any]:
    return {
        "competencia": m.competencia.isoformat(),
        "receita": _texto(m.receita), "compras": _texto(m.compras), "folha": _texto(m.folha),
        "fecha": m.fecha, "aproximados": m.aproximados, "origens": m.origens, "avisos": m.avisos,
        "duvidas": [{"codigo": d.codigo, "nome": d.nome, "valor": str(d.valor), "resposta": d.resposta}
                    for d in m.duvidas],
    }  # fmt: skip


def _empresa(e: Empresa) -> dict[str, Any]:
    return {
        "id": str(e.id), "cnpj": e.cnpj, "nome": e.nome, "regime": e.regime, "situacao": e.situacao,
        "escolhida": e.escolhida, "ja_na_carteira": e.ja_na_carteira, "entrou_agora": e.entrou_agora,
        "cliente_id": _texto(e.cliente_id), "tem_balancete": e.tem_balancete,
        "meses": [_mes(m) for m in e.meses],
    }  # fmt: skip


def _importacao(i: Importacao | None) -> dict[str, Any] | None:
    if i is None:
        return None
    return {
        "id": str(i.id),
        "estado": i.estado,
        "adicionada_em": i.adicionada_em.isoformat() if i.adicionada_em else None,
        "empresas": [_empresa(e) for e in i.empresas],
        "arquivos": [
            {"id": str(a.id), "nome": a.nome, "tipo": a.tipo, "competencia": a.competencia.isoformat(),
             "empresa_id": _texto(a.empresa_id), "empresa_no_arquivo": a.empresa_no_arquivo}
            for a in i.arquivos
        ],
        "pendencias": i.pendencias,
    }  # fmt: skip


# Rotas


def _quem(request: Request) -> tuple[psycopg.Connection, Usuario]:
    usuario: Usuario = request.user.dados  # type: ignore[union-attr]
    return conexao(request._request), usuario


def _validos(modelo: type[serializers.Serializer[Any]], request: Request) -> dict[str, Any]:
    dados = modelo(data=request.data)
    if not dados.is_valid():
        campo, erros = next(iter(dados.errors.items()))
        raise Erro(422, f"{campo}: {erros[0]}")
    return dict(dados.validated_data)


def _responder(request: Request, importacao_id: UUID, acao: Any, **extra: Any) -> Response:
    """Roda a mudança, confirma e devolve a importação como ficou."""
    con, u = _quem(request)
    try:
        acao(con, u)
        con.commit()
        atual = importacoes.obter_importacao(con, u, importacao_id)
    except ImportacaoNaoEncontrada:
        con.rollback()
        raise Erro(404, "Importação não encontrada") from None
    except (ImportacaoInvalida, ClienteInvalido) as erro:
        con.rollback()
        raise Erro(422, str(erro)) from None
    return Response({"importacao": _importacao(atual), **extra})


@api_view(["GET", "POST"])
def lista(request: Request) -> Response:
    """GET: a importação aberta e a última que entrou (para desfazer). POST: começa ou retoma."""
    con, u = _quem(request)
    if request.method == "POST":
        importacoes.abrir_importacao(con, u)
        con.commit()
    return Response(
        {
            "aberta": _importacao(importacoes.importacao_aberta(con, u)),
            "ultima": _importacao(importacoes.ultima_adicionada(con, u)),
        }
    )


@api_view(["POST"])
def empresas(request: Request, importacao_id: UUID) -> Response:
    arquivo = request.FILES.get("arquivo")
    if arquivo is None:
        raise Erro(422, "Escolha a relação de empresas")
    try:
        relacao = ler_relacao_de_empresas(arquivo.read(MAX_BYTES_POR_ARQUIVO + 1))
    except ArquivoInvalido as erro:
        raise Erro(422, str(erro)) from None
    avisos = list(relacao.avisos)
    novas = [EmpresaParaImportar(e.cnpj, e.nome, e.regime, e.situacao, e.ativa) for e in relacao.empresas]

    def acao(con: psycopg.Connection, u: Usuario) -> None:
        avisos.extend(importacoes.incluir_empresas(con, u, importacao_id, novas))

    return _responder(request, importacao_id, acao, avisos=avisos)


@api_view(["POST"])
def empresa(request: Request, importacao_id: UUID, empresa_id: UUID) -> Response:
    dados = _validos(MudancaDeEmpresa, request)
    return _responder(
        request,
        importacao_id,
        lambda con, u: importacoes.mudar_empresa(con, u, importacao_id, empresa_id, **dados),
    )


@api_view(["POST"])
def arquivos(request: Request, importacao_id: UUID) -> Response:
    """Vários de uma vez. Um arquivo com problema é recusado com o motivo e não barra os outros."""
    enviados = request.FILES.getlist("arquivos")
    if not enviados or len(enviados) > MAX_ARQUIVOS:
        raise Erro(422, f"Envie de 1 a {MAX_ARQUIVOS} arquivos por vez")
    if sum(a.size or 0 for a in enviados) > MAX_BYTES:
        raise Erro(413, "Os arquivos passam de 100 MB no total")
    recusados: list[dict[str, str]] = []

    def acao(con: psycopg.Connection, u: Usuario) -> None:
        importacoes.obter_importacao(con, u, importacao_id)
        for enviado in enviados:
            nome = enviado.name or "sem-nome"
            try:
                lido = ler_arquivo(nome, enviado.read(MAX_BYTES_POR_ARQUIVO + 1))
                importacoes.incluir_arquivo(con, configuracao().armazenamento, u, importacao_id, lido)
                con.commit()
            except (ArquivoInvalido, ImportacaoInvalida) as erro:
                con.rollback()
                recusados.append({"arquivo": nome, "motivo": str(erro)})

    return _responder(request, importacao_id, acao, recusados=recusados)


@api_view(["POST"])
def ligar(request: Request, importacao_id: UUID, arquivo_id: UUID) -> Response:
    cnpj = _validos(LigacaoDeArquivo, request)["cnpj"]
    return _responder(
        request,
        importacao_id,
        lambda con, u: importacoes.ligar_arquivo(con, u, importacao_id, arquivo_id, cnpj),
    )


@api_view(["POST"])
def remover(request: Request, importacao_id: UUID, arquivo_id: UUID) -> Response:
    return _responder(
        request,
        importacao_id,
        lambda con, u: importacoes.remover_arquivo(con, u, importacao_id, arquivo_id),
    )


@api_view(["POST"])
def responder(request: Request, importacao_id: UUID) -> Response:
    dados = _validos(RespostaDeConta, request)
    return _responder(
        request, importacao_id, lambda con, u: importacoes.responder_conta(con, u, importacao_id, **dados)
    )


@api_view(["POST"])
def adicionar(request: Request, importacao_id: UUID) -> Response:
    return _responder(
        request,
        importacao_id,
        lambda con, u: importacoes.adicionar(con, configuracao().armazenamento, u, importacao_id),
    )


@api_view(["POST"])
def desfazer(request: Request, importacao_id: UUID) -> Response:
    return _responder(request, importacao_id, lambda con, u: importacoes.desfazer(con, u, importacao_id))


@api_view(["POST"])
def descartar(request: Request, importacao_id: UUID) -> Response:
    return _responder(request, importacao_id, lambda con, u: importacoes.descartar(con, u, importacao_id))
