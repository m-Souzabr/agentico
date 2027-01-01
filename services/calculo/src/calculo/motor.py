"""Ponto de entrada do motor: recebe uma entrada simples, devolve o resultado com a memória.

Operações já disponíveis (cada uma cresce conforme os casos de referência chegam):
    `simples.das`         RBT12, receita do mês, anexo -> faixa, alíquota efetiva e DAS
    `regular.apuracao`    vendas e compras com crédito -> IBS e CBS a recolher
    `diagnostico.*`       estimativas do semestre e a projeção delas (ver diagnostico.py)
Ainda não existe, de propósito: a comparação dentro e fora do DAS. Ela depende das regras dos
casos 25 a 30 (#9) e do formato dos casos de Marcio.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from calculo import diagnostico, regular, simples
from calculo.memoria import Memoria
from calculo.regras import Regra, Regras

CENTAVO = Decimal("0.01")


class EntradaInvalida(ValueError):
    pass


@dataclass(frozen=True)
class Resultado:
    saidas: dict[str, Decimal]
    memoria: Memoria
    regras_usadas: list[Regra] = field(default_factory=list)
    versao_das_regras: str = ""


def _dinheiro(entrada: Mapping[str, Any], campo: str) -> Decimal:
    if campo not in entrada:
        raise EntradaInvalida(f"Falta {campo} na entrada")
    valor = entrada[campo]
    if isinstance(valor, float):
        raise EntradaInvalida(f'{campo}: escreva o valor como texto, por exemplo "1234.56"')
    try:
        return Decimal(str(valor))
    except ArithmeticError:
        raise EntradaInvalida(f'{campo}: "{valor}" não é um número') from None


def _data(entrada: Mapping[str, Any], campo: str = "fato_gerador") -> date:
    if campo not in entrada:
        raise EntradaInvalida(f"Falta {campo} (data AAAA-MM-DD) na entrada")
    try:
        return date.fromisoformat(entrada[campo])
    except ValueError:
        raise EntradaInvalida(f'{campo}: "{entrada[campo]}" não é uma data AAAA-MM-DD') from None


def _das(regras: Regras, e: Mapping[str, Any], mem: Memoria) -> dict[str, Decimal]:
    em, rbt12 = _data(e), _dinheiro(e, "rbt12")
    anexo = str(e.get("anexo", ""))
    if not anexo:
        raise EntradaInvalida("Falta anexo na entrada")
    efetiva = simples.aliquota_efetiva(regras, anexo, rbt12, em, mem)
    valor = mem.registrar(
        "DAS do mês", "receita_mes x aliquota_efetiva", _dinheiro(e, "receita_mes") * efetiva
    )
    return {"aliquota_efetiva": efetiva, "das": valor}


def _regular(regras: Regras, e: Mapping[str, Any], mem: Memoria) -> dict[str, Decimal]:
    em = _data(e)
    vendas, compras = _dinheiro(e, "base_vendas"), _dinheiro(e, "base_compras_com_credito")
    saidas: dict[str, Decimal] = {}
    for tributo in ("cbs", "ibs"):
        saidas |= regular.apurar(regras, tributo, vendas, compras, em, mem)
    return saidas


def _regime_normal(regras: Regras, e: Mapping[str, Any], mem: Memoria) -> dict[str, Decimal]:
    regime = str(e.get("regime", ""))
    if regime not in ("presumido", "real"):
        raise EntradaInvalida("regime: use presumido ou real")
    return diagnostico.regime_normal(
        regras, regime, _dinheiro(e, "receita_media"), _dinheiro(e, "compras_media"),
        _data(e, "fato_gerador_atual"), _data(e), mem,
    )  # fmt: skip


def _simples_fora(regras: Regras, e: Mapping[str, Any], mem: Memoria) -> dict[str, Decimal]:
    parte = _dinheiro(e, "parte_empresas")
    if not 0 <= parte <= 1:
        raise EntradaInvalida("parte_empresas: use um número de 0 a 1")
    return diagnostico.simples(
        regras, _dinheiro(e, "receita_media"), _dinheiro(e, "compras_media"),
        _dinheiro(e, "pis_cofins_no_das"), parte, _data(e), mem,
    )  # fmt: skip


def _projecao(regras: Regras, e: Mapping[str, Any], mem: Memoria) -> dict[str, Decimal]:
    receita = _dinheiro(e, "receita_media")
    if receita <= 0:
        raise EntradaInvalida("receita_media: precisa ser maior que zero")
    return diagnostico.projecao(regras, _dinheiro(e, "impacto"), receita, _data(e), mem)


OPERACOES: dict[str, Callable[[Regras, Mapping[str, Any], Memoria], dict[str, Decimal]]] = {
    "simples.das": _das,
    "regular.apuracao": _regular,
    "diagnostico.regime_normal": _regime_normal,
    "diagnostico.simples": _simples_fora,
    "diagnostico.projecao": _projecao,
}


def arredondar(valor: Decimal) -> Decimal:
    """Centavo, meio para cima. A regra de arredondamento oficial ainda será conferida nos casos."""
    return valor.quantize(CENTAVO, rounding=ROUND_HALF_UP)


def calcular(entrada: Mapping[str, Any], regras: Regras) -> Resultado:
    operacao = entrada.get("operacao")
    if operacao not in OPERACOES:
        raise EntradaInvalida(
            f"Operação desconhecida: {operacao}. Disponíveis: {', '.join(OPERACOES)}"
        )
    memoria = Memoria()
    saidas = OPERACOES[operacao](regras, entrada, memoria)
    return Resultado(saidas, memoria, regras.usadas, regras.versao)
