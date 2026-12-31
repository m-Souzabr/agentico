"""Rotas do assistente: pergunta em linguagem natural, geral ou sobre um cliente.

A resposta é escrita em segundo plano e a tela acompanha. O que o modelo devolve só aparece depois de
`agente.assistente.interpretar` conferir as citações e os números.
"""

import logging
from collections.abc import Callable
from datetime import date, timedelta
from typing import Any
from uuid import UUID
from zoneinfo import ZoneInfo

import psycopg
from agente.assistente import INSTRUCOES, WORKFLOW, interpretar
from agente.executor import (
    CONCLUIDA,
    EM_ANDAMENTO,
    Contexto,
    Ferramenta,
    executar,
    historico,
    iniciar_execucao,
    marcar_falha,
)
from agente.executor import Configuracao as ConfiguracaoDoAgente
from agente.normas import ferramentas_de_normas
from agente.privacidade import Mascarador
from banco import abrir_sessao
from banco.autenticacao import Usuario
from banco.clientes import obter_cliente
from banco.normas import listar_normas
from rest_framework import serializers
from rest_framework.decorators import api_view
from rest_framework.request import Request
from rest_framework.response import Response

from api.acesso import conexao
from api.analise import analisar_cliente
from api.configuracao import Assistente, configuracao
from api.rest import Erro

log = logging.getLogger(__name__)

SEM_RESPOSTA_APOS = timedelta(minutes=10)
FALHAS = {
    "falhou": "Não foi possível responder. Tente de novo",
    "interrompida_por_custo": "A pergunta passou do limite de gasto. Tente uma pergunta mais direta",
}


class NovaPergunta(serializers.Serializer[Any]):
    pergunta = serializers.CharField(max_length=2000)
    cliente_id = serializers.UUIDField(required=False, allow_null=True, default=None)


def _eu(request: Request) -> Usuario:
    usuario: Usuario = request.user.dados  # type: ignore[union-attr]
    return usuario


# O que o modelo pode consultar


def _regras_fiscais(hoje: date) -> Ferramenta:
    def consultar(ctx: Contexto, a: dict[str, Any]) -> dict[str, Any]:
        em = date.fromisoformat(a["data"]) if a.get("data") else hoje
        with ctx.sessao():
            linhas = ctx.conexao.execute(
                "SELECT tributo, chave, valor, unidade, norma, descricao, vigencia_inicio, vigencia_fim"
                " FROM regra WHERE revisado_por IS NOT NULL AND vigencia_inicio <= %s"
                " AND (vigencia_fim IS NULL OR vigencia_fim >= %s)"
                " AND (cliente_id IS NULL OR cliente_id = %s) ORDER BY tributo, chave",
                (em, em, ctx.cliente_id),
            ).fetchall()
        nomes = ("tributo", "chave", "valor", "unidade", "norma", "descricao", "inicio", "fim")
        return {
            "data": em.isoformat(),
            "regras": [{n: None if v is None else str(v) for n, v in zip(nomes, r, strict=True)}
                       for r in linhas],
            "aviso": None if linhas else "Não há regra revisada nesta data. Não informe alíquota nem prazo.",
        }  # fmt: skip

    return Ferramenta(
        "consultar_regras_fiscais",
        "Alíquotas, percentuais e prazos revisados pelo contador, vigentes na data. "
        "É a única fonte de número fiscal.",
        {"properties": {"data": {"type": "string", "description": "AAAA-MM-DD. Padrão: hoje."}}},
        consultar,
    )


def _dados_do_cliente(hoje: date) -> Ferramenta:
    def consultar(ctx: Contexto, _: dict[str, Any]) -> dict[str, Any]:
        assert ctx.cliente_id is not None
        a = analisar_cliente(ctx.conexao, ctx.usuario.escritorio_id, ctx.cliente_id, hoje)
        # Sem o nome e sem identificador: o modelo não precisa deles.
        return {k: v for k, v in a.items() if k not in ("cliente_id", "nome", "memoria", "regras")}

    return Ferramenta(
        "consultar_cliente",
        "Regime, receita e compras médias, estimativa do impacto e pontos de atenção do cliente desta"
        " conversa. As contas já vêm prontas do motor de cálculo.",
        {"properties": {}},
        consultar,
    )


def _config(a: Assistente) -> ConfiguracaoDoAgente:
    return ConfiguracaoDoAgente(
        modelo=a.nome_do_modelo, instrucoes=INSTRUCOES, precos=a.precos,
        teto_custo_usd=a.teto_custo_usd, mascarador=Mascarador(),
    )  # fmt: skip


def _tarefa(
    a: Assistente, config: ConfiguracaoDoAgente, u: Usuario, execucao_id: UUID, com_cliente: bool
) -> Callable[[], None]:
    hoje = configuracao().hoje()
    ferramentas = [*ferramentas_de_normas(lambda: hoje), _regras_fiscais(hoje)]
    if com_cliente:
        ferramentas.append(_dados_do_cliente(hoje))

    def rodar() -> None:
        con = configuracao().conectar()
        try:
            con.execute("SET ROLE agentico_app")
            con.commit()
            try:
                executar(con, u, execucao_id, config=config, modelo=a.modelo, ferramentas=ferramentas)
            except Exception:
                log.exception("A pergunta %s caiu", execucao_id)
                con.rollback()
                marcar_falha(con, u, execucao_id, "A resposta foi interrompida")
            con.commit()
        except Exception:
            log.exception("Não foi possível registrar a falha da pergunta %s", execucao_id)
        finally:
            con.close()

    return rodar


# Rotas

_COLUNAS = (
    "SELECT e.id, e.cliente_id, c.nome, e.estado, e.criado_em, e.atualizada_em < now() - %s,"
    " (SELECT v.conteudo->>'texto' FROM execucao_evento v WHERE v.execucao_id = e.id AND v.seq = 1)"
    " FROM execucao e LEFT JOIN cliente c ON c.id = e.cliente_id WHERE e.workflow = %s"
)


def _resumo(linha: tuple[Any, ...]) -> dict[str, Any]:
    id_, cliente_id, nome, estado, criado_em, parada, pergunta = linha
    if estado == EM_ANDAMENTO and parada:
        estado = "falhou"  # o servidor caiu no meio
    return {
        "id": str(id_), "cliente_id": str(cliente_id) if cliente_id else None, "cliente_nome": nome,
        "estado": estado, "criado_em": criado_em.isoformat(), "pergunta": pergunta,
        "erro": FALHAS.get(estado),
    }  # fmt: skip


def _por_que_nao(a: Assistente | None) -> str | None:
    return None if a else "O assistente ainda não foi ligado: falta configurar a chave e o modelo de IA"


@api_view(["GET", "POST"])
def perguntas(request: Request) -> Response:
    con, u, a = conexao(request._request), _eu(request), configuracao().assistente
    if request.method == "GET":
        with abrir_sessao(con, u.escritorio_id):
            linhas = con.execute(
                _COLUNAS + " ORDER BY e.criado_em DESC LIMIT 50", (SEM_RESPOSTA_APOS, WORKFLOW)
            ).fetchall()
        return Response({
            "indisponivel": _por_que_nao(a),
            "normas": len(listar_normas(con)),
            "perguntas": [_resumo(x) for x in linhas],
        })  # fmt: skip
    dados = NovaPergunta(data=request.data)
    if not dados.is_valid():
        campo, erros = next(iter(dados.errors.items()))
        raise Erro(422, f"{campo}: {erros[0]}")
    if a is None:
        raise Erro(409, _por_que_nao(a) or "")
    cliente_id = dados.validated_data["cliente_id"]
    if cliente_id is not None and obter_cliente(con, u, cliente_id) is None:
        raise Erro(404, "Cliente não encontrado")
    config = _config(a)
    execucao_id = iniciar_execucao(
        con, u, cliente_id=cliente_id, workflow=WORKFLOW, pergunta=dados.validated_data["pergunta"],
        config=config,
    )  # fmt: skip
    con.commit()
    configuracao().executar_em_segundo_plano(_tarefa(a, config, u, execucao_id, cliente_id is not None))
    return Response({"id": str(execucao_id)}, status=202)


@api_view(["GET"])
def pergunta(request: Request, execucao_id: UUID) -> Response:
    con, u = conexao(request._request), _eu(request)
    with abrir_sessao(con, u.escritorio_id):
        linha = con.execute(
            _COLUNAS + " AND e.id = %s", (SEM_RESPOSTA_APOS, WORKFLOW, execucao_id)
        ).fetchone()
    if linha is None:
        raise Erro(404, "Pergunta não encontrada")
    return Response({**_resumo(linha), "resposta": _resposta(con, u, execucao_id, linha)})


def _resposta(
    con: psycopg.Connection, u: Usuario, execucao_id: UUID, linha: tuple[Any, ...]
) -> dict[str, Any] | None:
    if linha[3] != CONCLUIDA:
        return None
    eventos = list(historico(con, u, execucao_id))
    texto = next((c["texto"] for t, c in reversed(eventos) if t == "saida_modelo"), None) or ""
    r = interpretar(con, texto, eventos, linha[4].astimezone(ZoneInfo("America/Sao_Paulo")).date())
    return {
        "resposta": r.resposta, "exemplo": r.exemplo, "alertas": r.alertas, "sem_fonte": r.sem_fonte,
        "fundamentacao": [
            {"citacao": f.citacao, "explicacao": f.explicacao, "texto": f.texto, "fonte_url": f.fonte_url}
            for f in r.fundamentacao
        ],
    }  # fmt: skip
