"""Como o escritório e o contador aparecem no parecer: logo e registro no CRC."""

import re
from dataclasses import dataclass

import psycopg

from banco.autenticacao import Acao, Usuario, exigir
from banco.sessao import abrir_sessao

TAMANHO_DA_LOGO = 512_000
_ASSINATURAS = ((b"\x89PNG\r\n\x1a\n", "image/png"), (b"\xff\xd8\xff", "image/jpeg"))
_UFS = (
    "AC AL AM AP BA CE DF ES GO MA MG MS MT PA PB PE PI PR RJ RN RO RR RS SC SE SP TO"
).split()
# UF, seis dígitos, tipo do registro e, às vezes, dígito: "SP-123456/O-7", "1SP123456/O-7".
_CRC = re.compile(r"^\d?([A-Z]{2})-?\d{6}/?[OPTS](-?\d)?(-?[TS]-?[A-Z]{2})?$")


class IdentidadeInvalida(ValueError):
    """A mensagem é para o usuário."""


@dataclass(frozen=True)
class Logo:
    conteudo: bytes
    tipo: str


@dataclass(frozen=True)
class Identidade:
    nome: str
    logo: Logo | None
    crc: str | None  # o de quem consultou


def obter_identidade(conexao: psycopg.Connection, usuario: Usuario) -> Identidade:
    with abrir_sessao(conexao, usuario.escritorio_id):
        linha = conexao.execute(
            "SELECT e.nome, e.logo, e.logo_tipo, u.crc FROM escritorio e"
            " JOIN usuario u ON u.escritorio_id = e.id WHERE u.id = %s",
            (usuario.id,),
        ).fetchone()
    assert linha is not None
    return Identidade(linha[0], Logo(linha[1], linha[2]) if linha[1] else None, linha[3])


def gravar_crc(conexao: psycopg.Connection, usuario: Usuario, crc: str) -> None:
    """Cada contador responsável informa o próprio registro. Vazio apaga."""
    exigir(usuario, Acao.APROVAR)
    texto = re.sub(r"\s+", "", crc).upper().removeprefix("CRC").lstrip("-/")
    if texto:
        m = _CRC.match(texto)
        if m is None or m[1] not in _UFS or len(texto) > 20:
            raise IdentidadeInvalida("Informe o CRC como no registro, por exemplo SP-123456/O-7")
    with abrir_sessao(conexao, usuario.escritorio_id):
        conexao.execute("UPDATE usuario SET crc = %s WHERE id = %s", (texto or None, usuario.id))


def gravar_logo(conexao: psycopg.Connection, usuario: Usuario, conteudo: bytes | None) -> None:
    """Só PNG e JPEG, pelo conteúdo e não pelo nome. SVG fica de fora porque pode levar script."""
    exigir(usuario, Acao.CONFIGURAR_ESCRITORIO)
    tipo = None
    if conteudo is not None:
        if len(conteudo) > TAMANHO_DA_LOGO:
            raise IdentidadeInvalida("A logo passa de 500 KB")
        tipo = next((t for inicio, t in _ASSINATURAS if conteudo.startswith(inicio)), None)
        if tipo is None:
            raise IdentidadeInvalida("Envie a logo em PNG ou JPEG")
    with abrir_sessao(conexao, usuario.escritorio_id):
        conexao.execute(
            "UPDATE escritorio SET logo = %s, logo_tipo = %s WHERE id = %s",
            (conteudo, tipo, usuario.escritorio_id),
        )
