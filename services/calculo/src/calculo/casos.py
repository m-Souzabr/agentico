"""Casos de referência do motor.

Cada caso é um arquivo JSON em `services/calculo/casos/`. O motor só é aceito quando acerta todos
ao centavo; se um caso falhar, o motor está errado, não o caso.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

PASTA = Path(__file__).resolve().parents[2] / "casos"
CAMPOS = ("id", "descricao", "entrada", "esperado", "fonte")


class CasoInvalido(ValueError):
    pass


@dataclass(frozen=True)
class Caso:
    id: str
    descricao: str
    entrada: dict[str, Any]
    esperado: dict[str, Decimal]
    fonte: str


def _arquivos(pasta: Path) -> list[Path]:
    return sorted(p for p in pasta.glob("*.json") if p.is_file())


def _decimal(valor: object, onde: str) -> Decimal:
    if isinstance(valor, float) or not isinstance(valor, str | int):
        raise CasoInvalido(f'{onde}: escreva o valor como texto, por exemplo "1234.56"')
    try:
        return Decimal(valor)
    except InvalidOperation:
        raise CasoInvalido(f'{onde}: "{valor}" não é um número') from None


def carregar_casos(pasta: Path = PASTA) -> list[Caso]:
    casos: list[Caso] = []
    vistos: set[str] = set()
    for arquivo in _arquivos(pasta):
        try:
            bruto = json.loads(arquivo.read_text(encoding="utf-8"))
        except json.JSONDecodeError as e:
            raise CasoInvalido(f"{arquivo.name}: JSON inválido ({e.msg})") from None
        faltando = [c for c in CAMPOS if c not in bruto]
        if faltando:
            raise CasoInvalido(f"{arquivo.name}: falta {', '.join(faltando)}")
        if bruto["id"] in vistos:
            raise CasoInvalido(f"{arquivo.name}: id {bruto['id']} repetido")
        vistos.add(bruto["id"])
        esperado = {
            k: _decimal(v, f"{arquivo.name}: esperado.{k}") for k, v in bruto["esperado"].items()
        }
        casos.append(
            Caso(bruto["id"], bruto["descricao"], bruto["entrada"], esperado, bruto["fonte"])
        )
    return casos
