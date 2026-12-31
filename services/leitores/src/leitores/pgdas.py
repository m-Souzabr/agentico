"""Leitor do extrato do Simples Nacional (PGDAS-D, em PDF).

Lê o que a empresa declarou: receita do mês, RBT12, folha de 12 meses, fator r e o DAS por tributo.
Confere as somas do próprio documento e aponta o que não bate. Não calcula imposto nenhum.
"""

import io
import re
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

from leitores.erros import ArquivoInvalido

TAMANHO_MAXIMO = 10 * 1024 * 1024
TRIBUTOS = ("IRPJ", "CSLL", "COFINS", "PIS", "CPP", "ICMS", "IPI", "ISS")
_N = r"-?\d{1,3}(?:\.\d{3})*,\d{2}"
_CNPJ = r"[0-9A-Z]{2}\.[0-9A-Z]{3}\.[0-9A-Z]{3}/[0-9A-Z]{4}-\d{2}"
_MES_VALOR = re.compile(rf"(\d{{2}})/(\d{{4}})\s+({_N})")


@dataclass(frozen=True)
class ExtratoPgdas:
    empresa: str
    cnpj: str  # do primeiro estabelecimento; a matriz, se estiver no extrato
    estabelecimentos: list[str]
    competencia: date
    optante: bool
    retificadora: bool
    receita: Decimal
    rbt12: Decimal
    rba: Decimal | None  # receita do ano-calendário corrente
    rbaa: Decimal | None  # receita do ano-calendário anterior
    receitas_anteriores: dict[date, Decimal]  # mercado interno + externo
    folhas: dict[date, Decimal]
    fator_r: Decimal | None  # como está no extrato, com duas casas
    anexo_do_fator_r: str | None
    debitos: dict[str, Decimal]  # DAS declarado, por tributo
    total_debitos: Decimal
    avisos: list[str] = field(default_factory=list)


def ler_pgdas_pdf(conteudo: bytes) -> ExtratoPgdas:
    if len(conteudo) > TAMANHO_MAXIMO:
        raise ArquivoInvalido("O arquivo é grande demais para um extrato do PGDAS-D.")
    if conteudo[:5] != b"%PDF-":
        raise ArquivoInvalido("Envie o extrato do PGDAS-D em PDF.")
    from pypdf import PdfReader

    try:
        paginas = PdfReader(io.BytesIO(conteudo)).pages
        texto = "\n".join(p.extract_text(extraction_mode="layout") for p in paginas)
    except Exception as erro:
        raise ArquivoInvalido("Não consegui ler o texto deste PDF.") from erro
    return ler_pgdas_texto(texto)


def ler_pgdas_texto(texto: str) -> ExtratoPgdas:
    if "PGDAS-D" not in texto or "Extrato do Simples Nacional" not in texto:
        raise ArquivoInvalido("Este PDF não é um extrato do PGDAS-D.")
    empresa = _exigir(r"Nome Empresarial:\s*(.+)", texto, "o nome da empresa")
    pa = re.search(r"Período de Apuração \(PA\):\s*(\d{2})/(\d{4})", texto)
    if pa is None:
        raise ArquivoInvalido("O extrato não traz o período de apuração.")
    competencia = _mes(pa.group(1), pa.group(2))
    cnpjs = [re.sub(r"[./-]", "", c)
             for c in re.findall(rf"CNPJ Estabelecimento:\s*({_CNPJ})", texto)]  # fmt: skip
    if not cnpjs:
        raise ArquivoInvalido("O extrato não traz o CNPJ de nenhum estabelecimento.")
    receita = _total_da_linha(r"Receita Bruta do PA \(RPA\)[^\n]*?", texto)
    # As linhas de RBT12 e RBT12p começam iguais: a proporcionalizada não tem o "ao PA" com valor.
    rbt12 = _total_da_linha(r"acumulada nos doze meses anteriores ao PA", texto)
    if receita is None or rbt12 is None:
        raise ArquivoInvalido("O extrato não traz a receita do mês ou dos 12 meses anteriores.")

    interno = _serie(_trecho(texto, "2.2.1)", "2.2.2)"))
    externo = _serie(_trecho(texto, "2.2.2)", "2.3)"))
    anteriores = {m: interno.get(m, Decimal(0)) + externo.get(m, Decimal(0))
                  for m in sorted(interno.keys() | externo.keys())}  # fmt: skip
    folhas = _serie(_trecho(texto, "2.3)", "2.3.1)"))
    fator = re.search(r"Fator r\s*=\s*(\d+,\d+)(?:\s*-\s*Anexo\s+([IV]+))?", texto)
    debitos, total = _debitos(_trecho(texto, "4) Total Geral da Empresa", "5) DAS"))

    extrato = ExtratoPgdas(
        empresa=" ".join(empresa.split()),
        cnpj=next((c for c in cnpjs if c[8:12] == "0001"), cnpjs[0]),
        estabelecimentos=cnpjs,
        competencia=competencia,
        optante=re.search(r"Optante pelo Simples Nacional:\s*Sim", texto) is not None,
        retificadora="Apuração Retificadora" in texto,
        receita=receita,
        rbt12=rbt12,
        rba=_total_da_linha(r"acumulada no ano-calendário corrente \(RBA\)", texto),
        rbaa=_total_da_linha(r"acumulada no ano-calendário anterior", texto),
        receitas_anteriores=anteriores,
        folhas=folhas,
        fator_r=_numero(fator.group(1)) if fator else None,
        anexo_do_fator_r=fator.group(2) if fator else None,
        debitos=debitos,
        total_debitos=total,
    )
    extrato.avisos.extend(_conferir(extrato, texto))
    return extrato


def _conferir(e: ExtratoPgdas, texto: str) -> list[str]:
    avisos = []
    doze = [_somar_meses(e.competencia, -n) for n in range(1, 13)]
    faltam = [m for m in doze if m not in e.receitas_anteriores]
    if faltam:
        avisos.append(
            "Sem receita informada em " + ", ".join(f"{m:%m/%Y}" for m in sorted(faltam)) + "."
        )
    elif sum((e.receitas_anteriores[m] for m in doze), Decimal(0)) != e.rbt12:
        avisos.append("A soma dos 12 meses anteriores não dá a RBT12 do extrato.")
    total = re.search(rf"Total de Folhas de Salários Anteriores[^\n]*?({_N})", texto)
    if total and sum(e.folhas.values(), Decimal(0)) != _numero(total.group(1)):
        avisos.append("A soma das folhas não dá o total do extrato.")
    informados = [_numero(v) for v in re.findall(rf"Valor Informado:\s*({_N})", texto)]
    if informados and sum(informados, Decimal(0)) != e.receita:
        avisos.append("A receita dos estabelecimentos não soma a receita do mês.")
    if sum(e.debitos.values(), Decimal(0)) != e.total_debitos:
        avisos.append("Os tributos não somam o total do DAS.")
    return avisos


def _debitos(trecho: str) -> tuple[dict[str, Decimal], Decimal]:
    """Primeira linha de nove valores depois do título: IRPJ, CSLL, ..., ISS e o total."""
    for linha in trecho.splitlines():
        valores = re.findall(_N, linha)
        if len(valores) == len(TRIBUTOS) + 1:
            numeros = [_numero(v) for v in valores]
            return dict(zip(TRIBUTOS, numeros[:-1], strict=True)), numeros[-1]
    raise ArquivoInvalido("O extrato não traz o total do débito por tributo.")


def _serie(trecho: str) -> dict[date, Decimal]:
    return {_mes(m, a): _numero(v) for m, a, v in _MES_VALOR.findall(trecho)}


def _trecho(texto: str, de: str, ate: str) -> str:
    inicio = texto.find(de)
    if inicio < 0:
        return ""
    fim = texto.find(ate, inicio + len(de))
    return texto[inicio + len(de) : fim if fim >= 0 else len(texto)]


def _total_da_linha(rotulo: str, texto: str) -> Decimal | None:
    """Interno, externo e total na mesma linha do rótulo: devolve o total."""
    achado = re.search(rf"{rotulo}[ \t]+{_N}[ \t]+{_N}[ \t]+({_N})", texto)
    return _numero(achado.group(1)) if achado else None


def _exigir(padrao: str, texto: str, o_que: str) -> str:
    achado = re.search(padrao, texto)
    if achado is None:
        raise ArquivoInvalido(f"O extrato não traz {o_que}.")
    return achado.group(1).strip()


def _numero(texto: str) -> Decimal:
    return Decimal(texto.replace(".", "").replace(",", "."))


def _mes(mes: str, ano: str) -> date:
    try:
        return date(int(ano), int(mes), 1)
    except ValueError as erro:
        raise ArquivoInvalido(f"Mês inválido no extrato: {mes}/{ano}.") from erro


def _somar_meses(mes: date, n: int) -> date:
    total = mes.year * 12 + mes.month - 1 + n
    return date(total // 12, total % 12 + 1, 1)
