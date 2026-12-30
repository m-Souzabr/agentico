"""Leitor das notícias da reforma tributária publicadas pela Receita Federal.

Lê o RSS (que, apesar do cabeçalho `atom+xml`, é RSS 1.0 em RDF) e, se ele falhar, a própria
listagem da página. O texto sai como foi publicado: a licença (CC BY-ND 3.0) não permite derivações.
"""

import re
from dataclasses import dataclass
from datetime import UTC, datetime
from html.parser import HTMLParser
from zoneinfo import ZoneInfo

from defusedxml import DefusedXmlException
from defusedxml.ElementTree import ParseError, fromstring

from leitores.erros import ArquivoInvalido

FONTE = "Receita Federal"
_RSS = "{http://purl.org/rss/1.0/}"
_DC = "{http://purl.org/dc/elements/1.1/}"
_RDF = "{http://www.w3.org/1999/02/22-rdf-syntax-ns#}"
_FUSO = ZoneInfo("America/Sao_Paulo")
_HTTPS_GOV = re.compile(r"^https://(www\.)?gov\.br/[^\s]*$")


@dataclass(frozen=True)
class Noticia:
    titulo: str
    link: str
    resumo: str
    publicada_em: datetime
    assunto: str | None
    origem: str  # "rss" ou "listagem"


def _limpar(texto: str | None) -> str:
    return re.sub(r"\s+", " ", texto or "").strip()


def _link(texto: str | None) -> str:
    link = _limpar(texto)
    if not _HTTPS_GOV.match(link):
        raise ArquivoInvalido(f"Endereço de notícia fora do gov.br: {link[:80]!r}")
    return link


def ler_rss(conteudo: bytes) -> list[Noticia]:
    """Notícias do RSS 1.0. Item sem título, link ou data válidos é recusado com o motivo."""
    try:
        raiz = fromstring(conteudo)
    except (ParseError, DefusedXmlException, ValueError) as e:
        raise ArquivoInvalido(f"O feed não é um XML válido: {e}") from None
    if raiz.tag != f"{_RDF}RDF":
        raise ArquivoInvalido("O feed não está no formato esperado (RSS 1.0)")
    noticias: list[Noticia] = []
    for item in raiz.findall(f"{_RSS}item"):
        titulo = _limpar(item.findtext(f"{_RSS}title"))
        data = _limpar(item.findtext(f"{_DC}date"))
        if not titulo:
            raise ArquivoInvalido("Item do feed sem título")
        try:
            publicada = datetime.fromisoformat(data.replace("Z", "+00:00"))
        except ValueError:
            raise ArquivoInvalido(f"Item do feed com data inválida: {titulo[:60]!r}") from None
        if publicada.tzinfo is None:
            publicada = publicada.replace(tzinfo=UTC)
        assunto = _limpar(item.findtext(f"{_DC}subject")) or None
        link = _link(item.findtext(f"{_RSS}link"))
        resumo = _limpar(item.findtext(f"{_RSS}description"))
        noticias.append(Noticia(titulo, link, resumo, publicada.astimezone(UTC), assunto, "rss"))
    if not noticias:
        raise ArquivoInvalido("O feed não trouxe nenhuma notícia")
    return noticias


class _Listagem(HTMLParser):
    """Lê os `<article class="tileItem">` da página: título, link, resumo, etiqueta, data e hora."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.artigos: list[dict[str, str]] = []
        self._atual: dict[str, str] | None = None
        self._campo: str | None = None
        self._icone: str | None = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        a = {k: v or "" for k, v in attrs}
        classes = a.get("class", "").split()
        if tag == "article" and "tileItem" in classes:
            self._atual = {}
            self.artigos.append(self._atual)
        elif self._atual is None:
            return
        elif tag == "a" and "summary" in classes and "url" in classes:
            self._atual["link"] = a.get("href", "")
            self._campo = "titulo"
        elif tag == "span" and "description" in classes:
            self._campo = "resumo"
        elif tag == "a" and "link-category" in classes:
            self._campo = "assunto"
        elif tag == "i" and a.get("class", "").startswith("icon-"):
            self._icone = a["class"]
            self._campo = self._icone

    def handle_endtag(self, tag: str) -> None:
        if tag in ("a", "span", "i"):
            self._campo = None if tag != "i" else self._campo

    def handle_data(self, data: str) -> None:
        if self._atual is None or self._campo is None:
            return
        self._atual[self._campo] = self._atual.get(self._campo, "") + data

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.handle_starttag(tag, attrs)


def ler_listagem(html: str) -> list[Noticia]:
    """Notícias da listagem HTML da página, usada quando o RSS falha."""
    leitor = _Listagem()
    leitor.feed(html)
    noticias: list[Noticia] = []
    for a in leitor.artigos:
        titulo = _limpar(a.get("titulo"))
        dia = _limpar(a.get("icon-day"))
        hora = _limpar(a.get("icon-hour")).lower()
        if not titulo or not a.get("link"):
            raise ArquivoInvalido("A listagem tem uma notícia sem título ou endereço")
        casamento = re.fullmatch(r"(\d{2})/(\d{2})/(\d{4})", dia)
        h = re.fullmatch(r"(\d{1,2})h(\d{2})", hora)
        if not casamento:
            raise ArquivoInvalido(f"A listagem tem uma notícia com data inválida: {titulo[:60]!r}")
        d, m, ano = (int(x) for x in casamento.groups())
        hh, mm = (int(h.group(1)), int(h.group(2))) if h else (0, 0)
        try:
            quando = datetime(ano, m, d, hh, mm, tzinfo=_FUSO).astimezone(UTC)
        except ValueError:
            raise ArquivoInvalido(
                f"A listagem tem uma notícia com data inválida: {titulo[:60]!r}"
            ) from None
        resumo = _limpar(a.get("resumo"))
        assunto = _limpar(a.get("assunto")) or None
        noticias.append(Noticia(titulo, _link(a["link"]), resumo, quando, assunto, "listagem"))
    if not noticias:
        raise ArquivoInvalido("A listagem não trouxe nenhuma notícia")
    return noticias
