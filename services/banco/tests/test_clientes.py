from datetime import date
from uuid import UUID

import psycopg
import pytest

from banco import abrir_sessao
from banco.autenticacao import Papel, Usuario, cadastrar_usuario
from banco.clientes import (
    ClienteInvalido,
    criar_cliente,
    listar_clientes,
    obter_cliente,
)
from banco.cnpj import CnpjInvalido, formatar, normalizar, validar

SENHA = "uma-senha-longa-123"


@pytest.mark.parametrize(
    "cnpj",
    ["11.222.333/0001-81", "11222333000181", "12.ABC.345/01DE-35", "12abc34501de35"],
)
def test_cnpj_valido_numerico_e_alfanumerico(cnpj: str) -> None:
    assert validar(cnpj) == normalizar(cnpj)


@pytest.mark.parametrize(
    "cnpj",
    ["11.222.333/0001-82", "12.ABC.345/01DE-36", "00000000000000", "123", "12.ABC.345/01DE-3X", ""],
)
def test_cnpj_invalido(cnpj: str) -> None:
    with pytest.raises(CnpjInvalido):
        validar(cnpj)


def test_formatar_cnpj() -> None:
    assert formatar("12ABC34501DE35") == "12.ABC.345/01DE-35"


@pytest.fixture()
def usuarios(conexao: psycopg.Connection) -> tuple[Usuario, Usuario]:
    conexao.execute("RESET ROLE")
    ids = [
        conexao.execute("INSERT INTO escritorio (nome) VALUES (%s) RETURNING id", (n,)).fetchone()
        for n in ("A", "B")
    ]
    conexao.execute("SET ROLE agentico_app")
    conexao.commit()
    out = []
    for i, (linha, email) in enumerate(zip(ids, ("a@x.com", "b@x.com"), strict=True)):
        assert linha is not None
        uid = cadastrar_usuario(conexao, linha[0], email, f"U{i}", Papel.USUARIO, SENHA)
        out.append(Usuario(uid, linha[0], email, f"U{i}", Papel.USUARIO))
    return out[0], out[1]


def _doc(con: psycopg.Connection, u: Usuario, cliente: UUID, tipo: str, hash_: str) -> None:
    with abrir_sessao(con, u.escritorio_id, cliente):
        con.execute(
            "INSERT INTO documento (escritorio_id, cliente_id, nome, tipo, caminho, competencia,"
            " hash_sha256, tamanho_bytes) VALUES (%s, %s, 'x', %s, 'k', '2027-02-01', %s, 1)",
            (u.escritorio_id, cliente, tipo, hash_ * 64),
        )


def test_cadastro_guarda_cnpj_normalizado_e_lista(
    conexao: psycopg.Connection, usuarios: tuple[Usuario, Usuario]
) -> None:
    a, _ = usuarios
    cid = criar_cliente(
        conexao, a, nome="  Padaria   Modelo ", cnpj="12.abc.345/01de-35", regime="simples"
    )
    (cli,) = listar_clientes(conexao, a)
    assert (cli.id, cli.nome, cli.cnpj, cli.regime) == (
        cid,
        "Padaria Modelo",
        "12ABC34501DE35",
        "simples",
    )
    assert cli.dados_faltando and cli.proximo_passo == "Enviar o balancete"


def test_validacoes_do_cadastro(
    conexao: psycopg.Connection, usuarios: tuple[Usuario, Usuario]
) -> None:
    a, _ = usuarios
    for ruim in (
        {"nome": "", "cnpj": "11.222.333/0001-81", "regime": "real"},
        {"nome": "X", "cnpj": "11.222.333/0001-82", "regime": "real"},
        {"nome": "X", "cnpj": "11.222.333/0001-81", "regime": "mei"},
    ):
        with pytest.raises(ClienteInvalido):
            criar_cliente(conexao, a, **ruim)
    criar_cliente(conexao, a, nome="X", cnpj="11.222.333/0001-81", regime=None)
    with pytest.raises(ClienteInvalido, match="Já existe"):
        criar_cliente(conexao, a, nome="Y", cnpj="11222333000181", regime="real")


def test_mesmo_cnpj_em_outro_escritorio_e_permitido_e_isolado(
    conexao: psycopg.Connection, usuarios: tuple[Usuario, Usuario]
) -> None:
    a, b = usuarios
    criar_cliente(conexao, a, nome="De A", cnpj="11.222.333/0001-81", regime="real")
    criar_cliente(conexao, b, nome="De B", cnpj="11.222.333/0001-81", regime="real")
    assert [c.nome for c in listar_clientes(conexao, a)] == ["De A"]
    assert [c.nome for c in listar_clientes(conexao, b)] == ["De B"]


def test_busca_por_nome_e_cnpj_sem_curingas(
    conexao: psycopg.Connection, usuarios: tuple[Usuario, Usuario]
) -> None:
    a, _ = usuarios
    criar_cliente(conexao, a, nome="Padaria Trigo", cnpj="11.222.333/0001-81", regime="simples")
    criar_cliente(conexao, a, nome="Clínica 100%", cnpj="12.ABC.345/01DE-35", regime="presumido")
    assert [c.nome for c in listar_clientes(conexao, a, "trigo")] == ["Padaria Trigo"]
    assert [c.nome for c in listar_clientes(conexao, a, "11.222.333")] == ["Padaria Trigo"]
    assert [c.nome for c in listar_clientes(conexao, a, "100%")] == ["Clínica 100%"]
    assert [c.nome for c in listar_clientes(conexao, a, "%")] == ["Clínica 100%"]  # % é literal
    assert listar_clientes(conexao, a, "_____") == []


def test_situacao_dos_dados_e_proximo_passo(
    conexao: psycopg.Connection, usuarios: tuple[Usuario, Usuario]
) -> None:
    a, _ = usuarios
    cid = criar_cliente(conexao, a, nome="C", cnpj="11.222.333/0001-81", regime="real")
    _doc(conexao, a, cid, "balancete", "a")
    cli = obter_cliente(conexao, a, cid)
    assert cli and cli.tem_balancete and not cli.tem_xml
    assert cli.proximo_passo == "Enviar os XML das notas" and cli.ultima_competencia == date(
        2027, 2, 1
    )
    _doc(conexao, a, cid, "xml", "b")
    cli = obter_cliente(conexao, a, cid)
    assert cli and not cli.dados_faltando and cli.proximo_passo == "Pronto para a análise"
    assert cli.n_documentos == 2


def test_cliente_de_outro_escritorio_nao_e_obtido(
    conexao: psycopg.Connection, usuarios: tuple[Usuario, Usuario]
) -> None:
    a, b = usuarios
    cid = criar_cliente(conexao, a, nome="De A", cnpj="11.222.333/0001-81", regime="real")
    assert obter_cliente(conexao, b, cid) is None
