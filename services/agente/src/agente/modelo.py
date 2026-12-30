"""Fronteira com o modelo. O laço do agente só conhece esta interface."""

from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any, Protocol


@dataclass(frozen=True)
class ChamadaFerramenta:
    id: str
    nome: str
    argumentos: dict[str, Any]


@dataclass(frozen=True)
class RespostaModelo:
    itens: list[dict[str, Any]]  # itens de saída, como devem voltar na próxima chamada
    texto: str | None
    chamadas: list[ChamadaFerramenta]
    tokens_entrada: int
    tokens_saida: int
    chamadas_invalidas: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class Precos:
    """Preço por milhão de tokens, em dólares. Vem da configuração, nunca do código."""

    entrada_por_milhao: Decimal
    saida_por_milhao: Decimal

    def custo(self, tokens_entrada: int, tokens_saida: int) -> Decimal:
        return (
            Decimal(tokens_entrada) * self.entrada_por_milhao
            + Decimal(tokens_saida) * self.saida_por_milhao
        ) / Decimal(1_000_000)


class Modelo(Protocol):
    def responder(
        self,
        *,
        modelo: str,
        instrucoes: str,
        entrada: list[dict[str, Any]],
        ferramentas: list[dict[str, Any]],
        max_tokens_saida: int,
    ) -> RespostaModelo: ...
