"""Conferência da resposta do assistente. Norma e números FICTÍCIOS."""

import json
from datetime import date
from typing import Any

import psycopg
import pytest
from banco.normas import cadastrar_dispositivo, cadastrar_norma

from agente.assistente import NAO_CONFERIDO, interpretar

D = date(2027, 3, 1)


@pytest.fixture()
def con(conexao: psycopg.Connection) -> psycopg.Connection:
    conexao.execute("RESET ROLE")
    n = cadastrar_norma(
        conexao, tipo="TESTE", numero="10", ano=2025, ementa="Fictícia",
        fonte_url="https://exemplo.gov.br/t", vigencia_inicio=date(2026, 1, 1),
    )  # fmt: skip
    cadastrar_dispositivo(conexao, n, referencia="Art. 30", texto="O redutor é de 77%.",
                          fonte_url="https://exemplo.gov.br/t#30", vigencia_inicio=D)  # fmt: skip
    conexao.execute("SET ROLE agentico_app")
    return conexao


def _saida(**partes: Any) -> str:
    return json.dumps({"resposta": "Sim.", "fundamentacao": [], "exemplo": None, **partes})


def _pergunta(texto: str = "E então?") -> tuple[str, dict[str, Any]]:
    return "mensagem_usuario", {"texto": texto}


def _ferramenta(dado: Any, ok: bool = True) -> tuple[str, dict[str, Any]]:
    return "resultado_ferramenta", {"ok": ok, "saida": json.dumps(dado)}


def test_citacao_conferida_traz_texto_e_fonte_e_a_inventada_some(con: psycopg.Connection) -> None:
    texto = _saida(fundamentacao=[
        {"citacao": "TESTE 10/2025, art. 30", "explicacao": "Trata do redutor."},
        {"citacao": "TESTE 99/2025, art. 1º", "explicacao": "Inventada."},
    ])  # fmt: skip
    r = interpretar(con, texto, [_pergunta()], D)
    (f,) = r.fundamentacao
    assert (f.texto, f.fonte_url) == ("O redutor é de 77%.", "https://exemplo.gov.br/t#30")
    assert not r.sem_fonte and "1 citação retirada" in r.alertas[0]


def test_sem_citacao_conferida_a_resposta_sai_marcada(con: psycopg.Connection) -> None:
    assert interpretar(con, _saida(), [_pergunta()], D).sem_fonte
    r = interpretar(con, "Só texto, sem JSON.", [_pergunta()], D)
    assert r.resposta == "Só texto, sem JSON." and "fora do formato" in r.alertas[0]


def test_numero_so_fica_se_veio_da_ferramenta_da_norma_ou_da_pergunta(
    con: psycopg.Connection,
) -> None:
    eventos = [
        _pergunta("Fatura R$ 1,5 milhão"),
        _ferramenta({"regras": [{"valor": "0.10400000"}, {"valor": "-1234.50"}], "artigo": 30}),
        _ferramenta({"valor": "55"}, ok=False),
    ]
    citada = [{"citacao": "TESTE 10/2025, art. 30", "explicacao": "Redutor de 77%, não de 88%."}]
    r = interpretar(
        con,
        _saida(resposta="São 10,4% e R$ 1.234,50 sobre R$ 1.500.000,00; nunca 26% nem 30% nem 55%.",
               fundamentacao=citada),
        eventos, D,
    )  # fmt: skip
    n = NAO_CONFERIDO
    assert r.resposta == (
        f"São 10,4% e R$ 1.234,50 sobre R$ 1.500.000,00; nunca {n} nem {n} nem {n}."
    )
    assert r.fundamentacao[0].explicacao == f"Redutor de 77%, não de {n}."
    assert any("número foi retirado" in a for a in r.alertas)


def test_exemplo_pode_ter_valor_ilustrativo_mas_nao_aliquota_inventada(
    con: psycopg.Connection,
) -> None:
    r = interpretar(con, _saida(exemplo="Venda de R$ 1.000,00 a 12%."), [_pergunta()], D)
    assert r.exemplo == f"Venda de R$ 1.000,00 a {NAO_CONFERIDO}."
