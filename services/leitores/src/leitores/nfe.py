"""Leitor de NF-e e NFC-e (XML), com os campos da reforma (grupo IBSCBS, NT 2025.002).

Lê o que está no documento e confere os totais; não calcula imposto nenhum.
O XML é tratado como dado não confiável: DTD e entidades são recusados.
"""

import re
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal, InvalidOperation
from xml.etree.ElementTree import Element  # só para tipos; o parse usa defusedxml

from defusedxml import DefusedXmlException
from defusedxml.ElementTree import fromstring

from leitores.erros import ArquivoInvalido

TAMANHO_MAXIMO = 5 * 1024 * 1024
# Com o CNPJ alfanumérico, o trecho do CNPJ na chave pode ter letras (premissa: DV por ASCII - 48).
_CHAVE = re.compile(r"^[0-9A-Z]{43}[0-9]$")


@dataclass(frozen=True)
class ItemNota:
    numero: int
    codigo: str
    descricao: str
    ncm: str | None
    cfop: str | None
    valor: Decimal
    desconto: Decimal
    cst_icms: str | None
    cst_pis: str | None
    cst_cofins: str | None
    cst_ibs_cbs: str | None
    c_class_trib: str | None
    base_ibs_cbs: Decimal | None
    valor_ibs: Decimal | None
    valor_cbs: Decimal | None


@dataclass(frozen=True)
class NotaFiscal:
    chave: str
    modelo: str
    serie: str
    numero: str
    emissao: date | None
    saida: bool | None  # tpNF: 1 = saída, 0 = entrada (do ponto de vista do emitente)
    emitente: str | None
    destinatario: str | None
    situacao: str  # autorizada | sem_protocolo | cStat NNN
    itens: list[ItemNota]
    total_produtos: Decimal | None
    total_desconto: Decimal | None
    total_nota: Decimal | None
    total_ibs: Decimal | None
    total_cbs: Decimal | None
    divergencias: list[str] = field(default_factory=list)


def _nome(el: Element) -> str:
    return el.tag.rsplit("}", 1)[-1]


def _filho(el: Element | None, *caminho: str) -> Element | None:
    atual = el
    for nome in caminho:
        if atual is None:
            return None
        atual = next((c for c in atual if _nome(c) == nome), None)
    return atual


def _texto(el: Element | None, *caminho: str) -> str | None:
    alvo = _filho(el, *caminho)
    if alvo is None or alvo.text is None:
        return None
    return alvo.text.strip() or None


def _decimal(el: Element | None, *caminho: str) -> Decimal | None:
    t = _texto(el, *caminho)
    if t is None:
        return None
    try:
        valor = Decimal(t)
    except InvalidOperation:
        raise ArquivoInvalido(
            f"Valor numérico inválido em {'/'.join(caminho)}: {t[:30]!r}"
        ) from None
    if not valor.is_finite():
        raise ArquivoInvalido(f"Valor numérico inválido em {'/'.join(caminho)}")
    return valor


def dv_chave(base43: str) -> int:
    """DV da chave: módulo 11, pesos 2 a 9 da direita para a esquerda, valor ASCII - 48."""
    soma = sum((ord(d) - 48) * (2 + i % 8) for i, d in enumerate(reversed(base43)))
    resto = soma % 11
    return 0 if resto < 2 else 11 - resto


def _cst_filho(grupo: Element | None, tags: tuple[str, ...]) -> str | None:
    """O CST fica um nível abaixo (ICMS00, PISAliq...): pega o primeiro que existir."""
    if grupo is None:
        return None
    for variante in grupo:
        for tag in tags:
            valor = _texto(variante, tag)
            if valor:
                return valor
    return None


def _item(det: Element) -> ItemNota:
    prod, imposto = _filho(det, "prod"), _filho(det, "imposto")
    if prod is None:
        raise ArquivoInvalido("Item sem o grupo prod")
    try:
        numero = int(det.attrib.get("nItem", ""))
    except ValueError:
        raise ArquivoInvalido("Item sem número (nItem)") from None
    valor = _decimal(prod, "vProd")
    if valor is None:
        raise ArquivoInvalido(f"Item {numero} sem valor (vProd)")
    ibscbs = _filho(imposto, "IBSCBS")
    g = _filho(ibscbs, "gIBSCBS")
    return ItemNota(
        numero=numero,
        codigo=_texto(prod, "cProd") or "",
        descricao=_texto(prod, "xProd") or "",
        ncm=_texto(prod, "NCM"),
        cfop=_texto(prod, "CFOP"),
        valor=valor,
        desconto=_decimal(prod, "vDesc") or Decimal(0),
        cst_icms=_cst_filho(_filho(imposto, "ICMS"), ("CST", "CSOSN")),
        cst_pis=_cst_filho(_filho(imposto, "PIS"), ("CST",)),
        cst_cofins=_cst_filho(_filho(imposto, "COFINS"), ("CST",)),
        cst_ibs_cbs=_texto(ibscbs, "CST"),
        c_class_trib=_texto(ibscbs, "cClassTrib"),
        base_ibs_cbs=_decimal(g, "vBC"),
        valor_ibs=_decimal(g, "vIBS"),
        valor_cbs=_decimal(g, "gCBS", "vCBS"),
    )


def _situacao(raiz: Element) -> str:
    stat = _texto(_filho(raiz, "protNFe", "infProt"), "cStat") if _nome(raiz) == "nfeProc" else None
    if stat is None:
        return "sem_protocolo"
    return "autorizada" if stat in ("100", "150") else f"cStat {stat}"


def _soma(valores: list[Decimal | None]) -> Decimal | None:
    presentes = [v for v in valores if v is not None]
    return sum(presentes, Decimal(0)) if presentes else None


def ler_nfe(conteudo: bytes) -> NotaFiscal:
    if len(conteudo) > TAMANHO_MAXIMO:
        raise ArquivoInvalido("O XML passa de 5 MB")
    try:
        raiz = fromstring(conteudo, forbid_dtd=True, forbid_entities=True, forbid_external=True)
    except DefusedXmlException:
        raise ArquivoInvalido("O XML contém DTD ou entidades externas e foi recusado") from None
    except Exception:
        raise ArquivoInvalido("O arquivo não é um XML válido") from None
    nome_raiz = _nome(raiz)
    if nome_raiz in ("procEventoNFe", "resNFe", "resEvento", "retEnviNFe"):
        raise ArquivoInvalido("Este XML é um evento ou resumo, não uma NF-e completa")
    nfe = raiz if nome_raiz == "NFe" else _filho(raiz, "NFe")
    inf = _filho(nfe, "infNFe")
    if inf is None:
        raise ArquivoInvalido("Não encontrei uma NF-e neste XML (falta infNFe)")

    chave = inf.attrib.get("Id", "").removeprefix("NFe")
    if not _CHAVE.match(chave):
        raise ArquivoInvalido(
            "A chave de acesso não tem 44 posições (43 de 0-9 ou A-Z e o dígito final)"
        )
    if dv_chave(chave[:43]) != int(chave[43]):
        raise ArquivoInvalido("O dígito verificador da chave de acesso não confere")

    ide = _filho(inf, "ide")
    modelo = _texto(ide, "mod") or ""
    if modelo not in ("55", "65"):
        raise ArquivoInvalido(f"Modelo {modelo or 'ausente'} não é NF-e (55) nem NFC-e (65)")
    emissao = None
    texto_emissao = _texto(ide, "dhEmi") or _texto(ide, "dEmi")
    if texto_emissao:
        try:
            emissao = date.fromisoformat(texto_emissao[:10])
        except ValueError:
            raise ArquivoInvalido("Data de emissão inválida") from None
    tp = _texto(ide, "tpNF")

    itens = [_item(d) for d in inf if _nome(d) == "det"]
    if not itens:
        raise ArquivoInvalido("A nota não tem itens")
    numeros = [i.numero for i in itens]
    if len(set(numeros)) != len(numeros):
        raise ArquivoInvalido("A nota tem itens com o mesmo número")

    tot = _filho(inf, "total")
    icms_tot = _filho(tot, "ICMSTot")
    ibs_tot = _filho(tot, "IBSCBSTot")
    nota = NotaFiscal(
        chave=chave,
        modelo=modelo,
        serie=_texto(ide, "serie") or "",
        numero=_texto(ide, "nNF") or "",
        emissao=emissao,
        saida={"1": True, "0": False}.get(tp or ""),
        emitente=_texto(inf, "emit", "CNPJ") or _texto(inf, "emit", "CPF"),
        destinatario=_texto(inf, "dest", "CNPJ")
        or _texto(inf, "dest", "CPF")
        or _texto(inf, "dest", "idEstrangeiro"),
        situacao=_situacao(raiz),
        itens=itens,
        total_produtos=_decimal(icms_tot, "vProd"),
        total_desconto=_decimal(icms_tot, "vDesc"),
        total_nota=_decimal(icms_tot, "vNF"),
        total_ibs=_decimal(ibs_tot, "gIBS", "vIBS"),
        total_cbs=_decimal(ibs_tot, "gCBS", "vCBS"),
    )
    nota.divergencias.extend(_conferir(nota))
    return nota


def _conferir(n: NotaFiscal) -> list[str]:
    """Confere os totais do documento com a soma dos itens. Só aponta; não corrige."""
    achados: list[str] = []
    pares = [
        (
            "valor dos produtos (vProd)",
            n.total_produtos,
            sum((i.valor for i in n.itens), Decimal(0)),
        ),
        ("desconto (vDesc)", n.total_desconto, sum((i.desconto for i in n.itens), Decimal(0))),
        ("IBS (vIBS)", n.total_ibs, _soma([i.valor_ibs for i in n.itens])),
        ("CBS (vCBS)", n.total_cbs, _soma([i.valor_cbs for i in n.itens])),
    ]
    for rotulo, total, soma in pares:
        if total is not None and soma is not None and total != soma:
            achados.append(
                f"O total de {rotulo} do documento ({total}) difere da soma dos itens ({soma})"
            )
    return achados
