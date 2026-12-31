"""Balancete, relação de empresas e reconhecimento de PDF. Tudo FICTÍCIO."""

import pytest

from leitores import (
    ArquivoInvalido,
    ler_balancete,
    ler_relacao_de_empresas,
    ler_relatorio,
    linhas_do_pdf,
    tipo_do_pdf,
)
from tests import amostras_financeiras as amostras


@pytest.mark.parametrize("classificacao", [False, True])
def test_balancete_em_pdf_da_o_mesmo_que_em_excel(classificacao: bool) -> None:
    do_pdf = ler_balancete(amostras.balancete_pdf(classificacao=classificacao), "b.pdf")
    do_excel = ler_balancete(amostras.xls(amostras.linhas_balancete()), "b.xls")

    def contas(b: object) -> list[tuple[object, ...]]:
        return [(c.codigo, c.nome, c.nivel, c.saldo_anterior, c.debito, c.credito, c.saldo_atual)
                for c in b.contas]  # type: ignore[attr-defined]  # fmt: skip

    assert contas(do_pdf) == contas(do_excel)
    assert (do_pdf.empresa, do_pdf.cnpj, do_pdf.inicio) == (do_excel.empresa, do_excel.cnpj, do_excel.inicio)  # fmt: skip
    for campo in ("receita", "compras", "folha"):
        assert getattr(do_pdf, campo).valor == getattr(do_excel, campo).valor
    assert do_pdf.fecha and do_pdf.avisos == []


def test_balancete_em_pdf_com_linha_perdida_e_recusado() -> None:
    sem_uma = [c for c in amostras.CONTAS if c[0] != 9]
    with pytest.raises(ArquivoInvalido, match="RESULTADO não é a soma.*Excel"):
        ler_balancete(amostras.balancete_pdf(sem_uma))


def test_pagina_dominio_le_o_balancete_em_pdf_mas_nao_o_razao() -> None:
    r = ler_relatorio("b.pdf", amostras.balancete_pdf(), "balancete")
    assert (r.cnpj, r.linhas, r.fechado, r.erros) == ("11222333000181", 11, True, [])
    with pytest.raises(ArquivoInvalido, match="ainda não lê este relatório em PDF"):
        ler_relatorio("r.pdf", amostras.balancete_pdf(), "razao")


def test_relacao_de_empresas_em_pdf() -> None:
    titulos = [
        (20.0, "Código"),
        (60.0, "Razão Social"),
        (260.0, "CNPJ"),
        (350.0, "Regime"),
        (450.0, "Situação"),
    ]
    empresas = [
        ["1", "FARMÁCIA EXEMPLO LTDA", "11.222.333/0001-81", "Simples Nacional", "Ativa"],
        ["2", "LIVRARIA EXEMPLO", "55.666.777/0001-81", "Lucro Presumido", "Baixada"],
    ]
    paginas = [
        [(200.0, 800.0, "Relação de Empresas"), *[(x, 780.0, t) for x, t in titulos],
         *[(x + 2, 768.0, v) for (x, _), v in zip(titulos, e, strict=True)]]
        for e in empresas
    ]  # fmt: skip
    r = ler_relacao_de_empresas(amostras.pdf_com_posicoes(paginas))
    assert [(e.cnpj, e.nome, e.regime, e.ativa) for e in r.empresas] == [
        ("11222333000181", "FARMÁCIA EXEMPLO LTDA", "simples", True),
        ("55666777000181", "LIVRARIA EXEMPLO", "presumido", False),
    ]
    assert "lida de um PDF" in r.avisos[-1]


@pytest.mark.parametrize(
    ("conteudo", "tipo"),
    [
        (amostras.balancete_pdf(), "balancete"),
        (amostras.pdf(amostras.texto_pgdas()), "pgdas"),
        (amostras.pdf(amostras.texto_faturamento()), "faturamento"),
        (amostras.pdf("CONTRATO SOCIAL"), None),
    ],
)
def test_reconhece_o_tipo(conteudo: bytes, tipo: str | None) -> None:
    assert tipo_do_pdf(linhas_do_pdf(conteudo)) == tipo


def test_pdf_sem_texto_ou_quebrado() -> None:
    with pytest.raises(ArquivoInvalido, match="imagem ou digitalização"):
        linhas_do_pdf(amostras.pdf(""))
    with pytest.raises(ArquivoInvalido):
        linhas_do_pdf(b"%PDF-1.4 lixo")
    with pytest.raises(ArquivoInvalido, match="Não reconheci a tabela"):
        ler_balancete(amostras.pdf("BALANCETE sem tabela"))
