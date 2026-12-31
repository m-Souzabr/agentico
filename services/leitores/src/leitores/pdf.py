"""Lê tabelas de PDF pelas coordenadas do texto. O arquivo é tratado como dado não confiável.

O texto corrido não serve: o Domínio desenha as linhas alternadas duas vezes (uma como fundo) e o
nível da conta só aparece no recuo. Aqui cada pedaço de texto guarda onde está na página.
"""

import io
import re
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from typing import TYPE_CHECKING

from leitores.erros import ArquivoInvalido
from leitores.planilha import sem_acento

if TYPE_CHECKING:
    from pdfminer.layout import LTChar

MAX_PAGINAS = 300
_MESMA_LINHA = 0.8  # pontos; o texto de fundo do Domínio fica a mais de 1 ponto da linha


@dataclass(frozen=True)
class Pedaco:
    x0: float
    x1: float
    texto: str


Linha = list[Pedaco]  # da esquerda para a direita


def e_pdf(conteudo: bytes) -> bool:
    return conteudo[:5] == b"%PDF-"


def linhas_do_pdf(conteudo: bytes) -> list[Linha]:
    """As linhas de todas as páginas, de cima para baixo."""
    from pdfminer.converter import PDFPageAggregator
    from pdfminer.pdfinterp import PDFPageInterpreter, PDFResourceManager
    from pdfminer.pdfpage import PDFPage

    linhas: list[Linha] = []
    try:
        recursos = PDFResourceManager()
        # Sem LAParams, as letras vêm na ordem do arquivo, sem agrupamento por adivinhação.
        paginador = PDFPageAggregator(recursos, laparams=None)
        interprete = PDFPageInterpreter(recursos, paginador)
        for n, pagina in enumerate(PDFPage.get_pages(io.BytesIO(conteudo)), start=1):
            if n > MAX_PAGINAS:
                raise ArquivoInvalido(f"O PDF tem mais de {MAX_PAGINAS} páginas.")
            interprete.process_page(pagina)
            linhas += _linhas_da_pagina(_letras(paginador.get_result()))
    except ArquivoInvalido:
        raise
    except Exception as erro:
        raise ArquivoInvalido("Não consegui ler o texto deste PDF.") from erro
    if not linhas:
        raise ArquivoInvalido(
            "Este PDF não tem texto: parece uma imagem ou digitalização. Salve o relatório em PDF"
            " direto pelo Domínio."
        )
    return linhas


def _letras(container: Iterable[object]) -> Iterator["LTChar"]:
    from pdfminer.layout import LTChar, LTFigure

    for item in container:
        if isinstance(item, LTChar):
            yield item
        elif isinstance(item, LTFigure):
            yield from _letras(item)


def _linhas_da_pagina(letras: Iterable["LTChar"]) -> list[Linha]:
    pedacos: list[tuple[float, Pedaco]] = []
    texto, x0, x1, base = "", 0.0, 0.0, 0.0

    def fechar() -> None:
        if texto.strip():
            recuo = 0.0 if texto[0] != " " else (x1 - x0) * _espacos(texto) / len(texto)
            pedacos.append((base, Pedaco(x0 + recuo, x1, " ".join(texto.split()))))

    for letra in letras:
        y, vao = letra.matrix[5], letra.x0 - x1
        junto = texto and abs(y - base) < 0.1 and -0.2 * letra.size < vao < letra.size
        if not junto:
            fechar()
            texto, x0, base = "", letra.x0, y
        elif vao > 0.2 * letra.size:
            texto += " "
        texto += letra.get_text()
        x1 = letra.x1
    fechar()

    linhas: list[tuple[float, Linha]] = []
    for y, pedaco in sorted(pedacos, key=lambda p: -p[0]):
        if linhas and linhas[-1][0] - y < _MESMA_LINHA:
            linhas[-1][1].append(pedaco)
        else:
            linhas.append((y, [pedaco]))
    return [sorted(linha, key=lambda p: p.x0) for _, linha in linhas]


def _espacos(texto: str) -> int:
    return len(texto) - len(texto.lstrip(" "))


def tipo_do_pdf(linhas: list[Linha]) -> str | None:
    """pgdas, faturamento ou balancete, pelo título. None quando não é nenhum deles."""
    texto = re.sub(r"\s", "", "".join(sem_acento(p.texto) for linha in linhas for p in linha))
    if "PGDAS-D" in texto and "EXTRATODOSIMPLESNACIONAL" in texto:
        return "pgdas"
    if "RELATORIODEFATURAMENTO" in texto:
        return "faturamento"
    return "balancete" if "BALANCETE" in texto else None
