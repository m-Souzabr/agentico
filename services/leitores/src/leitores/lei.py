"""Texto de lei em HTML (como o Planalto publica) separado em artigos e parágrafos.

Cada artigo é um dispositivo (caput com incisos) e cada parágrafo é outro: é assim que se cita.
Texto riscado é redação antiga e fica de fora. Trecho entre aspas é redação dada a outra lei: fica
dentro do artigo que a altera.
"""

import re
from dataclasses import dataclass
from html.parser import HTMLParser

from leitores.erros import ArquivoInvalido

_BLOCO = {"p", "br", "div", "tr", "li", "table", "blockquote", "h1", "h2", "h3", "h4", "h5", "h6"}
_FORA = {"strike", "s", "del", "script", "style", "head"}
_SEM_FIM = {"br", "img", "hr", "meta", "link", "input", "col", "area", "base", "wbr"}

_ARTIGO = re.compile(r"^Art\.?\s*(\d{1,3}(?:\.\d{3})+|\d+)\s*[ºo°]?\s*((?:-[A-Z]+)?)(?=[\s.–-]|$)")
_PARAGRAFO = re.compile(r"^§\s*(\d+)\s*[ºo°]?\s*((?:-[A-Z]+)?)(?=[\s.–-]|$)")
_UNICO = re.compile(r"^Parágrafo único", re.IGNORECASE)
_TITULO = re.compile(
    r"^(LIVRO|TÍTULO|CAPÍTULO|Seção|Subseção|SEÇÃO|SUBSEÇÃO)\s+([IVXLCDM]+|ÚNIC[OA])\b"
)
_FIM = re.compile(r"^(ANEXO\b|Brasília,)")
_SEM_TEXTO = re.compile(
    r"^[\s.–-]*\(?\s*(revogad[oa]|vetad[oa])\b[^)]*\)?[\s.;]*(\([^)]*\)[\s.;]*)*$", re.IGNORECASE
)

_FECHA_ASPAS = re.compile(r"[”\"](\s*\(NR\))?[\s.;]*(\([^)]*\)[\s.;]*)*$")


@dataclass(frozen=True)
class Dispositivo:
    referencia: str
    texto: str


@dataclass(frozen=True)
class Lei:
    dispositivos: list[Dispositivo]
    avisos: list[str]


class _Linhas(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.linhas: list[str] = [""]
        self._abertas: list[tuple[str, bool]] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in _BLOCO:
            self.linhas.append("")
        if tag not in _SEM_FIM:
            estilo = (dict(attrs).get("style") or "").replace(" ", "").lower()
            self._abertas.append((tag, tag in _FORA or "line-through" in estilo))

    def handle_endtag(self, tag: str) -> None:
        if tag in _BLOCO:
            self.linhas.append("")
        for i in range(len(self._abertas) - 1, -1, -1):
            if self._abertas[i][0] == tag:  # fecha também o que ficou aberto por dentro
                del self._abertas[i:]
                break

    def handle_data(self, data: str) -> None:
        if not any(fora for _, fora in self._abertas):
            self.linhas[-1] += data


def _decodificar(conteudo: bytes) -> str:
    try:
        return conteudo.decode("utf-8")
    except UnicodeDecodeError:
        return conteudo.decode("cp1252", "replace")


def _ordinal(numero: str, sufixo: str) -> str:
    return f"{numero}{'º' if len(numero) == 1 else ''}{sufixo}"


def ler_lei(conteudo: bytes) -> Lei:
    leitor = _Linhas()
    leitor.feed(_decodificar(conteudo))
    linhas = [" ".join(linha.split()) for linha in leitor.linhas]

    blocos: list[tuple[str, list[str]]] = []
    artigo: str | None = None
    entre_aspas = False
    avisos: list[str] = []
    for linha in filter(None, linhas):
        if not entre_aspas:
            if m := _ARTIGO.match(linha):
                artigo = f"Art. {_ordinal(m[1].replace('.', ''), m[2])}"
                blocos.append((artigo, [linha[m.end() :]]))
                continue
            if artigo and _FIM.match(linha):
                break
            if _TITULO.match(linha):
                # O nome do capítulo não é texto do artigo anterior.
                blocos.append(("", []))
                continue
            if artigo and (m := _PARAGRAFO.match(linha)):
                blocos.append((f"{artigo}, § {_ordinal(m[1], m[2])}", [linha[m.end() :]]))
                continue
            if artigo and (m := _UNICO.match(linha)):
                blocos.append((f"{artigo}, parágrafo único", [linha[m.end() :]]))
                continue
            entre_aspas = linha[0] in "“\"" and not _FECHA_ASPAS.search(linha[1:])
        elif _FECHA_ASPAS.search(linha):
            entre_aspas = False
        if blocos and blocos[-1][0]:
            blocos[-1][1].append(linha)

    textos: dict[str, str] = {}
    for referencia, partes in blocos:
        if not referencia:
            continue
        texto = "\n".join(partes).lstrip(" .–-").strip()
        if not texto or _SEM_TEXTO.match(texto):
            textos.pop(referencia, None)  # revogado ou vetado: a redação anterior também não vale
            continue
        if referencia in textos:
            avisos.append(f"{referencia} aparece mais de uma vez; ficou a última redação")
            del textos[referencia]
        textos[referencia] = texto
    if not textos:
        raise ArquivoInvalido("Não encontrei artigos neste arquivo")
    lidos = {int(m[1]) for r in textos if (m := re.fullmatch(r"Art\. (\d+)º?", r))}
    if faltam := sorted(set(range(min(lidos, default=1), max(lidos, default=0))) - lidos):
        avisos.append(
            "Artigos sem texto em vigor (revogados, vetados ou não lidos): "
            + ", ".join(map(str, faltam[:50]))
        )
    if entre_aspas:
        avisos.append("Há aspas sem fechamento no fim do texto; confira os últimos artigos")
    return Lei([Dispositivo(r, t) for r, t in textos.items()], avisos)
