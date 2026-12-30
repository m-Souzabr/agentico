"""Roda os casos de referência contra o motor e diz, em português, o que diverge."""

from __future__ import annotations

from pathlib import Path

from calculo.casos import PASTA, Caso, carregar_casos
from calculo.motor import arredondar, calcular
from calculo.regras import Regras


def conferir(caso: Caso) -> list[str]:
    """Lista vazia: o caso passou, ao centavo."""
    regras = Regras.de_dicionarios(caso.entrada.get("regras", []))
    try:
        resultado = calcular(caso.entrada, regras)
    except Exception as e:  # o caso falha com o motivo, em vez de derrubar a rodada
        return [f"{type(e).__name__}: {e}"]
    problemas: list[str] = []
    for nome, esperado in caso.esperado.items():
        if nome not in resultado.saidas:
            problemas.append(f"{nome}: o motor não calcula este resultado")
            continue
        obtido = arredondar(resultado.saidas[nome])
        if obtido != arredondar(esperado):
            problemas.append(f"{nome}: esperado {esperado}, obtido {obtido}")
    return problemas


def rodar(pasta: Path = PASTA) -> dict[str, list[str]]:
    return {c.id: conferir(c) for c in carregar_casos(pasta)}


def relatorio(pasta: Path = PASTA) -> tuple[str, bool]:
    resultados = rodar(pasta)
    if not resultados:
        return (
            "Nenhum caso de referência ainda. Marcio os coloca em services/calculo/casos/.",
            True,
        )
    certos = sum(1 for p in resultados.values() if not p)
    linhas = [f"{certos} de {len(resultados)} casos certos ao centavo"]
    for id_, problemas in resultados.items():
        if problemas:
            linhas.append(f"  {id_}")
            linhas += [f"    - {p}" for p in problemas]
    return "\n".join(linhas), certos == len(resultados)
