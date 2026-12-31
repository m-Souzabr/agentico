"""Diagnóstico da carteira: o que o banco sabe de cada cliente, o que falta perguntar e a ordem.

A conta do impacto fica fora daqui, no motor de cálculo. Quem liga os dois é a API.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

import psycopg
from psycopg.types.json import Jsonb

from banco import workflows as wf
from banco.autenticacao import Acao, Usuario, exigir
from banco.importacoes import NumerosDoMes
from banco.sessao import abrir_sessao

COMPRADOR, REGIME = "comprador:", "regime:"
# Quanto das vendas vai para empresas, conforme a resposta. "nao_sei" deixa sem estimativa.
PARTE_EMPRESAS = {
    "empresas": Decimal(1), "meio_a_meio": Decimal("0.5"), "consumidores": Decimal(0),
}  # fmt: skip


@dataclass(frozen=True)
class ClienteDaCarteira:
    id: UUID
    nome: str
    regime: str | None


def clientes(con: psycopg.Connection) -> list[ClienteDaCarteira]:
    return [
        ClienteDaCarteira(*linha)
        for linha in con.execute(
            "SELECT id, nome, regime FROM cliente WHERE arquivado_em IS NULL ORDER BY lower(nome)"
        )
    ]


def parte_vendida_a_empresas(con: psycopg.Connection) -> dict[UUID, Decimal]:
    """Pelas notas emitidas: parte do valor em que o comprador tem CNPJ. Sem nota, sem entrada."""
    linhas = con.execute(
        "SELECT n.cliente_id, coalesce(sum(n.total_nota) FILTER (WHERE n.destinatario IS NOT NULL),"
        " 0) / sum(n.total_nota) FROM nota_fiscal n JOIN cliente c ON c.id = n.cliente_id"
        " WHERE n.emitente = c.cnpj AND n.situacao = 'autorizada' AND n.saida IS NOT FALSE"
        " GROUP BY n.cliente_id HAVING sum(n.total_nota) > 0"
    ).fetchall()
    return dict(linhas)


def numeros(con: psycopg.Connection) -> dict[UUID, list[NumerosDoMes]]:
    """Os meses importados de cada cliente, do mais antigo ao mais novo."""
    saida: dict[UUID, list[NumerosDoMes]] = {}
    for cliente_id, *mes in con.execute(
        "SELECT DISTINCT ON (cliente_id, competencia) cliente_id, competencia, receita, compras,"
        " folha, detalhes FROM cliente_mes ORDER BY cliente_id, competencia, criado_em DESC"
    ):
        saida.setdefault(cliente_id, []).append(NumerosDoMes(*mes))
    return saida


def com_balancete(con: psycopg.Connection) -> set[UUID]:
    linhas = con.execute("SELECT DISTINCT cliente_id FROM documento WHERE tipo = 'balancete'")
    return {linha[0] for linha in linhas}


def arquivos_usados(con: psycopg.Connection, ids: Sequence[UUID]) -> list[dict[str, Any]]:
    """Um resumo por tipo: a carteira tem arquivos demais para listar um a um."""
    linhas = con.execute(
        "SELECT tipo, count(*), count(DISTINCT cliente_id) FROM documento"
        " WHERE cliente_id = ANY(%s) AND tipo IN ('balancete', 'pgdas', 'faturamento', 'xml')"
        " GROUP BY tipo ORDER BY tipo",
        (list(ids),),
    ).fetchall()
    return [
        {"nome": f"{n} {'arquivo' if n == 1 else 'arquivos'} de {c}"
                 f" {'cliente' if c == 1 else 'clientes'}", "tipo": tipo}
        for tipo, n, c in linhas
    ]  # fmt: skip


def prazo_da_opcao(con: psycopg.Connection) -> date | None:
    """Fim da próxima janela de opção do Simples: a vigência da regra é a própria janela."""
    linha = con.execute(
        "SELECT vigencia_fim FROM regra WHERE tributo = 'SIMPLES'"
        " AND chave = 'opcao_regular.janela' AND revisado_por IS NOT NULL AND cliente_id IS NULL"
        " AND vigencia_fim >= (now() AT TIME ZONE 'America/Sao_Paulo')::date"
        " ORDER BY vigencia_fim LIMIT 1"
    ).fetchone()
    return linha[0] if linha else None


def respostas(con: psycopg.Connection, andamento_id: UUID) -> dict[str, str]:
    linhas = con.execute(
        "SELECT chave, resposta FROM workflow_pergunta"
        " WHERE andamento_id = %s AND resposta IS NOT NULL",
        (andamento_id,),
    ).fetchall()
    return dict(linhas)


def reunir(ctx: wf.ContextoEtapa) -> wf.Resultado:
    """Etapa 1: conta a carteira e abre só as perguntas que o cadastro e as notas não respondem."""
    con, a = ctx.con, ctx.andamento
    carteira = clientes(con)
    if not carteira:
        return wf.Resultado("aguardando_dados", pendencias=["Importe os clientes do Domínio"])
    pelas_notas = parte_vendida_a_empresas(con)
    perguntas = {"periodo": "Primeiro mês do semestre analisado"}
    for c in carteira:
        if c.regime is None:
            perguntas[f"{REGIME}{c.id}"] = f"{c.nome}: qual é o regime tributário?"
        # A venda a empresas só muda a conta de quem é, ou pode ser, do Simples.
        if c.regime in (None, "simples") and c.id not in pelas_notas:
            perguntas[f"{COMPRADOR}{c.id}"] = f"{c.nome}: quem compra mais?"
    con.execute(
        "DELETE FROM workflow_pergunta WHERE andamento_id = %s AND NOT chave = ANY(%s)",
        (a.id, list(perguntas)),
    )
    for chave, rotulo in perguntas.items():
        con.execute(
            "INSERT INTO workflow_pergunta (andamento_id, escritorio_id, chave, rotulo)"
            " VALUES (%s, %s, %s, %s) ON CONFLICT DO NOTHING",
            (a.id, a.escritorio_id, chave, rotulo),
        )
    regimes: dict[str, int] = {}
    for c in carteira:
        regimes[c.regime or "nao_informado"] = regimes.get(c.regime or "nao_informado", 0) + 1
    return wf.Resultado(
        dados={"clientes": len(carteira), "regimes": regimes},
        arquivos=arquivos_usados(con, [c.id for c in carteira]),
    )


def ordenar(itens: list[dict[str, Any]], periodo: date) -> list[dict[str, Any]]:
    """Primeiro quem tem valor em jogo: pelo prazo e, no mesmo prazo, pelo maior valor.

    Depois quem não muda e, por último, quem está sem estimativa.
    """

    def posicao(i: dict[str, Any]) -> tuple[int, str, Decimal, str]:
        valor = Decimal(i["valor"]) if i["valor"] is not None else None
        grupo = 2 if valor is None else 1 if valor == 0 else 0
        return (
            grupo,
            i["prazo"] or periodo.isoformat(),
            -abs(valor or Decimal(0)),
            i["nome"].lower(),
        )

    return sorted(itens, key=posicao)


# A ordem do contador ------------------------------------------------------------------------------


def _resultados(con: psycopg.Connection, andamento_id: UUID) -> tuple[dict[str, Any], list[str]]:
    linhas: dict[int, dict[str, Any]] = dict(
        con.execute(
            "SELECT numero, resultado FROM workflow_etapa WHERE andamento_id = %s AND numero >= 3",
            (andamento_id,),
        ).fetchall()
    )
    return linhas[3], linhas[4].get("ordem") or []


def descartar_ordem_antiga(con: psycopg.Connection, andamento_id: UUID, ids: set[str]) -> None:
    """Ao recalcular, a ordem do contador só continua se a carteira ainda é a mesma."""
    _, ordem = _resultados(con, andamento_id)
    if ordem and set(ordem) != ids:
        _gravar_ordem(con, andamento_id, None)


def _gravar_ordem(con: psycopg.Connection, andamento_id: UUID, ordem: list[str] | None) -> None:
    con.execute(
        "UPDATE workflow_etapa SET resultado = %s WHERE andamento_id = %s AND numero = 4",
        (Jsonb({"ordem": ordem} if ordem else {}), andamento_id),
    )


def mudar_ordem(
    con: psycopg.Connection, usuario: Usuario, andamento_id: UUID, ordem: list[str] | None
) -> None:
    """A ordem da pessoa vale mais que a sugerida. `None` volta à sugerida."""
    exigir(usuario, Acao.USAR)
    with abrir_sessao(con, usuario.escritorio_id):
        linha = con.execute(
            "SELECT a.estado, e.estado FROM workflow_andamento a JOIN workflow_etapa e"
            " ON e.andamento_id = a.id AND e.numero = 3"
            " WHERE a.id = %s AND a.workflow = 'diagnostico' FOR UPDATE OF a",
            (andamento_id,),
        ).fetchone()
        if linha is None:
            raise wf.WorkflowNaoEncontrado("Diagnóstico não encontrado")
        if linha[0] == "aprovado":
            raise wf.EstadoIncompativel("Desfaça a aprovação antes de mudar a ordem")
        if linha[1] != "concluida":
            raise wf.EstadoIncompativel("Calcule o impacto antes de mudar a ordem")
        impacto, _ = _resultados(con, andamento_id)
        if ordem is not None and sorted(ordem) != sorted(
            i["cliente_id"] for i in impacto["clientes"]
        ):
            raise wf.WorkflowInvalido("A ordem precisa ter cada cliente do diagnóstico uma vez")
        _gravar_ordem(con, andamento_id, ordem)


@dataclass(frozen=True)
class Prioridades:
    andamento_id: UUID
    aprovado_em: datetime
    periodo: str
    clientes: list[dict[str, Any]]


def prioridades(con: psycopg.Connection, usuario: Usuario) -> Prioridades | None:
    """A ordem que vale na Carteira: a do último diagnóstico aprovado."""
    with abrir_sessao(con, usuario.escritorio_id):
        linha = con.execute(
            "SELECT a.id, e.concluida_em FROM workflow_andamento a JOIN workflow_etapa e"
            " ON e.andamento_id = a.id AND e.numero = 4"
            " WHERE a.workflow = 'diagnostico' AND a.estado = 'aprovado'"
            " ORDER BY e.concluida_em DESC LIMIT 1"
        ).fetchone()
        if linha is None:
            return None
        impacto, ordem = _resultados(con, linha[0])
        ativos = {str(c.id) for c in clientes(con)}
    por_id = {i["cliente_id"]: i for i in impacto["clientes"]}
    return Prioridades(
        linha[0], linha[1], impacto["periodo"],
        [por_id[i] for i in (ordem or por_id) if i in ativos],
    )  # fmt: skip
