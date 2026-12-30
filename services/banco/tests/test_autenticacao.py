from uuid import UUID

import psycopg
import pytest

from banco import abrir_sessao
from banco.autenticacao import (
    Acao,
    CredenciaisInvalidas,
    Papel,
    PermissaoNegada,
    Usuario,
    cadastrar_usuario,
    entrar,
    exigir,
    hash_senha,
    pode,
    sair,
    validar_sessao,
    verificar_senha,
)

SENHA = "uma-senha-longa-123"


def _escritorio(con: psycopg.Connection, nome: str = "Escritório") -> UUID:
    con.execute("RESET ROLE")
    linha = con.execute(
        "INSERT INTO escritorio (nome) VALUES (%s) RETURNING id", (nome,)
    ).fetchone()
    con.execute("SET ROLE agentico_app")
    con.commit()
    assert linha is not None
    return linha[0]  # type: ignore[no-any-return]


@pytest.fixture()
def esc(conexao: psycopg.Connection) -> UUID:
    return _escritorio(conexao)


def test_senha_nunca_e_guardada_em_texto(conexao: psycopg.Connection, esc: UUID) -> None:
    cadastrar_usuario(conexao, esc, "ana@x.com", "Ana", Papel.USUARIO, SENHA)
    conexao.execute("RESET ROLE")
    (armazenado,) = conexao.execute("SELECT senha_hash FROM credencial").fetchone() or ("",)
    assert SENHA not in armazenado and armazenado.startswith("scrypt$")


def test_hash_verifica_e_e_salgado() -> None:
    a, b = hash_senha(SENHA), hash_senha(SENHA)
    assert a != b
    assert verificar_senha(SENHA, a) and not verificar_senha("outra", a)
    assert not verificar_senha(SENHA, "lixo")


def test_senha_curta_e_recusada(conexao: psycopg.Connection, esc: UUID) -> None:
    with pytest.raises(ValueError):
        cadastrar_usuario(conexao, esc, "a@x.com", "A", Papel.USUARIO, "curta")


def test_login_abre_sessao_valida(conexao: psycopg.Connection, esc: UUID) -> None:
    cadastrar_usuario(conexao, esc, "Ana@X.com", "Ana", Papel.CONTADOR_RESPONSAVEL, SENHA)
    aberta = entrar(conexao, " ana@x.com ", SENHA)
    assert aberta.usuario.papel is Papel.CONTADOR_RESPONSAVEL
    assert aberta.usuario.escritorio_id == esc
    atual = validar_sessao(conexao, aberta.token)
    assert atual == aberta.usuario


def test_login_com_senha_ou_email_errado_falha_com_a_mesma_mensagem(
    conexao: psycopg.Connection, esc: UUID
) -> None:
    cadastrar_usuario(conexao, esc, "ana@x.com", "Ana", Papel.USUARIO, SENHA)
    with pytest.raises(CredenciaisInvalidas) as senha_errada:
        entrar(conexao, "ana@x.com", "senha-errada-123")
    with pytest.raises(CredenciaisInvalidas) as sem_usuario:
        entrar(conexao, "ninguem@x.com", SENHA)
    assert str(senha_errada.value) == str(sem_usuario.value)


def test_encerrar_sessao_invalida_o_token(conexao: psycopg.Connection, esc: UUID) -> None:
    cadastrar_usuario(conexao, esc, "ana@x.com", "Ana", Papel.USUARIO, SENHA)
    aberta = entrar(conexao, "ana@x.com", SENHA)
    sair(conexao, aberta.token)
    assert validar_sessao(conexao, aberta.token) is None


def test_sessao_expirada_e_token_inventado_nao_valem(
    conexao: psycopg.Connection, esc: UUID
) -> None:
    cadastrar_usuario(conexao, esc, "ana@x.com", "Ana", Papel.USUARIO, SENHA)
    aberta = entrar(conexao, "ana@x.com", SENHA)
    conexao.execute("RESET ROLE")
    conexao.execute("UPDATE sessao_login SET expira_em = now() - interval '1 minute'")
    conexao.execute("SET ROLE agentico_app")
    conexao.commit()
    assert validar_sessao(conexao, aberta.token) is None
    assert validar_sessao(conexao, "token-inventado") is None


def test_token_nao_fica_guardado_em_texto(conexao: psycopg.Connection, esc: UUID) -> None:
    cadastrar_usuario(conexao, esc, "ana@x.com", "Ana", Papel.USUARIO, SENHA)
    aberta = entrar(conexao, "ana@x.com", SENHA)
    conexao.execute("RESET ROLE")
    hashes = [r[0] for r in conexao.execute("SELECT token_hash FROM sessao_login")]
    assert aberta.token not in hashes


def test_aplicacao_nao_le_credenciais_nem_sessoes(conexao: psycopg.Connection, esc: UUID) -> None:
    cadastrar_usuario(conexao, esc, "ana@x.com", "Ana", Papel.USUARIO, SENHA)
    for tabela in ("credencial", "sessao_login"):
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            conexao.execute(f"SELECT * FROM {tabela}")  # noqa: S608
        conexao.rollback()
        conexao.execute("SET ROLE agentico_app")


def test_permissoes_por_papel() -> None:
    assert pode(Papel.CONTADOR_RESPONSAVEL, Acao.APROVAR)
    assert not pode(Papel.ADMINISTRADOR, Acao.APROVAR)
    assert not pode(Papel.USUARIO, Acao.APROVAR)
    assert pode(Papel.ADMINISTRADOR, Acao.PUBLICAR_SKILL)
    assert not pode(Papel.CONTADOR_RESPONSAVEL, Acao.PUBLICAR_SKILL)
    assert not pode(Papel.USUARIO, Acao.PUBLICAR_SKILL)
    assert all(pode(p, Acao.USAR) for p in Papel)


def test_exigir_levanta_para_papel_sem_permissao() -> None:
    eu = UUID(int=1)
    usuario = Usuario(eu, eu, "a@x.com", "A", Papel.USUARIO)
    with pytest.raises(PermissaoNegada):
        exigir(usuario, Acao.APROVAR)
    exigir(usuario, Acao.USAR)


def _artefato(con: psycopg.Connection, esc: UUID) -> tuple[UUID, UUID]:
    with abrir_sessao(con, esc):
        cli = con.execute(
            "INSERT INTO cliente (escritorio_id, nome) VALUES (%s, 'C') RETURNING id", (esc,)
        ).fetchone()
        assert cli is not None
        art = con.execute(
            "INSERT INTO artefato (escritorio_id, cliente_id, titulo, conteudo_md)"
            " VALUES (%s, %s, 't', 'c') RETURNING id",
            (esc, cli[0]),
        ).fetchone()
        assert art is not None
    return cli[0], art[0]


@pytest.mark.parametrize(
    ("papel", "aprova"),
    [(Papel.CONTADOR_RESPONSAVEL, True), (Papel.ADMINISTRADOR, False), (Papel.USUARIO, False)],
)
def test_banco_so_aceita_aprovacao_do_contador_responsavel(
    conexao: psycopg.Connection, esc: UUID, papel: Papel, aprova: bool
) -> None:
    uid = cadastrar_usuario(conexao, esc, "p@x.com", "P", papel, SENHA)
    cli, art = _artefato(conexao, esc)
    comando = (
        "INSERT INTO aprovacao (escritorio_id, cliente_id, artefato_id, usuario_id, decisao)"
        " VALUES (%s, %s, %s, %s, 'aprovado')"
    )
    if aprova:
        with abrir_sessao(conexao, esc):
            conexao.execute(comando, (esc, cli, art, uid))
    else:
        with pytest.raises(psycopg.errors.InsufficientPrivilege), abrir_sessao(conexao, esc):
            conexao.execute(comando, (esc, cli, art, uid))


def test_login_de_um_escritorio_nao_enxerga_o_outro(conexao: psycopg.Connection) -> None:
    a, b = _escritorio(conexao, "A"), _escritorio(conexao, "B")
    cadastrar_usuario(conexao, a, "a@x.com", "A", Papel.ADMINISTRADOR, SENHA)
    cadastrar_usuario(conexao, b, "b@x.com", "B", Papel.USUARIO, SENHA)
    sessao_a = entrar(conexao, "a@x.com", SENHA)
    assert sessao_a.usuario.escritorio_id == a
    with abrir_sessao(conexao, sessao_a.usuario.escritorio_id):
        emails = {r[0] for r in conexao.execute("SELECT email FROM usuario")}
    assert emails == {"a@x.com"}
