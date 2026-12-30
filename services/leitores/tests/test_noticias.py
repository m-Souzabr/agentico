from datetime import UTC, datetime
from pathlib import Path

import pytest

from leitores import ArquivoInvalido, ler_listagem, ler_rss

AMOSTRAS = Path(__file__).parent / "amostras"


def test_rss_real_vira_noticias_sem_alterar_o_texto() -> None:
    noticias = ler_rss((AMOSTRAS / "receita_rss.xml").read_bytes())
    assert len(noticias) == 3
    primeira = noticias[0]
    assert (
        primeira.titulo
        == "Receita Federal orienta empresas exportadoras sobre habilitação para suspensão do IBS e da CBS"
    )
    assert primeira.resumo.startswith("Empresas certificadas no programa OEA")
    assert primeira.link.startswith("https://www.gov.br/receitafederal/")
    assert primeira.publicada_em == datetime(2026, 12, 29, 17, 45, 40, tzinfo=UTC)
    assert primeira.assunto == "RTC" and primeira.origem == "rss"


def test_listagem_real_vira_noticias_com_hora_de_brasilia() -> None:
    noticias = ler_listagem((AMOSTRAS / "receita_listagem.html").read_text(encoding="utf-8"))
    assert len(noticias) == 3
    primeira = noticias[0]
    assert primeira.titulo.startswith("Simples Nacional: mudanças na tributação")
    assert primeira.resumo.startswith("Medida assegura a continuidade")
    assert primeira.assunto == "RTC" and primeira.origem == "listagem"
    assert primeira.publicada_em == datetime(2026, 12, 30, 19, 19, tzinfo=UTC)  # 16h19 em Brasília


def test_feed_que_nao_e_o_esperado_e_recusado_com_motivo() -> None:
    with pytest.raises(ArquivoInvalido, match="XML válido"):
        ler_rss(b"<html>")
    with pytest.raises(ArquivoInvalido, match="RSS 1.0"):
        ler_rss(b"<rss><channel/></rss>")
    with pytest.raises(ArquivoInvalido, match="nenhuma notícia"):
        ler_rss(b'<rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#"/>')
    with pytest.raises(ArquivoInvalido, match="nenhuma notícia"):
        ler_listagem("<html><body>Página de manutenção</body></html>")


def test_xml_perigoso_e_recusado() -> None:
    bomba = b'<?xml version="1.0"?><!DOCTYPE x [<!ENTITY a "aaaa"><!ENTITY b "&a;&a;&a;&a;">]><x>&b;</x>'
    with pytest.raises(ArquivoInvalido):
        ler_rss(bomba)


def test_item_com_data_ou_endereco_invalido_nao_passa() -> None:
    base = (AMOSTRAS / "receita_rss.xml").read_text(encoding="utf-8")
    with pytest.raises(ArquivoInvalido, match="data inválida"):
        ler_rss(base.replace("2026-12-29T17:45:40Z", "ontem").encode())
    with pytest.raises(ArquivoInvalido, match="fora do gov.br"):
        ler_rss(
            base.replace(
                "<link>https://www.gov.br/receitafederal/pt-br/assuntos/noticias/2026/dezembro/receita-federal-orienta",
                "<link>https://golpe.example/x?",
            ).encode()
        )
