from datetime import timedelta
from pathlib import Path

from api.noticias import URL_LISTAGEM, URL_RSS, FalhaDeRede, buscar_url
from tests.conftest import Ambiente

AMOSTRAS = Path(__file__).parents[2] / "leitores" / "tests" / "amostras"
RSS = (AMOSTRAS / "receita_rss.xml").read_bytes()
LISTAGEM = (AMOSTRAS / "receita_listagem.html").read_bytes()


class Fonte:
    """Troca a rede: responde por endereço e conta quantas vezes foi chamada."""

    def __init__(self, respostas: dict[str, bytes | Exception]) -> None:
        self.respostas = respostas
        self.chamadas: list[str] = []

    def __call__(self, url: str) -> bytes:
        self.chamadas.append(url)
        r = self.respostas[url]
        if isinstance(r, Exception):
            raise r
        return r


def _logado(amb: Ambiente) -> dict[str, str]:
    amb.usuario(amb.escritorio("A"), "ana@x.com")
    return amb.entrar("ana@x.com")


def test_exige_login(amb: Ambiente) -> None:
    assert amb.http.get("/noticias").status_code == 401


def test_le_o_rss_guarda_e_mostra_com_fonte_licenca_e_data_da_leitura(amb: Ambiente) -> None:
    amb.config.buscar_noticias = Fonte({URL_RSS: RSS})
    h = _logado(amb)
    r = amb.http.get("/noticias", headers=h).json()
    assert [n["fonte"] for n in r["noticias"]] == ["Receita Federal"] * 3
    primeira = r["noticias"][0]
    assert primeira["titulo"].startswith("Receita Federal orienta empresas exportadoras")
    assert primeira["link"].startswith("https://www.gov.br/receitafederal/")
    assert primeira["publicada_em"] == "2026-12-29T17:45:40+00:00"
    assert (
        r["leitura"]["origem"] == "rss" and r["leitura"]["ultima_leitura"] and not r["leitura"]["com_falha"]
    )
    assert "CC BY-ND 3.0" in r["licenca"]["nome"] and r["licenca"]["url"].startswith(
        "https://creativecommons.org/"
    )


def test_nao_le_a_fonte_a_cada_pedido_e_nao_duplica(amb: Ambiente) -> None:
    fonte = Fonte({URL_RSS: RSS})
    amb.config.buscar_noticias = fonte
    h = _logado(amb)
    amb.http.get("/noticias", headers=h)
    assert len(amb.http.get("/noticias", headers=h).json()["noticias"]) == 3
    assert fonte.chamadas == [URL_RSS]  # o segundo pedido usou o que já estava guardado
    with amb.banco() as con:  # passa o intervalo: lê de novo, mas sem duplicar
        con.execute("UPDATE leitura_noticias SET ultima_tentativa = now() - interval '31 minutes'")
        con.commit()
    assert len(amb.http.get("/noticias", headers=h).json()["noticias"]) == 3
    assert fonte.chamadas == [URL_RSS, URL_RSS]


def test_se_o_rss_falha_le_a_listagem_da_pagina(amb: Ambiente) -> None:
    fonte = Fonte({URL_RSS: FalhaDeRede("Sem resposta da Receita: TimeoutError"), URL_LISTAGEM: LISTAGEM})
    amb.config.buscar_noticias = fonte
    h = _logado(amb)
    r = amb.http.get("/noticias", headers=h).json()
    assert len(r["noticias"]) == 3 and r["leitura"]["origem"] == "listagem"
    assert fonte.chamadas == [URL_RSS, URL_LISTAGEM]


def test_rss_estragado_tambem_cai_para_a_listagem(amb: Ambiente) -> None:
    amb.config.buscar_noticias = Fonte({URL_RSS: b"<html>manutencao</html>", URL_LISTAGEM: LISTAGEM})
    h = _logado(amb)
    assert amb.http.get("/noticias", headers=h).json()["leitura"]["origem"] == "listagem"


def test_pagina_continua_com_o_que_ja_tem_quando_a_fonte_cai(amb: Ambiente) -> None:
    amb.config.buscar_noticias = Fonte({URL_RSS: RSS})
    h = _logado(amb)
    amb.http.get("/noticias", headers=h)
    with amb.banco() as con:
        con.execute("UPDATE leitura_noticias SET ultima_tentativa = now() - interval '31 minutes'")
        con.commit()
    queda = FalhaDeRede("Sem resposta da Receita: ConnectionError")
    amb.config.buscar_noticias = Fonte({URL_RSS: queda, URL_LISTAGEM: queda})
    r = amb.http.get("/noticias", headers=h)
    assert r.status_code == 200
    corpo = r.json()
    assert len(corpo["noticias"]) == 3  # o histórico fica
    assert corpo["leitura"]["com_falha"] is True and corpo["leitura"]["origem"] == "rss"
    assert corpo["leitura"]["ultima_leitura"]  # a data da última leitura que deu certo continua visível


def test_fonte_fora_do_ar_desde_o_inicio_mostra_lista_vazia_e_tenta_de_novo_logo(amb: Ambiente) -> None:
    queda = FalhaDeRede("x")
    fonte = Fonte({URL_RSS: queda, URL_LISTAGEM: queda})
    amb.config.buscar_noticias = fonte
    h = _logado(amb)
    r = amb.http.get("/noticias", headers=h).json()
    assert (
        r["noticias"] == [] and r["leitura"]["com_falha"] is True and r["leitura"]["ultima_leitura"] is None
    )
    amb.http.get("/noticias", headers=h)
    assert len(fonte.chamadas) == 2  # a segunda foi barrada: só retoma depois de uns minutos
    with amb.banco() as con:
        con.execute("UPDATE leitura_noticias SET ultima_tentativa = ultima_tentativa - interval '6 minutes'")
        con.commit()
    amb.config.buscar_noticias = Fonte({URL_RSS: RSS})
    assert len(amb.http.get("/noticias", headers=h).json()["noticias"]) == 3


def test_busca_de_rede_so_aceita_o_gov_br_por_https() -> None:
    for url in (
        "http://www.gov.br/x",
        "https://golpe.example/x",
        "file:///etc/passwd",
        "https://gov.br.golpe.example/",
    ):
        try:
            buscar_url(url)
        except FalhaDeRede as e:
            assert "não permitido" in str(e)
        else:
            raise AssertionError(url)


def test_intervalo_padrao_e_de_meia_hora() -> None:
    from api.noticias import INTERVALO

    assert INTERVALO == timedelta(minutes=30)
