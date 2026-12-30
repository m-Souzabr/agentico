from dataclasses import replace
from datetime import date
from decimal import Decimal
from uuid import UUID

import psycopg
import pytest

from banco import abrir_sessao
from banco.autenticacao import Papel, Usuario, cadastrar_usuario
from banco.notas import (
    ItemParaGravar,
    NotaDeOutroCliente,
    NotaDuplicada,
    NotaInvalida,
    NotaParaGravar,
    chaves_existentes,
    gravar_nota,
    listar_notas,
)

SENHA = "uma-senha-longa-123"
CNPJ = "11222333000181"
CHAVE = "35270311222333000181550010000000011000000010"


def _item(n: int = 1, **kw: object) -> ItemParaGravar:
    base = dict(
        numero=n, codigo=f"P{n}", descricao=f"Produto {n}", ncm="19059090", cfop="5102",
        valor=Decimal("100.00"), desconto=Decimal("0"), cst_icms="00", cst_pis="01",
        cst_cofins="01", cst_ibs_cbs="000", c_class_trib="000001",
        base_ibs_cbs=Decimal("100.00"), valor_ibs=Decimal("0.10"), valor_cbs=Decimal("0.90"),
    )  # fmt: skip
    return ItemParaGravar(**{**base, **kw})  # type: ignore[arg-type]


def _nota(**kw: object) -> NotaParaGravar:
    base = dict(
        chave=CHAVE, modelo="55", serie="1", numero="1", emissao=date(2027, 3, 10), saida=True,
        emitente=CNPJ, destinatario="99888777000166", situacao="autorizada",
        total_produtos=Decimal("100.00"), total_desconto=Decimal("0"),
        total_nota=Decimal("100.00"), total_ibs=Decimal("0.10"), total_cbs=Decimal("0.90"),
        divergencias=["aviso de teste"], itens=[_item()],
    )  # fmt: skip
    return NotaParaGravar(**{**base, **kw})  # type: ignore[arg-type]


def _escritorio(con: psycopg.Connection, nome: str, email: str) -> tuple[Usuario, UUID]:
    con.execute("RESET ROLE")
    esc = con.execute("INSERT INTO escritorio (nome) VALUES (%s) RETURNING id", (nome,)).fetchone()
    con.execute("SET ROLE agentico_app")
    con.commit()
    assert esc is not None
    uid = cadastrar_usuario(con, esc[0], email, nome, Papel.USUARIO, SENHA)
    u = Usuario(uid, esc[0], email, nome, Papel.USUARIO)
    with abrir_sessao(con, u.escritorio_id):
        cli = con.execute(
            "INSERT INTO cliente (escritorio_id, nome, cnpj)"
            " VALUES (%s, 'Cliente', %s) RETURNING id",
            (u.escritorio_id, CNPJ),
        ).fetchone()
    assert cli is not None
    return u, cli[0]


def _documento(con: psycopg.Connection, u: Usuario, cliente: UUID, hash_: str = "a") -> UUID:
    with abrir_sessao(con, u.escritorio_id, cliente):
        linha = con.execute(
            "INSERT INTO documento (escritorio_id, cliente_id, nome, tipo, caminho, competencia,"
            " hash_sha256, tamanho_bytes) VALUES (%s, %s, 'n.xml', 'xml', 'k', '2027-03-01', %s, 1)"
            " RETURNING id",
            (u.escritorio_id, cliente, hash_ * 64),
        ).fetchone()
    assert linha is not None
    return linha[0]  # type: ignore[no-any-return]


@pytest.fixture()
def cen(conexao: psycopg.Connection) -> tuple[Usuario, UUID, UUID]:
    u, cli = _escritorio(conexao, "A", "a@x.com")
    return u, cli, _documento(conexao, u, cli)


def test_grava_nota_e_itens_e_lista(
    conexao: psycopg.Connection, cen: tuple[Usuario, UUID, UUID]
) -> None:
    u, cli, doc = cen
    nid = gravar_nota(
        conexao, u, cliente_id=cli, documento_id=doc, nota=_nota(itens=[_item(1), _item(2)])
    )
    (resumo,) = listar_notas(conexao, u, cli)
    assert (resumo.id, resumo.chave, resumo.n_itens, resumo.n_divergencias) == (nid, CHAVE, 2, 1)
    assert resumo.total_nota == Decimal("100.00") and resumo.emissao == date(2027, 3, 10)
    with abrir_sessao(conexao, u.escritorio_id, cli):
        linha = conexao.execute(
            "SELECT ncm, cfop, cst_ibs_cbs, c_class_trib, valor_cbs FROM nota_item WHERE numero = 2"
        ).fetchone()
    assert linha == ("19059090", "5102", "000", "000001", Decimal("0.90"))
    assert chaves_existentes(conexao, u, cli, [CHAVE, "x"]) == {CHAVE}
    assert chaves_existentes(conexao, u, cli, []) == set()


def test_nota_de_outro_cnpj_e_cliente_sem_cnpj_sao_recusados(
    conexao: psycopg.Connection, cen: tuple[Usuario, UUID, UUID]
) -> None:
    u, cli, doc = cen
    alheia = _nota(emitente="55666777000188", destinatario="99888777000166")
    with pytest.raises(NotaDeOutroCliente, match="não é deste cliente"):
        gravar_nota(conexao, u, cliente_id=cli, documento_id=doc, nota=alheia)
    como_destino = _nota(emitente="55666777000188", destinatario=CNPJ)
    gravar_nota(
        conexao, u, cliente_id=cli, documento_id=doc, nota=como_destino
    )  # destinatário vale
    with abrir_sessao(conexao, u.escritorio_id):
        sem = conexao.execute(
            "INSERT INTO cliente (escritorio_id, nome) VALUES (%s, 'Sem CNPJ') RETURNING id",
            (u.escritorio_id,),
        ).fetchone()
    assert sem is not None
    with pytest.raises(NotaDeOutroCliente, match="Cadastre o CNPJ"):
        gravar_nota(
            conexao, u, cliente_id=sem[0], documento_id=doc, nota=_nota(chave=CHAVE[:-1] + "9")
        )
    assert len(listar_notas(conexao, u, cli)) == 1


def test_chave_repetida_no_mesmo_cliente_e_recusada(
    conexao: psycopg.Connection, cen: tuple[Usuario, UUID, UUID]
) -> None:
    u, cli, doc = cen
    gravar_nota(conexao, u, cliente_id=cli, documento_id=doc, nota=_nota())
    with pytest.raises(NotaDuplicada):
        gravar_nota(conexao, u, cliente_id=cli, documento_id=doc, nota=_nota())
    assert len(listar_notas(conexao, u, cli)) == 1


def test_item_repetido_nao_vira_duplicada_e_nao_deixa_nota_pela_metade(
    conexao: psycopg.Connection, cen: tuple[Usuario, UUID, UUID]
) -> None:
    u, cli, doc = cen
    with pytest.raises(psycopg.errors.UniqueViolation):
        gravar_nota(
            conexao, u, cliente_id=cli, documento_id=doc, nota=_nota(itens=[_item(1), _item(1)])
        )
    conexao.rollback()
    conexao.execute("SET ROLE agentico_app")
    assert listar_notas(conexao, u, cli) == []


def test_sem_emissao_ou_sem_itens_e_invalida(
    conexao: psycopg.Connection, cen: tuple[Usuario, UUID, UUID]
) -> None:
    u, cli, doc = cen
    for ruim in (_nota(emissao=None), _nota(itens=[])):
        with pytest.raises(NotaInvalida):
            gravar_nota(conexao, u, cliente_id=cli, documento_id=doc, nota=ruim)


def test_nota_importada_nao_muda_nem_some(
    conexao: psycopg.Connection, cen: tuple[Usuario, UUID, UUID]
) -> None:
    u, cli, doc = cen
    gravar_nota(conexao, u, cliente_id=cli, documento_id=doc, nota=_nota())
    comandos = ("UPDATE nota_fiscal SET situacao = 'x'", "DELETE FROM nota_item")
    for sql in comandos:  # o papel da aplicação nem tem o privilégio
        with (
            pytest.raises(psycopg.errors.InsufficientPrivilege),
            abrir_sessao(conexao, u.escritorio_id, cli),
        ):
            conexao.execute(sql)
    conexao.execute("RESET ROLE")
    for sql in comandos:  # e nem o dono da tabela consegue: o gatilho barra
        with pytest.raises(psycopg.errors.IntegrityConstraintViolation), conexao.transaction():
            conexao.execute(sql)
    conexao.execute("SET ROLE agentico_app")
    assert len(listar_notas(conexao, u, cli)) == 1


def test_outro_escritorio_nao_ve_as_notas(
    conexao: psycopg.Connection, cen: tuple[Usuario, UUID, UUID]
) -> None:
    u, cli, doc = cen
    gravar_nota(conexao, u, cliente_id=cli, documento_id=doc, nota=_nota())
    outro, cli_b = _escritorio(conexao, "B", "b@x.com")
    assert listar_notas(conexao, outro, cli_b) == []
    assert listar_notas(conexao, outro, cli) == []
    assert chaves_existentes(conexao, outro, cli, [CHAVE]) == set()
    mesma = replace(_nota(), chave=CHAVE)
    gravar_nota(
        conexao, outro, cliente_id=cli_b, documento_id=_documento(conexao, outro, cli_b), nota=mesma
    )
    assert (
        len(listar_notas(conexao, outro, cli_b)) == 1
    )  # mesma chave em outro escritório é outra linha
