from dataclasses import replace
from datetime import date

from banco.normas import cadastrar_dispositivo, cadastrar_norma
from fastapi.testclient import TestClient

from api.app import criar_app
from tests.conftest import Ambiente

URL = "https://exemplo.gov.br/teste"


def _carga(amb: Ambiente) -> None:
    with amb.banco() as con:  # carga feita pelo dono do banco, como será em produção
        n = cadastrar_norma(con, tipo="TESTE", numero="10", ano=2025, ementa="Norma fictícia",
                            fonte_url=URL, vigencia_inicio=date(2026, 1, 1))  # fmt: skip
        cadastrar_dispositivo(con, n, referencia="Art. 9º", texto="Biscoitos fictícios têm alíquota.",
                              fonte_url=URL, vigencia_inicio=date(2026, 1, 1))  # fmt: skip
        cadastrar_dispositivo(con, n, referencia="Art. 20", texto="Regra antiga sobre pães fictícios.",
                              fonte_url=URL, vigencia_inicio=date(2026, 1, 1), vigencia_fim=date(2026, 12, 31))  # fmt: skip # noqa: E501
        con.commit()


def _logado(amb: Ambiente) -> dict[str, str]:
    amb.usuario(amb.escritorio("A"), "ana@x.com")
    return amb.entrar("ana@x.com")


def test_lista_e_busca_com_fonte_e_vigencia(amb: Ambiente) -> None:
    _carga(amb)
    h = _logado(amb)
    (n,) = amb.http.get("/normas", headers=h).json()
    assert n["norma"] == "TESTE 10/2025" and n["fonte_url"] == URL and n["vigencia_fim"] is None
    r = amb.http.get("/normas/busca", params={"q": "aliquota biscoito", "em": "2027-03-01"}, headers=h).json()
    assert [(t["norma"], t["referencia"], t["fonte_url"]) for t in r] == [("TESTE 10/2025", "Art. 9º", URL)]
    assert r[0]["vigencia_inicio"] == "2026-01-01"


def test_busca_respeita_a_data(amb: Ambiente) -> None:
    _carga(amb)
    h = _logado(amb)
    q = {"q": "pães"}
    assert (
        amb.http.get("/normas/busca", params={**q, "em": "2026-06-01"}, headers=h).json()[0]["referencia"]
        == "Art. 20"
    )
    assert amb.http.get("/normas/busca", params={**q, "em": "2027-06-01"}, headers=h).json() == []
    # sem data, vale o "hoje" da configuração (fixado aqui para não depender do calendário)
    fixo = TestClient(criar_app(replace(amb.config, hoje=lambda: date(2027, 6, 1))))
    assert fixo.get("/normas/busca", params=q, headers=h).json() == []
    fixo = TestClient(criar_app(replace(amb.config, hoje=lambda: date(2026, 6, 1))))
    assert fixo.get("/normas/busca", params=q, headers=h).json()[0]["referencia"] == "Art. 20"


def test_exige_login_e_consulta_valida(amb: Ambiente) -> None:
    assert amb.http.get("/normas").status_code == 401
    assert amb.http.get("/normas/busca", params={"q": "x"}).status_code == 401
    h = _logado(amb)
    assert amb.http.get("/normas/busca", headers=h).status_code == 422
    assert amb.http.get("/normas/busca", params={"q": "x" * 201}, headers=h).status_code == 422
    assert amb.http.get("/normas/busca", params={"q": "x", "em": "ontem"}, headers=h).status_code == 422
