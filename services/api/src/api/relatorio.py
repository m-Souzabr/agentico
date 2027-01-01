"""O relatório do cliente em Markdown: situação, impacto, projeção, recomendações e providências.

O texto é montado aqui a partir da análise, sem IA. Vira parecer só com a aprovação do contador.
"""

from datetime import date
from decimal import Decimal
from typing import Any

from banco.tarefas import CHECKLIST
from banco.workflows import REGIMES

from api.analise import brl, pct


def _lista(itens: list[str]) -> str:
    return "\n".join(f"- {i}" for i in itens)


def recomendacoes(a: dict[str, Any]) -> list[str]:
    """O que fazer, pela situação do cliente. Serve ao relatório e ao plano de ação."""
    saida: list[str] = []
    if a["situacao"] == "perde":
        reajuste = pct(a["projecao"]["reajuste"])
        saida += [
            f"Rever a formação de preço: um reajuste de {reajuste} anularia a perda estimada",
            "Revisar os contratos em vigor para saber quais permitem repasse",
            "Buscar crédito nas compras: conferir fornecedores e despesas hoje sem crédito",
        ]
    elif a["situacao"] == "ganha":
        saida += [
            "Decidir quanto do ganho estimado vira preço menor e quanto vira margem",
            "Conferir se os fornecedores vão destacar CBS e IBS, porque o ganho depende do crédito",
        ]
    elif a["situacao"] == "decidir":
        ate = f" até {date.fromisoformat(a['prazo']):%d/%m/%Y}" if a.get("prazo") else ""
        saida += [
            f"Decidir{ate} se recolhe CBS e IBS fora do DAS",
            "Confirmar com os principais compradores se eles aproveitam o crédito",
        ]
    elif a["situacao"] == "sem_mudanca":
        saida.append(
            "Ficar no DAS por enquanto e refazer a conta se as vendas a empresas ou as compras mudarem"
            if a["regime"] == "simples"
            else "Manter o acompanhamento e refazer a conta se receita ou compras mudarem"
        )
    return saida


def _riscos_e_oportunidades(a: dict[str, Any]) -> list[str]:
    saida = {
        "perde": ["Risco: margem menor se o preço não mudar"],
        "ganha": ["Oportunidade: carga menor que a de hoje, se o crédito das compras se confirmar"],
        "decidir": ["Oportunidade: gerar crédito para quem compra e aproveitar o das compras, fora do DAS"],
        "sem_mudanca": ["Risco: comprador do regime regular pode preferir fornecedor que gera mais crédito"]
        if a["regime"] == "simples"
        else [],
    }.get(a["situacao"], [])
    if a["confianca"] != "alta":
        saida = [*saida, "Risco: a estimativa tem poucos dados e pode mudar com os próximos balancetes"]
    return saida + [f"Ponto de revisão: {m['texto']}" for m in a["motivos"] if m["tipo"] == "revisao"]


def conclusao(a: dict[str, Any]) -> str:
    p, inicio = a["projecao"], date.fromisoformat(a["periodo"])
    quando = f"no semestre que começa em {inicio:%m/%Y}"
    if a["situacao"] == "perde":
        return (
            f"A empresa deve pagar {brl(abs(Decimal(a['valor'])))} a mais {quando},"
            f" o equivalente a {pct(abs(Decimal(p['sobre_receita'])))} da receita, se nada mudar."
        )
    if a["situacao"] == "ganha":
        return f"A empresa deve pagar {brl(a['valor'])} a menos {quando}, se nada mudar."
    if a["situacao"] == "decidir":
        return f"Recolher CBS e IBS fora do DAS pode valer {brl(a['valor'])} {quando}."
    if a["regime"] == "simples":
        return f"Ficar no DAS é a melhor escolha nesta estimativa, {quando}."
    return f"A estimativa não mostra mudança {quando}."


def _efeito(a: dict[str, Any], valor: Decimal) -> str:
    """O sinal em palavras: quem recebe o parecer não precisa saber se menos é bom ou ruim."""
    if valor == 0:
        return "Efeito"
    if a["situacao"] == "decidir":
        return "Ganho possível"
    return "A pagar a mais" if valor < 0 else "A pagar a menos"


def relatorio(a: dict[str, Any]) -> str:
    p = a["projecao"]
    inicio = date.fromisoformat(a["periodo"])
    situacao = [
        f"Regime tributário: {REGIMES[a['regime']]}",
        f"Receita média por mês: {brl(a['receita_media'])}",
        f"Compras médias por mês: {brl(a['compras_media'])}",
    ]
    premissas = [
        f"Semestre analisado: a partir de {inicio:%m/%Y}",
        f"Confiança da estimativa: {({'alta': 'alta', 'media': 'média', 'baixa': 'baixa'})[a['confianca']]}",
        *a["ressalvas"],
    ]
    projecoes = [f"{_efeito(a, v)} {quando}: {brl(abs(v))}" for quando, v in (
        ("por mês", Decimal(p["mensal"])), ("em 12 meses", Decimal(p["anual"])),
    )]  # fmt: skip
    rever = [
        "Mudança de alíquota ou de regra da transição",
        "Mudança de regime, de receita ou de compras do cliente",
        "Chegada de balancete ou de notas de novos meses",
    ]
    partes = [
        f"# Impacto da reforma tributária: {a['nome']}",
        "## Conclusão", conclusao(a),
        "## Situação atual", _lista(situacao),
        "## Resultado", _lista([f"{r['rotulo']}: {brl(r['valor'])}" for r in a["resultado"]]),
        "## Projeções", _lista(projecoes),
        "## Riscos e oportunidades", _lista(_riscos_e_oportunidades(a) or ["Nenhum ponto relevante"]),
        "## Recomendações", _lista(recomendacoes(a)),
        "## Providências", _lista(list(CHECKLIST[a["regime"]])),
        "## Premissas", _lista(premissas),
        "## Quando rever", _lista(rever),
    ]  # fmt: skip
    return "\n\n".join(partes) + "\n"
