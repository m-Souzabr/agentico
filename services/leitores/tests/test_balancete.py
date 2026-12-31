from collections.abc import Callable
from decimal import Decimal

import pytest

from leitores import ArquivoInvalido
from leitores.balancete import ler_balancete, ler_linhas
from leitores.planilha import decimal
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


@pytest.mark.parametrize("remover", ["Empresa:", "Período:"])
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


def test_sem_cnpj_le_e_deixa_quem_importa_dizer_de_quem_e() -> None:
    linhas = [ln for ln in linhas_balancete() if not (ln and ln[0] == "C.N.P.J.:")]
    assert ler_linhas(linhas, "x").cnpj is None


def test_cnpj_alfanumerico() -> None:
    linhas = linhas_balancete()
    linhas[1][1] = "12.ABC.345/01DE-35"
    assert ler_linhas(linhas, "x").cnpj == "12ABC34501DE35"


def test_xls_com_posicao_da_planilha_errada_como_o_do_dominio() -> None:
    bom = xls(linhas_balancete())
    # Registro BOUNDSHEET: tipo 0x0085, tamanho e, em seguida, a posição da planilha (4 bytes).
    nome = bom.index(b"Balancete")
    inicio = bom.rindex(b"\x85\x00", 0, nome)
    certa = int.from_bytes(bom[inicio + 4 : inicio + 8], "little")
    ruim = bom[: inicio + 4] + (certa + 100).to_bytes(4, "little") + bom[inicio + 8 :]
    b = ler_balancete(ruim)
    assert len(b.contas) == len(CONTAS) and b.avisos == []


OUTRAS = [
    (20, "   OUTRAS RECEITAS OPERACIONAIS", "0.00", "0.00", "350.00", "-350.00"),
    (21, "      RECEITAS DIVERSAS", "0.00", "0.00", "350.00", "-350.00"),
    (22, "         BONIFICAÇÕES RECEBIDAS", "0.00", "0.00", "300.00", "-300.00"),
    (23, "         JUROS APLICAÇÃO FINANCEIRA", "0.00", "0.00", "50.00", "-50.00"),
    (24, "         SEM MOVIMENTO", "-10.00", "0.00", "0.00", "-10.00"),
    (25, "   OUTRO GRUPO", "0.00", "0.00", "5.00", "-5.00"),
]


def test_conta_duvidosa_e_so_a_que_o_nome_nao_explica() -> None:
    b = ler_linhas(linhas_balancete([*CONTAS, *OUTRAS]), "x")
    assert [(c.codigo, c.nome) for c in b.duvidas] == [("22", "BONIFICAÇÕES RECEBIDAS")]


def test_receita_zerada_pelo_encerramento_avisa_e_nao_vira_numero() -> None:
    contas = [
        (c, n, "-180000.00", "200000.00", "20000.00", "0.00") if n.strip().startswith("RECEITA") else
        (c, n, a, d, cr, at) for c, n, a, d, cr, at in CONTAS
    ]  # fmt: skip
    b = ler_linhas(linhas_balancete(contas), "x")
    assert b.zerado_pelo_encerramento
    assert b.receita is None and b.folha is None
    assert any("Desconsiderar zeramento" in a for a in b.avisos)


@pytest.mark.parametrize(
    ("celula", "esperado"),
    [("3.597.390,14D", "3597390.14"), ("94.362,92C", "-94362.92"), ("1234.56", "1234.56"),
     ("1.234", "1234.00"), (0.1 + 0.2, "0.30"), ("abc", None), ("", None), (float("nan"), None), (True, None)],
)  # fmt: skip
def test_numero_da_celula(celula: object, esperado: str | None) -> None:
    assert decimal(celula) == (Decimal(esperado) if esperado else None)


def test_debitos_diferentes_dos_creditos_avisam_que_nao_fecha() -> None:
    assert ler_linhas(linhas_balancete(), "x").fecha
    b = ler_linhas(linhas_balancete(CONTAS[:-1]), "x")  # sem o PASSIVO
    assert not b.fecha
    assert any("total de débitos é diferente" in a for a in b.avisos)
