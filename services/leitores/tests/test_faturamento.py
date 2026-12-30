from datetime import date
from decimal import Decimal

import pytest

from leitores import ArquivoInvalido
from leitores.faturamento import ler_faturamento_pdf, ler_faturamento_texto
from tests.amostras_financeiras import pdf, texto_faturamento


def test_le_os_doze_meses_do_pdf() -> None:
    f = ler_faturamento_pdf(pdf(texto_faturamento()))
    assert (f.empresa, f.cnpj) == ("FARMÁCIA EXEMPLO LTDA", "11222333000181")
    assert len(f.meses) == 12
    assert f.meses[0].mes == date(2025, 12, 1) and f.meses[-1].mes == date(2026, 11, 1)
    assert f.meses[0].total == Decimal("10000.00") and f.meses[0].saidas == Decimal("1000.00")
    assert f.total_12_meses == sum((m.total for m in f.meses), Decimal(0))
    assert f.ausentes == [] and f.avisos == []


def test_mes_ausente_e_apontado() -> None:
    f = ler_faturamento_texto(texto_faturamento(sem=("Março 2026",)))
    assert len(f.meses) == 11
    assert f.ausentes == [date(2026, 3, 1)]
    assert "Falta o mês 03/2026." in f.avisos


def test_mes_repetido_e_apontado() -> None:
    texto = texto_faturamento()
    linha = next(ln for ln in texto.splitlines() if ln.startswith("Maio 2026"))
    f = ler_faturamento_texto(texto + "\n" + linha)
    assert "05/2026 aparece mais de uma vez." in f.avisos


def test_total_que_nao_bate_e_apontado() -> None:
    f = ler_faturamento_texto(texto_faturamento(total_errado=True))
    assert "A soma dos meses não bate com o total do relatório." in f.avisos


def test_colunas_que_nao_somam_o_total_do_mes() -> None:
    texto = texto_faturamento().replace("0,00 10.000,00", "0,00 10.001,00", 1)
    f = ler_faturamento_texto(texto)
    assert any("não somam o total do mês" in a for a in f.avisos)


def test_relatorio_sem_cabecalho_e_recusado() -> None:
    with pytest.raises(ArquivoInvalido, match="Não reconheci o relatório"):
        ler_faturamento_texto("Dezembro 2025 1,00 2,00 0,00 3,00")


def test_arquivo_que_nao_e_pdf_e_recusado() -> None:
    with pytest.raises(ArquivoInvalido, match="PDF"):
        ler_faturamento_pdf(b"nao e pdf")
