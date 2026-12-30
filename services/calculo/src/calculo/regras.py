"""Regras fiscais com vigência, como o motor as enxerga.

O motor não tem alíquota, faixa, teto nem prazo escritos no código. Tudo chega como `Regra`,
escolhida pela data do fato gerador. Em produção a lista vem da tabela de regras revisadas
(`banco.regras`); nos casos de referência ela vem do próprio arquivo do caso.
"""

from __future__ import annotations

import hashlib
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Any


class SemRegra(LookupError):
    """Não há regra vigente para o tributo e a chave na data pedida."""


class RegraEmAberto(NotImplementedError):
    """O cálculo depende de uma decisão que ainda não foi registrada (casos 25 a 30, #9)."""


@dataclass(frozen=True)
class Regra:
    tributo: str
    chave: str
    valor: Decimal
    unidade: str  # "percentual", "fracao" ou "reais"
    vigencia_inicio: date
    vigencia_fim: date | None
    norma: str
    versao: str

    @property
    def id(self) -> str:
        return f"{self.tributo}.{self.chave}@{self.versao}"

    def fracao(self) -> Decimal:
        """O valor como fração (10% vira 0,10). Só vale para regras percentuais ou fracionárias."""
        if self.unidade == "percentual":
            return self.valor / Decimal(100)
        if self.unidade == "fracao":
            return self.valor
        raise ValueError(f"{self.id}: a unidade {self.unidade} não é uma taxa")

    def vale_em(self, dia: date) -> bool:
        return self.vigencia_inicio <= dia and (
            self.vigencia_fim is None or dia <= self.vigencia_fim
        )

    @classmethod
    def de_dicionario(cls, d: Mapping[str, Any]) -> Regra:
        fim = d.get("vigencia_fim")
        return cls(
            tributo=d["tributo"],
            chave=d["chave"],
            valor=Decimal(str(d["valor"])),
            unidade=d.get("unidade", "percentual"),
            vigencia_inicio=date.fromisoformat(d["vigencia_inicio"]),
            vigencia_fim=date.fromisoformat(fim) if fim else None,
            norma=d["norma"],
            versao=str(d.get("versao", "1")),
        )


class Regras:
    """Conjunto de regras. Guarda quais foram usadas para o resultado dizer a versão."""

    def __init__(self, regras: Iterable[Regra]) -> None:
        self._regras = list(regras)
        self._usadas: dict[str, Regra] = {}

    @classmethod
    def de_dicionarios(cls, itens: Iterable[Mapping[str, Any]]) -> Regras:
        return cls(Regra.de_dicionario(i) for i in itens)

    def existe(self, tributo: str, chave: str, em: date) -> bool:
        return any(
            r.tributo == tributo and r.chave == chave and r.vale_em(em) for r in self._regras
        )

    def vigente(self, tributo: str, chave: str, em: date) -> Regra:
        candidatas = [
            r for r in self._regras if r.tributo == tributo and r.chave == chave and r.vale_em(em)
        ]
        if not candidatas:
            raise SemRegra(f"Não há regra vigente para {tributo}.{chave} em {em.isoformat()}")
        if len(candidatas) > 1:
            ids = ", ".join(r.id for r in candidatas)
            raise SemRegra(
                f"Mais de uma regra vale para {tributo}.{chave} em {em.isoformat()}: {ids}"
            )
        regra = candidatas[0]
        self._usadas[regra.id] = regra
        return regra

    @property
    def usadas(self) -> list[Regra]:
        return [self._usadas[k] for k in sorted(self._usadas)]

    @property
    def versao(self) -> str:
        """Identifica o conjunto de regras que o cálculo usou. Muda se qualquer uma mudar."""
        bruto = "|".join(f"{r.id}={r.valor}:{r.vigencia_inicio}" for r in self.usadas)
        return hashlib.sha256(bruto.encode()).hexdigest()[:12]
