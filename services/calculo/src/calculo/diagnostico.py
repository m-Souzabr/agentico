"""Estimativas do diagnóstico da carteira: quanto a CBS e o IBS mudam em um semestre.

São ESTIMATIVAS para ordenar clientes, não a simulação do parecer (#35). O que supõem:
- preço e volume iguais aos da média mensal lida dos balancetes;
- alíquota da tabela aplicada a toda a receita, sem redução setorial (uma regra própria do cliente
  na tabela tem preferência);
- crédito sobre todas as compras lidas do balancete.
ICMS e ISS ficam fora das duas pontas: nada muda neles aqui.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from calculo import regular
from calculo.memoria import Memoria
from calculo.regras import Regras

MESES = 6


def _no_semestre(rotulo: str, media: Decimal, memoria: Memoria) -> Decimal:
    return memoria.registrar(f"{rotulo} no semestre", f"{media} x {MESES} meses", media * MESES)


def regime_normal(
    regras: Regras, regime: str, receita_media: Decimal, compras_media: Decimal,
    em_atual: date, em_novo: date, memoria: Memoria,
) -> dict[str, Decimal]:  # fmt: skip
    """Presumido e real: PIS e Cofins de hoje contra CBS e IBS. Positivo: passa a pagar menos."""
    receita = _no_semestre("Receita", receita_media, memoria)
    compras = _no_semestre("Compras", compras_media, memoria)
    atual = Decimal(0)
    for tributo, nome in (("pis", "PIS"), ("cofins", "Cofins")):
        aliquota = regras.vigente(tributo, f"{regime}.aliquota", em_atual).fracao()
        # No lucro real o PIS e a Cofins já dão crédito das compras; no presumido, não.
        base = receita - compras if regime == "real" else receita
        formula = f"({receita} - {compras})" if regime == "real" else f"{receita}"
        atual += memoria.registrar(f"{nome} de hoje", f"{formula} x {aliquota}", base * aliquota)
    novo = Decimal(0)
    for tributo in ("cbs", "ibs"):
        s = regular.apurar(regras, tributo, receita, compras, em_novo, memoria)
        novo += s[f"{tributo}_a_recolher"] - s[f"{tributo}_saldo_credor"]
    impacto = memoria.registrar("Diferença no semestre", f"{atual} - {novo}", atual - novo)
    return {"atual": atual, "novo": novo, "impacto": impacto}


def simples(
    regras: Regras, receita_media: Decimal, compras_media: Decimal, pis_cofins_no_das: Decimal,
    parte_empresas: Decimal, em: date, memoria: Memoria,
) -> dict[str, Decimal]:  # fmt: skip
    """Recolher CBS e IBS fora do DAS, comparado a ficar. Positivo: há valor em sair.

    Ao sair, a empresa passa a ter crédito das compras e deixa de pagar a parte do DAS que a CBS
    substitui. O imposto a mais sobre vendas a empresas vira crédito de quem compra, por isso não
    pesa; sobre vendas a consumidores, é custo.
    """
    receita = _no_semestre("Receita", receita_media, memoria)
    compras = _no_semestre("Compras", compras_media, memoria)
    aliquota = Decimal(0)
    for tributo in ("cbs", "ibs"):
        aliquota += regras.vigente(tributo, "aliquota", em).fracao()
    credito = memoria.registrar(
        "Crédito das compras ao sair", f"{compras} x {aliquota}", compras * aliquota
    )
    a_mais = memoria.registrar(
        "Imposto a mais sobre as vendas ao sair",
        f"{receita} x ({aliquota} - {pis_cofins_no_das} de PIS e Cofins no DAS)",
        receita * (aliquota - pis_cofins_no_das),
    )
    sem_credito = memoria.registrar(
        "Parte vendida a consumidores", f"1 - {parte_empresas}", 1 - parte_empresas
    )
    impacto = memoria.registrar(
        "Valor de sair do DAS no semestre",
        f"{credito} - {a_mais} x {sem_credito}",
        credito - a_mais * sem_credito,
    )
    return {"credito_compras": credito, "imposto_a_mais": a_mais, "impacto": impacto}


def projecao(
    regras: Regras, impacto: Decimal, receita_media: Decimal, em: date, memoria: Memoria
) -> dict[str, Decimal]:
    """O efeito do semestre visto por mês e em 12 meses, e o reajuste de preço que o anula.

    Cada real a mais de preço também paga CBS e IBS; por isso o reajuste divide pelo que sobra.
    """
    receita = _no_semestre("Receita", receita_media, memoria)
    if receita <= 0:
        raise ValueError("a receita média precisa ser maior que zero")
    aliquota = Decimal(0)
    for tributo in ("cbs", "ibs"):
        aliquota += regras.vigente(tributo, "aliquota", em).fracao()
    perda = max(-impacto, Decimal(0))
    return {
        "mensal": memoria.registrar("Efeito por mês", f"{impacto} / {MESES}", impacto / MESES),
        "anual": memoria.registrar("Efeito em 12 meses", f"{impacto} x 2", impacto * 2),
        "sobre_receita": memoria.registrar(
            "Efeito sobre a receita", f"{impacto} / {receita}", impacto / receita
        ),
        "reajuste": memoria.registrar(
            "Reajuste de preço que anula a perda",
            f"{perda} / ({receita} x (1 - {aliquota}))",
            perda / (receita * (1 - aliquota)),
        ),
    }
