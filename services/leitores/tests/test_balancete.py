from collections.abc import Callable
from decimal import Decimal

import pytest

from leitores import ArquivoInvalido
from leitores.balancete import ler_balancete, ler_linhas
from tests.amostras_financeiras import CONTAS, linhas_balancete, xls, xlsx


@pytest.mark.parametrize("gerar", [xls, xlsx], ids=["xls", "xlsx"])
def test_le_cabecalho_e_contas_do_excel(gerar: Callable[[list[list[object]]], bytes]) -> None:
    b = ler_balancete(gerar(linhas_balancete()), "Balancete 10-2026")
    assert (b.empresa, b.cnpj) == ("FARMÁCIA EXEMPLO LTDA", "11222333000181")
    assert (b.inicio.isoformat(), b.fim.isoformat()) == ("2026-10-01", "2026-10-31")
    assert len(b.contas) == len(CONTAS)
    assert b.avisos == []
    estoque = b.contas[2]
    assert (estoque.codigo, estoque.nome, estoque.nivel) == (
        "3",
        "MERCADORIAS, PRODUTOS E INSUMOS",
        2,
    )
    assert estoque.debito == Decimal("500.00")


def test_receita_e_o_movimento_do_mes_com_origem() -> None:
    b = ler_linhas(linhas_balancete(), "Balancete 10-2026")
    assert b.receita is not None
    assert b.receita.valor == Decimal("20000.00")
    assert "linha 12" in b.receita.origem and "RECEITA BRUTA" in b.receita.origem
    assert not b.receita.aproximado


def test_folha_soma_os_dois_grupos_de_pessoal_sem_duplicar_filhos() -> None:
    b = ler_linhas(linhas_balancete(), "x")
    assert b.folha is not None
    assert b.folha.valor == Decimal("9000.00")
    assert b.folha.aproximado
    assert b.folha.origem.count("DESPESAS COM PESSOAL") == 2


def test_compras_sao_marcadas_como_aproximacao() -> None:
    b = ler_linhas(linhas_balancete(), "x")
    assert b.compras is not None
    assert b.compras.valor == Decimal("500.00")
    assert b.compras.aproximado and "não separa compras" in b.compras.nota


def test_conta_que_nao_fecha_vira_aviso() -> None:
    contas = [*CONTAS[:1], (2, "   ESTOQUE", "1000.00", "500.00", "200.00", "9999.00"), *CONTAS[2:]]
    b = ler_linhas(linhas_balancete(contas), "x")
    assert any("Linha 9 (ESTOQUE)" in a and "não dá o saldo atual" in a for a in b.avisos)


def test_conta_de_receita_ausente_vira_aviso_e_nao_zero() -> None:
    sem = [c for c in CONTAS if "RECEITA" not in c[1]]
    b = ler_linhas(linhas_balancete(sem), "x")
    assert b.receita is None
    assert "Não achei a conta de receita neste balancete." in b.avisos


def test_valor_que_nao_e_numero_aponta_a_linha() -> None:
    linhas = linhas_balancete()
    linhas[8][6] = "abc"
    with pytest.raises(ArquivoInvalido, match="Linha 9: valor que não é número"):
        ler_linhas(linhas, "x")


@pytest.mark.parametrize("remover", ["Empresa:", "C.N.P.J.:", "Período:"])
def test_cabecalho_incompleto_e_recusado(remover: str) -> None:
    linhas = [ln for ln in linhas_balancete() if not (ln and ln[0] == remover)]
    with pytest.raises(ArquivoInvalido, match="Não reconheci o balancete"):
        ler_linhas(linhas, "x")


def test_cabecalho_sem_coluna_diz_qual() -> None:
    linhas = linhas_balancete()
    linhas[6][7] = ""
    with pytest.raises(ArquivoInvalido, match="credito"):
        ler_linhas(linhas, "x")


def test_arquivo_que_nao_e_excel_e_recusado() -> None:
    with pytest.raises(ArquivoInvalido, match="Excel"):
        ler_balancete(b"%PDF-1.4 nao e excel")
    with pytest.raises(ArquivoInvalido, match="grande demais"):
        ler_balancete(b"PK" + b"0" * (11 * 1024 * 1024))
