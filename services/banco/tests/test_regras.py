from datetime import date
from decimal import Decimal
from uuid import UUID

import psycopg
import pytest

from banco import abrir_sessao
from banco.autenticacao import Papel, PermissaoNegada, Usuario, cadastrar_usuario
from banco.regras import (
    RegraNaoEncontrada,
    cadastrar_regra,
    encerrar_regra,
    regra_vigente,
    revisar_regra,
)

SENHA = "uma-senha-longa-123"


def _usuario(con: psycopg.Connection, esc: UUID, email: str, papel: Papel) -> Usuario:
    uid = cadastrar_usuario(con, esc, email, email, papel, SENHA)
    return Usuario(uid, esc, email, email, papel)


@pytest.fixture()
def esc(conexao: psycopg.Connection) -> UUID:
    conexao.execute("RESET ROLE")
    linha = conexao.execute("INSERT INTO escritorio (nome) VALUES ('E') RETURNING id").fetchone()
    conexao.execute("SET ROLE agentico_app")
    conexao.commit()
    assert linha is not None
    return linha[0]  # type: ignore[no-any-return]


@pytest.fixture()
def contador(conexao: psycopg.Connection, esc: UUID) -> Usuario:
    return _usuario(conexao, esc, "c@x.com", Papel.CONTADOR_RESPONSAVEL)


@pytest.fixture()
def analista(conexao: psycopg.Connection, esc: UUID) -> Usuario:
    return _usuario(conexao, esc, "u@x.com", Papel.USUARIO)


def _nova(
    con: psycopg.Connection, quem: Usuario, valor: str, inicio: str, fim: str | None = None,
    cliente_id: UUID | None = None, chave: str = "aliquota",
) -> UUID:  # fmt: skip
    return cadastrar_regra(
        con, quem, tributo="cbs", chave=chave, valor=Decimal(valor), unidade="percentual",
        norma="Norma fictícia de teste", descricao="d", vigencia_inicio=date.fromisoformat(inicio),
        vigencia_fim=date.fromisoformat(fim) if fim else None, cliente_id=cliente_id,
    )  # fmt: skip


def test_regra_sem_revisao_nao_e_usada(
    conexao: psycopg.Connection, esc: UUID, contador: Usuario
) -> None:
    _nova(conexao, contador, "0.9", "2027-01-01")
    with pytest.raises(RegraNaoEncontrada):
        regra_vigente(conexao, esc, "CBS", "aliquota", date(2027, 3, 1))


def test_regra_revisada_e_escolhida_pela_data_do_fato_gerador(
    conexao: psycopg.Connection, esc: UUID, contador: Usuario
) -> None:
    antiga = _nova(conexao, contador, "0.90", "2027-01-01")
    revisar_regra(conexao, contador, antiga)
    encerrar_regra(conexao, contador, antiga, date(2027, 12, 31))
    nova = _nova(conexao, contador, "1.50", "2028-01-01")
    revisar_regra(conexao, contador, nova)

    assert regra_vigente(conexao, esc, "cbs", "aliquota", date(2027, 6, 30)).valor == Decimal("0.9")
    assert regra_vigente(conexao, esc, "CBS", "aliquota", date(2027, 12, 31)).id == antiga
    assert regra_vigente(conexao, esc, "CBS", "aliquota", date(2028, 1, 1)).id == nova
    with pytest.raises(RegraNaoEncontrada):
        regra_vigente(conexao, esc, "CBS", "aliquota", date(2026, 12, 31))


def test_mudar_a_data_e_so_dado_nao_codigo(
    conexao: psycopg.Connection, esc: UUID, contador: Usuario
) -> None:
    r1 = _nova(conexao, contador, "1", "2027-01-01")
    revisar_regra(conexao, contador, r1)
    assert regra_vigente(conexao, esc, "CBS", "aliquota", date(2027, 5, 1)).id == r1
    encerrar_regra(conexao, contador, r1, date(2027, 4, 30))
    r2 = _nova(conexao, contador, "2", "2027-05-01")
    revisar_regra(conexao, contador, r2)
    assert regra_vigente(conexao, esc, "CBS", "aliquota", date(2027, 5, 1)).id == r2


def test_so_o_contador_responsavel_revisa(
    conexao: psycopg.Connection, contador: Usuario, analista: Usuario
) -> None:
    regra = _nova(conexao, analista, "1", "2027-01-01")
    with pytest.raises(PermissaoNegada):
        revisar_regra(conexao, analista, regra)


def test_banco_recusa_revisao_por_quem_nao_e_contador(
    conexao: psycopg.Connection, esc: UUID, analista: Usuario
) -> None:
    regra = _nova(conexao, analista, "1", "2027-01-01")
    with pytest.raises(psycopg.errors.InsufficientPrivilege), abrir_sessao(conexao, esc):
        conexao.execute(
            "UPDATE regra SET revisado_por = %s, revisado_em = now() WHERE id = %s",
            (analista.id, regra),
        )


def test_vigencias_revisadas_nao_podem_se_sobrepor(
    conexao: psycopg.Connection, contador: Usuario
) -> None:
    a = _nova(conexao, contador, "1", "2027-01-01", "2027-12-31")
    b = _nova(conexao, contador, "2", "2027-06-01")
    revisar_regra(conexao, contador, a)
    with pytest.raises(psycopg.errors.ExclusionViolation):
        revisar_regra(conexao, contador, b)


def test_regra_revisada_nao_muda_de_valor_nem_e_apagada(
    conexao: psycopg.Connection, esc: UUID, contador: Usuario
) -> None:
    r = _nova(conexao, contador, "1", "2027-01-01")
    revisar_regra(conexao, contador, r)
    with pytest.raises(psycopg.errors.IntegrityConstraintViolation), abrir_sessao(conexao, esc):
        conexao.execute("UPDATE regra SET valor = 99 WHERE id = %s", (r,))
    with pytest.raises(psycopg.errors.IntegrityConstraintViolation), abrir_sessao(conexao, esc):
        conexao.execute("DELETE FROM regra WHERE id = %s", (r,))
    with pytest.raises(psycopg.errors.IntegrityConstraintViolation), abrir_sessao(conexao, esc):
        conexao.execute("UPDATE regra SET vigencia_inicio = '2020-01-01' WHERE id = %s", (r,))
    assert regra_vigente(conexao, esc, "CBS", "aliquota", date(2027, 2, 1)).valor == Decimal("1")


def test_vigencia_ja_encerrada_nao_pode_ser_estendida(
    conexao: psycopg.Connection, esc: UUID, contador: Usuario
) -> None:
    r = _nova(conexao, contador, "1", "2027-01-01")
    revisar_regra(conexao, contador, r)
    encerrar_regra(conexao, contador, r, date(2027, 3, 31))
    with pytest.raises(psycopg.errors.IntegrityConstraintViolation), abrir_sessao(conexao, esc):
        conexao.execute("UPDATE regra SET vigencia_fim = '2099-12-31' WHERE id = %s", (r,))


def test_regra_do_cliente_tem_preferencia_e_nao_vaza_para_outro(
    conexao: psycopg.Connection, esc: UUID, contador: Usuario
) -> None:
    with abrir_sessao(conexao, esc):
        ids = [
            conexao.execute(
                "INSERT INTO cliente (escritorio_id, nome) VALUES (%s, %s) RETURNING id", (esc, n)
            ).fetchone()
            for n in ("C1", "C2")
        ]
    c1, c2 = (i[0] for i in ids if i)
    geral = _nova(conexao, contador, "1", "2027-01-01")
    propria = _nova(conexao, contador, "5", "2027-01-01", cliente_id=c1)
    revisar_regra(conexao, contador, geral)
    revisar_regra(conexao, contador, propria)
    d = date(2027, 6, 1)
    assert regra_vigente(conexao, esc, "CBS", "aliquota", d).id == geral
    assert regra_vigente(conexao, esc, "CBS", "aliquota", d, c1).id == propria
    assert regra_vigente(conexao, esc, "CBS", "aliquota", d, c2).id == geral


def test_regra_de_outro_escritorio_nao_e_usada(
    conexao: psycopg.Connection, esc: UUID, contador: Usuario
) -> None:
    conexao.execute("RESET ROLE")
    outro_linha = conexao.execute(
        "INSERT INTO escritorio (nome) VALUES ('Outro') RETURNING id"
    ).fetchone()
    conexao.execute("SET ROLE agentico_app")
    conexao.commit()
    assert outro_linha is not None
    r = _nova(conexao, contador, "1", "2027-01-01")
    revisar_regra(conexao, contador, r)
    with pytest.raises(RegraNaoEncontrada):
        regra_vigente(conexao, outro_linha[0], "CBS", "aliquota", date(2027, 6, 1))


def test_versao_identifica_regra_e_revisao(
    conexao: psycopg.Connection, esc: UUID, contador: Usuario
) -> None:
    r = _nova(conexao, contador, "1", "2027-01-01")
    revisar_regra(conexao, contador, r)
    regra = regra_vigente(conexao, esc, "CBS", "aliquota", date(2027, 6, 1))
    assert regra.versao.startswith(str(r)) and "sem-revisao" not in regra.versao
    assert regra.revisado_por == contador.id
