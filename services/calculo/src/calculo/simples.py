"""Simples Nacional: faixa, alíquota efetiva e DAS, a partir da tabela de regras.

Convenção das chaves (tributo `simples`), para cada anexo e faixa:
    `<anexo>.faixa_<k>.limite_superior`   teto da receita bruta de 12 meses (RBT12) da faixa
    `<anexo>.faixa_<k>.aliquota_nominal`  alíquota nominal da faixa
    `<anexo>.faixa_<k>.parcela_deduzir`   parcela a deduzir, em reais
A tabela vem de regras revisadas (#8 e #26): este módulo só aplica a fórmula.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from calculo.memoria import Memoria
from calculo.regras import RegraEmAberto, Regras, SemRegra

LIMITE_DE_FAIXAS = 20


class ForaDoSimples(ValueError):
    """A receita passa do teto da última faixa: a decisão sobre a 6ª faixa está em aberto (#9)."""


def aliquota_efetiva(
    regras: Regras, anexo: str, rbt12: Decimal, em: date, memoria: Memoria
) -> Decimal:
    if rbt12 <= 0:
        raise RegraEmAberto(
            "Início de atividade (RBT12 zerado): a regra ainda não foi definida (#9)"
        )
    faixa = _faixa(regras, anexo, rbt12, em)
    prefixo = f"{anexo}.faixa_{faixa}"
    aliquota = regras.vigente("simples", f"{prefixo}.aliquota_nominal", em).fracao()
    deduzir = regras.vigente("simples", f"{prefixo}.parcela_deduzir", em).valor
    memoria.registrar("Faixa do Anexo", f"anexo {anexo}, RBT12 {rbt12}", Decimal(faixa))
    return memoria.registrar(
        "Alíquota efetiva",
        f"(RBT12 {rbt12} x {aliquota} - {deduzir}) / RBT12",
        (rbt12 * aliquota - deduzir) / rbt12,
    )


def _faixa(regras: Regras, anexo: str, rbt12: Decimal, em: date) -> int:
    for k in range(1, LIMITE_DE_FAIXAS + 1):
        chave = f"{anexo}.faixa_{k}.limite_superior"
        if not regras.existe("simples", chave, em):
            if k == 1:
                raise SemRegra(f"Não há tabela do Simples para o anexo {anexo} em {em.isoformat()}")
            break
        if rbt12 <= regras.vigente("simples", chave, em).valor:
            return k
    raise ForaDoSimples(
        f"RBT12 {rbt12} passa do teto do anexo {anexo}: regra da 6ª faixa em aberto (#9)"
    )
