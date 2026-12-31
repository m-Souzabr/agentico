from collections.abc import Callable

import pytest

from leitores import ArquivoInvalido
from leitores.empresas import ler_linhas_de_empresas, ler_relacao_de_empresas
from tests.amostras_financeiras import linhas_de_empresas, xls, xlsx


@pytest.mark.parametrize("gerar", [xls, xlsx], ids=["xls", "xlsx"])
def test_le_a_relacao(gerar: Callable[[list[list[object]]], bytes]) -> None:
    r = ler_relacao_de_empresas(gerar(linhas_de_empresas()))
    assert [(e.cnpj, e.regime, e.ativa) for e in r.empresas] == [
        ("11222333000181", "simples", True),
        ("07526557000100", "real", True),  # o Excel tinha comido o zero à esquerda
        ("55666777000188", "presumido", False),
        ("99888777000166", None, True),
    ]
    assert any("PRODUTOR EXEMPLO" in a and "sem CNPJ" in a for a in r.avisos)
    assert any("REPETIDA" in a and "repetido" in a for a in r.avisos)
    assert any("«Imune»" in a for a in r.avisos)


def test_relatorio_sem_regime_avisa() -> None:
    linhas = [[c for j, c in enumerate(ln) if j != 3] for ln in linhas_de_empresas()]
    r = ler_linhas_de_empresas(linhas)
    assert all(e.regime is None for e in r.empresas)
    assert "O relatório não traz o regime: informe em cada empresa." in r.avisos


def test_planilha_sem_as_colunas_e_recusada() -> None:
    with pytest.raises(ArquivoInvalido, match="CNPJ e nome"):
        ler_linhas_de_empresas([["Código", "Valor"], [1, 2]])
    with pytest.raises(ArquivoInvalido, match="nenhuma empresa"):
        ler_linhas_de_empresas([["Nome", "CNPJ"]])
