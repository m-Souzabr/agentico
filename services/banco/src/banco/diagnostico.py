"""O que o banco sabe de cada cliente para estimar o impacto da reforma na carteira.

A conta fica no motor de cálculo. Quem liga os dois é a API. Tudo aqui lê a sessão já aberta: do
escritório (a carteira) ou presa a um cliente (a simulação).
"""

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from uuid import UUID

import psycopg

from banco.importacoes import NumerosDoMes

# Quanto das vendas vai para empresas, conforme a resposta guardada no cadastro.
PARTE_EMPRESAS = {
    "empresas": Decimal(1), "meio_a_meio": Decimal("0.5"), "consumidores": Decimal(0),
}  # fmt: skip


@dataclass(frozen=True)
class ClienteDaCarteira:
    id: UUID
    nome: str
    regime: str | None
    compradores: str | None


def clientes(con: psycopg.Connection) -> list[ClienteDaCarteira]:
    return [
        ClienteDaCarteira(*linha)
        for linha in con.execute(
            "SELECT id, nome, regime, compradores FROM cliente WHERE arquivado_em IS NULL"
            " ORDER BY lower(nome)"
        )
    ]


def parte_vendida_a_empresas(con: psycopg.Connection) -> dict[UUID, Decimal]:
    """Pelas notas emitidas: parte do valor em que o comprador tem CNPJ. Sem nota, sem entrada."""
    return dict(
        con.execute(
            "SELECT n.cliente_id, coalesce(sum(n.total_nota)"
            " FILTER (WHERE n.destinatario IS NOT NULL), 0) / sum(n.total_nota)"
            " FROM nota_fiscal n JOIN cliente c ON c.id = n.cliente_id"
            " WHERE n.emitente = c.cnpj AND n.situacao = 'autorizada' AND n.saida IS NOT FALSE"
            " GROUP BY n.cliente_id HAVING sum(n.total_nota) > 0"
        ).fetchall()
    )


def numeros(con: psycopg.Connection) -> dict[UUID, list[NumerosDoMes]]:
    """Os meses lidos de cada cliente, do mais antigo ao mais novo."""
    saida: dict[UUID, list[NumerosDoMes]] = {}
    for cliente_id, *mes in con.execute(
        "SELECT DISTINCT ON (cliente_id, competencia) cliente_id, competencia, receita, compras,"
        " folha, detalhes FROM cliente_mes"
        " ORDER BY cliente_id, competencia, criado_em DESC, importacao_id NULLS FIRST"
    ):
        saida.setdefault(cliente_id, []).append(NumerosDoMes(*mes))
    return saida


def com_balancete(con: psycopg.Connection) -> set[UUID]:
    linhas = con.execute("SELECT DISTINCT cliente_id FROM documento WHERE tipo = 'balancete'")
    return {linha[0] for linha in linhas}


def prazo_da_opcao(con: psycopg.Connection, hoje: date) -> date | None:
    """Fim da próxima janela de opção do Simples: a vigência da regra é a própria janela."""
    linha = con.execute(
        "SELECT vigencia_fim FROM regra WHERE tributo = 'SIMPLES'"
        " AND chave = 'opcao_regular.janela' AND revisado_por IS NOT NULL AND cliente_id IS NULL"
        " AND vigencia_fim >= %s ORDER BY vigencia_fim LIMIT 1",
        (hoje,),
    ).fetchone()
    return linha[0] if linha else None


def inicio_da_analise(con: psycopg.Connection, hoje: date) -> date | None:
    """Primeiro mês a analisar: o atual, se a CBS já vale, ou aquele em que ela começa."""
    linha = con.execute(
        "SELECT greatest(vigencia_inicio, %(hoje)s) FROM regra WHERE tributo = 'CBS'"
        " AND chave = 'aliquota' AND revisado_por IS NOT NULL AND cliente_id IS NULL"
        " AND (vigencia_fim IS NULL OR vigencia_fim >= %(hoje)s) ORDER BY 1 LIMIT 1",
        {"hoje": hoje},
    ).fetchone()
    return linha[0].replace(day=1) if linha else None


@dataclass(frozen=True)
class Sinais:
    """O que pede atenção sem depender de conta."""

    notas_com_divergencia: int
    tarefas_atrasadas: int
    pareceres_a_revisar: int
    numeros_mais_novos: bool  # chegou balancete depois do último relatório aprovado


def sinais(con: psycopg.Connection, hoje: date) -> dict[UUID, Sinais]:
    linhas = con.execute(
        "SELECT c.id,"
        " (SELECT count(*) FROM nota_fiscal n WHERE n.cliente_id = c.id"
        "   AND jsonb_array_length(n.divergencias) > 0),"
        " (SELECT count(*) FROM tarefa t WHERE t.cliente_id = c.id AND t.estado = 'aberta'"
        "   AND t.prazo < %s),"
        " (SELECT count(*) FROM artefato a WHERE a.cliente_id = c.id AND (a.estado = 'revisar'"
        "   OR (a.estado = 'aprovado' AND a.validade < %s))),"
        " coalesce((SELECT max(m.criado_em) FROM cliente_mes m WHERE m.cliente_id = c.id)"
        "  > (SELECT max(a.aprovado_em) FROM artefato a JOIN workflow_andamento w"
        "     ON w.id = a.andamento_id WHERE a.cliente_id = c.id AND w.workflow = 'simulacao'),"
        "  false)"
        " FROM cliente c WHERE c.arquivado_em IS NULL",
        (hoje, hoje),
    ).fetchall()
    return {r[0]: Sinais(*r[1:]) for r in linhas}
