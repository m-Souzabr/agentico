"""Leitor da EFD ICMS/IPI (SPED Fiscal): itens das notas (NCM, CST, CFOP) e conferência de totais.

Layout conforme o Guia Prático EFD-ICMS/IPI 3.1.8. Registros lidos: 0000, 0200, C100, C170,
9900 e 9999. Só lê e confere; não calcula imposto. A EFD-Contribuições tem outro leiaute e ainda
não é lida: o arquivo é recusado em vez de interpretado errado.
"""

import re
from collections import Counter
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal, InvalidOperation

from leitores.erros import ArquivoInvalido

TAMANHO_MAXIMO = 200 * 1024 * 1024
_DATA = re.compile(r"^\d{8}$")
SEM_ITENS = {"02", "03", "04", "05"}  # cancelado, cancelado extemporâneo, denegado, inutilizado


@dataclass(frozen=True)
class ItemSped:
    numero: int
    codigo: str
    descricao: str | None
    ncm: str | None
    cfop: str | None
    valor: Decimal
    desconto: Decimal
    cst_icms: str | None
    cst_pis: str | None
    cst_cofins: str | None


@dataclass(frozen=True)
class DocumentoSped:
    linha: int
    saida: bool  # IND_OPER: 1 = saída, 0 = entrada
    emissao_propria: bool  # IND_EMIT: 0 = emissão própria, 1 = terceiros
    modelo: str
    situacao: str
    numero: str
    chave: str | None
    emissao: date | None
    valor_documento: Decimal | None
    valor_mercadorias: Decimal | None
    itens: list[ItemSped]


@dataclass(frozen=True)
class Escrituracao:
    cnpj: str
    nome: str
    inicio: date
    fim: date
    documentos: list[DocumentoSped]
    divergencias: list[str] = field(default_factory=list)
    avisos: list[str] = field(default_factory=list)


def _decodificar(conteudo: bytes) -> str:
    try:
        return conteudo.decode("utf-8")
    except UnicodeDecodeError:
        return conteudo.decode("latin-1")  # o SPED oficial é ISO-8859-1


def _data(valor: str | None) -> date | None:
    if not valor or not _DATA.match(valor):
        return None
    try:
        return date(int(valor[4:]), int(valor[2:4]), int(valor[:2]))
    except ValueError:
        return None


def _num(valor: str | None) -> Decimal | None:
    if not valor:
        return None
    try:
        n = Decimal(valor.replace(",", "."))
    except InvalidOperation:
        return None
    return n if n.is_finite() else None


class _Campos:
    """Campos de uma linha, numerados como no guia (REG = 1). Campo ausente vira None."""

    def __init__(self, linha: str) -> None:
        self.valores = linha.strip().split("|")[1:-1]

    def __getitem__(self, posicao: int) -> str | None:
        i = posicao - 1
        if i >= len(self.valores):
            return None
        return self.valores[i].strip() or None


def ler_efd_icms_ipi(conteudo: bytes) -> Escrituracao:  # noqa: PLR0912, PLR0915
    if len(conteudo) > TAMANHO_MAXIMO:
        raise ArquivoInvalido("O arquivo passa de 200 MB")
    if b"\x00" in conteudo[:4096]:
        raise ArquivoInvalido("O arquivo não é texto (SPED é um arquivo de texto)")
    linhas = [ln for ln in _decodificar(conteudo).splitlines() if ln.strip()]
    if not linhas or not linhas[0].lstrip("﻿").startswith("|0000|"):
        raise ArquivoInvalido("O arquivo não começa com o registro 0000: não é um SPED")
    abertura = _Campos(linhas[0].lstrip("﻿"))
    inicio, fim = _data(abertura[4]), _data(abertura[5])
    if inicio is None or fim is None:
        raise ArquivoInvalido(
            "O registro 0000 não tem o leiaute da EFD ICMS/IPI (datas nos campos 4 e 5). "
            "A EFD-Contribuições ainda não é lida"
        )
    cnpj = abertura[7] or ""
    if not re.fullmatch(r"[0-9A-Z]{12}[0-9]{2}", cnpj):
        raise ArquivoInvalido("CNPJ do registro 0000 ausente ou inválido")

    itens_cadastro: dict[str, tuple[str | None, str | None]] = {}
    documentos: list[DocumentoSped] = []
    divergencias: list[str] = []
    avisos: list[str] = []
    contagem: Counter[str] = Counter()
    declarado_9900: dict[str, int] = {}
    qtd_9999: int | None = None
    atual: dict[str, object] | None = None

    def fechar() -> None:
        nonlocal atual
        if atual is None:
            return
        doc = DocumentoSped(**atual)  # type: ignore[arg-type]
        documentos.append(doc)
        # Regra do Guia Prático (C100, campo 16): para modelo diferente de 55, emissão de
        # terceiros e situação 00 ou 01, VL_MERC deve ser a soma de VL_ITEM dos C170.
        if (
            doc.modelo != "55"
            and not doc.emissao_propria
            and doc.situacao in ("00", "01")
            and doc.valor_mercadorias is not None
        ):
            soma = sum((i.valor for i in doc.itens), Decimal(0))
            if soma != doc.valor_mercadorias:
                divergencias.append(
                    f"Linha {doc.linha}: VL_MERC do documento {doc.numero} "
                    f"({doc.valor_mercadorias}) difere da soma dos itens ({soma})"
                )
        atual = None

    for n, linha in enumerate(linhas, start=1):
        if not linha.startswith("|"):
            avisos.append(f"Linha {n} ignorada: não começa com '|'")
            continue
        reg = linha[1:].split("|", 1)[0]
        contagem[reg] += 1
        c = _Campos(linha)
        if reg == "0200" and c[2]:
            itens_cadastro[c[2]] = (c[3], c[8])
        elif reg == "C100":
            fechar()
            situacao = c[6] or ""
            atual = {
                "linha": n,
                "saida": c[2] == "1",
                "emissao_propria": c[3] == "0",
                "modelo": c[5] or "",
                "situacao": situacao,
                "numero": c[8] or "",
                "chave": c[9],
                "emissao": _data(c[10]),
                "valor_documento": _num(c[12]),
                "valor_mercadorias": _num(c[16]),
                "itens": [],
            }
        elif reg == "C170":
            if atual is None:
                avisos.append(f"Linha {n}: item C170 sem documento C100 antes dele")
                continue
            valor, num_item = _num(c[7]), c[2]
            if valor is None or num_item is None or not num_item.isdigit():
                avisos.append(f"Linha {n}: item C170 sem número ou valor válido")
                continue
            cadastro = itens_cadastro.get(c[3] or "", (None, None))
            atual["itens"].append(  # type: ignore[attr-defined]
                ItemSped(
                    numero=int(num_item),
                    codigo=c[3] or "",
                    descricao=cadastro[0],
                    ncm=cadastro[1],
                    cfop=c[11],
                    valor=valor,
                    desconto=_num(c[8]) or Decimal(0),
                    cst_icms=c[10],
                    cst_pis=c[25],
                    cst_cofins=c[31],
                )
            )
        elif reg == "9900" and c[2]:
            qtd = c[3]
            declarado_9900[c[2]] = int(qtd) if qtd and qtd.isdigit() else -1
        elif reg == "9999":
            total = c[2]
            qtd_9999 = int(total) if total and total.isdigit() else -1
    fechar()

    if qtd_9999 is None:
        raise ArquivoInvalido("O arquivo está incompleto: falta o registro 9999 de encerramento")
    if qtd_9999 != len(linhas):
        divergencias.append(
            f"O registro 9999 declara {qtd_9999} linhas, mas o arquivo tem {len(linhas)}"
        )
    for reg, declarado in sorted(declarado_9900.items()):
        if declarado != contagem[reg]:
            divergencias.append(
                f"O registro 9900 declara {declarado} registros {reg}, "
                f"mas o arquivo tem {contagem[reg]}"
            )
    for reg in sorted(set(contagem) - set(declarado_9900)):
        divergencias.append(f"O registro {reg} existe no arquivo mas não consta no 9900")
    return Escrituracao(cnpj, abertura[6] or "", inicio, fim, documentos, divergencias, avisos)
