# ruff: noqa: E501
"""Testes do motor com regras FICTÍCIAS (números redondos, só para provar a mecânica).

Nada aqui é valor fiscal. Os valores certos vêm dos casos conferidos por Marcio (casos/).
"""

from datetime import date
from decimal import Decimal

import pytest

from calculo.casos import Caso
from calculo.executor import conferir, relatorio
from calculo.motor import EntradaInvalida, arredondar, calcular
from calculo.regras import Regra, RegraEmAberto, Regras, SemRegra
from calculo.simples import ForaDoSimples


def regra(tributo: str, chave: str, valor: str, unidade: str = "percentual", ini: str = "2027-01-01",
          fim: str | None = None, versao: str = "t1") -> Regra:  # fmt: skip
    return Regra(tributo, chave, Decimal(valor), unidade, date.fromisoformat(ini),
                 date.fromisoformat(fim) if fim else None, "Norma fictícia", versao)  # fmt: skip


def tabela() -> list[Regra]:
    return [
        regra("simples", "X.faixa_1.limite_superior", "100000", "reais"),
        regra("simples", "X.faixa_1.aliquota_nominal", "10"),
        regra("simples", "X.faixa_1.parcela_deduzir", "0", "reais"),
        regra("simples", "X.faixa_2.limite_superior", "200000", "reais"),
        regra("simples", "X.faixa_2.aliquota_nominal", "20"),
        regra("simples", "X.faixa_2.parcela_deduzir", "10000", "reais"),
        regra("cbs", "aliquota", "10"),
        regra("ibs", "aliquota", "5"),
    ]


def das(rbt12: str, receita: str, em: str = "2027-03-31") -> dict[str, Decimal]:
    return calcular({"operacao": "simples.das", "fato_gerador": em, "anexo": "X", "rbt12": rbt12,
                     "receita_mes": receita}, Regras(tabela())).saidas  # fmt: skip


def test_faixa_um_usa_a_aliquota_nominal() -> None:
    s = das("100000", "10000")
    assert s["aliquota_efetiva"] == Decimal("0.1") and s["das"] == Decimal("1000")


def test_faixa_dois_desconta_a_parcela_a_deduzir() -> None:
    # (150000 x 0,20 - 10000) / 150000 = 0,13333...; DAS = 15000 x isso
    s = das("150000", "15000")
    assert arredondar(s["das"]) == Decimal("2000.00")


def test_limite_da_faixa_pertence_a_faixa_de_baixo() -> None:
    assert das("100000", "1")["aliquota_efetiva"] == Decimal("0.1")
    assert das("100000.01", "1")["aliquota_efetiva"] != Decimal("0.1")


def test_acima_do_teto_diz_que_a_regra_esta_em_aberto() -> None:
    with pytest.raises(ForaDoSimples, match="6ª faixa em aberto"):
        das("200000.01", "1")


def test_inicio_de_atividade_nao_e_chutado() -> None:
    with pytest.raises(RegraEmAberto, match="Início de atividade"):
        das("0", "1000")


def test_sem_tabela_na_data_do_fato_gerador_diz_qual_regra_falta() -> None:
    with pytest.raises(SemRegra, match="Não há tabela do Simples para o anexo X em 2026-12-31"):
        das("50000", "1", em="2026-12-31")


def test_regra_e_escolhida_pela_data_e_mudar_a_data_nao_muda_codigo() -> None:
    regras = tabela() + [
        regra("simples", "X.faixa_1.aliquota_nominal", "12", ini="2028-01-01", versao="t2")
    ]
    regras = [
        r for r in regras if not (r.chave == "X.faixa_1.aliquota_nominal" and r.versao == "t1")
    ] + [regra("simples", "X.faixa_1.aliquota_nominal", "10", fim="2027-12-31", versao="t1")]
    base = {"operacao": "simples.das", "anexo": "X", "rbt12": "50000", "receita_mes": "1000"}
    assert calcular({**base, "fato_gerador": "2027-06-30"}, Regras(regras)).saidas[
        "das"
    ] == Decimal("100")
    assert calcular({**base, "fato_gerador": "2028-06-30"}, Regras(regras)).saidas[
        "das"
    ] == Decimal("120")


def test_duas_regras_valendo_ao_mesmo_tempo_sao_recusadas() -> None:
    regras = Regras([regra("cbs", "aliquota", "1"), regra("cbs", "aliquota", "2", versao="t2")])
    with pytest.raises(SemRegra, match="Mais de uma regra"):
        regras.vigente("cbs", "aliquota", date(2027, 3, 1))


def test_resultado_traz_memoria_e_versao_das_regras() -> None:
    r = calcular({"operacao": "simples.das", "fato_gerador": "2027-03-31", "anexo": "X", "rbt12": "50000",
                  "receita_mes": "1000"}, Regras(tabela()))  # fmt: skip
    assert [ln.descricao for ln in r.memoria.linhas] == [
        "Faixa do Anexo",
        "Alíquota efetiva",
        "DAS do mês",
    ]
    assert r.versao_das_regras and {x.chave for x in r.regras_usadas} == {
        "X.faixa_1.limite_superior", "X.faixa_1.aliquota_nominal", "X.faixa_1.parcela_deduzir"
    }  # fmt: skip
    assert "1. Faixa do Anexo" in r.memoria.texto()


def test_versao_das_regras_muda_quando_uma_regra_muda() -> None:
    def versao(aliquota: str) -> str:
        regras = Regras([regra("cbs", "aliquota", aliquota), regra("ibs", "aliquota", "5")])
        return calcular({"operacao": "regular.apuracao", "fato_gerador": "2027-03-31", "base_vendas": "1",
                         "base_compras_com_credito": "1"}, regras).versao_das_regras  # fmt: skip

    assert versao("10") == versao("10") != versao("11")


def test_apuracao_regular_debito_menos_credito() -> None:
    s = calcular({"operacao": "regular.apuracao", "fato_gerador": "2027-03-31", "base_vendas": "10000",
                  "base_compras_com_credito": "4000"}, Regras(tabela())).saidas  # fmt: skip
    assert (s["cbs_debito"], s["cbs_credito"], s["cbs_a_recolher"]) == (
        Decimal("1000"),
        Decimal("400"),
        Decimal("600"),
    )
    assert (s["ibs_a_recolher"], s["ibs_saldo_credor"]) == (Decimal("300"), Decimal("0"))


def test_credito_maior_que_o_debito_vira_saldo_credor() -> None:
    s = calcular({"operacao": "regular.apuracao", "fato_gerador": "2027-03-31", "base_vendas": "1000",
                  "base_compras_com_credito": "3000"}, Regras(tabela())).saidas  # fmt: skip
    assert s["cbs_a_recolher"] == 0 and s["cbs_saldo_credor"] == Decimal("200")


@pytest.mark.parametrize(
    ("entrada", "mensagem"),
    [
        ({}, "Operação desconhecida"),
        (
            {"operacao": "simples.das", "anexo": "X", "rbt12": "1", "receita_mes": "1"},
            "Falta fato_gerador",
        ),
        ({"operacao": "simples.das", "fato_gerador": "31/03/2027", "anexo": "X"}, "não é uma data"),
        (
            {
                "operacao": "simples.das",
                "fato_gerador": "2027-03-31",
                "anexo": "X",
                "rbt12": 1.5,
                "receita_mes": "1",
            },
            "escreva o valor como texto",
        ),
        (
            {
                "operacao": "simples.das",
                "fato_gerador": "2027-03-31",
                "anexo": "X",
                "rbt12": "abc",
                "receita_mes": "1",
            },
            "não é um número",
        ),
        (
            {
                "operacao": "simples.das",
                "fato_gerador": "2027-03-31",
                "rbt12": "1",
                "receita_mes": "1",
            },
            "Falta anexo",
        ),
    ],
)
def test_entrada_ruim_diz_o_que_esta_errado(entrada: dict[str, object], mensagem: str) -> None:
    with pytest.raises(EntradaInvalida, match=mensagem):
        calcular(entrada, Regras(tabela()))


def test_arredondamento_ao_centavo_meio_para_cima() -> None:
    assert arredondar(Decimal("1.005")) == Decimal("1.01") and arredondar(
        Decimal("1.004")
    ) == Decimal("1.00")


def _caso(esperado: dict[str, str]) -> Caso:
    entrada = {"operacao": "simples.das", "fato_gerador": "2027-03-31", "anexo": "X", "rbt12": "100000",
               "receita_mes": "10000", "regras": [
                   {"tributo": "simples", "chave": "X.faixa_1.limite_superior", "valor": "100000", "unidade": "reais", "vigencia_inicio": "2027-01-01", "norma": "n"},
                   {"tributo": "simples", "chave": "X.faixa_1.aliquota_nominal", "valor": "10", "vigencia_inicio": "2027-01-01", "norma": "n"},
                   {"tributo": "simples", "chave": "X.faixa_1.parcela_deduzir", "valor": "0", "unidade": "reais", "vigencia_inicio": "2027-01-01", "norma": "n"}]}  # fmt: skip
    return Caso("c", "d", entrada, {k: Decimal(v) for k, v in esperado.items()}, "fonte")


def test_executor_aprova_caso_certo() -> None:
    assert conferir(_caso({"das": "1000.00"})) == []


def test_executor_aponta_diferenca_de_um_centavo() -> None:
    assert conferir(_caso({"das": "1000.01"})) == ["das: esperado 1000.01, obtido 1000.00"]


def test_executor_aponta_resultado_que_o_motor_ainda_nao_calcula() -> None:
    assert conferir(_caso({"parcela_irpj": "1"})) == [
        "parcela_irpj: o motor não calcula este resultado"
    ]


def test_executor_mostra_o_motivo_quando_o_caso_nao_roda() -> None:
    caso = _caso({"das": "1"})
    caso.entrada["rbt12"] = "0"
    (problema,) = conferir(caso)
    assert problema.startswith("RegraEmAberto: Início de atividade")


def test_relatorio_sem_casos_nao_falha(tmp_path: object) -> None:
    from pathlib import Path

    texto, ok = relatorio(Path(str(tmp_path)))
    assert ok and "Nenhum caso de referência ainda" in texto


# Estimativas do diagnóstico -----------------------------------------------------------------------


def _do_diagnostico(**entrada: str) -> dict[str, Decimal]:
    regras = [*tabela(), regra("pis", "presumido.aliquota", "1", ini="2026-01-01", fim="2026-12-31"),
              regra("cofins", "presumido.aliquota", "3", ini="2026-01-01", fim="2026-12-31"),
              regra("pis", "real.aliquota", "2", ini="2026-01-01", fim="2026-12-31"),
              regra("cofins", "real.aliquota", "8", ini="2026-01-01", fim="2026-12-31")]  # fmt: skip
    base = {"fato_gerador": "2027-07-01", "fato_gerador_atual": "2026-11-01", "receita_media": "1000",
            "compras_media": "600"}  # fmt: skip
    return calcular({**base, **entrada}, Regras(regras)).saidas


def test_presumido_perde_e_real_compara_credito_com_credito() -> None:
    # Semestre: receita 6000, compras 3600. CBS e IBS: (6000 - 3600) x 15% = 360.
    presumido = _do_diagnostico(operacao="diagnostico.regime_normal", regime="presumido")
    assert [presumido[k] for k in ("atual", "novo", "impacto")] == [240, 360, -120]
    real = _do_diagnostico(operacao="diagnostico.regime_normal", regime="real")
    assert [real[k] for k in ("atual", "impacto")] == [240, -120]  # (6000 - 3600) x 10%


def test_simples_so_ganha_ao_sair_se_vende_a_quem_usa_o_credito() -> None:
    # Crédito das compras: 3600 x 15% = 540. A mais nas vendas: 6000 x (15% - 2%) = 780.
    simples = {"operacao": "diagnostico.simples", "pis_cofins_no_das": "0.02"}
    assert _do_diagnostico(**simples, parte_empresas="1")["impacto"] == 540
    assert _do_diagnostico(**simples, parte_empresas="0.5")["impacto"] == 150
    assert _do_diagnostico(**simples, parte_empresas="0")["impacto"] == -240


@pytest.mark.parametrize("entrada, erro", [
    ({"operacao": "diagnostico.regime_normal", "regime": "simples"}, "regime"),
    ({"operacao": "diagnostico.simples", "pis_cofins_no_das": "0", "parte_empresas": "2"}, "de 0 a 1"),
])  # fmt: skip
def test_diagnostico_recusa_entrada_sem_sentido(entrada: dict[str, str], erro: str) -> None:
    with pytest.raises(EntradaInvalida, match=erro):
        _do_diagnostico(**entrada)


def test_projecao_mostra_o_mes_o_ano_e_o_reajuste_que_anula_a_perda() -> None:
    # Perde 120 no semestre com receita de 6000 e 15% de CBS e IBS.
    p = _do_diagnostico(operacao="diagnostico.projecao", impacto="-120")
    esperado = (Decimal(-20), Decimal(-240), Decimal("-0.02"))
    assert (p["mensal"], p["anual"], p["sobre_receita"]) == esperado
    # Conferência: o reajuste sobre a receita, menos os 15%, devolve os 120.
    assert (6000 * p["reajuste"] * Decimal("0.85")).quantize(Decimal("0.01")) == 120
    assert _do_diagnostico(operacao="diagnostico.projecao", impacto="50")["reajuste"] == 0
    with pytest.raises(EntradaInvalida, match="receita_media"):
        _do_diagnostico(operacao="diagnostico.projecao", impacto="-1", receita_media="0")
