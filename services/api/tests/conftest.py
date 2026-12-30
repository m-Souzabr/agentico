import os
import uuid
from collections.abc import Callable, Iterator
from pathlib import Path

import psycopg
import pytest
from banco import aplicar_migracoes
from banco.armazenamento import ArmazenamentoLocal
from banco.autenticacao import Papel, cadastrar_usuario
from banco.regras import cadastrar_regra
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


def parecer(
    amb: Ambiente, esc: uuid.UUID, cliente_id: uuid.UUID, titulo: str, md: str = "# t\n",
    validade: str | None = None, estado: str = "aprovado",
) -> uuid.UUID:  # fmt: skip
    """Cria um parecer aprovado direto no banco (como contador), para os testes da API."""
    from datetime import date
    from decimal import Decimal

    from banco.artefatos import aprovar_artefato, criar_artefato
    from banco.autenticacao import Usuario
    from banco.regras import regra_vigente, revisar_regra

    with amb.banco() as con:
        con.execute("SET ROLE agentico_app")
        uid = cadastrar_usuario(
            con, esc, f"c-{uuid.uuid4().hex[:6]}@x.com", "Marcia", Papel.CONTADOR_RESPONSAVEL, SENHA
        )
        u = Usuario(uid, esc, "c@x.com", "Marcia", Papel.CONTADOR_RESPONSAVEL)
        chave = f"k{uuid.uuid4().hex[:6]}"
        rid = cadastrar_regra(
            con, u, tributo="CBS", chave=chave, valor=Decimal("1"), unidade="percentual",
            norma="n", descricao="d", vigencia_inicio=date(2027, 1, 1),
        )  # fmt: skip
        revisar_regra(con, u, rid)
        regra = regra_vigente(con, esc, "CBS", chave, date(2027, 3, 1))
        a = criar_artefato(
            con, u, cliente_id=cliente_id, titulo=titulo, conteudo_md=md,
            competencia=date(2027, 3, 1), fontes=["balancete.pdf"], regras=[regra],
            validade=date.fromisoformat(validade) if validade else None,
        )  # fmt: skip
        aprovar_artefato(con, u, a.id)
        if estado != "aprovado":
            from banco import abrir_sessao

            with abrir_sessao(con, esc, cliente_id):
                con.execute("UPDATE artefato SET estado = %s WHERE id = %s", (estado, a.id))
        con.commit()
    return a.id
