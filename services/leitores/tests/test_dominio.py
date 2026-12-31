import io
from datetime import date
from decimal import Decimal
from typing import Any

import pytest
from openpyxl import Workbook

from leitores import ArquivoInvalido, ler_relatorio
from tests import amostras_financeiras as amostras

CABECALHO = [
    ["Empresa: Distribuidora Campo Largo Ltda", None, None, None],
    ["CNPJ: 11.222.333/0001-81"],
    ["Período: 01/03/2027 a 31/03/2027"],
    [],
    ["Código", "Descrição", "Débito", "Crédito"],
]
CONTAS = [
    ["1", "Ativo", 1500, 0],
    ["1.1", "Caixa", 1000, 0],
    ["1.2", "Estoques", 500, 0],
    ["2", "Passivo", 0, 1500],
    ["2.1", "Fornecedores", 0, 1500],
    ["Total", None, 1500, 1500],
]


def xlsx(linhas: list[Any]) -> bytes:
    pasta = Workbook()
    for linha in linhas:
        pasta.active.append(linha)  # type: ignore[union-attr]
    saida = io.BytesIO()
    pasta.save(saida)
    return saida.getvalue()


def test_balancete_xlsx_le_empresa_periodo_e_fecha_sem_contar_sintetica_em_dobro() -> None:
    r = ler_relatorio("bal.xlsx", xlsx(CABECALHO + CONTAS), "balancete")
    assert (r.cnpj, r.empresa) == ("11222333000181", "Distribuidora Campo Largo Ltda")
    assert (r.inicio, r.fim, r.competencia) == (
        date(2027, 3, 1),
        date(2027, 3, 31),
        date(2027, 3, 1),
    )
    assert (r.total_debito, r.total_credito, r.linhas) == (Decimal(1500), Decimal(1500), 5)
    assert r.fechado and r.erros == []


def test_balancete_que_nao_fecha_e_valor_invalido_apontam_a_linha() -> None:
    contas = [
        ["1.1", "Caixa", "1.000,50", "0"],
        ["2.1", "Fornecedores", "0", "900,00"],
        ["3.1", "Capital", "abc", 0],
    ]
    r = ler_relatorio("bal.xlsx", xlsx(CABECALHO + contas), "balancete")
    assert (
        not r.fechado and r.total_debito == Decimal("1000.50") and r.total_credito == Decimal(900)
    )
    assert [(e.linha, "inválido" in e.motivo) for e in r.erros] == [(8, True)]


def test_balancete_em_texto_com_ponto_e_virgula_e_acento_no_cabecalho() -> None:
    texto = "Empresa: Cli SA;;;\nCNPJ: 11222333000181\nCompetência: 03/2027\nCódigo;Descrição;Débito;Crédito\n1;Caixa;10,00;0\n2;Capital;0;10,00\n"
    r = ler_relatorio("bal.txt", texto.encode("cp1252"), "balancete")
    assert (
        r.competencia == date(2027, 3, 1)
        and r.fechado
        and r.linhas == 2
        and r.cnpj == "11222333000181"
    )


def test_conta_repetida_e_negativa_sao_erros() -> None:
    r = ler_relatorio(
        "b.xlsx",
        xlsx(CABECALHO + [["1", "A", 5, 0], ["1", "A", 5, 0], ["2", "B", -1, 0]]),
        "balancete",
    )
    assert sorted(e.linha for e in r.erros) == [6, 7, 8]


def test_razao_soma_lancamentos_e_aponta_conta_faltando() -> None:
    linhas = [["CNPJ: 11222333000181"], ["Período: 01/03/2027 a 31/03/2027"],
              ["Data", "Conta débito", "Conta crédito", "Valor"],
              ["31/03/2027", "118", "114", "2.912,00"], ["31/03/2027", "118", "", 10], ["31/03/2027", "118", "114", 0]]  # fmt: skip
    r = ler_relatorio("razao.xlsx", xlsx(linhas), "razao")
    assert r.linhas == 1 and r.fechado and r.total_debito == Decimal("2912.00")
    assert [e.linha for e in r.erros] == [5, 6]


def test_plano_de_contas() -> None:
    texto = "Código|Nome\n1|Ativo\n1.1|Caixa\n1.1|Outra\n2|\n"
    r = ler_relatorio("plano.txt", texto.encode(), "plano")
    assert r.linhas == 2 and [e.linha for e in r.erros] == [4, 5]


@pytest.mark.parametrize(
    ("nome", "conteudo", "trecho"),
    [
        ("a.pdf", b"%PDF-1.4", "não lê PDF"),
        ("a.xls", b"\xd0\xcf\x11\xe0xxxx", "abrir este arquivo .xls"),
        ("a.xlsx", b"PKlixo", "corrompido"),
        ("a.txt", b"", "vazio"),
        ("a.doc", b"abc", "Formato não aceito"),
        ("a.txt", b"sem colunas aqui", "colunas"),
        ("a.txt", b"Nome;Idade\nA;3\n", "cabeçalho"),
    ],
)
def test_arquivos_que_nao_da_para_ler(nome: str, conteudo: bytes, trecho: str) -> None:
    with pytest.raises(ArquivoInvalido, match=trecho):
        ler_relatorio(nome, conteudo, "balancete")


def test_balancete_sem_colunas_de_valor_e_tipo_desconhecido() -> None:
    with pytest.raises(ArquivoInvalido, match="Débito e Crédito"):
        ler_relatorio("a.txt", b"C\xc3\xb3digo;Descri\xc3\xa7\xc3\xa3o\n1;Caixa\n", "balancete")
    with pytest.raises(ArquivoInvalido, match="desconhecido"):
        ler_relatorio("a.txt", b"x", "xml")


@pytest.mark.parametrize("formato", [amostras.xls, amostras.xlsx])
def test_balancete_como_o_dominio_salva(formato: Any) -> None:
    r = ler_relatorio("bal", formato(amostras.linhas_balancete()), "balancete")
    assert (r.cnpj, r.empresa) == ("11222333000181", "FARMÁCIA EXEMPLO LTDA")
    assert (r.inicio, r.fim, r.linhas) == (date(2026, 10, 1), date(2026, 10, 31), 11)
    assert r.total_debito == r.total_credito == Decimal("20200.00") and r.erros == []


def test_balancete_do_dominio_aponta_a_conta_que_nao_fecha_e_os_totais_diferentes() -> None:
    contas = [*amostras.CONTAS[:-1], (11, "PASSIVO", "-1000.00", "9999.00", "0.00", "9700.00")]
    r = ler_relatorio("bal.xls", amostras.xls(amostras.linhas_balancete(contas)), "balancete")
    assert not r.fechado
    assert [(e.linha, "PASSIVO" in e.motivo) for e in r.erros] == [(18, True)]


def test_razao_em_xls_e_cnpj_com_letras() -> None:
    linhas: list[Any] = [["CNPJ: 12.ABC.345/01DE-35"], ["Período: 01/03/2027 a 31/03/2027"],
                         ["Data", "Conta débito", "Conta crédito", "Valor"],
                         ["31/03/2027", "118", "114", 10.0]]  # fmt: skip
    r = ler_relatorio("razao.xls", amostras.xls(linhas), "razao")
    assert (r.cnpj, r.linhas, r.fechado) == ("12ABC34501DE35", 1, True)
