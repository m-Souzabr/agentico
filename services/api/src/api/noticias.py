"""Leitura das notícias da reforma na Receita Federal: busca de rede, rodízio RSS -> listagem e guarda."""

import logging
import urllib.error
import urllib.request
from collections.abc import Callable
from datetime import timedelta
from urllib.parse import urlparse

import psycopg
from banco.noticias import guardar_noticias, registrar_falha, registrar_leitura, reservar_leitura
from leitores import ArquivoInvalido, ler_listagem, ler_rss

log = logging.getLogger(__name__)

URL_LISTAGEM = (
    "https://www.gov.br/receitafederal/pt-br/acesso-a-informacao/acoes-e-programas/"
    "reforma-tributaria-do-consumo/ultimas-noticias"
)
URL_RSS = f"{URL_LISTAGEM}/noticias/RSS"
HOST_PERMITIDO = "www.gov.br"
AGENTE = "Agentico/0.2 (leitor das noticias da reforma tributaria; uso interno de escritorio contabil)"
INTERVALO = timedelta(minutes=30)
REPETIR_APOS_FALHA = timedelta(minutes=5)
TEMPO_LIMITE_S = 6
MAX_BYTES = 3 * 1024 * 1024


class FalhaDeRede(Exception):
    pass


class _SoMesmoSite(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):  # type: ignore[no-untyped-def]
        if urlparse(newurl).hostname != HOST_PERMITIDO or not newurl.startswith("https://"):
            raise FalhaDeRede("A página mandou para outro endereço")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def buscar_url(url: str) -> bytes:
    """Baixa só do gov.br, por HTTPS, com limite de tempo e tamanho. Todo problema vira `FalhaDeRede`."""
    alvo = urlparse(url)
    if alvo.scheme != "https" or alvo.hostname != HOST_PERMITIDO:
        raise FalhaDeRede("Endereço não permitido")
    pedido = urllib.request.Request(
        url, headers={"User-Agent": AGENTE, "Accept": "application/rss+xml, text/html, */*"}
    )
    try:
        with urllib.request.build_opener(_SoMesmoSite).open(pedido, timeout=TEMPO_LIMITE_S) as r:
            corpo: bytes = r.read(MAX_BYTES + 1)
    except FalhaDeRede:
        raise
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        raise FalhaDeRede(f"Sem resposta da Receita: {type(e).__name__}") from None
    if len(corpo) > MAX_BYTES:
        raise FalhaDeRede("Resposta grande demais")
    return corpo


def atualizar_noticias(
    con: psycopg.Connection, buscar: Callable[[str], bytes], *, intervalo: timedelta = INTERVALO
) -> None:
    """Lê a fonte se já passou o intervalo desde a última tentativa. Nunca levanta erro."""
    if not reservar_leitura(con, intervalo):
        con.commit()
        return
    con.commit()  # fixa a reserva antes da rede, para outro pedido não ler junto
    erros: list[str] = []
    for origem, url in (("rss", URL_RSS), ("listagem", URL_LISTAGEM)):
        try:
            conteudo = buscar(url)
            noticias = (
                ler_rss(conteudo) if origem == "rss" else ler_listagem(conteudo.decode("utf-8", "replace"))
            )
        except (FalhaDeRede, ArquivoInvalido) as e:
            erros.append(f"{origem}: {e}")
            continue
        guardar_noticias(con, noticias)
        registrar_leitura(con, origem)
        con.commit()
        if erros:
            log.warning("Notícias lidas pela %s porque o RSS falhou (%s)", origem, "; ".join(erros))
        return
    log.warning("Não foi possível ler as notícias da Receita: %s", "; ".join(erros))
    registrar_falha(con, "; ".join(erros), intervalo, REPETIR_APOS_FALHA)
    con.commit()
