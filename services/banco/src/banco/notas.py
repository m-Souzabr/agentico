"""Notas fiscais importadas dos XML. Entram uma vez por cliente e chave, e não mudam depois."""

import json
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from uuid import UUID

import psycopg

from banco import cnpj as cnpj_mod
from banco.autenticacao import Acao, Usuario, exigir
from banco.sessao import abrir_sessao


class NotaInvalida(ValueError):
    pass


class NotaDeOutroCliente(NotaInvalida):
    pass


class NotaDuplicada(NotaInvalida):
    pass


@dataclass(frozen=True)
class ItemParaGravar:
    numero: int
    codigo: str
    descricao: str
    ncm: str | None
    cfop: str | None
    valor: Decimal
    desconto: Decimal
    cst_icms: str | None
    cst_pis: str | None
    cst_cofins: str | None
    cst_ibs_cbs: str | None
    c_class_trib: str | None
    base_ibs_cbs: Decimal | None
    valor_ibs: Decimal | None
    valor_cbs: Decimal | None


@dataclass(frozen=True)
class NotaParaGravar:
    chave: str
    modelo: str
    serie: str
    numero: str
    emissao: date | None
    saida: bool | None
    emitente: str | None
    destinatario: str | None
    situacao: str
    total_produtos: Decimal | None
    total_desconto: Decimal | None
    total_nota: Decimal | None
    total_ibs: Decimal | None
    total_cbs: Decimal | None
    divergencias: list[str]
    itens: list[ItemParaGravar]


@dataclass(frozen=True)
class NotaResumo:
    id: UUID
    chave: str
    modelo: str
    numero: str
    emissao: date
    saida: bool | None
    situacao: str
    n_itens: int
    total_nota: Decimal | None
    n_divergencias: int
    importado_em: datetime


def cnpj_do_cliente(conexao: psycopg.Connection, usuario: Usuario, cliente_id: UUID) -> str | None:
    with abrir_sessao(conexao, usuario.escritorio_id, cliente_id):
        linha = conexao.execute("SELECT cnpj FROM cliente WHERE id = %s", (cliente_id,)).fetchone()
    if linha is None:
        raise NotaInvalida("Cliente não encontrado")
    return linha[0]  # type: ignore[no-any-return]


def conferir_cliente(cnpj_cliente: str | None, nota: NotaParaGravar) -> None:
    """A nota precisa citar o CNPJ do cliente como emitente ou destinatário."""
    if not cnpj_cliente:
        raise NotaDeOutroCliente("Cadastre o CNPJ do cliente antes de importar notas")
    alvo = cnpj_mod.normalizar(cnpj_cliente)
    citados = {cnpj_mod.normalizar(c) for c in (nota.emitente, nota.destinatario) if c}
    if alvo not in citados:
        raise NotaDeOutroCliente(
            "Esta nota não é deste cliente: o CNPJ dele não é o emitente nem o destinatário"
        )


def chaves_existentes(
    conexao: psycopg.Connection, usuario: Usuario, cliente_id: UUID, chaves: list[str]
) -> set[str]:
    if not chaves:
        return set()
    with abrir_sessao(conexao, usuario.escritorio_id, cliente_id):
        linhas = conexao.execute(
            "SELECT chave FROM nota_fiscal WHERE cliente_id = %s AND chave = ANY(%s)",
            (cliente_id, chaves),
        ).fetchall()
    return {linha[0] for linha in linhas}


def gravar_nota(
    conexao: psycopg.Connection,
    usuario: Usuario,
    *,
    cliente_id: UUID,
    documento_id: UUID,
    nota: NotaParaGravar,
) -> UUID:
    """Grava a nota e os itens de uma vez. Recusa nota de outro cliente e chave repetida."""
    exigir(usuario, Acao.USAR)
    if nota.emissao is None:
        raise NotaInvalida("A nota não tem data de emissão")
    if not nota.itens:
        raise NotaInvalida("A nota não tem itens")
    conferir_cliente(cnpj_do_cliente(conexao, usuario, cliente_id), nota)
    try:
        with abrir_sessao(conexao, usuario.escritorio_id, cliente_id):
            linha = conexao.execute(
                "INSERT INTO nota_fiscal (escritorio_id, cliente_id, documento_id, chave, modelo,"
                " serie, numero, emissao, saida, emitente, destinatario, situacao, total_produtos,"
                " total_desconto, total_nota, total_ibs, total_cbs, divergencias, importado_por)"
                " VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s,"
                " %s, %s) RETURNING id",
                (
                    usuario.escritorio_id, cliente_id, documento_id, nota.chave, nota.modelo,
                    nota.serie, nota.numero, nota.emissao, nota.saida, nota.emitente,
                    nota.destinatario, nota.situacao, nota.total_produtos, nota.total_desconto,
                    nota.total_nota, nota.total_ibs, nota.total_cbs,
                    json.dumps(nota.divergencias), usuario.id,
                ),
            ).fetchone()  # fmt: skip
            assert linha is not None
            nota_id: UUID = linha[0]
            with conexao.cursor() as cur:
                cur.executemany(
                    "INSERT INTO nota_item (nota_id, escritorio_id, cliente_id, numero, codigo,"
                    " descricao, ncm, cfop, valor, desconto, cst_icms, cst_pis, cst_cofins,"
                    " cst_ibs_cbs, c_class_trib, base_ibs_cbs, valor_ibs, valor_cbs)"
                    " VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s,"
                    " %s, %s)",
                    [
                        (
                            nota_id, usuario.escritorio_id, cliente_id, i.numero, i.codigo,
                            i.descricao, i.ncm, i.cfop, i.valor, i.desconto, i.cst_icms,
                            i.cst_pis, i.cst_cofins, i.cst_ibs_cbs, i.c_class_trib,
                            i.base_ibs_cbs, i.valor_ibs, i.valor_cbs,
                        )
                        for i in nota.itens
                    ],
                )  # fmt: skip
    except psycopg.errors.UniqueViolation as erro:
        if erro.diag.constraint_name == "nota_unica_por_cliente":
            raise NotaDuplicada(nota.chave) from None
        raise
    return nota_id


def listar_notas(
    conexao: psycopg.Connection, usuario: Usuario, cliente_id: UUID
) -> list[NotaResumo]:
    with abrir_sessao(conexao, usuario.escritorio_id, cliente_id):
        linhas = conexao.execute(
            "SELECT n.id, n.chave, n.modelo, n.numero, n.emissao, n.saida, n.situacao,"
            " (SELECT count(*) FROM nota_item i WHERE i.nota_id = n.id), n.total_nota,"
            " jsonb_array_length(n.divergencias), n.importado_em"
            " FROM nota_fiscal n ORDER BY n.emissao DESC, n.numero"
        ).fetchall()
    return [NotaResumo(*linha) for linha in linhas]
