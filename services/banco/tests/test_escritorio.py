from uuid import UUID

import psycopg
import pytest

from banco.autenticacao import Papel, PermissaoNegada, Usuario, cadastrar_usuario
from banco.escritorio import IdentidadeInvalida, gravar_crc, gravar_logo, obter_identidade

PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 20


def _usuario(con: psycopg.Connection, esc: UUID, papel: Papel) -> Usuario:
    email = f"{papel.value}-{esc}@x.com"
    uid = cadastrar_usuario(con, esc, email, "Ana", papel, "uma-senha-longa-123")
    return Usuario(uid, esc, email, "Ana", papel)


@pytest.fixture()
def escritorios(conexao: psycopg.Connection) -> list[UUID]:
    conexao.execute("RESET ROLE")
    linhas = conexao.execute(
        "INSERT INTO escritorio (nome) VALUES ('A'), ('B') RETURNING id"
    ).fetchall()
    conexao.execute("SET ROLE agentico_app")
    conexao.commit()
    return [linha[0] for linha in linhas]


def test_logo_e_crc_ficam_no_proprio_escritorio(
    conexao: psycopg.Connection, escritorios: list[UUID]
) -> None:
    ana = _usuario(conexao, escritorios[0], Papel.CONTADOR_RESPONSAVEL)
    bia = _usuario(conexao, escritorios[1], Papel.CONTADOR_RESPONSAVEL)
    gravar_crc(conexao, ana, " crc sp-123456/o-7 ")
    gravar_logo(conexao, ana, PNG)
    i = obter_identidade(conexao, ana)
    assert i.crc == "SP-123456/O-7" and i.logo and (i.logo.conteudo, i.logo.tipo) == (
        PNG,
        "image/png",
    )
    outra = obter_identidade(conexao, bia)
    assert (outra.nome, outra.logo, outra.crc) == ("B", None, None)
    gravar_crc(conexao, ana, "")
    gravar_logo(conexao, ana, None)
    i = obter_identidade(conexao, ana)
    assert (i.logo, i.crc) == (None, None)


def test_recusa_crc_e_imagem_invalidos(
    conexao: psycopg.Connection, escritorios: list[UUID]
) -> None:
    ana = _usuario(conexao, escritorios[0], Papel.CONTADOR_RESPONSAVEL)
    for valido in ("1SP123456/O-7", "RJ-012345/O", "SP-123456/O-7-T-RJ"):
        gravar_crc(conexao, ana, valido)
    for crc in ("123456", "XX-123456/O-7", "SP-12345/O", "SP-123456/O-7<b>"):
        with pytest.raises(IdentidadeInvalida):
            gravar_crc(conexao, ana, crc)
    for logo in (b"<svg onload='x'/>", b"", PNG + b"0" * 512_000):
        with pytest.raises(IdentidadeInvalida):
            gravar_logo(conexao, ana, logo)


def test_quem_pode_mudar(conexao: psycopg.Connection, escritorios: list[UUID]) -> None:
    admin = _usuario(conexao, escritorios[0], Papel.ADMINISTRADOR)
    comum = _usuario(conexao, escritorios[0], Papel.USUARIO)
    gravar_logo(conexao, admin, PNG)
    with pytest.raises(PermissaoNegada):
        gravar_crc(conexao, admin, "SP-123456/O-7")
    with pytest.raises(PermissaoNegada):
        gravar_logo(conexao, comum, None)
