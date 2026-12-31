"""Abre planilhas .xls e .xlsx em linhas e colunas. O arquivo é tratado como dado não confiável."""

import io
import math
import re
import struct
import unicodedata
from decimal import Decimal

from leitores.erros import ArquivoInvalido

MAX_LINHAS = 50_000
_CENTAVO = Decimal("0.01")
_CNPJ = re.compile(
    r"(?<![0-9A-Z])[0-9A-Z]{2}\.?[0-9A-Z]{3}\.?[0-9A-Z]{3}/?[0-9A-Z]{4}-?[0-9]{2}(?![0-9A-Z])"
)
_FORMATO_BR = re.compile(r"^-?(\d{1,3}(\.\d{3})+|\d+)(,\d+)?$")
_FORMATO_PONTO = re.compile(r"^-?\d+\.\d{1,2}$")


def sem_acento(texto: str) -> str:
    base = unicodedata.normalize("NFD", texto)
    return "".join(c for c in base if not unicodedata.combining(c)).upper().strip()


def achar_cnpj(texto: str) -> str | None:
    """O CNPJ do texto, sem pontuação. Aceita o alfanumérico. Não confere os dígitos."""
    achado = _CNPJ.search(texto.upper())
    return re.sub(r"[./-]", "", achado.group()) if achado else None


def decimal(valor: object) -> Decimal | None:
    """Número da célula, ou None se não for número. Texto pode trazer D (devedor) ou C (credor)."""
    if isinstance(valor, bool) or valor is None:
        return None
    if isinstance(valor, int | float):
        return Decimal(repr(float(valor))).quantize(_CENTAVO) if math.isfinite(valor) else None
    if not isinstance(valor, str):
        return None
    texto, sinal = valor.strip(), 1
    if texto[-1:].upper() in ("D", "C"):
        sinal = -1 if texto[-1].upper() == "C" else 1
        texto = texto[:-1].strip()
    if _FORMATO_PONTO.match(texto):
        return Decimal(texto).quantize(_CENTAVO) * sinal
    if _FORMATO_BR.match(texto):
        return Decimal(texto.replace(".", "").replace(",", ".")).quantize(_CENTAVO) * sinal
    return None


def abrir_planilha(conteudo: bytes, o_que: str = "o arquivo") -> list[list[object]]:
    if conteudo[:2] == b"PK":
        return _abrir_xlsx(conteudo)
    if conteudo[:4] == b"\xd0\xcf\x11\xe0":
        return _abrir_xls(conteudo)
    raise ArquivoInvalido(f"Envie {o_que} em Excel (.xls ou .xlsx).")


def _abrir_xls(conteudo: bytes) -> list[list[object]]:
    import olefile
    import xlrd

    try:
        planilha = xlrd.open_workbook(file_contents=conteudo).sheet_by_index(0)
    except Exception:
        # Alguns .xls do Domínio trazem a posição da planilha errada no cabeçalho. Procuro o
        # registro de início da planilha (BOF, tipo 0x0010) no fluxo e uso essa posição.
        try:
            fluxo = olefile.OleFileIO(io.BytesIO(conteudo)).openstream("Workbook").read()
            livro = xlrd.open_workbook(file_contents=fluxo, on_demand=True)
            livro._sh_abs_posn = _inicios_de_planilha(fluxo)  # type: ignore[attr-defined]  # noqa: SLF001
            planilha = livro.get_sheet(0)
        except Exception as erro:
            raise ArquivoInvalido("Não consegui abrir este arquivo .xls.") from erro
    if planilha.nrows > MAX_LINHAS:
        raise ArquivoInvalido("A planilha tem linhas demais.")
    return [list(planilha.row_values(i)) for i in range(planilha.nrows)]


def _inicios_de_planilha(fluxo: bytes) -> list[int]:
    posicao, inicios = 0, []
    while posicao + 8 <= len(fluxo):
        tipo, tamanho = struct.unpack_from("<HH", fluxo, posicao)
        conteudo_da_folha = struct.unpack_from("<H", fluxo, posicao + 6)[0]
        if tipo == 0x0809 and tamanho >= 4 and conteudo_da_folha == 0x10:
            inicios.append(posicao)
        posicao += 4 + tamanho
    return inicios


def _abrir_xlsx(conteudo: bytes) -> list[list[object]]:
    from openpyxl import load_workbook

    linhas: list[list[object]] = []
    try:
        planilha = load_workbook(io.BytesIO(conteudo), read_only=True, data_only=True).worksheets[0]
        for linha in planilha.iter_rows(values_only=True):
            if len(linhas) >= MAX_LINHAS:
                raise ArquivoInvalido("A planilha tem linhas demais.")
            linhas.append(list(linha))
    except ArquivoInvalido:
        raise
    except Exception as erro:
        raise ArquivoInvalido("Não consegui abrir este arquivo .xlsx.") from erro
    return linhas
