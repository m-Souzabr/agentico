"""Regras fiscais com vigência e revisão.

Todo número fiscal usado pelo motor vem daqui, escolhido pela data do fato gerador.
Regra sem revisão do contador responsável nunca é usada.
"""

from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from uuid import UUID

import psycopg

from banco.autenticacao import Acao, Usuario, exigir
from banco.sessao import abrir_sessao

_COLUNAS = (
    "id, tributo, chave, valor, unidade, norma, descricao, vigencia_inicio, vigencia_fim,"
    " cliente_id, revisado_por, revisado_em"
)


class RegraNaoEncontrada(Exception):
    """Não há regra revisada e vigente para a data. O motor deve parar, nunca adivinhar."""


@dataclass(frozen=True)
class Regra:
    id: UUID
    tributo: str
    chave: str
    valor: Decimal
    unidade: str
    norma: str
    descricao: str
    vigencia_inicio: date
    vigencia_fim: date | None
    cliente_id: UUID | None
    revisado_por: UUID | None
    revisado_em: datetime | None

    @property
    def versao(self) -> str:
        """Identifica exatamente esta regra e sua revisão, para registrar no resultado."""
        revisao = self.revisado_em.isoformat() if self.revisado_em else "sem-revisao"
        return f"{self.id}@{revisao}"


def _regra(linha: tuple[object, ...]) -> Regra:
    return Regra(*linha)  # type: ignore[arg-type]


def cadastrar_regra(  # noqa: PLR0913
    conexao: psycopg.Connection,
    usuario: Usuario,
    *,
    tributo: str,
    chave: str,
    valor: Decimal,
    unidade: str,
    norma: str,
    descricao: str,
    vigencia_inicio: date,
    vigencia_fim: date | None = None,
    cliente_id: UUID | None = None,
) -> UUID:
    """Cria uma regra sem revisão. Ela só passa a valer depois de revisada."""
    exigir(usuario, Acao.USAR)
    with abrir_sessao(conexao, usuario.escritorio_id):
        linha = conexao.execute(
            "INSERT INTO regra (escritorio_id, cliente_id, tributo, chave, valor, unidade, norma,"
            " descricao, vigencia_inicio, vigencia_fim)"
            " VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id",
            (
                usuario.escritorio_id, cliente_id, tributo.upper(), chave, valor, unidade, norma,
                descricao, vigencia_inicio, vigencia_fim,
            ),
        ).fetchone()  # fmt: skip
    assert linha is not None
    resultado: UUID = linha[0]
    return resultado


def revisar_regra(conexao: psycopg.Connection, usuario: Usuario, regra_id: UUID) -> None:
    """Registra que o contador responsável conferiu a regra com a norma citada."""
    exigir(usuario, Acao.REVISAR_REGRA)
    with abrir_sessao(conexao, usuario.escritorio_id):
        atualizadas = conexao.execute(
            "UPDATE regra SET revisado_por = %s, revisado_em = now()"
            " WHERE id = %s AND revisado_por IS NULL",
            (usuario.id, regra_id),
        ).rowcount
    if atualizadas != 1:
        raise RegraNaoEncontrada(f"Regra {regra_id} não existe ou já foi revisada")


def encerrar_regra(
    conexao: psycopg.Connection, usuario: Usuario, regra_id: UUID, ultimo_dia: date
) -> None:
    """Encerra a vigência de uma regra revisada para que outra assuma a partir do dia seguinte."""
    exigir(usuario, Acao.REVISAR_REGRA)
    with abrir_sessao(conexao, usuario.escritorio_id):
        atualizadas = conexao.execute(
            "UPDATE regra SET vigencia_fim = %s WHERE id = %s AND vigencia_fim IS NULL",
            (ultimo_dia, regra_id),
        ).rowcount
    if atualizadas != 1:
        raise RegraNaoEncontrada(f"Regra {regra_id} não existe ou já tem fim de vigência")


def regras_das_versoes(
    conexao: psycopg.Connection, escritorio_id: UUID, versoes: list[str]
) -> list[Regra]:
    """As regras usadas em um resultado já calculado, pela versão que ficou registrada nele."""
    ids = [UUID(v.split("@")[0]) for v in versoes]
    with abrir_sessao(conexao, escritorio_id):
        linhas = conexao.execute(
            f"SELECT {_COLUNAS} FROM regra WHERE id = ANY(%s) ORDER BY tributo, chave",  # noqa: S608
            (ids,),
        ).fetchall()
    achadas = [_regra(linha) for linha in linhas]
    if {r.versao for r in achadas} != set(versoes):
        raise RegraNaoEncontrada("Uma regra usada no cálculo mudou; rode a análise de novo")
    return achadas


def regra_vigente(
    conexao: psycopg.Connection,
    escritorio_id: UUID,
    tributo: str,
    chave: str,
    data_fato: date,
    cliente_id: UUID | None = None,
) -> Regra:
    """A regra revisada que vale na data do fato gerador.

    Com cliente, uma regra específica dele tem preferência sobre a geral do escritório.
    """
    with abrir_sessao(conexao, escritorio_id, cliente_id):
        linha = conexao.execute(
            f"SELECT {_COLUNAS} FROM regra"  # noqa: S608
            " WHERE tributo = %s AND chave = %s AND revisado_por IS NOT NULL"
            " AND vigencia_inicio <= %s AND (vigencia_fim IS NULL OR vigencia_fim >= %s)"
            " AND (cliente_id IS NULL OR cliente_id = %s)"
            " ORDER BY cliente_id NULLS LAST LIMIT 1",
            (tributo.upper(), chave, data_fato, data_fato, cliente_id),
        ).fetchone()
    if linha is None:
        raise RegraNaoEncontrada(
            f"Sem regra revisada para {tributo.upper()}/{chave} em {data_fato.isoformat()}"
        )
    return _regra(linha)
