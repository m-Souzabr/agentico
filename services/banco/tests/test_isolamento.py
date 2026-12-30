from dataclasses import dataclass
from uuid import UUID

import psycopg
import pytest

from banco import abrir_sessao


@dataclass
class Cenario:
    esc_a: UUID
    esc_b: UUID
    cli_a1: UUID
    cli_a2: UUID
    cli_b1: UUID


def _uuid(linha: tuple[UUID] | None) -> UUID:
    assert linha is not None
    return linha[0]


@pytest.fixture()
def cenario(conexao: psycopg.Connection) -> Cenario:
    ids: dict[str, UUID] = {}
    for chave, nome in (("a", "Escritório A"), ("b", "Escritório B")):
        # Sem escritório na sessão não se cria nada: o id é gerado e a sessão aberta em seguida.
        ids[chave] = _uuid(conexao.execute("SELECT gen_random_uuid()").fetchone())
        conexao.execute("RESET ROLE")
        conexao.execute("INSERT INTO escritorio (id, nome) VALUES (%s, %s)", (ids[chave], nome))
        conexao.execute("SET ROLE agentico_app")
    conexao.commit()
    clientes: dict[str, UUID] = {}
    for chave, esc, nome in (
        ("a1", "a", "Cliente A1"),
        ("a2", "a", "Cliente A2"),
        ("b1", "b", "Cliente B1"),
    ):
        with abrir_sessao(conexao, ids[esc]):
            clientes[chave] = _uuid(
                conexao.execute(
                    "INSERT INTO cliente (escritorio_id, nome) VALUES (%s, %s) RETURNING id",
                    (ids[esc], nome),
                ).fetchone()
            )
            conexao.execute(
                "INSERT INTO documento (escritorio_id, cliente_id, nome, tipo, caminho,"
                " competencia, hash_sha256, tamanho_bytes)"
                " VALUES (%s, %s, %s, 'balancete', 'x', '2027-01-01', repeat('a', 64), 1)",
                (ids[esc], clientes[chave], f"doc {nome}"),
            )
            conexao.execute(
                "INSERT INTO regra (escritorio_id, cliente_id, tributo, chave, valor, unidade,"
                " norma, descricao, vigencia_inicio)"
                " VALUES (%s, %s, 'CBS', 'R1', 1, 'percentual', 'norma', 'regra do cliente',"
                " '2027-01-01')",
                (ids[esc], clientes[chave]),
            )
        with abrir_sessao(conexao, ids[esc]):
            if chave == "a1":
                conexao.execute(
                    "INSERT INTO regra (escritorio_id, tributo, chave, valor, unidade, norma,"
                    " descricao, vigencia_inicio)"
                    " VALUES (%s, 'CBS', 'GERAL', 1, 'percentual', 'norma', 'regra geral',"
                    " '2027-01-01')",
                    (ids[esc],),
                )
    return Cenario(ids["a"], ids["b"], clientes["a1"], clientes["a2"], clientes["b1"])


def _nomes(con: psycopg.Connection, tabela: str) -> set[str]:
    coluna = "descricao" if tabela == "regra" else "nome"
    return {r[0] for r in con.execute(f"SELECT {coluna} FROM {tabela}")}  # noqa: S608


def test_sem_sessao_nada_e_visivel(conexao: psycopg.Connection, cenario: Cenario) -> None:
    for tabela in ("cliente", "documento", "regra", "escritorio"):
        assert conexao.execute(f"SELECT count(*) FROM {tabela}").fetchone() == (0,)  # noqa: S608


def test_escritorio_nao_le_dados_de_outro_escritorio(
    conexao: psycopg.Connection, cenario: Cenario
) -> None:
    with abrir_sessao(conexao, cenario.esc_a):
        assert _nomes(conexao, "cliente") == {"Cliente A1", "Cliente A2"}
        assert _nomes(conexao, "documento") == {"doc Cliente A1", "doc Cliente A2"}
    with abrir_sessao(conexao, cenario.esc_b):
        assert _nomes(conexao, "cliente") == {"Cliente B1"}


def test_escritorio_nao_escreve_em_outro_escritorio(
    conexao: psycopg.Connection, cenario: Cenario
) -> None:
    with pytest.raises(psycopg.errors.InsufficientPrivilege), abrir_sessao(conexao, cenario.esc_a):
        conexao.execute(
            "INSERT INTO cliente (escritorio_id, nome) VALUES (%s, 'invasor')", (cenario.esc_b,)
        )


def test_escritorio_nao_altera_nem_apaga_dados_de_outro(
    conexao: psycopg.Connection, cenario: Cenario
) -> None:
    with abrir_sessao(conexao, cenario.esc_a):
        atualizados = conexao.execute(
            "UPDATE cliente SET nome = 'x' WHERE id = %s", (cenario.cli_b1,)
        ).rowcount
        apagados = conexao.execute("DELETE FROM cliente WHERE id = %s", (cenario.cli_b1,)).rowcount
    assert atualizados == 0 and apagados == 0
    with abrir_sessao(conexao, cenario.esc_b):
        assert _nomes(conexao, "cliente") == {"Cliente B1"}


def test_sessao_de_cliente_nao_le_dados_de_outro_cliente(
    conexao: psycopg.Connection, cenario: Cenario
) -> None:
    with abrir_sessao(conexao, cenario.esc_a, cenario.cli_a1):
        assert _nomes(conexao, "cliente") == {"Cliente A1"}
        assert _nomes(conexao, "documento") == {"doc Cliente A1"}
    with abrir_sessao(conexao, cenario.esc_a, cenario.cli_a2):
        assert _nomes(conexao, "documento") == {"doc Cliente A2"}


def test_sessao_de_cliente_ve_regras_gerais_e_proprias(
    conexao: psycopg.Connection, cenario: Cenario
) -> None:
    with abrir_sessao(conexao, cenario.esc_a, cenario.cli_a2):
        assert _nomes(conexao, "regra") == {"regra geral", "regra do cliente"}
        assert conexao.execute("SELECT count(*) FROM regra").fetchone() == (2,)


def test_sessao_de_cliente_nao_escreve_em_outro_cliente(
    conexao: psycopg.Connection, cenario: Cenario
) -> None:
    with (
        pytest.raises(psycopg.errors.InsufficientPrivilege),
        abrir_sessao(conexao, cenario.esc_a, cenario.cli_a1),
    ):
        conexao.execute(
            "INSERT INTO documento (escritorio_id, cliente_id, nome, tipo, caminho,"
            " competencia, hash_sha256, tamanho_bytes)"
            " VALUES (%s, %s, 'x', 'x', 'x', '2027-01-01', repeat('a', 64), 1)",
            (cenario.esc_a, cenario.cli_a2),
        )


def test_cliente_de_outro_escritorio_e_barrado_pela_chave(
    conexao: psycopg.Connection, cenario: Cenario
) -> None:
    with pytest.raises(psycopg.errors.ForeignKeyViolation), abrir_sessao(conexao, cenario.esc_a):
        conexao.execute(
            "INSERT INTO documento (escritorio_id, cliente_id, nome, tipo, caminho,"
            " competencia, hash_sha256, tamanho_bytes)"
            " VALUES (%s, %s, 'x', 'x', 'x', '2027-01-01', repeat('b', 64), 1)",
            (cenario.esc_a, cenario.cli_b1),
        )


def test_todo_registro_de_cliente_carrega_escritorio_e_cliente(
    conexao: psycopg.Connection,
) -> None:
    for tabela in ("documento", "execucao", "artefato", "aprovacao"):
        colunas = {
            r[0]
            for r in conexao.execute(
                "SELECT column_name FROM information_schema.columns WHERE table_name = %s",
                (tabela,),
            )
        }
        assert {"escritorio_id", "cliente_id"} <= colunas, tabela


def test_toda_tabela_de_negocio_tem_rls_ativa_e_forcada(conexao: psycopg.Connection) -> None:
    linhas = conexao.execute(
        "SELECT relname, relrowsecurity, relforcerowsecurity FROM pg_class c"
        " JOIN pg_namespace n ON n.oid = c.relnamespace"
        " WHERE n.nspname = 'public' AND c.relkind = 'r'"
        " AND relname NOT IN ('migracao_aplicada', 'credencial', 'sessao_login')"
    ).fetchall()
    assert len(linhas) == 9
    assert all(rls and forcada for _, rls, forcada in linhas), linhas


def test_usuarios_e_regras_nao_vazam_entre_escritorios(
    conexao: psycopg.Connection, cenario: Cenario
) -> None:
    for esc, email in ((cenario.esc_a, "a@a.com"), (cenario.esc_b, "b@b.com")):
        with abrir_sessao(conexao, esc):
            conexao.execute(
                "INSERT INTO usuario (escritorio_id, email, nome, papel)"
                " VALUES (%s, %s, 'u', 'usuario')",
                (esc, email),
            )
    with abrir_sessao(conexao, cenario.esc_a):
        assert {r[0] for r in conexao.execute("SELECT email FROM usuario")} == {"a@a.com"}
        assert conexao.execute("SELECT count(*) FROM regra").fetchone() == (3,)
    with abrir_sessao(conexao, cenario.esc_b):
        assert {r[0] for r in conexao.execute("SELECT email FROM usuario")} == {"b@b.com"}
        assert conexao.execute("SELECT count(*) FROM regra").fetchone() == (1,)


def test_escopo_nao_vaza_depois_de_sair_da_sessao(
    conexao: psycopg.Connection, cenario: Cenario
) -> None:
    # Transação externa já aberta: o escopo anterior precisa ser restaurado ao sair.
    conexao.execute("SELECT 1")
    with abrir_sessao(conexao, cenario.esc_a):
        assert len(_nomes(conexao, "cliente")) == 2
    assert conexao.execute("SELECT count(*) FROM cliente").fetchone() == (0,)
    with abrir_sessao(conexao, cenario.esc_a):
        with abrir_sessao(conexao, cenario.esc_b):
            assert _nomes(conexao, "cliente") == {"Cliente B1"}
        assert len(_nomes(conexao, "cliente")) == 2
