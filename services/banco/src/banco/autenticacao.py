"""Login, sessão e papéis de acesso.

Papéis: administrador, contador responsável e usuário. Só o contador responsável
aprova; só o administrador publica skills.
"""

import base64
import hashlib
import hmac
import secrets
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import timedelta
from enum import StrEnum
from uuid import UUID

import psycopg
from psycopg import sql

from banco.sessao import abrir_sessao

DURACAO_SESSAO = timedelta(hours=12)
_SCRYPT_N, _SCRYPT_R, _SCRYPT_P = 2**14, 8, 1
SENHA_MINIMA = 10


class Papel(StrEnum):
    ADMINISTRADOR = "administrador"
    CONTADOR_RESPONSAVEL = "contador_responsavel"
    USUARIO = "usuario"


class Acao(StrEnum):
    APROVAR = "aprovar"
    PUBLICAR_SKILL = "publicar_skill"
    REVISAR_REGRA = "revisar_regra"
    CONFIGURAR_ESCRITORIO = "configurar_escritorio"
    USAR = "usar"


_PERMISSOES: dict[Acao, frozenset[Papel]] = {
    Acao.APROVAR: frozenset({Papel.CONTADOR_RESPONSAVEL}),
    Acao.PUBLICAR_SKILL: frozenset({Papel.ADMINISTRADOR}),
    Acao.REVISAR_REGRA: frozenset({Papel.CONTADOR_RESPONSAVEL}),
    Acao.CONFIGURAR_ESCRITORIO: frozenset({Papel.ADMINISTRADOR, Papel.CONTADOR_RESPONSAVEL}),
    Acao.USAR: frozenset(Papel),
}


class CredenciaisInvalidas(Exception):
    """E-mail ou senha incorretos. A mensagem nunca diz qual dos dois."""


class PermissaoNegada(Exception):
    pass


@dataclass(frozen=True)
class Usuario:
    id: UUID
    escritorio_id: UUID
    email: str
    nome: str
    papel: Papel


@dataclass(frozen=True)
class SessaoAberta:
    token: str
    usuario: Usuario


def pode(papel: Papel, acao: Acao) -> bool:
    return papel in _PERMISSOES[acao]


def exigir(usuario: Usuario, acao: Acao) -> None:
    if not pode(usuario.papel, acao):
        raise PermissaoNegada(f"O papel {usuario.papel.value} não pode executar {acao.value}")


def hash_senha(senha: str) -> str:
    sal = secrets.token_bytes(16)
    derivada = hashlib.scrypt(
        senha.encode(), salt=sal, n=_SCRYPT_N, r=_SCRYPT_R, p=_SCRYPT_P, dklen=32
    )
    partes = (
        "scrypt",
        str(_SCRYPT_N),
        str(_SCRYPT_R),
        str(_SCRYPT_P),
        base64.b64encode(sal).decode(),
        base64.b64encode(derivada).decode(),
    )
    return "$".join(partes)


def verificar_senha(senha: str, armazenado: str) -> bool:
    try:
        _, n, r, p, sal, esperado = armazenado.split("$")
        derivada = hashlib.scrypt(
            senha.encode(), salt=base64.b64decode(sal), n=int(n), r=int(r), p=int(p), dklen=32
        )
        return hmac.compare_digest(derivada, base64.b64decode(esperado))
    except (ValueError, TypeError):
        return False


_HASH_FALSO = hash_senha("senha-que-nunca-existe")


def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


@contextmanager
def _como_auth(conexao: psycopg.Connection) -> Iterator[None]:
    """Assume o papel agentico_auth e sempre devolve o papel anterior ao sair."""
    linha = conexao.execute("SELECT current_user").fetchone()
    assert linha is not None
    anterior = linha[0]
    conexao.execute("SET LOCAL ROLE agentico_auth")
    try:
        yield
    finally:
        conexao.execute(sql.SQL("SET LOCAL ROLE {}").format(sql.Identifier(anterior)))


def cadastrar_usuario(
    conexao: psycopg.Connection,
    escritorio_id: UUID,
    email: str,
    nome: str,
    papel: Papel,
    senha: str,
) -> UUID:
    if len(senha) < SENHA_MINIMA:
        raise ValueError(f"A senha precisa ter ao menos {SENHA_MINIMA} caracteres")
    email = email.strip().lower()
    with abrir_sessao(conexao, escritorio_id):
        linha = conexao.execute(
            "INSERT INTO usuario (escritorio_id, email, nome, papel)"
            " VALUES (%s, %s, %s, %s) RETURNING id",
            (escritorio_id, email, nome, papel.value),
        ).fetchone()
        assert linha is not None
        usuario_id: UUID = linha[0]
        with _como_auth(conexao):
            conexao.execute(
                "INSERT INTO credencial (email, usuario_id, escritorio_id, senha_hash)"
                " VALUES (%s, %s, %s, %s)",
                (email, usuario_id, escritorio_id, hash_senha(senha)),
            )
    return usuario_id


def _carregar_usuario(
    conexao: psycopg.Connection, usuario_id: UUID, escritorio_id: UUID
) -> Usuario | None:
    with abrir_sessao(conexao, escritorio_id):
        linha = conexao.execute(
            "SELECT id, escritorio_id, email, nome, papel FROM usuario WHERE id = %s",
            (usuario_id,),
        ).fetchone()
    if linha is None:
        return None
    return Usuario(linha[0], linha[1], linha[2], linha[3], Papel(linha[4]))


def entrar(conexao: psycopg.Connection, email: str, senha: str) -> SessaoAberta:
    """Confere e-mail e senha e abre uma sessão. O token só existe aqui; o banco guarda o hash."""
    email = email.strip().lower()
    with conexao.transaction(), _como_auth(conexao):
        linha = conexao.execute(
            "SELECT usuario_id, escritorio_id, senha_hash FROM credencial WHERE email = %s",
            (email,),
        ).fetchone()
        valida = verificar_senha(senha, linha[2] if linha else _HASH_FALSO)
        if linha is None or not valida:
            raise CredenciaisInvalidas("E-mail ou senha incorretos")
        token = secrets.token_urlsafe(32)
        conexao.execute(
            "INSERT INTO sessao_login (token_hash, usuario_id, escritorio_id, expira_em)"
            " VALUES (%s, %s, %s, now() + %s)",
            (_hash_token(token), linha[0], linha[1], DURACAO_SESSAO),
        )
    usuario = _carregar_usuario(conexao, linha[0], linha[1])
    if usuario is None:
        raise CredenciaisInvalidas("E-mail ou senha incorretos")
    return SessaoAberta(token, usuario)


def validar_sessao(conexao: psycopg.Connection, token: str) -> Usuario | None:
    """Devolve o usuário da sessão, ou None se ela não existe, expirou ou foi encerrada."""
    with conexao.transaction(), _como_auth(conexao):
        linha = conexao.execute(
            "SELECT usuario_id, escritorio_id FROM sessao_login"
            " WHERE token_hash = %s AND encerrada_em IS NULL AND expira_em > now()",
            (_hash_token(token),),
        ).fetchone()
    if linha is None:
        return None
    return _carregar_usuario(conexao, linha[0], linha[1])


def sair(conexao: psycopg.Connection, token: str) -> None:
    with conexao.transaction(), _como_auth(conexao):
        conexao.execute(
            "UPDATE sessao_login SET encerrada_em = now()"
            " WHERE token_hash = %s AND encerrada_em IS NULL",
            (_hash_token(token),),
        )
