from decimal import Decimal

import pytest

from leitores import ArquivoInvalido, ler_nfe
from leitores.nfe import dv_chave
from tests.fixtures import chave_valida, nfe_xml


def test_le_dados_gerais_e_campos_por_item() -> None:
    nota = ler_nfe(nfe_xml([{}, {"valor": "50.50", "ncm": "22021000", "cfop": "6102"}]))
    assert (nota.modelo, nota.serie, nota.numero, nota.situacao) == ("55", "1", "1", "autorizada")
    assert nota.chave == chave_valida(1)
    assert str(nota.emissao) == "2027-03-10" and nota.saida is True
    assert (nota.emitente, nota.destinatario) == ("11222333000181", "99888777000166")
    a, b = nota.itens
    assert (a.numero, a.ncm, a.cfop, a.valor) == (1, "19059090", "5102", Decimal("100.00"))
    assert (a.cst_icms, a.cst_pis, a.cst_cofins) == ("00", "01", "01")
    assert (a.cst_ibs_cbs, a.c_class_trib) == ("000", "000001")
    assert (a.base_ibs_cbs, a.valor_ibs, a.valor_cbs) == (
        Decimal("100.00"),
        Decimal("0.10"),
        Decimal("0.90"),
    )
    assert (b.ncm, b.cfop, b.valor) == ("22021000", "6102", Decimal("50.50"))
    assert nota.total_produtos == Decimal("150.50") and nota.divergencias == []


def test_simples_usa_csosn_e_nota_antiga_sem_grupo_da_reforma() -> None:
    item = {"icms": "<ICMSSN102><orig>0</orig><CSOSN>102</CSOSN></ICMSSN102>", "ibscbs": ""}
    nota = ler_nfe(nfe_xml([item]))
    i = nota.itens[0]
    assert i.cst_icms == "102"
    assert (i.cst_ibs_cbs, i.c_class_trib, i.base_ibs_cbs, i.valor_ibs) == (None, None, None, None)


def test_sem_namespace_e_sem_protocolo() -> None:
    nota = ler_nfe(nfe_xml(ns=False, protocolo=None))
    assert nota.situacao == "sem_protocolo" and len(nota.itens) == 1


def test_protocolo_de_nota_cancelada_nao_e_autorizada() -> None:
    assert ler_nfe(nfe_xml(protocolo="101")).situacao == "cStat 101"
    assert ler_nfe(nfe_xml(protocolo="150")).situacao == "autorizada"


def test_nfce_modelo_65() -> None:
    assert ler_nfe(nfe_xml(mod="65")).modelo == "65"


def test_totais_que_nao_conferem_sao_apontados() -> None:
    nota = ler_nfe(nfe_xml([{}, {}], total_vprod="199.00", total_vibs="0.50"))
    assert len(nota.divergencias) == 2
    assert "valor dos produtos (vProd)" in nota.divergencias[0] and "199.00" in nota.divergencias[0]
    assert "IBS (vIBS)" in nota.divergencias[1]
    assert ler_nfe(nfe_xml([{}, {}])).divergencias == []


def test_dv_da_chave_confere_com_calculo_independente() -> None:
    chave = chave_valida(123)
    assert dv_chave(chave[:43]) == int(chave[43])


@pytest.mark.parametrize(
    ("xml", "trecho"),
    [
        (b"nao e xml", "não é um XML"),
        (b"<a><b></a>", "não é um XML"),
        (b"<outra/>", "Não encontrei uma NF-e"),
        (b"<procEventoNFe><x/></procEventoNFe>", "evento ou resumo"),
        (nfe_xml(chave="1" * 44), "dígito verificador"),
        (nfe_xml(chave="123"), "44 posições"),
        (nfe_xml(mod="57"), "Modelo 57"),
        (nfe_xml([{"valor": "NaN"}]), "Valor numérico inválido"),
        (nfe_xml([{"valor": "abc"}]), "Valor numérico inválido"),
    ],
)
def test_arquivo_invalido_tem_motivo_claro(xml: bytes, trecho: str) -> None:
    with pytest.raises(ArquivoInvalido, match=trecho):
        ler_nfe(xml)


def test_nota_sem_itens_e_itens_repetidos() -> None:
    sem = nfe_xml().replace(b"<det ", b"<xdet ").replace(b"</det>", b"</xdet>")
    with pytest.raises(ArquivoInvalido, match="não tem itens"):
        ler_nfe(sem)
    dup = nfe_xml([{}, {}]).replace(b'nItem="2"', b'nItem="1"')
    with pytest.raises(ArquivoInvalido, match="mesmo número"):
        ler_nfe(dup)


def test_xml_malicioso_e_recusado() -> None:
    bomba = (
        b'<?xml version="1.0"?><!DOCTYPE l [<!ENTITY a "aaaaaaaaaa"><!ENTITY b "&a;&a;&a;&a;&a;">]>'
        b"<NFe>&b;&b;</NFe>"
    )
    with pytest.raises(ArquivoInvalido, match="DTD ou entidades"):
        ler_nfe(bomba)
    externa = (
        b'<?xml version="1.0"?><!DOCTYPE x [<!ENTITY e SYSTEM "file:///etc/passwd">]><NFe>&e;</NFe>'
    )
    with pytest.raises(ArquivoInvalido, match="DTD ou entidades"):
        ler_nfe(externa)


def test_limite_de_tamanho() -> None:
    with pytest.raises(ArquivoInvalido, match="5 MB"):
        ler_nfe(b"<a>" + b"x" * (5 * 1024 * 1024) + b"</a>")


def test_chave_com_cnpj_alfanumerico() -> None:
    chave = chave_valida(5, cnpj="12ABC34501DE35")
    assert "ABC" in chave
    nota = ler_nfe(nfe_xml(chave=chave))
    assert nota.chave == chave
    errada = chave[:43] + str((int(chave[43]) + 1) % 10)
    with pytest.raises(ArquivoInvalido, match="dígito verificador"):
        ler_nfe(nfe_xml(chave=errada))
