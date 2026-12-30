"""Leitor do relatório de faturamento dos últimos 12 meses (PDF do sistema contábil).

Aponta mês ausente, mês repetido e valor que não fecha, em vez de adivinhar. Não calcula imposto.
"""

import io
import re
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal, InvalidOperation

from leitores.erros import ArquivoInvalido

TAMANHO_MAXIMO = 5 * 1024 * 1024
MESES = ("janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho", "agosto",
         "setembro", "outubro", "novembro", "dezembro")  # fmt: skip
_NUMERO = r"-?\d{1,3}(?:\.\d{3})*,\d{2}"
_LINHA = re.compile(
    rf"^\s*([A-Za-zçÇ]+)\s+(\d{{4}})\s+({_NUMERO})\s+({_NUMERO})\s+({_NUMERO})\s+({_NUMERO})\s*$"
)
_CNPJ = re.compile(r"CNPJ:\s*([0-9A-Z]{2}\.[0-9A-Z]{3}\.[0-9A-Z]{3}/[0-9A-Z]{4}-\d{2})")
_PERIODO = re.compile(r"Per[ií]odo:\s*(\d{2})/(\d{2})/(\d{4})\s*a\s*(\d{2})/(\d{2})/(\d{4})")
_EMPRESA = re.compile(r"Empresa:\s*(.+)")


def _numero(texto: str) -> Decimal:
    try:
        return Decimal(texto.replace(".", "").replace(",", "."))
    except InvalidOperation as erro:  # a expressão regular já garante o formato
        raise ArquivoInvalido(f"Valor inválido: {texto}") from erro


@dataclass(frozen=True)
class MesFaturado:
    mes: date  # sempre o dia 1
    saidas: Decimal
    servicos: Decimal
    outros: Decimal
    total: Decimal
    linha: int


@dataclass(frozen=True)
class Faturamento:
    empresa: str
    cnpj: str
    meses: list[MesFaturado]
    total_12_meses: Decimal
    ausentes: list[date] = field(default_factory=list)
    avisos: list[str] = field(default_factory=list)


def ler_faturamento_pdf(conteudo: bytes) -> Faturamento:
    if len(conteudo) > TAMANHO_MAXIMO:
        raise ArquivoInvalido("O arquivo é grande demais para um relatório de faturamento.")
    if conteudo[:5] != b"%PDF-":
        raise ArquivoInvalido("Envie o relatório de faturamento em PDF.")
    from pypdf import PdfReader

    try:
        texto = "\n".join(
            p.extract_text(extraction_mode="layout") for p in PdfReader(io.BytesIO(conteudo)).pages
        )
    except Exception as erro:
        raise ArquivoInvalido("Não consegui ler o texto deste PDF.") from erro
    return ler_faturamento_texto(texto)


def ler_faturamento_texto(texto: str) -> Faturamento:
    empresa, cnpj = _EMPRESA.search(texto), _CNPJ.search(texto)
    periodo = _PERIODO.search(texto)
    if not (empresa and cnpj and periodo):
        raise ArquivoInvalido("Não reconheci o relatório: faltam empresa, CNPJ ou período.")
    avisos: list[str] = []
    meses: list[MesFaturado] = []
    total_declarado: Decimal | None = None
    for numero, linha in enumerate(texto.splitlines(), start=1):
        achou = _LINHA.match(linha)
        if achou is None:
            if linha.strip().lower().startswith("totais"):
                valores = re.findall(_NUMERO, linha)
                total_declarado = _numero(valores[-1]) if valores else None
            continue
        nome, ano, s, v, o, t = achou.groups()
        if nome.lower() not in MESES:
            avisos.append(f"Linha {numero}: mês desconhecido «{nome}».")
            continue
        saidas, servicos, outros, total = _numero(s), _numero(v), _numero(o), _numero(t)
        mes = date(int(ano), MESES.index(nome.lower()) + 1, 1)
        if saidas + servicos + outros != total:
            avisos.append(f"{nome} {ano}: as colunas não somam o total do mês.")
        meses.append(MesFaturado(mes, saidas, servicos, outros, total, numero))

    repetidos = {m.mes for m in meses if sum(1 for x in meses if x.mes == m.mes) > 1}
    avisos += [f"{m:%m/%Y} aparece mais de uma vez." for m in sorted(repetidos)]
    ausentes = _ausentes(periodo.groups(), {m.mes for m in meses})
    avisos += [f"Falta o mês {m:%m/%Y}." for m in ausentes]
    soma = sum((m.total for m in meses), Decimal(0))
    if total_declarado is not None and soma != total_declarado:
        avisos.append("A soma dos meses não bate com o total do relatório.")
    return Faturamento(
        empresa.group(1).strip(), re.sub(r"[./-]", "", cnpj.group(1)), meses, soma, ausentes, avisos
    )


def _ausentes(periodo: tuple[str, ...], presentes: set[date]) -> list[date]:
    d1, m1, a1, d2, m2, a2 = (int(x) for x in periodo)
    ausentes, ano, mes = [], a1, m1
    while (ano, mes) <= (a2, m2):
        if date(ano, mes, 1) not in presentes:
            ausentes.append(date(ano, mes, 1))
        ano, mes = (ano + 1, 1) if mes == 12 else (ano, mes + 1)
    return ausentes
