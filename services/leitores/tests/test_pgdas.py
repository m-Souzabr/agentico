from datetime import date
from decimal import Decimal

import pytest

from leitores import ArquivoInvalido
from leitores.pgdas import ler_pgdas_pdf, ler_pgdas_texto
from tests.amostras_financeiras import pdf, texto_pgdas


def test_le_o_extrato_em_pdf() -> None:
    e = ler_pgdas_pdf(pdf(texto_pgdas()))
    assert (e.empresa, e.cnpj, e.competencia) == (
        "FARMÁCIA EXEMPLO LTDA",
        "11222333000181",
        date(2026, 10, 1),
    )
    assert e.optante and not e.retificadora
    assert (e.receita, e.rbt12) == (Decimal("20000.00"), Decimal("120000.00"))
    assert (e.rba, e.rbaa) == (Decimal("110000.00"), Decimal("130000.00"))
    assert len(e.receitas_anteriores) == 12
    assert e.folhas[date(2026, 10, 1)] == Decimal("3000.00")
    assert (e.fator_r, e.anexo_do_fator_r) == (Decimal("0.30"), "III")
    assert e.debitos["ISS"] == Decimal("70.00") and e.total_debitos == Decimal("280.00")
    assert e.avisos == []


def test_rbt12_que_nao_bate_com_os_meses_e_apontada() -> None:
    e = ler_pgdas_texto(texto_pgdas(rbt12=Decimal("120000.01")))
    assert e.avisos == ["A soma dos 12 meses anteriores não dá a RBT12 do extrato."]


def test_mes_sem_receita_informada_e_apontado() -> None:
    e = ler_pgdas_texto(texto_pgdas(sem_mes="03/2026"))
    assert e.avisos == ["Sem receita informada em 03/2026."]


def test_folha_que_nao_soma_e_apontada() -> None:
    e = ler_pgdas_texto(texto_pgdas(folha_total="39.000,01"))
    assert "A soma das folhas não dá o total do extrato." in e.avisos


def test_nao_optante() -> None:
    assert not ler_pgdas_texto(texto_pgdas(optante="Não")).optante


@pytest.mark.parametrize("conteudo", [b"nao e pdf", pdf("Outro documento")])
def test_arquivo_errado_e_recusado(conteudo: bytes) -> None:
    with pytest.raises(ArquivoInvalido, match="PGDAS-D"):
        ler_pgdas_pdf(conteudo)


@pytest.mark.parametrize(
    "sem",
    ["Período de Apuração (PA)", "CNPJ Estabelecimento", "Receita Bruta do PA", "Nome Empresarial"],
)
def test_extrato_incompleto_e_recusado(sem: str) -> None:
    with pytest.raises(ArquivoInvalido, match="O extrato não traz"):
        ler_pgdas_texto(texto_pgdas().replace(sem, "X"))
