from decimal import Decimal

import pytest

from leitores import ArquivoInvalido, ler_efd_icms_ipi
from tests.fixtures import c100, c170, chave_valida, sped_txt

ITEM_0200 = "|0200|P1|Pão francês|||UN|00|19059090||00||||"


def test_le_cabecalho_documentos_e_itens_com_ncm_cst_e_cfop() -> None:
    esc = ler_efd_icms_ipi(
        sped_txt(
            [
                ITEM_0200,
                c100(),
                c170(1, "P1", "60,00", "000", "5102"),
                c170(2, "P1", "40,00", "060", "5405", "04", "05"),
            ]
        )  # fmt: skip
    )
    assert (esc.cnpj, esc.nome) == ("11222333000181", "EMPRESA FICTICIA LTDA")
    assert (str(esc.inicio), str(esc.fim)) == ("2027-03-01", "2027-03-31")
    (doc,) = esc.documentos
    assert (doc.modelo, doc.saida, doc.emissao_propria, doc.situacao) == ("55", False, False, "00")
    assert doc.chave == chave_valida(7)
    assert doc.valor_mercadorias == Decimal("100.00") and str(doc.emissao) == "2027-03-10"
    a, b = doc.itens
    assert (a.ncm, a.descricao, a.cst_icms, a.cfop, a.valor) == (
        "19059090", "Pão francês", "000", "5102", Decimal("60.00"),
    )  # fmt: skip
    assert (b.cst_icms, b.cfop, b.cst_pis, b.cst_cofins) == ("060", "5405", "04", "05")
    assert esc.divergencias == [] and esc.avisos == []


def test_arquivo_em_utf8_tambem_e_lido() -> None:
    dados = sped_txt([ITEM_0200, c100(), c170()]).decode("latin-1").encode("utf-8")
    assert ler_efd_icms_ipi(dados).documentos[0].itens[0].descricao == "Pão francês"


def test_documento_cancelado_nao_tem_itens_e_ncm_ausente_do_0200_fica_vazio() -> None:
    esc = ler_efd_icms_ipi(sped_txt([c100(sit="02"), c100(), c170(1, "SEM0200")]))
    assert [d.situacao for d in esc.documentos] == ["02", "00"]
    assert esc.documentos[0].itens == []
    assert esc.documentos[1].itens[0].ncm is None


def test_regra_vl_merc_so_vale_para_modelo_diferente_de_55_de_terceiros() -> None:
    errado = [c100(mod="65", ind_emit="1", vl_merc="100,00"), c170(1, valor="90,00")]
    esc = ler_efd_icms_ipi(sped_txt(errado))
    assert len(esc.divergencias) == 1 and "VL_MERC" in esc.divergencias[0]
    certo = [c100(mod="65", vl_merc="100,00"), c170(1, valor="60,00"), c170(2, valor="40,00")]
    assert ler_efd_icms_ipi(sped_txt(certo)).divergencias == []
    # emissão própria, mesmo no modelo 65: a regra também não se aplica
    assert (
        ler_efd_icms_ipi(
            sped_txt([c100(mod="65", ind_emit="0"), c170(1, valor="90,00")])
        ).divergencias
        == []
    )
    # modelo 55 e emissão própria: a regra do guia não se aplica, então não há alarme
    assert (
        ler_efd_icms_ipi(
            sped_txt([c100(mod="55", ind_emit="0"), c170(1, valor="90,00")])
        ).divergencias
        == []
    )


def test_totais_do_bloco_9_sao_conferidos() -> None:
    bom = sped_txt([c100(), c170()])
    assert ler_efd_icms_ipi(bom).divergencias == []
    texto = bom.decode("latin-1")
    errado_9999 = texto.rsplit("|9999|", 1)[0] + "|9999|999|\r\n"
    esc = ler_efd_icms_ipi(errado_9999.encode("latin-1"))
    assert any("9999 declara 999" in d for d in esc.divergencias)
    errado_9900 = texto.replace("|9900|C170|1|", "|9900|C170|5|")
    assert any(
        "declara 5 registros C170" in d for d in ler_efd_icms_ipi(errado_9900.encode()).divergencias
    )
    sem_9900 = "\r\n".join(
        ln for ln in texto.splitlines() if not ln.startswith("|9900|C170|")
    ).replace("|9999|", "|9999|")
    assert any(
        "C170 existe no arquivo mas não consta" in d
        for d in ler_efd_icms_ipi(sem_9900.encode()).divergencias
    )


def test_linhas_estranhas_viram_aviso_e_item_orfao_tambem() -> None:
    esc = ler_efd_icms_ipi(sped_txt(["lixo sem pipe", c170()], fechar=False) + b"|9999|3|\r\n")
    assert any("não começa com" in a for a in esc.avisos)
    assert any("sem documento C100" in a for a in esc.avisos)


@pytest.mark.parametrize(
    ("dados", "trecho"),
    [
        (b"", "não começa com o registro 0000"),
        (b"|C100|x|\r\n", "não começa com o registro 0000"),
        (b"%PDF-1.4\x00\x01\x02", "não é texto"),
        (sped_txt([c100()], fechar=False), "falta o registro 9999"),
        (b"|0000|012|0|0|0|01012027|31012027|EMPRESA|11222333000181|SP|||||A|\r\n|9999|2|\r\n",
         "EFD-Contribuições"),
        (sped_txt([]).replace(b"11222333000181", b"123"), "CNPJ"),
        (sped_txt([], cnpj="12abc34501de35"), "CNPJ"),
    ],
)  # fmt: skip
def test_arquivo_invalido(dados: bytes, trecho: str) -> None:
    with pytest.raises(ArquivoInvalido, match=trecho):
        ler_efd_icms_ipi(dados)


def test_cnpj_alfanumerico_do_leiaute_021() -> None:
    esc = ler_efd_icms_ipi(
        sped_txt([c100(chave=chave_valida(3, cnpj="12ABC34501DE35"))], cnpj="12ABC34501DE35")
    )
    assert esc.cnpj == "12ABC34501DE35" and esc.documentos[0].chave is not None
