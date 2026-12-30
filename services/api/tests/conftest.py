import os
import uuid
from collections.abc import Callable, Iterator
from pathlib import Path

import psycopg
import pytest
from banco import aplicar_migracoes
from banco.armazenamento import ArmazenamentoLocal
from banco.autenticacao import Papel, cadastrar_usuario
from fastapi.testclient import TestClient
from psycopg.conninfo import make_conninfo

from api.app import Configuracao, criar_app

URL_ADMIN = os.environ.get("AGENTICO_TEST_DATABASE_URL", "postgresql://localhost/postgres")
SENHA = "uma-senha-longa-123"


@pytest.fixture()
def banco() -> Iterator[Callable[[], psycopg.Connection]]:
    nome = f"agentico_api_{uuid.uuid4().hex[:12]}"
    admin = psycopg.connect(URL_ADMIN, autocommit=True)
    admin.execute(f'CREATE DATABASE "{nome}"')
    info = make_conninfo(URL_ADMIN, dbname=nome)
    with psycopg.connect(info) as con:
        aplicar_migracoes(con)
    try:
        yield lambda: psycopg.connect(info)
    finally:
        admin.execute(f'DROP DATABASE "{nome}" WITH (FORCE)')
        admin.close()


class Ambiente:
    def __init__(self, banco: Callable[[], psycopg.Connection], pasta: Path) -> None:
        self.banco = banco
        self.relogio_valor = 0.0
        self.config = Configuracao(
            conectar=banco,
            armazenamento=ArmazenamentoLocal(pasta),
            relogio=lambda: self.relogio_valor,
        )
        self.http = TestClient(criar_app(self.config))

    def escritorio(self, nome: str) -> uuid.UUID:
        with self.banco() as con:
            linha = con.execute(
                "INSERT INTO escritorio (nome) VALUES (%s) RETURNING id", (nome,)
            ).fetchone()
            con.commit()
        assert linha is not None
        return linha[0]  # type: ignore[no-any-return]

    def usuario(self, esc: uuid.UUID, email: str, papel: Papel = Papel.USUARIO) -> None:
        with self.banco() as con:
            con.execute("SET ROLE agentico_app")
            cadastrar_usuario(con, esc, email, email, papel, SENHA)

    def entrar(self, email: str) -> dict[str, str]:
        r = self.http.post("/login", json={"email": email, "senha": SENHA})
        assert r.status_code == 200, r.text
        return {"Authorization": f"Bearer {r.json()['token']}"}


@pytest.fixture()
def amb(banco: Callable[[], psycopg.Connection], tmp_path: Path) -> Ambiente:
    return Ambiente(banco, tmp_path / "arquivos")
