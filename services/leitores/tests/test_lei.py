"""Lei FICTÍCIA no formato da página do Planalto."""

import pytest

from leitores import ArquivoInvalido, ler_lei

PAGINA = """<html><head><title>Lei</title></head><body>
<p>LEI COMPLEMENTAR Nº 10</p><p>CAPÍTULO I</p><p>DAS REGRAS</p>
<p><a name="art1"></a>Art. 1<u><sup>o</sup></u>&nbsp; Fica instituído
 o tributo fictício:</p><p>I - um; e</p><p>II - outro.</p>
<p>§ 1º Vale para todos.</p><p>§ 1º-A. Menos alguns.</p><p>Parágrafo único. Fim.</p>
<p>CAPÍTULO II</p><p>DO NOME QUE NÃO É TEXTO</p>
<p><strike>Art. 2º Redação antiga.</strike></p>
<p>Art. 2º Redação nova. (Redação dada pela Lei nº 11)</p>
<p style="text-decoration: line-through">§ 1º Riscado pelo estilo.</p>
<p>§ 2º (Revogado). (Revogado pela Lei nº 11)</p>
<p>§ 3º (VETADO).</p>
<p>Art. 10-A. A Lei nº 5 passa a vigorar com esta redação:</p>
<p>“Art. 7º Texto da outra lei.</p><p>§ 1º Também da outra.” (NR)</p>
<p>§ 1º Este é do 10-A.</p>
<p>Art. 3º (VETADO)</p><p>Art. 4º Último.</p>
<p>Brasília, 1º de janeiro.</p><p>Art. 9º do anexo.</p>
</body></html>"""


def test_separa_artigos_paragrafos_e_deixa_de_fora_o_que_nao_vale() -> None:
    lei = ler_lei(PAGINA.encode("cp1252"))
    textos = {d.referencia: d.texto for d in lei.dispositivos}
    assert list(textos) == [
        "Art. 1º", "Art. 1º, § 1º", "Art. 1º, § 1º-A", "Art. 1º, parágrafo único", "Art. 2º",
        "Art. 10-A", "Art. 10-A, § 1º", "Art. 4º",
    ]  # fmt: skip
    assert textos["Art. 1º"] == "Fica instituído o tributo fictício:\nI - um; e\nII - outro."
    assert textos["Art. 2º"] == "Redação nova. (Redação dada pela Lei nº 11)"
    assert "Também da outra" in textos["Art. 10-A"]
    assert textos["Art. 10-A, § 1º"] == "Este é do 10-A."
    assert lei.avisos == ["Artigos sem texto em vigor (revogados, vetados ou não lidos): 3"]


def test_redacao_repetida_sem_risco_fica_a_ultima_com_aviso() -> None:
    lei = ler_lei("<p>Art. 1º Antiga.</p><p>Art. 1º Nova.</p>".encode())
    assert [d.texto for d in lei.dispositivos] == ["Nova."]
    assert "mais de uma vez" in lei.avisos[0]


def test_arquivo_sem_artigo_e_recusado() -> None:
    with pytest.raises(ArquivoInvalido, match="Não encontrei artigos"):
        ler_lei(b"<p>Nada aqui</p>")
