"""IBS e CBS no regime regular: débito das vendas menos o crédito das compras.

As alíquotas vêm de regras (`cbs.aliquota`, `ibs.aliquota`), nunca do código.
Crédito maior que o débito vira saldo credor, sem ser negado nem compensado aqui.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from calculo.memoria import Memoria
from calculo.regras import Regras


def apurar(
    regras: Regras,
    tributo: str,
    base_vendas: Decimal,
    base_compras_com_credito: Decimal,
    em: date,
    memoria: Memoria,
) -> dict[str, Decimal]:
    aliquota = regras.vigente(tributo, "aliquota", em).fracao()
    rotulo = tributo.upper()
    debito = memoria.registrar(
        f"{rotulo} devido nas vendas", f"{base_vendas} x {aliquota}", base_vendas * aliquota
    )
    credito = memoria.registrar(
        f"{rotulo} creditado nas compras",
        f"{base_compras_com_credito} x {aliquota}",
        base_compras_com_credito * aliquota,
    )
    saldo = memoria.registrar(f"{rotulo} a recolher", f"{debito} - {credito}", debito - credito)
    return {
        f"{tributo}_debito": debito,
        f"{tributo}_credito": credito,
        f"{tributo}_a_recolher": max(saldo, Decimal(0)),
        f"{tributo}_saldo_credor": max(-saldo, Decimal(0)),
    }
