"""Memória de cálculo: cada passo com o que foi feito, a conta e o valor."""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal


@dataclass(frozen=True)
class Linha:
    passo: int
    descricao: str
    formula: str
    valor: Decimal


@dataclass
class Memoria:
    linhas: list[Linha] = field(default_factory=list)

    def registrar(self, descricao: str, formula: str, valor: Decimal) -> Decimal:
        """Anota o passo e devolve o valor, para a conta seguir na mesma linha."""
        self.linhas.append(Linha(len(self.linhas) + 1, descricao, formula, valor))
        return valor

    def texto(self) -> str:
        return "\n".join(
            f"{ln.passo}. {ln.descricao}: {ln.formula} = {ln.valor}" for ln in self.linhas
        )
