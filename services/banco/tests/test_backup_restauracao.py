import os
import subprocess
import uuid
from collections.abc import Iterator
from pathlib import Path
from urllib.parse import urlparse, urlunparse

import psycopg
import pytest
from psycopg.conninfo import make_conninfo

from banco import abrir_sessao, aplicar_migracoes

URL_ADMIN = os.environ.get("AGENTICO_TEST_DATABASE_URL", "postgresql://localhost/postgres")
SCRIPTS = Path(__file__).resolve().parents[3] / "scripts"


def _url(nome: str) -> str:
    partes = urlparse(URL_ADMIN)
    return urlunparse(partes._replace(path=f"/{nome}"))


@pytest.fixture()
def bancos() -> Iterator["Fabrica"]:
    fabrica = Fabrica()
    yield fabrica
    fabrica.limpar()


class Fabrica:
    def __init__(self) -> None:
        self._admin = psycopg.connect(URL_ADMIN, autocommit=True)
        self._criados: list[str] = []

    def criar(self) -> str:
        nome = f"agentico_bkp_{uuid.uuid4().hex[:12]}"
        self._admin.execute(f'CREATE DATABASE "{nome}"')
        self._criados.append(nome)
        return nome

    def conectar(self, nome: str) -> psycopg.Connection:
        return psycopg.connect(make_conninfo(URL_ADMIN, dbname=nome))

    def limpar(self) -> None:
        for nome in self._criados:
            self._admin.execute(f'DROP DATABASE IF EXISTS "{nome}" WITH (FORCE)')
        self._admin.close()


def _rodar(script: str, *args: str, url: str) -> subprocess.CompletedProcess[str]:
    env = {**os.environ, "AGENTICO_DATABASE_URL": url}
    return subprocess.run(
        [str(SCRIPTS / script), *args], env=env, capture_output=True, text=True, check=False
    )


def _popular(con: psycopg.Connection) -> tuple[str, str]:
    """Dois escritórios com um cliente cada, para provar o isolamento depois de restaurar."""
    ids = []
    for nome in ("Escritório A", "Escritório B"):
        ids.append(
            con.execute(
                "INSERT INTO escritorio (nome) VALUES (%s) RETURNING id", (nome,)
            ).fetchone()
        )
    for (esc_id,), nome in zip(
        (i for i in ids if i), ("Cliente de A", "Cliente de B"), strict=True
    ):
        con.execute("INSERT INTO cliente (escritorio_id, nome) VALUES (%s, %s)", (esc_id, nome))
    con.commit()
    assert ids[0] and ids[1]
    return str(ids[0][0]), str(ids[1][0])


def _clientes_vistos(con: psycopg.Connection, escritorio: str) -> set[str]:
    con.execute("SET ROLE agentico_app")
    try:
        with abrir_sessao(con, uuid.UUID(escritorio)):
            return {r[0] for r in con.execute("SELECT nome FROM cliente")}
    finally:
        con.execute("RESET ROLE")


def test_backup_e_restauracao_preservam_dados_isolamento_e_permissoes(
    bancos: Fabrica, tmp_path: Path
) -> None:
    origem = bancos.criar()
    with bancos.conectar(origem) as con:
        aplicar_migracoes(con)
        esc_a, esc_b = _popular(con)

    backup = _rodar("backup.sh", str(tmp_path), url=_url(origem))
    assert backup.returncode == 0, backup.stderr
    dump = Path(backup.stdout.strip().splitlines()[-1])
    assert dump.exists() and Path(f"{dump}.sha256").exists()

    destino = bancos.criar()
    restauracao = _rodar("restaurar.sh", str(dump), url=_url(destino))
    assert restauracao.returncode == 0, restauracao.stderr

    with bancos.conectar(destino) as con:
        # Dados voltaram e a segurança por linha continua valendo para o papel da aplicação.
        assert _clientes_vistos(con, esc_a) == {"Cliente de A"}
        assert _clientes_vistos(con, esc_b) == {"Cliente de B"}
        aplicadas = {r[0] for r in con.execute("SELECT nome FROM migracao_aplicada")}
        assert "0001_base.sql" in aplicadas
        forcada = con.execute(
            "SELECT relforcerowsecurity FROM pg_class WHERE relname = 'cliente'"
        ).fetchone()
        assert forcada == (True,)
        assert aplicar_migracoes(con) == []  # nada pendente: o esquema voltou completo


def test_restauracao_recusa_banco_com_dados_e_copia_adulterada(
    bancos: Fabrica, tmp_path: Path
) -> None:
    origem = bancos.criar()
    with bancos.conectar(origem) as con:
        aplicar_migracoes(con)
        _popular(con)
    dump = Path(
        _rodar("backup.sh", str(tmp_path), url=_url(origem)).stdout.strip().splitlines()[-1]
    )

    com_dados = _rodar("restaurar.sh", str(dump), url=_url(origem))
    assert com_dados.returncode == 4 and "não está vazio" in com_dados.stderr

    dump.write_bytes(dump.read_bytes() + b"adulterado")
    vazio = bancos.criar()
    adulterada = _rodar("restaurar.sh", str(dump), url=_url(vazio))
    assert adulterada.returncode == 3 and "não confere" in adulterada.stderr
    with bancos.conectar(vazio) as con:
        assert con.execute(
            "SELECT count(*) FROM pg_tables WHERE schemaname='public'"
        ).fetchone() == (0,)


def test_retorno_a_versao_anterior_restaura_o_esquema_e_os_dados(
    bancos: Fabrica, tmp_path: Path
) -> None:
    """Publicação ruim: volta-se para a cópia feita antes da migração e reaplica-se depois."""
    producao = bancos.criar()
    with bancos.conectar(producao) as con:
        assert aplicar_migracoes(con, ate="0005")[-1].startswith("0005")
        esc_a, _ = _popular(con)
        backup = _rodar("backup.sh", str(tmp_path), url=_url(producao))  # antes de publicar
        assert backup.returncode == 0, backup.stderr
        dump = Path(backup.stdout.strip().splitlines()[-1])
        novas = aplicar_migracoes(con)  # a "versão nova" muda o esquema
        assert novas and con.execute("SELECT to_regclass('execucao_evento')").fetchone() != (None,)

    anterior = bancos.criar()
    assert _rodar("restaurar.sh", str(dump), url=_url(anterior)).returncode == 0
    with bancos.conectar(anterior) as con:
        assert con.execute("SELECT to_regclass('execucao_evento')").fetchone() == (None,)
        assert _clientes_vistos(con, esc_a) == {"Cliente de A"}
        assert aplicar_migracoes(con) == novas  # e dá para tentar de novo
        assert con.execute("SELECT to_regclass('execucao_evento')").fetchone() != (None,)


def test_migracao_com_defeito_nao_deixa_o_banco_pela_metade(
    bancos: Fabrica, tmp_path: Path
) -> None:
    pasta = tmp_path / "migracoes"
    pasta.mkdir()
    (pasta / "0001_ok.sql").write_text("CREATE TABLE a (id int);")
    (pasta / "0002_defeito.sql").write_text("CREATE TABLE b (id int); SELECT 1/0;")
    nome = bancos.criar()
    with bancos.conectar(nome) as con:
        with pytest.raises(psycopg.errors.DivisionByZero):
            aplicar_migracoes(con, diretorio=pasta)
        assert con.execute("SELECT to_regclass('a')").fetchone() != (None,)  # anterior ficou
        assert con.execute("SELECT to_regclass('b')").fetchone() == (None,)  # defeituosa sumiu
        assert {r[0] for r in con.execute("SELECT nome FROM migracao_aplicada")} == {"0001_ok.sql"}
