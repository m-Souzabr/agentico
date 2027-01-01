"""Tarefas, pendências automáticas, orientações e classificação das notas. Dados FICTÍCIOS."""

from datetime import date
from uuid import UUID

import psycopg
import pytest

from banco import abrir_sessao, classificacao, tarefas
from banco.autenticacao import Papel, Usuario, cadastrar_usuario
from banco.clientes import ClienteInvalido, criar_cliente, mudar_perfil, obter_cliente
from banco.tarefas import NovaTarefa, TarefaInvalida

CNPJ = "11222333000181"


def _usuario(con: psycopg.Connection, email: str) -> Usuario:
    con.execute("RESET ROLE")
    linha = con.execute("INSERT INTO escritorio (nome) VALUES ('E') RETURNING id").fetchone()
    con.execute("SET ROLE agentico_app")
    con.commit()
    assert linha is not None
    uid = cadastrar_usuario(con, linha[0], email, "Ana", Papel.USUARIO, "uma-senha-longa-123")
    return Usuario(uid, linha[0], email, "Ana", Papel.USUARIO)


@pytest.fixture()
def u(conexao: psycopg.Connection) -> Usuario:
    return _usuario(conexao, "ana@x.com")


@pytest.fixture()
def cliente(conexao: psycopg.Connection, u: Usuario) -> UUID:
    return criar_cliente(conexao, u, nome="Padaria", cnpj=CNPJ, regime="simples")


def _documento(con: psycopg.Connection, u: Usuario, cliente: UUID, tipo: str) -> UUID:
    with abrir_sessao(con, u.escritorio_id, cliente):
        linha = con.execute(
            "INSERT INTO documento (escritorio_id, cliente_id, nome, tipo, caminho, competencia,"
            " hash_sha256, tamanho_bytes) VALUES (%s, %s, 'a', %s, 'k', '2027-03-01', %s, 1)"
            " RETURNING id",
            (u.escritorio_id, cliente, tipo, tipo.encode().hex().ljust(64, "0")),
        ).fetchone()
    assert linha is not None
    return linha[0]  # type: ignore[no-any-return]


def _nota(con: psycopg.Connection, u: Usuario, cliente: UUID, itens: list[tuple[str, ...]]) -> None:
    doc = _documento(con, u, cliente, "xml")
    with abrir_sessao(con, u.escritorio_id, cliente):
        linha = con.execute(
            "INSERT INTO nota_fiscal (escritorio_id, cliente_id, documento_id, chave, modelo,"
            " serie, numero, emissao, situacao, emitente, importado_por) VALUES (%s, %s, %s, %s,"
            " '55', '1', '10', '2027-03-10', 'autorizada', %s, %s) RETURNING id",
            (u.escritorio_id, cliente, doc, "1" * 44, CNPJ, u.id),
        ).fetchone()
        assert linha is not None
        for n, (codigo, ncm, cst, classe) in enumerate(itens, 1):
            con.execute(
                "INSERT INTO nota_item (nota_id, escritorio_id, cliente_id, numero, codigo,"
                " descricao, ncm, cst_ibs_cbs, c_class_trib, valor)"
                " VALUES (%s, %s, %s, %s, %s, 'Produto', %s, %s, %s, 10)",
                (linha[0], u.escritorio_id, cliente, n, codigo, ncm or None, cst or None,
                 classe or None),
            )  # fmt: skip


def test_pendencia_abre_sozinha_nao_repete_e_fecha_quando_se_resolve(
    conexao: psycopg.Connection, u: Usuario, cliente: UUID
) -> None:
    assert tarefas.sincronizar(conexao, u.escritorio_id) == (3, 0)
    assert tarefas.sincronizar(conexao, u.escritorio_id) == (0, 0)
    abertas = tarefas.listar(conexao, u)
    assert {t.titulo for t in abertas} == {
        "Pedir o balancete dos últimos 12 meses",
        "Pedir os XML das notas emitidas e recebidas",
        "Pedir o extrato do PGDAS-D",
    }
    assert all(t.automatica and t.cliente_nome == "Padaria" for t in abertas)
    dispensada = next(t for t in abertas if "XML" in t.titulo)
    tarefas.mudar(conexao, u, dispensada.id, estado="dispensada")
    _documento(conexao, u, cliente, "pgdas")
    assert tarefas.sincronizar(conexao, u.escritorio_id) == (0, 1)  # a dispensada não volta
    estados = {t.titulo: t.estado for t in tarefas.listar(conexao, u, cliente)}
    assert estados["Pedir o extrato do PGDAS-D"] == "concluida"
    assert estados["Pedir os XML das notas emitidas e recebidas"] == "dispensada"


def test_checklist_segue_o_regime_e_completar_nao_duplica(
    conexao: psycopg.Connection, u: Usuario, cliente: UUID
) -> None:
    n = tarefas.criar_checklist(conexao, u, cliente)
    assert n == len(tarefas.CHECKLIST["simples"])
    assert tarefas.criar_checklist(conexao, u, cliente) == 0
    mudar_perfil(conexao, u, cliente, regime=None, compradores="empresas")
    with pytest.raises(TarefaInvalida, match="regime"):
        tarefas.criar_checklist(conexao, u, cliente)


def test_tarefa_manual_prazo_conclusao_e_reabertura(
    conexao: psycopg.Connection, u: Usuario, cliente: UUID
) -> None:
    nova = NovaTarefa("Ligar para o cliente", cliente_id=cliente, prazo=date(2027, 3, 5))
    tarefas.criar(conexao, u, [nova])
    (t,) = tarefas.listar(conexao, u)
    tarefas.mudar(conexao, u, t.id, estado="concluida")
    (t,) = tarefas.listar(conexao, u)
    assert (t.estado, t.encerrada_por) == ("concluida", "Ana") and t.encerrada_em
    tarefas.mudar(conexao, u, t.id, estado="aberta", prazo=None, mudar_prazo=True)
    (t,) = tarefas.listar(conexao, u)
    assert (t.estado, t.prazo, t.encerrada_em) == ("aberta", None, None)
    for ruim in (NovaTarefa("  "), NovaTarefa("x", "nada"), NovaTarefa("x" * 301)):
        with pytest.raises(TarefaInvalida):
            tarefas.criar(conexao, u, [ruim])


def test_orientacao_fica_registrada_e_nao_muda(
    conexao: psycopg.Connection, u: Usuario, cliente: UUID
) -> None:
    tarefas.registrar_orientacao(conexao, u, cliente, " Revise os contratos ")
    (o,) = tarefas.listar_orientacoes(conexao, u, cliente)
    assert (o.texto, o.autor, o.origem) == ("Revise os contratos", "Ana", "contador")
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        with abrir_sessao(conexao, u.escritorio_id):
            conexao.execute("UPDATE orientacao SET texto = 'x'")
    with pytest.raises(TarefaInvalida):
        tarefas.registrar_orientacao(conexao, u, cliente, "  ")


def test_outro_escritorio_nao_ve_nem_muda(
    conexao: psycopg.Connection, u: Usuario, cliente: UUID
) -> None:
    tarefas.criar_checklist(conexao, u, cliente)
    t = tarefas.listar(conexao, u)[0]
    outro = _usuario(conexao, "bia@y.com")
    assert tarefas.listar(conexao, outro) == []
    with pytest.raises(TarefaInvalida, match="não encontrada"):
        tarefas.mudar(conexao, outro, t.id, estado="concluida")
    with pytest.raises(TarefaInvalida, match="Cliente não encontrado"):
        tarefas.registrar_orientacao(conexao, outro, cliente, "x")
    with pytest.raises(ClienteInvalido):
        mudar_perfil(conexao, outro, cliente, regime="real", compradores=None)


def test_perfil_do_cliente(conexao: psycopg.Connection, u: Usuario, cliente: UUID) -> None:
    mudar_perfil(conexao, u, cliente, regime="real", compradores="consumidores")
    c = obter_cliente(conexao, u, cliente)
    assert c and (c.regime, c.compradores) == ("real", "consumidores")
    with pytest.raises(ClienteInvalido, match="Regime"):
        mudar_perfil(conexao, u, cliente, regime="mei", compradores=None)


def test_classificacao_aponta_ausente_malformado_incoerente_e_ncm_que_varia(
    conexao: psycopg.Connection, u: Usuario, cliente: UUID
) -> None:
    _nota(conexao, u, cliente, [
        ("certo", "19059090", "000", "000001"),
        ("a", "123", "000", "000001"),
        ("b", "19059090", "", ""),
        ("c", "19059090", "200", "000001"),
        ("d", "19059090", "0", "000001"),
        ("e", "19059090", "000", "000001"),
        ("e", "19053100", "000", "000001"),
    ])  # fmt: skip
    with abrir_sessao(conexao, u.escritorio_id, cliente):
        r = classificacao.revisar(conexao)
        assert classificacao.itens_com_problema(conexao) == {cliente: 6}
    assert (r.notas, r.itens, r.com_problema) == (1, 7, 6)
    por_item = {(e["codigo"], e["item"]): e["problemas"] for e in r.erros}
    assert por_item == {
        ("a", 2): [classificacao.SEM_NCM],
        ("b", 3): [classificacao.SEM_CLASSIFICACAO],
        ("c", 4): [classificacao.INCOERENTE],
        ("d", 5): [classificacao.FORMATO],
        ("e", 6): [classificacao.NCM_VARIA],
        ("e", 7): [classificacao.NCM_VARIA],
    }
