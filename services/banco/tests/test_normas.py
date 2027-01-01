"""Normas FICTÍCIAS (tipo TESTE): o repositório não traz texto de norma real nem valor fiscal."""

from datetime import date
from uuid import UUID

import psycopg
import pytest

from banco.normas import (
    CitacaoBloqueada,
    NormaInvalida,
    buscar,
    cadastrar_dispositivo,
    cadastrar_norma,
    dispositivo_citado,
    listar_normas,
    normalizar_referencia,
    separar_citacao,
    verificar_citacoes,
)

URL = "https://exemplo.gov.br/teste"
D = date(2027, 3, 1)


def _carga(con: psycopg.Connection) -> UUID:
    con.execute("RESET ROLE")
    n = cadastrar_norma(con, tipo="teste", numero="10", ano=2025, ementa="Norma fictícia",
                        fonte_url=URL, vigencia_inicio=date(2026, 1, 1))  # fmt: skip
    for ref, txt, ini, fim in [
        (
            "Art. 9º",
            "A venda de biscoitos fictícios tem alíquota de referência.",
            date(2026, 1, 1),
            None,
        ),
        ("Art. 9º, § 1º", "Cooperativas fictícias seguem regime próprio.", date(2026, 1, 1), None),
        ("Art. 20", "Regra antiga sobre pães fictícios.", date(2026, 1, 1), date(2026, 12, 31)),
        ("Art. 21", "Regra futura sobre pães fictícios.", date(2028, 1, 1), None),
    ]:
        cadastrar_dispositivo(con, n, referencia=ref, texto=txt, fonte_url=URL,
                              vigencia_inicio=ini, vigencia_fim=fim)  # fmt: skip
    con.execute("SET ROLE agentico_app")
    return n


def test_referencias_equivalentes_viram_a_mesma_chave() -> None:
    assert normalizar_referencia("art. 9º, § 1º") == normalizar_referencia("Art 9, §1")
    assert normalizar_referencia("Art. 9º") != normalizar_referencia("Art. 9º, § 1º")
    assert normalizar_referencia("art. 9º, parágrafo único") == "art9paru"


def test_separa_a_citacao() -> None:
    assert separar_citacao("LC 214/2025, art. 9º") == ("LC", "214", 2025, "art. 9º")
    assert separar_citacao("lei nº 1.234/2024") == ("LEI", "1234", 2024, None)
    for ruim in ("artigo qualquer", "LC 214", "/2025"):
        with pytest.raises(NormaInvalida):
            separar_citacao(ruim)


def test_busca_acha_sem_depender_de_acento_e_so_o_vigente(conexao: psycopg.Connection) -> None:
    _carga(conexao)
    assert [t.referencia for t in buscar(conexao, "aliquota biscoito", D)] == ["Art. 9º"]
    achado = buscar(conexao, "cooperativa", D)[0]
    assert achado.norma == "TESTE 10/2025" and achado.fonte_url == URL
    assert "<b>" in achado.trecho  # destaca o termo achado
    assert [t.referencia for t in buscar(conexao, "pães", date(2026, 6, 1))] == ["Art. 20"]
    assert [
        t.referencia for t in buscar(conexao, "pães", D)
    ] == []  # antigo já encerrou, futuro não começou
    assert [t.referencia for t in buscar(conexao, "pães", date(2028, 2, 1))] == ["Art. 21"]
    assert buscar(conexao, "   ", D) == [] and buscar(conexao, "inexistente", D) == []


def test_busca_com_texto_estranho_nao_quebra(conexao: psycopg.Connection) -> None:
    _carga(conexao)
    for q in ("'; DROP TABLE norma;--", "a & | ! ( b", "x" * 5000):
        buscar(conexao, q, D)
    assert len(listar_normas(conexao)) == 1


def test_citacao_valida_passa(conexao: psycopg.Connection) -> None:
    _carga(conexao)
    verificar_citacoes(
        conexao, ["TESTE 10/2025", "teste 10/2025, art 9", "TESTE nº 10/2025, Art. 9º, §1º"], D
    )


def test_citacao_sem_base_ou_fora_de_vigencia_e_bloqueada(conexao: psycopg.Connection) -> None:
    _carga(conexao)
    with pytest.raises(CitacaoBloqueada) as e:
        verificar_citacoes(
            conexao,
            ["TESTE 99/2025", "TESTE 10/2025, art. 99", "TESTE 10/2025, art. 20",
             "TESTE 10/2025, art. 21", "texto solto"],
            D,
        )  # fmt: skip
    msgs = e.value.problemas
    assert len(msgs) == 5  # todas são apontadas de uma vez, nenhuma passa
    assert "norma não está na base" in msgs[0] and "dispositivo não está na base" in msgs[1]
    assert "não estava em vigor" in msgs[2] and "não estava em vigor" in msgs[3]
    assert "fora do formato" in msgs[4]
    with pytest.raises(CitacaoBloqueada, match="norma não estava em vigor"):
        verificar_citacoes(conexao, ["TESTE 10/2025"], date(2025, 6, 1))


def test_app_so_le_e_o_texto_nao_muda_nem_some(conexao: psycopg.Connection) -> None:
    _carga(conexao)
    with pytest.raises(psycopg.errors.InsufficientPrivilege), conexao.transaction():
        conexao.execute("INSERT INTO norma (tipo, numero, ano, ementa, fonte_url, vigencia_inicio)"
                        " VALUES ('X','1',2025,'e','https://a','2026-01-01')")  # fmt: skip
    conexao.execute("RESET ROLE")
    for sql in ("UPDATE dispositivo SET texto = 'outro'", "UPDATE norma SET fonte_url = 'https://b'",
                "DELETE FROM dispositivo", "DELETE FROM norma"):  # fmt: skip
        with pytest.raises(psycopg.errors.IntegrityConstraintViolation), conexao.transaction():
            conexao.execute(sql)
    conexao.execute("UPDATE norma SET vigencia_fim = '2030-12-31'")  # encerrar a vigência pode
    conexao.execute("SET ROLE agentico_app")
    assert listar_normas(conexao)[0].vigencia_fim == date(2030, 12, 31)


def test_fonte_precisa_ser_https_e_norma_nao_repete(conexao: psycopg.Connection) -> None:
    n = _carga(conexao)
    conexao.execute("RESET ROLE")
    with pytest.raises(psycopg.errors.CheckViolation), conexao.transaction():
        cadastrar_dispositivo(conexao, n, referencia="Art. 50", texto="t", fonte_url="http://x",
                              vigencia_inicio=D)  # fmt: skip
    with pytest.raises(psycopg.errors.UniqueViolation), conexao.transaction():
        cadastrar_dispositivo(conexao, n, referencia="art 9", texto="t", fonte_url=URL,
                              vigencia_inicio=D)  # fmt: skip
    with pytest.raises(psycopg.errors.UniqueViolation), conexao.transaction():
        cadastrar_norma(conexao, tipo="TESTE", numero="10", ano=2025, ementa="e", fonte_url=URL,
                        vigencia_inicio=D)  # fmt: skip


def test_pergunta_inteira_acha_pela_palavra_que_existe(conexao: psycopg.Connection) -> None:
    _carga(conexao)
    achados = buscar(conexao, "Minha cooperativa vai pagar mais imposto em 2027?", D)
    assert [t.referencia for t in achados] == ["Art. 9º, § 1º"]


def test_texto_do_dispositivo_citado(conexao: psycopg.Connection) -> None:
    _carga(conexao)
    texto, fonte = dispositivo_citado(conexao, "teste 10/2025, art 9, § 1º")
    assert texto == "Cooperativas fictícias seguem regime próprio." and fonte == URL
    assert dispositivo_citado(conexao, "TESTE 10/2025")[0] == "Norma fictícia"
    with pytest.raises(NormaInvalida):
        dispositivo_citado(conexao, "TESTE 99/2025")
