"""Cadastro e lista de clientes do escritório."""

from dataclasses import dataclass
from datetime import date
from uuid import UUID

import psycopg

from banco import cnpj as cnpj_mod
from banco.autenticacao import Acao, Usuario, exigir
from banco.sessao import abrir_sessao

COMPRADORES = ("empresas", "meio_a_meio", "consumidores")
REGIMES = ("simples", "presumido", "real")


class ClienteInvalido(ValueError):
    pass


@dataclass(frozen=True)
class Cliente:
    id: UUID
    nome: str
    cnpj: str | None
    regime: str | None
    n_documentos: int
    ultima_competencia: date | None
    tem_balancete: bool
    tem_xml: bool
    compradores: str | None

    @property
    def dados_faltando(self) -> bool:
        return not (self.tem_balancete and self.tem_xml)

    @property
    def sem_estimativa(self) -> bool:
        """Sem balancete não há receita, compras e folha para estimar o impacto."""
        return not self.tem_balancete

    @property
    def proximo_passo(self) -> str:
        if not self.tem_balancete:
            return "Enviar o balancete"
        if not self.tem_xml:
            return "Enviar os XML das notas"
        return "Pronto para a análise"


_SELECT = (
    "SELECT c.id, c.nome, c.cnpj, c.regime,"
    " (SELECT count(*) FROM documento d WHERE d.cliente_id = c.id),"
    " (SELECT max(d.competencia) FROM documento d WHERE d.cliente_id = c.id),"
    " EXISTS (SELECT 1 FROM documento d WHERE d.cliente_id = c.id AND d.tipo = 'balancete'),"
    " EXISTS (SELECT 1 FROM documento d WHERE d.cliente_id = c.id AND d.tipo = 'xml'),"
    " c.compradores"
    " FROM cliente c WHERE c.arquivado_em IS NULL"
)


def criar_cliente(
    conexao: psycopg.Connection,
    usuario: Usuario,
    *,
    nome: str,
    cnpj: str,
    regime: str | None,
) -> UUID:
    exigir(usuario, Acao.USAR)
    nome = " ".join(nome.split())
    if not nome:
        raise ClienteInvalido("Informe o nome do cliente")
    if len(nome) > 200:
        raise ClienteInvalido("O nome é longo demais")
    if regime is not None and regime not in REGIMES:
        raise ClienteInvalido("Regime inválido")
    try:
        normalizado = cnpj_mod.validar(cnpj)
    except cnpj_mod.CnpjInvalido as erro:
        raise ClienteInvalido(str(erro)) from erro
    try:
        with abrir_sessao(conexao, usuario.escritorio_id):
            # Quem saiu da carteira volta com a mesma pasta: o documento original é preservado.
            linha = conexao.execute(
                "UPDATE cliente SET nome = %s, regime = coalesce(%s, regime), arquivado_em = NULL"
                " WHERE cnpj = %s AND arquivado_em IS NOT NULL RETURNING id",
                (nome, regime, normalizado),
            ).fetchone()
            if linha is None:
                linha = conexao.execute(
                    "INSERT INTO cliente (escritorio_id, nome, cnpj, regime)"
                    " VALUES (%s, %s, %s, %s) RETURNING id",
                    (usuario.escritorio_id, nome, normalizado, regime),
                ).fetchone()
    except psycopg.errors.UniqueViolation as erro:
        raise ClienteInvalido("Já existe um cliente com este CNPJ") from erro
    assert linha is not None
    resultado: UUID = linha[0]
    return resultado


def mudar_perfil(
    conexao: psycopg.Connection,
    usuario: Usuario,
    cliente_id: UUID,
    *,
    regime: str | None,
    compradores: str | None,
) -> None:
    """Regime e quem compra: o que a análise precisa saber e os arquivos nem sempre dizem."""
    exigir(usuario, Acao.USAR)
    if regime is not None and regime not in REGIMES:
        raise ClienteInvalido("Regime inválido")
    if compradores is not None and compradores not in COMPRADORES:
        raise ClienteInvalido("Escolha quem compra deste cliente")
    with abrir_sessao(conexao, usuario.escritorio_id, cliente_id):
        mudou = conexao.execute(
            "UPDATE cliente SET regime = %s, compradores = %s"
            " WHERE id = %s AND arquivado_em IS NULL",
            (regime, compradores, cliente_id),
        ).rowcount
    if not mudou:
        raise ClienteInvalido("Cliente não encontrado")


def listar_clientes(
    conexao: psycopg.Connection, usuario: Usuario, busca: str | None = None
) -> list[Cliente]:
    termo = " ".join((busca or "").split())
    with abrir_sessao(conexao, usuario.escritorio_id):
        if termo:
            escapado = termo.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
            linhas = conexao.execute(
                _SELECT + " AND (c.nome ILIKE %s OR c.cnpj ILIKE %s) ORDER BY lower(c.nome)",
                (f"%{escapado}%", f"%{cnpj_mod.normalizar(escapado)}%"),
            ).fetchall()
        else:
            linhas = conexao.execute(_SELECT + " ORDER BY lower(c.nome)").fetchall()
    return [Cliente(*linha) for linha in linhas]


def obter_cliente(
    conexao: psycopg.Connection, usuario: Usuario, cliente_id: UUID
) -> Cliente | None:
    with abrir_sessao(conexao, usuario.escritorio_id, cliente_id):
        linha = conexao.execute(_SELECT + " AND c.id = %s", (cliente_id,)).fetchone()
    return Cliente(*linha) if linha else None
