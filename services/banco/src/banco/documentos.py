"""Pasta por cliente: upload por competência, original preservado com hash."""

import hashlib
import hmac
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import PurePosixPath, PureWindowsPath
from uuid import UUID

import psycopg

from banco.armazenamento import Armazenamento
from banco.autenticacao import Usuario
from banco.sessao import abrir_sessao

TAMANHO_MAXIMO = 50 * 1024 * 1024


class DocumentoInvalido(Exception):
    pass


class DocumentoNaoEncontrado(Exception):
    pass


class ArquivoCorrompido(Exception):
    """O conteúdo guardado não confere com o hash registrado."""


@dataclass(frozen=True)
class Documento:
    id: UUID
    cliente_id: UUID
    competencia: date
    nome: str
    tipo: str
    hash_sha256: str
    tamanho_bytes: int
    chave: str


_COLUNAS = "id, cliente_id, competencia, nome, tipo, hash_sha256, tamanho_bytes, caminho"


def _nome_seguro(nome: str) -> str:
    base = PureWindowsPath(PurePosixPath(nome).name).name
    base = base.strip().replace("\x00", "")
    if not base or base in (".", ".."):
        raise DocumentoInvalido("Nome de arquivo inválido")
    return base[:200]


def enviar_documento(  # noqa: PLR0913
    conexao: psycopg.Connection,
    armazenamento: Armazenamento,
    usuario: Usuario,
    *,
    cliente_id: UUID,
    competencia: date,
    nome: str,
    tipo: str,
    conteudo: bytes,
) -> Documento:
    """Guarda o original e registra hash, cliente e competência. O mesmo arquivo não duplica."""
    if competencia.day != 1:
        raise DocumentoInvalido("A competência é sempre o primeiro dia do mês")
    if not conteudo:
        raise DocumentoInvalido("Arquivo vazio")
    if len(conteudo) > TAMANHO_MAXIMO:
        raise DocumentoInvalido("Arquivo acima do tamanho máximo")
    nome = _nome_seguro(nome)
    hash_ = hashlib.sha256(conteudo).hexdigest()
    chave = f"{usuario.escritorio_id}/{cliente_id}/{competencia:%Y-%m}/{hash_}"
    with abrir_sessao(conexao, usuario.escritorio_id, cliente_id):
        existente = conexao.execute(
            f"SELECT {_COLUNAS} FROM documento"  # noqa: S608
            " WHERE cliente_id = %s AND competencia = %s AND hash_sha256 = %s",
            (cliente_id, competencia, hash_),
        ).fetchone()
        if existente:
            return Documento(*existente)
        if not armazenamento.existe(chave):
            armazenamento.gravar(chave, conteudo)
        linha = conexao.execute(
            "INSERT INTO documento (escritorio_id, cliente_id, competencia, nome, tipo, caminho,"
            " hash_sha256, tamanho_bytes) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)"
            f" RETURNING {_COLUNAS}",  # noqa: S608
            (
                usuario.escritorio_id,
                cliente_id,
                competencia,
                nome,
                tipo,
                chave,
                hash_,
                len(conteudo),
            ),
        ).fetchone()
    assert linha is not None
    return Documento(*linha)


def listar_documentos(
    conexao: psycopg.Connection,
    usuario: Usuario,
    cliente_id: UUID,
    competencia: date | None = None,
) -> list[Documento]:
    with abrir_sessao(conexao, usuario.escritorio_id, cliente_id):
        linhas = conexao.execute(
            f"SELECT {_COLUNAS} FROM documento"  # noqa: S608
            " WHERE (%s::date IS NULL OR competencia = %s) ORDER BY competencia, nome",
            (competencia, competencia),
        ).fetchall()
    return [Documento(*linha) for linha in linhas]


def ler_documento(
    conexao: psycopg.Connection,
    armazenamento: Armazenamento,
    usuario: Usuario,
    documento_id: UUID,
    cliente_id: UUID,
) -> bytes:
    """Devolve o original, só se o documento pertencer ao cliente da sessão."""
    with abrir_sessao(conexao, usuario.escritorio_id, cliente_id):
        linha = conexao.execute(
            f"SELECT {_COLUNAS} FROM documento WHERE id = %s",  # noqa: S608
            (documento_id,),
        ).fetchone()
    if linha is None:
        raise DocumentoNaoEncontrado(str(documento_id))
    documento = Documento(*linha)
    conteudo = armazenamento.ler(documento.chave)
    if not hmac.compare_digest(hashlib.sha256(conteudo).hexdigest(), documento.hash_sha256):
        raise ArquivoCorrompido(str(documento_id))
    return conteudo


def envios_por_tipo(
    conexao: psycopg.Connection,
    usuario: Usuario,
    cliente_id: UUID,
    tipos: tuple[str, ...],
) -> list[tuple[Documento, datetime]]:
    """Documentos dos tipos pedidos, do mais recente ao mais antigo, com a data do envio."""
    with abrir_sessao(conexao, usuario.escritorio_id, cliente_id):
        linhas = conexao.execute(
            f"SELECT {_COLUNAS}, criado_em FROM documento"  # noqa: S608
            " WHERE tipo = ANY(%s) ORDER BY criado_em DESC, id",
            (list(tipos),),
        ).fetchall()
    return [(Documento(*linha[:-1]), linha[-1]) for linha in linhas]
