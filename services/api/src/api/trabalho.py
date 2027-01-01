"""Rotas do trabalho do contador: análise da carteira, tarefas, checklist, orientações e notícias."""

from datetime import date
from typing import Any
from uuid import UUID

import psycopg
from banco import abrir_sessao
from banco import tarefas as banco_tarefas
from banco.autenticacao import Usuario
from banco.clientes import obter_cliente
from banco.diagnostico import clientes as clientes_da_carteira
from banco.noticias import listar_noticias
from banco.tarefas import NovaTarefa, Tarefa, TarefaInvalida
from rest_framework import serializers
from rest_framework.decorators import api_view
from rest_framework.request import Request
from rest_framework.response import Response

from api.acesso import conexao
from api.analise import analisar_carteira, analisar_cliente
from api.configuracao import configuracao
from api.monitoramento import afetados, monitorar
from api.rest import Erro


class TarefaNova(serializers.Serializer[Any]):
    titulo = serializers.CharField(max_length=300)
    tipo = serializers.CharField(required=False, default="outra")
    cliente_id = serializers.UUIDField(required=False, allow_null=True, default=None)
    detalhe = serializers.CharField(required=False, allow_blank=True, default="", max_length=4000)
    prazo = serializers.DateField(required=False, allow_null=True, default=None)


class MudancaDeTarefa(serializers.Serializer[Any]):
    estado = serializers.CharField(required=False)
    prazo = serializers.DateField(required=False, allow_null=True)


class NovaOrientacao(serializers.Serializer[Any]):
    texto = serializers.CharField(max_length=10000)
    origem = serializers.ChoiceField(choices=["contador", "assistente"], default="contador")


def _validos(modelo: type[serializers.Serializer[Any]], request: Request) -> dict[str, Any]:
    dados = modelo(data=request.data)
    if not dados.is_valid():
        campo, erros = next(iter(dados.errors.items()))
        raise Erro(422, f"{campo}: {erros[0]}")
    return dict(dados.validated_data)


def _eu(request: Request) -> Usuario:
    usuario: Usuario = request.user.dados  # type: ignore[union-attr]
    return usuario


def _exigir_cliente(con: psycopg.Connection, u: Usuario, cliente_id: UUID) -> None:
    if obter_cliente(con, u, cliente_id) is None:
        raise Erro(404, "Cliente não encontrado")


# Análise


@api_view(["GET"])
def analise_da_carteira(request: Request) -> Response:
    con, u = conexao(request._request), _eu(request)
    return Response(analisar_carteira(con, u.escritorio_id, configuracao().hoje()))


@api_view(["GET"])
def analise_do_cliente(request: Request, cliente_id: UUID) -> Response:
    con, u = conexao(request._request), _eu(request)
    _exigir_cliente(con, u, cliente_id)
    return Response(analisar_cliente(con, u.escritorio_id, cliente_id, configuracao().hoje()))


# Tarefas


def _tarefa(t: Tarefa, hoje: date) -> dict[str, Any]:
    return {
        "id": str(t.id), "cliente_id": str(t.cliente_id) if t.cliente_id else None,
        "cliente_nome": t.cliente_nome, "tipo": t.tipo, "titulo": t.titulo, "detalhe": t.detalhe,
        "prazo": t.prazo.isoformat() if t.prazo else None, "estado": t.estado,
        "atrasada": t.estado == "aberta" and t.prazo is not None and t.prazo < hoje,
        "automatica": t.automatica,
        "encerrada_em": t.encerrada_em.isoformat() if t.encerrada_em else None,
        "encerrada_por": t.encerrada_por,
    }  # fmt: skip


@api_view(["GET", "POST"])
def tarefas(request: Request) -> Response:
    """A lista confere antes o que falta em cada cliente e o que saiu na fonte oficial."""
    con, u, hoje = conexao(request._request), _eu(request), configuracao().hoje()
    if request.method == "POST":
        try:
            banco_tarefas.criar(con, u, [NovaTarefa(**_validos(TarefaNova, request))])
        except TarefaInvalida as erro:
            raise Erro(422, str(erro)) from None
        con.commit()
        return Response({"ok": True}, status=201)
    cliente = request.query_params.get("cliente_id")
    try:
        cliente_id = UUID(cliente) if cliente else None
    except ValueError:
        raise Erro(422, "cliente_id: identificador inválido") from None
    monitorar(con, u.escritorio_id, hoje)
    lista = banco_tarefas.listar(con, u, cliente_id)
    con.commit()
    return Response([_tarefa(t, hoje) for t in lista])


@api_view(["POST"])
def tarefa(request: Request, tarefa_id: UUID) -> Response:
    con, u = conexao(request._request), _eu(request)
    dados = _validos(MudancaDeTarefa, request)
    try:
        banco_tarefas.mudar(
            con, u, tarefa_id, estado=dados.get("estado"), prazo=dados.get("prazo"),
            mudar_prazo="prazo" in dados,
        )  # fmt: skip
    except TarefaInvalida as erro:
        raise Erro(422, str(erro)) from None
    con.commit()
    return Response({"ok": True})


@api_view(["POST"])
def checklist(request: Request, cliente_id: UUID) -> Response:
    con, u = conexao(request._request), _eu(request)
    _exigir_cliente(con, u, cliente_id)
    try:
        criadas = banco_tarefas.criar_checklist(con, u, cliente_id)
    except TarefaInvalida as erro:
        raise Erro(422, str(erro)) from None
    con.commit()
    return Response({"criadas": criadas}, status=201)


# Orientações


@api_view(["GET", "POST"])
def orientacoes(request: Request, cliente_id: UUID) -> Response:
    con, u = conexao(request._request), _eu(request)
    _exigir_cliente(con, u, cliente_id)
    if request.method == "POST":
        dados = _validos(NovaOrientacao, request)
        try:
            banco_tarefas.registrar_orientacao(con, u, cliente_id, dados["texto"], dados["origem"])
        except TarefaInvalida as erro:
            raise Erro(422, str(erro)) from None
        con.commit()
        return Response({"ok": True}, status=201)
    return Response(
        [
            {"id": str(o.id), "texto": o.texto, "origem": o.origem, "autor": o.autor,
             "criado_em": o.criado_em.isoformat()}
            for o in banco_tarefas.listar_orientacoes(con, u, cliente_id)
        ]
    )  # fmt: skip


# Notícias


@api_view(["GET"])
def clientes_da_noticia(request: Request, noticia_id: UUID) -> Response:
    con, u = conexao(request._request), _eu(request)
    n = next((n for n in listar_noticias(con) if n.id == noticia_id), None)
    if n is None:
        raise Erro(404, "Notícia não encontrada")
    with abrir_sessao(con, u.escritorio_id):
        carteira = clientes_da_carteira(con)
    return Response(
        [
            {"id": str(a.cliente.id), "nome": a.cliente.nome, "motivos": a.motivos}
            for a in afetados(n, carteira)
        ]
    )
