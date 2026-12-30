import os
import uuid
from collections.abc import Iterator

import psycopg
import pytest
from psycopg.conninfo import make_conninfo

from banco import aplicar_migracoes

URL_ADMIN = os.environ.get("AGENTICO_TEST_DATABASE_URL", "postgresql://localhost/postgres")


@pytest.fixture()
def conexao() -> Iterator[psycopg.Connection]:
    """Banco temporário, migrado, acessado como o papel da aplicação (sem bypass de RLS)."""
    nome = f"agentico_teste_{uuid.uuid4().hex[:12]}"
    admin = psycopg.connect(URL_ADMIN, autocommit=True)
    admin.execute(f'CREATE DATABASE "{nome}"')
    con = psycopg.connect(make_conninfo(URL_ADMIN, dbname=nome))
    aplicar_migracoes(con)
    con.execute("SET ROLE agentico_app")
    con.commit()
    try:
        yield con
    finally:
        con.close()
        admin.execute(f'DROP DATABASE "{nome}" WITH (FORCE)')
        admin.close()
