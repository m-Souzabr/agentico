"""Rotas dos workflows: começar, retomar, responder, rodar etapa e a decisão do contador."""

import logging
from collections.abc import Callable
from functools import wraps
from typing import Any
from uuid import UUID

import psycopg
from banco import diagnostico as dg
from banco import workflows as wf
from banco.autenticacao import Usuario
from rest_framework.decorators import api_view
from rest_framework.request import Request
from rest_framework.response import Response

import api.diagnostico  # noqa: F401  liga as etapas do diagnóstico
from api.acesso import conexao
from api.configuracao import configuracao
from api.rest import Erro

log = logging.getLogger(__name__)


def _traduzir(rota: Callable[..., Response]) -> Callable[..., Response]:
    @wraps(rota)
    def envolvida(request: Request, *args: Any, **kwargs: Any) -> Response:
        con = conexao(request._request)
        try:
            return rota(request, *args, **kwargs)
        except wf.WorkflowNaoEncontrado:
            con.rollback()
            raise Erro(404, "Workflow não encontrado") from None
        except wf.WorkflowInvalido as e:
            con.rollback()
            raise Erro(422, str(e)) from None
        except wf.EstadoIncompativel as e:
            con.rollback()
            raise Erro(409, str(e)) from None

    return envolvida


def _eu(request: Request) -> Usuario:
    usuario: Usuario = request.user.dados  # type: ignore[union-attr]
    return usuario


def _iso(valor: Any) -> str | None:
    return valor.isoformat() if valor else None


def _corpo(request: Request) -> dict[str, Any]:
    dados = request.data
    if not isinstance(dados, dict):
        raise Erro(422, "Corpo inválido")
    return dict(dados)


def _texto(dados: dict[str, Any], campo: str, obrigatorio: bool = False) -> str | None:
    valor = dados.get(campo)
    if valor is None and not obrigatorio:
        return None
    if not isinstance(valor, str):
        raise Erro(422, f"{campo}: informe um texto")
    return valor


def _resumo(r: wf.Resumo) -> dict[str, Any]:
    d = wf.CATALOGO[r.workflow]
    return {
        "id": str(r.id),
        "workflow": r.workflow,
        "titulo": d.titulo,
        "cliente_id": str(r.cliente_id) if r.cliente_id else None,
        "cliente_nome": r.cliente_nome,
        "estado": r.estado,
        "situacao": r.situacao,
        "etapa_atual": r.etapa_atual,
        "etapa_titulo": d.etapas[r.etapa_atual - 1].titulo,
        "atualizado_em": _iso(r.atualizado_em),
    }


def _detalhe(d: wf.Detalhe) -> dict[str, Any]:
    a = d.andamento
    return {
        "id": str(a.id),
        "workflow": a.workflow,
        "titulo": wf.CATALOGO[a.workflow].titulo,
        "cliente_id": str(a.cliente_id) if a.cliente_id else None,
        "cliente_nome": a.cliente_nome,
        "estado": a.estado,
        "situacao": d.situacao,
        "versao_premissas": a.versao_premissas,
        "premissas": a.premissas,
        "anotacoes": a.anotacoes,
        "atualizado_em": _iso(a.atualizado_em),
        "etapas": [
            {
                "numero": e.numero,
                "titulo": e.titulo,
                "quem": e.quem,
                "aprovacao": e.aprovacao,
                "estado": e.estado,
                "resultado": e.resultado,
                "arquivos": e.arquivos,
                "regras": e.regras,
                "erro": e.erro,
                "nota": e.nota,
                "concluida_em": _iso(e.concluida_em),
                "concluida_por": e.concluida_por,
                "entra_com": e.entra_com,
            }
            for e in d.etapas
        ],
        "perguntas": [
            {
                "chave": p.chave,
                "rotulo": p.rotulo,
                "formato": p.formato,
                "resposta": p.resposta,
                "respondida_por": p.respondida_por,
                "respondida_em": _iso(p.respondida_em),
            }
            for p in d.perguntas
        ],
        "decisoes": [
            {
                "decisao": x.decisao,
                "usuario": x.usuario,
                "comentario": x.comentario,
                "versao_premissas": x.versao_premissas,
                "criado_em": _iso(x.criado_em),
            }
            for x in d.decisoes
        ],
        "motivos_bloqueio": d.motivos_bloqueio,
        "pode_aprovar": d.pode_aprovar,
    }


def _catalogo() -> list[dict[str, Any]]:
    return [
        {
            "id": d.id,
            "titulo": d.titulo,
            "descricao": d.descricao,
            "por_cliente": d.por_cliente,
            "etapas": [{"numero": e.numero, "titulo": e.titulo, "quem": e.quem} for e in d.etapas],
        }
        for d in wf.CATALOGO.values()
    ]


# Tarefa em segundo plano --------------------------------------------------------------------------


def _conexao_do_app() -> psycopg.Connection:
    con = configuracao().conectar()
    con.execute("SET ROLE agentico_app")
    con.commit()
    return con


def _tarefa(usuario: Usuario, andamento_id: UUID, numero: int) -> Callable[[], None]:
    def rodar() -> None:
        con = _conexao_do_app()
        try:
            wf.rodar_etapa(con, usuario, andamento_id, numero)
        except Exception:
            log.exception("A tarefa da etapa %s do andamento %s caiu", numero, andamento_id)
        finally:
            con.close()

    return rodar


def _despachar(usuario: Usuario, andamento_id: UUID, numero: int) -> None:
    configuracao().executar_em_segundo_plano(_tarefa(usuario, andamento_id, numero))


def _retomar_vencidas(con: psycopg.Connection, usuario: Usuario) -> None:
    """Etapa cujo processo caiu (reserva vencida) volta a rodar quando o escritório abre o app."""
    for andamento_id, numero in wf.etapas_vencidas(con, usuario):
        if wf.iniciar_etapa(con, usuario, andamento_id, numero) == "reservada":
            _despachar(usuario, andamento_id, numero)


# Rotas ----------------------------------------------------------------------------------------------


@api_view(["GET", "POST"])
@_traduzir
def workflows(request: Request) -> Response:
    con, u = conexao(request._request), _eu(request)
    if request.method == "POST":
        dados = _corpo(request)
        nome = _texto(dados, "workflow", obrigatorio=True)
        cliente = _texto(dados, "cliente_id")
        try:
            cliente_id = UUID(cliente) if cliente else None
        except ValueError:
            raise Erro(422, "cliente_id: identificador inválido") from None
        andamento_id, novo = wf.iniciar(con, u, nome or "", cliente_id)
        con.commit()
        return Response({"id": str(andamento_id), "novo": novo}, status=201 if novo else 200)
    _retomar_vencidas(con, u)
    return Response({"catalogo": _catalogo(), "andamentos": [_resumo(r) for r in wf.listar(con, u)]})


@api_view(["GET"])
@_traduzir
def workflow(request: Request, andamento_id: UUID) -> Response:
    con, u = conexao(request._request), _eu(request)
    _retomar_vencidas(con, u)
    return Response(_detalhe(wf.obter(con, u, andamento_id)))


@api_view(["POST"])
@_traduzir
def salvar(request: Request, andamento_id: UUID) -> Response:
    con, u = conexao(request._request), _eu(request)
    dados = _corpo(request)
    premissas = dados.get("premissas")
    if premissas is not None and not isinstance(premissas, dict):
        raise Erro(422, "premissas: informe um objeto")
    wf.salvar(con, u, andamento_id, anotacoes=_texto(dados, "anotacoes"), premissas=premissas)
    con.commit()
    return Response(_detalhe(wf.obter(con, u, andamento_id)))


@api_view(["POST"])
@_traduzir
def responder(request: Request, andamento_id: UUID, chave: str) -> Response:
    con, u = conexao(request._request), _eu(request)
    wf.responder(con, u, andamento_id, chave, _texto(_corpo(request), "resposta", obrigatorio=True) or "")
    con.commit()
    return Response(_detalhe(wf.obter(con, u, andamento_id)))


@api_view(["POST"])
@_traduzir
def executar(request: Request, andamento_id: UUID, numero: int) -> Response:
    """Reserva a etapa do agente e a manda rodar em segundo plano. A tela acompanha pelo andamento."""
    con, u = conexao(request._request), _eu(request)
    if wf.iniciar_etapa(con, u, andamento_id, numero) == "reservada":
        _despachar(u, andamento_id, numero)
    return Response(_detalhe(wf.obter(con, u, andamento_id)), status=202)


@api_view(["POST"])
@_traduzir
def concluir(request: Request, andamento_id: UUID, numero: int) -> Response:
    con, u = conexao(request._request), _eu(request)
    wf.concluir_etapa(con, u, andamento_id, numero, _texto(_corpo(request), "nota") or "")
    con.commit()
    return Response(_detalhe(wf.obter(con, u, andamento_id)))


@api_view(["POST"])
@_traduzir
def aprovar(request: Request, andamento_id: UUID) -> Response:
    con, u = conexao(request._request), _eu(request)
    wf.aprovar(con, u, andamento_id)
    con.commit()
    return Response(_detalhe(wf.obter(con, u, andamento_id)))


@api_view(["POST"])
@_traduzir
def devolver(request: Request, andamento_id: UUID) -> Response:
    con, u = conexao(request._request), _eu(request)
    wf.devolver(con, u, andamento_id, _texto(_corpo(request), "comentario", obrigatorio=True) or "")
    con.commit()
    return Response(_detalhe(wf.obter(con, u, andamento_id)))


@api_view(["POST"])
@_traduzir
def desfazer(request: Request, andamento_id: UUID) -> Response:
    con, u = conexao(request._request), _eu(request)
    wf.desfazer_aprovacao(con, u, andamento_id, _texto(_corpo(request), "motivo", obrigatorio=True) or "")
    con.commit()
    return Response(_detalhe(wf.obter(con, u, andamento_id)))


# Diagnóstico da carteira


@api_view(["POST"])
@_traduzir
def ordem(request: Request, andamento_id: UUID) -> Response:
    """A ordem escolhida pela pessoa. `null` volta à sugerida."""
    con, u = conexao(request._request), _eu(request)
    nova = _corpo(request).get("ordem")
    if nova is not None and not (isinstance(nova, list) and all(isinstance(i, str) for i in nova)):
        raise Erro(422, "ordem: informe a lista de clientes")
    dg.mudar_ordem(con, u, andamento_id, nova)
    con.commit()
    return Response(_detalhe(wf.obter(con, u, andamento_id)))


@api_view(["GET"])
def prioridades(request: Request) -> Response:
    """A ordem aprovada que vale na Carteira, ou `null` se ainda não há."""
    p = dg.prioridades(conexao(request._request), _eu(request))
    if p is None:
        return Response({"prioridades": None})
    campos = ("cliente_id", "situacao", "valor", "prazo", "motivo")
    return Response(
        {
            "prioridades": {
                "andamento_id": str(p.andamento_id),
                "aprovado_em": _iso(p.aprovado_em),
                "periodo": p.periodo,
                "clientes": [{k: c[k] for k in campos} for c in p.clientes],
            }
        }
    )
