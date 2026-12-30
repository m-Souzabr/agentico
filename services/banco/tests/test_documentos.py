import hashlib
from datetime import date
from pathlib import Path
from typing import Any
from uuid import UUID

import psycopg
import pytest

from banco import abrir_sessao
from banco.armazenamento import (
    ArmazenamentoLocal,
    ArmazenamentoS3,
    ArquivoJaExiste,
    ArquivoNaoEncontrado,
)
from banco.autenticacao import Papel, Usuario, cadastrar_usuario
from banco.documentos import (
    ArquivoCorrompido,
    DocumentoInvalido,
    DocumentoNaoEncontrado,
    enviar_documento,
    ler_documento,
    listar_documentos,
)

COMP = date(2027, 3, 1)
CONTEUDO = b"conteudo ficticio de um balancete"


@pytest.fixture()
def esc(conexao: psycopg.Connection) -> UUID:
    conexao.execute("RESET ROLE")
    linha = conexao.execute("INSERT INTO escritorio (nome) VALUES ('E') RETURNING id").fetchone()
    conexao.execute("SET ROLE agentico_app")
    conexao.commit()
    assert linha is not None
    return linha[0]  # type: ignore[no-any-return]


@pytest.fixture()
def usuario(conexao: psycopg.Connection, esc: UUID) -> Usuario:
    uid = cadastrar_usuario(conexao, esc, "u@x.com", "U", Papel.USUARIO, "uma-senha-longa-123")
    return Usuario(uid, esc, "u@x.com", "U", Papel.USUARIO)


def _cliente(con: psycopg.Connection, esc: UUID, nome: str) -> UUID:
    with abrir_sessao(con, esc):
        linha = con.execute(
            "INSERT INTO cliente (escritorio_id, nome) VALUES (%s, %s) RETURNING id", (esc, nome)
        ).fetchone()
    assert linha is not None
    return linha[0]  # type: ignore[no-any-return]


@pytest.fixture()
def clientes(conexao: psycopg.Connection, esc: UUID) -> tuple[UUID, UUID]:
    return _cliente(conexao, esc, "C1"), _cliente(conexao, esc, "C2")


@pytest.fixture()
def disco(tmp_path: Path) -> ArmazenamentoLocal:
    return ArmazenamentoLocal(tmp_path / "arquivos")


def _enviar(
    con: psycopg.Connection, disco: ArmazenamentoLocal, u: Usuario, cli: UUID, **kw: Any
) -> Any:
    args: dict[str, Any] = {
        "cliente_id": cli, "competencia": COMP, "nome": "balancete.pdf", "tipo": "balancete",
        "conteudo": CONTEUDO,
    }  # fmt: skip
    args.update(kw)
    return enviar_documento(con, disco, u, **args)


def test_upload_por_cliente_e_competencia_preserva_original_com_hash(
    conexao: psycopg.Connection, disco: ArmazenamentoLocal, usuario: Usuario, clientes: Any
) -> None:
    c1, _ = clientes
    doc = _enviar(conexao, disco, usuario, c1)
    assert doc.hash_sha256 == hashlib.sha256(CONTEUDO).hexdigest()
    assert doc.competencia == COMP and doc.tamanho_bytes == len(CONTEUDO)
    assert doc.chave.startswith(f"{usuario.escritorio_id}/{c1}/2027-03/")
    assert ler_documento(conexao, disco, usuario, doc.id, c1) == CONTEUDO
    assert [d.id for d in listar_documentos(conexao, usuario, c1)] == [doc.id]
    assert listar_documentos(conexao, usuario, c1, date(2027, 4, 1)) == []


def test_mesmo_arquivo_na_mesma_competencia_nao_duplica(
    conexao: psycopg.Connection, disco: ArmazenamentoLocal, usuario: Usuario, clientes: Any
) -> None:
    c1, _ = clientes
    a = _enviar(conexao, disco, usuario, c1)
    b = _enviar(conexao, disco, usuario, c1, nome="outro-nome.pdf")
    assert a.id == b.id and len(listar_documentos(conexao, usuario, c1)) == 1


def test_arquivo_e_inacessivel_a_partir_de_outro_cliente(
    conexao: psycopg.Connection, disco: ArmazenamentoLocal, usuario: Usuario, clientes: Any
) -> None:
    c1, c2 = clientes
    doc = _enviar(conexao, disco, usuario, c1)
    with pytest.raises(DocumentoNaoEncontrado):
        ler_documento(conexao, disco, usuario, doc.id, c2)
    assert listar_documentos(conexao, usuario, c2) == []


def test_arquivo_e_inacessivel_a_partir_de_outro_escritorio(
    conexao: psycopg.Connection, disco: ArmazenamentoLocal, usuario: Usuario, clientes: Any
) -> None:
    c1, _ = clientes
    doc = _enviar(conexao, disco, usuario, c1)
    conexao.execute("RESET ROLE")
    outro = conexao.execute("INSERT INTO escritorio (nome) VALUES ('O') RETURNING id").fetchone()
    conexao.execute("SET ROLE agentico_app")
    conexao.commit()
    assert outro is not None
    invasor = Usuario(UUID(int=9), outro[0], "i@x.com", "I", Papel.ADMINISTRADOR)
    with pytest.raises(DocumentoNaoEncontrado):
        ler_documento(conexao, disco, invasor, doc.id, c1)


def test_registro_do_original_nao_muda_nem_some(
    conexao: psycopg.Connection,
    disco: ArmazenamentoLocal,
    esc: UUID,
    usuario: Usuario,
    clientes: Any,
) -> None:
    c1, _ = clientes
    doc = _enviar(conexao, disco, usuario, c1)
    for comando in (
        "UPDATE documento SET hash_sha256 = repeat('a', 64) WHERE id = %s",
        "DELETE FROM documento WHERE id = %s",
    ):
        with pytest.raises(psycopg.errors.IntegrityConstraintViolation), abrir_sessao(conexao, esc):
            conexao.execute(comando, (doc.id,))


def test_conteudo_adulterado_no_armazenamento_e_detectado(
    conexao: psycopg.Connection,
    disco: ArmazenamentoLocal,
    tmp_path: Path,
    usuario: Usuario,
    clientes: Any,
) -> None:
    c1, _ = clientes
    doc = _enviar(conexao, disco, usuario, c1)
    (tmp_path / "arquivos" / doc.chave).write_bytes(b"adulterado")
    with pytest.raises(ArquivoCorrompido):
        ler_documento(conexao, disco, usuario, doc.id, c1)


@pytest.mark.parametrize(
    "ajuste",
    [{"competencia": date(2027, 3, 10)}, {"conteudo": b""}, {"nome": ""}, {"nome": ".."}],
)
def test_upload_invalido_e_recusado(
    conexao: psycopg.Connection,
    disco: ArmazenamentoLocal,
    usuario: Usuario,
    clientes: Any,
    ajuste: dict[str, Any],
) -> None:
    with pytest.raises(DocumentoInvalido):
        _enviar(conexao, disco, usuario, clientes[0], **ajuste)


def test_nome_com_caminho_vira_so_o_nome_do_arquivo(
    conexao: psycopg.Connection, disco: ArmazenamentoLocal, usuario: Usuario, clientes: Any
) -> None:
    doc = _enviar(conexao, disco, usuario, clientes[0], nome="../../etc/passwd")
    assert doc.nome == "passwd"
    doc2 = _enviar(conexao, disco, usuario, clientes[0], nome="C:\\temp\\x.pdf", conteudo=b"outro")
    assert doc2.nome == "x.pdf"


def test_armazenamento_local_nao_sobrescreve_nem_sai_da_raiz(tmp_path: Path) -> None:
    disco = ArmazenamentoLocal(tmp_path / "r")
    disco.gravar("a/b", b"1")
    with pytest.raises(ArquivoJaExiste):
        disco.gravar("a/b", b"2")
    assert disco.ler("a/b") == b"1"
    for ruim in ("../fora", "/abs", "a/../../fora", ""):
        with pytest.raises(ValueError):
            disco.gravar(ruim, b"x")
    with pytest.raises(ArquivoNaoEncontrado):
        disco.ler("nao/existe")


class _FakeS3:
    """Simula só o necessário do cliente boto3."""

    class _NoSuchKey(Exception):
        pass

    class _ClientError(Exception):
        def __init__(self, codigo: str) -> None:
            self.response = {"Error": {"Code": codigo}}

    class exceptions:  # noqa: N801
        NoSuchKey: type[Exception]
        ClientError: type[Exception]

    def __init__(self) -> None:
        self.objetos: dict[str, dict[str, Any]] = {}
        self.exceptions.NoSuchKey = self._NoSuchKey
        self.exceptions.ClientError = self._ClientError

    def put_object(self, **kw: Any) -> None:
        self.objetos[kw["Key"]] = kw

    def head_object(self, Bucket: str, Key: str) -> None:  # noqa: N803
        if Key not in self.objetos:
            raise self._ClientError("404")

    def get_object(self, Bucket: str, Key: str) -> dict[str, Any]:  # noqa: N803
        if Key not in self.objetos:
            raise self._NoSuchKey()
        corpo = self.objetos[Key]["Body"]
        return {"Body": type("B", (), {"read": lambda self: corpo})()}


def test_s3_grava_criptografado_na_regiao_de_sao_paulo_e_nao_sobrescreve() -> None:
    assert ArmazenamentoS3.REGIAO == "sa-east-1"
    falso = _FakeS3()
    s3 = ArmazenamentoS3("bucket-teste", falso)
    s3.gravar("e/c/2027-03/abc", b"x")
    assert falso.objetos["e/c/2027-03/abc"]["ServerSideEncryption"] == "AES256"
    assert falso.objetos["e/c/2027-03/abc"]["Bucket"] == "bucket-teste"
    assert s3.ler("e/c/2027-03/abc") == b"x" and s3.existe("e/c/2027-03/abc")
    with pytest.raises(ArquivoJaExiste):
        s3.gravar("e/c/2027-03/abc", b"y")
    with pytest.raises(ArquivoNaoEncontrado):
        s3.ler("nao/existe")
    assert not s3.existe("nao/existe")
