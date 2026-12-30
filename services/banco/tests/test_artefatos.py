from datetime import date
from decimal import Decimal
from uuid import UUID

import psycopg
import pytest

from banco import abrir_sessao
from banco.artefatos import (
    Artefato,
    ArtefatoInvalido,
    aprovar_artefato,
    artefatos_reutilizaveis,
    criar_artefato,
    exportar_md,
    obter_artefato,
)
from banco.autenticacao import Papel, PermissaoNegada, Usuario, cadastrar_usuario
from banco.regras import Regra, cadastrar_regra, encerrar_regra, regra_vigente, revisar_regra

SENHA = "uma-senha-longa-123"
COMP = date(2027, 3, 1)


def _usuario(con: psycopg.Connection, esc: UUID, email: str, papel: Papel) -> Usuario:
    uid = cadastrar_usuario(con, esc, email, email.split("@")[0], papel, SENHA)
    return Usuario(uid, esc, email, email.split("@")[0], papel)


@pytest.fixture()
def esc(conexao: psycopg.Connection) -> UUID:
    conexao.execute("RESET ROLE")
    linha = conexao.execute("INSERT INTO escritorio (nome) VALUES ('E') RETURNING id").fetchone()
    conexao.execute("SET ROLE agentico_app")
    conexao.commit()
    assert linha is not None
    return linha[0]  # type: ignore[no-any-return]


@pytest.fixture()
def contador(conexao: psycopg.Connection, esc: UUID) -> Usuario:
    return _usuario(conexao, esc, "marcia@x.com", Papel.CONTADOR_RESPONSAVEL)


@pytest.fixture()
def analista(conexao: psycopg.Connection, esc: UUID) -> Usuario:
    return _usuario(conexao, esc, "paulo@x.com", Papel.USUARIO)


@pytest.fixture()
def cliente(conexao: psycopg.Connection, esc: UUID) -> UUID:
    with abrir_sessao(conexao, esc):
        linha = conexao.execute(
            "INSERT INTO cliente (escritorio_id, nome)"
            " VALUES (%s, 'Cliente Fictício') RETURNING id",
            (esc,),
        ).fetchone()
    assert linha is not None
    return linha[0]  # type: ignore[no-any-return]


@pytest.fixture()
def regra(conexao: psycopg.Connection, esc: UUID, contador: Usuario) -> Regra:
    rid = cadastrar_regra(
        conexao, contador, tributo="CBS", chave="aliquota", valor=Decimal("1"),
        unidade="percentual", norma="Norma fictícia", descricao="d",
        vigencia_inicio=date(2027, 1, 1),
    )  # fmt: skip
    revisar_regra(conexao, contador, rid)
    return regra_vigente(conexao, esc, "CBS", "aliquota", COMP)


def _rascunho(
    con: psycopg.Connection, quem: Usuario, cli: UUID, r: Regra, **extra: object
) -> Artefato:
    args: dict[str, object] = {
        "cliente_id": cli, "titulo": "Simulação", "conteudo_md": "# Resultado\n\nTexto.",
        "competencia": COMP, "fontes": ["Relatório fictício do balancete"], "regras": [r],
    }  # fmt: skip
    args.update(extra)
    return criar_artefato(con, quem, **args)  # type: ignore[arg-type]


def test_artefato_nasce_rascunho_e_nao_e_reutilizado(
    conexao: psycopg.Connection, contador: Usuario, cliente: UUID, regra: Regra
) -> None:
    a = _rascunho(conexao, contador, cliente, regra)
    assert a.estado == "rascunho" and a.versao == 1
    assert artefatos_reutilizaveis(conexao, contador, cliente, date(2027, 4, 1)) == []


def test_so_o_contador_responsavel_aprova(
    conexao: psycopg.Connection, contador: Usuario, analista: Usuario, cliente: UUID, regra: Regra
) -> None:
    a = _rascunho(conexao, analista, cliente, regra)
    with pytest.raises(PermissaoNegada):
        aprovar_artefato(conexao, analista, a.id)
    aprovado = aprovar_artefato(conexao, contador, a.id)
    assert aprovado.estado == "aprovado" and aprovado.aprovado_por == contador.id


def test_agente_reutiliza_so_o_aprovado_e_valido(
    conexao: psycopg.Connection, contador: Usuario, cliente: UUID, regra: Regra
) -> None:
    a = _rascunho(conexao, contador, cliente, regra, validade=date(2027, 6, 30))
    aprovar_artefato(conexao, contador, a.id)
    assert len(artefatos_reutilizaveis(conexao, contador, cliente, date(2027, 6, 30))) == 1
    assert artefatos_reutilizaveis(conexao, contador, cliente, date(2027, 7, 1)) == []
    assert (
        artefatos_reutilizaveis(conexao, contador, cliente, date(2027, 4, 1), date(2027, 2, 1))
        == []
    )


def test_artefato_aprovado_nao_muda_nem_some(
    conexao: psycopg.Connection, esc: UUID, contador: Usuario, cliente: UUID, regra: Regra
) -> None:
    a = _rascunho(conexao, contador, cliente, regra)
    aprovar_artefato(conexao, contador, a.id)
    for comando in (
        "UPDATE artefato SET conteudo_md = 'adulterado' WHERE id = %s",
        "UPDATE artefato SET validade = '2099-01-01' WHERE id = %s",
        "DELETE FROM artefato WHERE id = %s",
    ):
        with pytest.raises(psycopg.errors.IntegrityConstraintViolation), abrir_sessao(conexao, esc):
            conexao.execute(comando, (a.id,))


def test_nova_versao_substitui_a_aprovada_anterior(
    conexao: psycopg.Connection, contador: Usuario, cliente: UUID, regra: Regra
) -> None:
    v1 = aprovar_artefato(conexao, contador, _rascunho(conexao, contador, cliente, regra).id)
    rascunho2 = _rascunho(
        conexao, contador, cliente, regra, grupo_id=v1.grupo_id, conteudo_md="# Revisado"
    )
    assert rascunho2.versao == 2
    assert len(artefatos_reutilizaveis(conexao, contador, cliente, date(2027, 4, 1))) == 1
    v2 = aprovar_artefato(conexao, contador, rascunho2.id)
    vigentes = artefatos_reutilizaveis(conexao, contador, cliente, date(2027, 4, 1))
    assert [x.id for x in vigentes] == [v2.id]


def test_mudanca_de_regra_marca_o_artefato_para_revisar(
    conexao: psycopg.Connection, contador: Usuario, cliente: UUID, regra: Regra
) -> None:
    a = aprovar_artefato(conexao, contador, _rascunho(conexao, contador, cliente, regra).id)
    # Encerrar a regra antes da competência e criar outra para o mesmo período muda o resultado.
    encerrar_regra(conexao, contador, regra.id, date(2027, 2, 28))
    nova = cadastrar_regra(
        conexao, contador, tributo="CBS", chave="aliquota", valor=Decimal("2"),
        unidade="percentual", norma="Norma fictícia 2", descricao="d",
        vigencia_inicio=date(2027, 3, 1),
    )  # fmt: skip
    revisar_regra(conexao, contador, nova)
    assert artefatos_reutilizaveis(conexao, contador, cliente, date(2027, 4, 1)) == []
    assert obter_artefato(conexao, contador, a.id).estado == "revisar"


def test_regra_futura_nao_invalida_artefato_de_outro_periodo(
    conexao: psycopg.Connection, contador: Usuario, cliente: UUID, regra: Regra
) -> None:
    a = aprovar_artefato(conexao, contador, _rascunho(conexao, contador, cliente, regra).id)
    encerrar_regra(conexao, contador, regra.id, date(2027, 12, 31))
    nova = cadastrar_regra(
        conexao, contador, tributo="CBS", chave="aliquota", valor=Decimal("2"),
        unidade="percentual", norma="Norma fictícia 2", descricao="d",
        vigencia_inicio=date(2028, 1, 1),
    )  # fmt: skip
    revisar_regra(conexao, contador, nova)
    assert [
        x.id for x in artefatos_reutilizaveis(conexao, contador, cliente, date(2027, 4, 1))
    ] == [a.id]


def test_exportacao_md_traz_cabecalho_completo(
    conexao: psycopg.Connection, contador: Usuario, cliente: UUID, regra: Regra
) -> None:
    a = aprovar_artefato(
        conexao,
        contador,
        _rascunho(conexao, contador, cliente, regra, validade=date(2027, 6, 30)).id,
    )
    texto = exportar_md(conexao, contador, a)
    cabecalho, corpo = texto.removeprefix("---\n").split("\n---\n", 1)
    for trecho in (
        'cliente: "Cliente Fictício"', 'competencia: "2027-03"', "Relatório fictício do balancete",
        regra.versao, 'aprovador: "marcia"', 'validade: "2027-06-30"', 'estado: "aprovado"',
        "versao: 1",
    ):  # fmt: skip
        assert trecho in cabecalho, trecho
    assert corpo.startswith("\n# Resultado") or corpo.startswith("# Resultado")


def test_artefato_exige_fonte_e_competencia_no_dia_1(
    conexao: psycopg.Connection, contador: Usuario, cliente: UUID, regra: Regra
) -> None:
    with pytest.raises(ArtefatoInvalido):
        _rascunho(conexao, contador, cliente, regra, fontes=[])
    with pytest.raises(ArtefatoInvalido):
        _rascunho(conexao, contador, cliente, regra, competencia=date(2027, 3, 15))


def test_artefato_de_outro_cliente_nao_e_visivel(
    conexao: psycopg.Connection, esc: UUID, contador: Usuario, cliente: UUID, regra: Regra
) -> None:
    with abrir_sessao(conexao, esc):
        outro_linha = conexao.execute(
            "INSERT INTO cliente (escritorio_id, nome) VALUES (%s, 'Outro') RETURNING id", (esc,)
        ).fetchone()
    assert outro_linha is not None
    aprovar_artefato(conexao, contador, _rascunho(conexao, contador, cliente, regra).id)
    assert artefatos_reutilizaveis(conexao, contador, outro_linha[0], date(2027, 4, 1)) == []


def _novo(
    con: psycopg.Connection, u: Usuario, cli: UUID, regra: Regra, titulo: str,
    grupo_id: UUID | None = None,
) -> Artefato:  # fmt: skip
    return criar_artefato(
        con, u, cliente_id=cli, titulo=titulo, conteudo_md="# x\n", competencia=COMP,
        fontes=["f.pdf"], regras=[regra], grupo_id=grupo_id,
    )  # fmt: skip


def test_listar_pareceres_so_em_vigor_com_revisar_primeiro(
    conexao: psycopg.Connection, esc: UUID, contador: Usuario, cliente: UUID, regra: Regra
) -> None:
    from banco.artefatos import listar_pareceres

    rascunho = _novo(conexao, contador, cliente, regra, "Rascunho")
    v1 = _novo(conexao, contador, cliente, regra, "Simulação")
    aprovar_artefato(conexao, contador, v1.id)
    v2 = _novo(conexao, contador, cliente, regra, "Simulação", grupo_id=v1.grupo_id)
    aprovar_artefato(conexao, contador, v2.id)  # v1 passa a substituída
    outro = _novo(conexao, contador, cliente, regra, "Plano de ação")
    aprovar_artefato(conexao, contador, outro.id)
    with abrir_sessao(conexao, esc, cliente):
        conexao.execute("UPDATE artefato SET estado = 'revisar' WHERE id = %s", (outro.id,))
    lista = listar_pareceres(conexao, contador)
    assert [(p.titulo, p.estado, p.versao) for p in lista] == [
        ("Plano de ação", "revisar", 1),
        ("Simulação", "aprovado", 2),
    ]
    assert rascunho.id not in {p.id for p in lista}
    assert lista[0].cliente_nome == "Cliente Fictício"


def test_busca_de_pareceres_por_cliente_e_assunto_sem_curingas(
    conexao: psycopg.Connection, contador: Usuario, cliente: UUID, regra: Regra
) -> None:
    from banco.artefatos import listar_pareceres

    a = _novo(conexao, contador, cliente, regra, "IBS e CBS dentro do DAS")
    aprovar_artefato(conexao, contador, a.id)
    b = _novo(conexao, contador, cliente, regra, "Reajuste 100%")
    aprovar_artefato(conexao, contador, b.id)
    assert [p.titulo for p in listar_pareceres(conexao, contador, "dentro do das")] == [a.titulo]
    assert {p.titulo for p in listar_pareceres(conexao, contador, "fictício")} == {
        a.titulo,
        b.titulo,
    }
    assert [p.titulo for p in listar_pareceres(conexao, contador, "100%")] == [b.titulo]
    assert len(listar_pareceres(conexao, contador, "%")) == 1  # % é literal
    assert listar_pareceres(conexao, contador, "inexistente") == []


def test_parecer_de_outro_escritorio_nao_aparece_nem_abre(
    conexao: psycopg.Connection, esc: UUID, contador: Usuario, cliente: UUID, regra: Regra
) -> None:
    from banco.artefatos import listar_pareceres, obter_parecer

    a = _novo(conexao, contador, cliente, regra, "Meu")
    aprovar_artefato(conexao, contador, a.id)
    conexao.execute("RESET ROLE")
    outro_esc = conexao.execute(
        "INSERT INTO escritorio (nome) VALUES ('Outro') RETURNING id"
    ).fetchone()
    conexao.execute("SET ROLE agentico_app")
    conexao.commit()
    assert outro_esc is not None
    intruso = _usuario(conexao, outro_esc[0], "x@y.com", Papel.CONTADOR_RESPONSAVEL)
    assert listar_pareceres(conexao, intruso) == []
    with pytest.raises(ArtefatoInvalido):
        obter_parecer(conexao, intruso, a.id)


def test_obter_parecer_traz_aprovador_historico_e_recusa_rascunho(
    conexao: psycopg.Connection, contador: Usuario, cliente: UUID, regra: Regra
) -> None:
    from banco.artefatos import obter_parecer

    v1 = _novo(conexao, contador, cliente, regra, "S")
    with pytest.raises(ArtefatoInvalido):
        obter_parecer(conexao, contador, v1.id)
    aprovar_artefato(conexao, contador, v1.id)
    v2 = _novo(conexao, contador, cliente, regra, "S", grupo_id=v1.grupo_id)
    aprovar_artefato(conexao, contador, v2.id)
    p = obter_parecer(conexao, contador, v2.id)
    assert (p.cliente_nome, p.aprovador_nome) == ("Cliente Fictício", "marcia")
    assert [(t, c) for t, c, _ in p.regras] == [("CBS", "aliquota")] and p.regras[0][
        2
    ] == regra.versao
    assert [(v, e) for _, v, e in p.versoes] == [(2, "aprovado"), (1, "substituido")]


def test_artefato_so_cita_norma_que_esta_na_base_e_vigente(
    conexao: psycopg.Connection, contador: Usuario, cliente: UUID, regra: Regra
) -> None:
    from banco.normas import CitacaoBloqueada, cadastrar_dispositivo, cadastrar_norma

    conexao.execute("RESET ROLE")
    url, inicio = "https://exemplo.gov.br/t", date(2026, 1, 1)
    n = cadastrar_norma(conexao, tipo="TESTE", numero="10", ano=2025, ementa="Fictícia",
                        fonte_url=url, vigencia_inicio=inicio)  # fmt: skip
    cadastrar_dispositivo(conexao, n, referencia="Art. 9º", texto="Texto fictício",
                          fonte_url=url, vigencia_inicio=inicio)  # fmt: skip
    conexao.execute("SET ROLE agentico_app")
    with pytest.raises(CitacaoBloqueada):
        _rascunho(conexao, contador, cliente, regra, normas=["TESTE 99/2025, art. 1"])
    with pytest.raises(CitacaoBloqueada):
        _rascunho(conexao, contador, cliente, regra, normas=["TESTE 10/2025", "inventada"])
    assert (
        _rascunho(conexao, contador, cliente, regra, normas=["TESTE 10/2025, art. 9"]).estado
        == "rascunho"
    )
