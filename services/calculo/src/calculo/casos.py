"""Casos de referência do motor e a trava que impede mudá-los sem a aprovação de Marcio.

Cada caso é um arquivo JSON em `services/calculo/casos/`. A trava (`TRAVA.sha256`) guarda o
hash de cada arquivo. O teste compara os dois: qualquer caso alterado, apagado ou acrescentado
quebra o CI, e a trava só muda por uma revisão de Marcio (`.github/CODEOWNERS`). Quem programa
o motor não atualiza a trava.
"""

from __future__ import annotations

import hashlib
import json
import sys
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

PASTA = Path(__file__).resolve().parents[2] / "casos"
TRAVA = "TRAVA.sha256"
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


def hash_de(arquivo: Path) -> str:
    return hashlib.sha256(arquivo.read_bytes()).hexdigest()


def calcular_trava(pasta: Path = PASTA) -> dict[str, str]:
    return {p.name: hash_de(p) for p in _arquivos(pasta)}


def ler_trava(pasta: Path = PASTA) -> dict[str, str]:
    arquivo = pasta / TRAVA
    if not arquivo.exists():
        return {}
    trava: dict[str, str] = {}
    for linha in arquivo.read_text(encoding="utf-8").splitlines():
        if linha.strip():
            digest, _, nome = linha.partition("  ")
            trava[nome] = digest
    return trava


def divergencias(pasta: Path = PASTA) -> list[str]:
    """Diz, em português, o que mudou em relação à trava. Lista vazia: nada mudou."""
    travada, atual = ler_trava(pasta), calcular_trava(pasta)
    problemas = [
        f"{n}: caso alterado" for n in sorted(atual) if n in travada and atual[n] != travada[n]
    ]
    problemas += [f"{n}: caso novo, fora da trava" for n in sorted(set(atual) - set(travada))]
    problemas += [f"{n}: caso apagado" for n in sorted(set(travada) - set(atual))]
    return problemas


def escrever_trava(pasta: Path = PASTA) -> None:
    linhas = [f"{d}  {n}" for n, d in calcular_trava(pasta).items()]
    (pasta / TRAVA).write_text("\n".join(linhas) + ("\n" if linhas else ""), encoding="utf-8")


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


def main(argv: list[str], pasta: Path = PASTA) -> int:
    """`python -m calculo.casos` confere a trava; `--atualizar` a refaz (só Marcio)."""
    if "--atualizar" in argv:
        escrever_trava(pasta)
        print(f"Trava atualizada: {len(calcular_trava(pasta))} casos")
        return 0
    problemas = divergencias(pasta)
    for p in problemas:
        print(p)
    return 1 if problemas else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
